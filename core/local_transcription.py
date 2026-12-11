"""Bounded offline re-transcription; Vosk remains the streaming endpoint detector."""
from __future__ import annotations
import base64,json,os,queue,subprocess,threading,time,sys,re,collections
from difflib import SequenceMatcher
from pathlib import Path
import numpy as np
from core.speech_address import normalize_address,fold
ROOT=Path(__file__).resolve().parents[1]

def speech_settings():
 try:return json.loads((ROOT/'config/speech_input.json').read_text(encoding='utf-8'))
 except (OSError,ValueError):return {}

def assess_transcripts(original,candidate,quality):
 """Independent second pass may repair words, never silently change intent."""
 from core.speech_address import normalize_voice_contact
 before=normalize_voice_contact(original);after=normalize_voice_contact(candidate)
 words=lambda s:re.findall(r'\w+',fold(s))
 a,b=words(before),words(after)
 protected={'no','nunca','jamas','tampoco','sin','ni','cero','uno','una','dos','tres','cuatro','cinco','seis','siete','ocho','nueve','diez','once','doce','veinte','treinta','cien','ciento','mil','millon','millones','borra','borrar','elimina','eliminar','envia','enviar','manda','mandar','compra','comprar','paga','pagar','publica','publicar','ejecuta','ejecutar','apaga','apagar'}
 critical=lambda tokens:[(w,tuple(tokens[max(0,i-1):i+2])) for i,w in enumerate(tokens) if w in protected or any(c.isdigit() for c in w)]
 reliable=bool(b) and quality.get('avg_logprob',-99)>=-.75 and quality.get('no_speech_prob',1)<.5
 if not reliable:return {'text':before,'needs_confirmation':True,'reason':'second_pass_unavailable_or_uncertain'}
 same=critical(a)==critical(b)
 overlap=sum((collections.Counter(a)&collections.Counter(b)).values())/max(1,len(a),len(b))
 substantial=not same or overlap<.65 or len(b)>max(6,len(a)*1.6)
 # Never replace a disputed negation, quantity or command in the displayed text.
 # Bag overlap alone also misses reordered words (e.g. which item to delete).
 reordered=a!=b and collections.Counter(a)==collections.Counter(b)
 substantial=substantial or reordered
 return {'text':before if substantial else after,'needs_confirmation':substantial,'reason':'recognizers_disagree' if substantial else 'verified_second_pass'}

def select_transcript(fallback,refined):
 """Keep streaming spelling when the second pass only offers a near duplicate."""
 original=normalize_address(fallback);candidate=normalize_address(refined)
 clean=lambda value: ''.join(c for c in fold(value) if c.isalnum())
 if not candidate:return original
 if original:
  words=lambda value: re.findall(r'\w+',fold(value))
  before=words(original);after=words(candidate)
  # A small second-pass model must not remove a negation, number, or half a sentence.
  if len(after)<len(before)*.85 or len(after)>len(before)*1.35:return original
  critical=lambda tokens: [word for word in tokens if word in {'no','nunca','sin','ni'} or any(c.isdigit() for c in word)]
  if critical(before)!=critical(after):return original
  shared=sum((collections.Counter(before)&collections.Counter(after)).values())
  if shared<.8*len(before):return original
 if original and SequenceMatcher(None,clean(original),clean(candidate)).ratio()>=.85:return original
 return candidate

class SpeechAudio:
 def __init__(self,rate):self.rate=rate;self.pre=bytearray();self.data=bytearray();self.active=False;self.too_long=False
 def reset(self):self.pre.clear();self.data.clear();self.active=False;self.too_long=False
 def feed(self,block):
  samples=np.frombuffer(block,np.int16).astype(float);rms=float(np.sqrt(np.mean(samples*samples))) if len(samples) else 0.
  if not self.active:
   self.pre.extend(block);limit=int(self.rate*.30)*2
   if len(self.pre)>limit:del self.pre[:-limit]
   if rms>65:self.active=True;self.data.extend(self.pre);self.pre.clear()
  else:self.data.extend(block)
  if len(self.data)>self.rate*2*25:self.too_long=True;self.data.clear()
 def finish(self):
  result=bytes(self.data) if not self.too_long else b'';self.reset();return result

class LocalTranscriber:
 def __init__(self):self.lock=threading.Lock();self.process=None;self.responses=queue.Queue();self.ready=threading.Event();self.counter=0;self.started=False;self.busy=threading.Event()
 def command(self):
  configured=speech_settings().get('model_dir','models/speech-whisper-tiny')
  model=ROOT/str(configured)
  if not model.is_dir():model=ROOT/'models/speech-whisper-tiny'
  if getattr(sys,'frozen',False):return [str(ROOT/'speech-runtime/CYRA-Local-STT.exe'),'--model-dir',str(model)]
  return [str(ROOT/'.speech-local/Scripts/python.exe'),'-u',str(ROOT/'core/local_stt_worker.py'),'--model-dir',str(model)]
 def available(self):return Path(self.command()[0]).is_file() and (Path(self.command()[-1])/'model.bin').is_file()
 def start(self):
  if not self.available():return False
  if self.process and self.process.poll() is None:return True
  self.ready.clear();self.busy.clear();self.responses=queue.Queue()
  self.process=subprocess.Popen(self.command(),stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,encoding='utf-8',bufsize=1,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
  process=self.process;responses=self.responses
  def read():
   try:
    for line in process.stdout:
     if self.process is not process:break
     try:value=json.loads(line)
     except ValueError:continue
     if value.get('ready'):self.ready.set()
     else:self.busy.clear();responses.put(value)
   except Exception:pass
  threading.Thread(target=read,daemon=True,name='CYRA-offline-STT-reader').start();return True
 def transcribe(self,pcm,rate,fallback,timeout=2):
  fallback=normalize_address(fallback)
  verify=speech_settings().get('verify',False)
  if verify:timeout=float(speech_settings().get('timeout_seconds',5))
  def unavailable(seconds=0.,failure='unknown'):return {'text':fallback,'engine':'vosk','refinementSeconds':seconds,'needs_confirmation':verify,'reason':'second_pass_unavailable','failure':failure,'cleanup_failure':getattr(self,'cleanup_failure','')}
  if not pcm:return unavailable(failure='empty_audio')
  if self.busy.is_set():return unavailable(failure='worker_busy')
  with self.lock:
   started=time.monotonic()
   try:
    if not self.start():return unavailable(round(time.monotonic()-started,3),'runtime_unavailable')
    # Model startup shares the request budget, rather than rejecting after 250 ms.
    if not self.ready.wait(max(0.,timeout-(time.monotonic()-started))):
     self._discard_worker()
     return unavailable(round(time.monotonic()-started,3),'worker_startup_timeout')
    if time.monotonic()-started>=timeout:return unavailable(round(time.monotonic()-started,3),'worker_startup_timeout')
    self.counter+=1;rid=self.counter;self.busy.set()
    self.process.stdin.write(json.dumps({'id':rid,'pcm':base64.b64encode(pcm).decode(),'rate':int(rate)})+'\n');self.process.stdin.flush()
    deadline=started+timeout
    while True:
     value=self.responses.get(timeout=max(.01,deadline-time.monotonic()))
     if value.get('id')==rid:break
     if time.monotonic()>=deadline:raise TimeoutError()
    if value.get('error'):return unavailable(round(time.monotonic()-started,3),'worker_error:'+str(value['error'])[:80])
    text=str(value.get('text') or '').strip()
    decision=assess_transcripts(fallback,text,value.get('quality',{})) if verify else {'text':select_transcript(fallback,text)}
    return {**decision,'quality':value.get('quality',{}),'refined_transcript':text,'engine':'whisper-local' if text else 'vosk','refinementSeconds':round(time.monotonic()-started,3)}
   except (queue.Empty,TimeoutError):
    self._discard_worker()
    return unavailable(round(time.monotonic()-started,3),'recognition_timeout')
   except Exception as error:
    self._discard_worker()
    return unavailable(round(time.monotonic()-started,3),'transport_error:'+type(error).__name__)
 def _discard_worker(self):
  # Windows venv launchers may own a second Python process. Kill that tree while
  # its root is still alive; never select a process by executable/model name.
  process=self.process;self.process=None;self.ready.clear();self.busy.clear()
  self.cleanup_failure=''
  if process and process.poll() is None:
   try:
    if os.name=='nt':
     result=subprocess.run(['taskkill','/PID',str(process.pid),'/T','/F'],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=1.5,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
     if result.returncode and process.poll() is None:raise RuntimeError('tree_cleanup_failed')
    else:process.terminate()
    process.wait(timeout=.25)
   except Exception as error:
    self.cleanup_failure=type(error).__name__
    # Best effort fallback is limited to the exact child handle we created.
    try:process.terminate()
    except Exception:pass
  if process:
   def close_pipes():
    # TextIOWrapper.close may wait on a blocked reader's lock or flush stdin.
    # Keep disposal off the microphone thread even if OS tree cleanup failed.
    for name in ('stdin','stdout','stderr'):
     stream=getattr(process,name,None)
     if stream is not None:
      try:stream.close()
      except Exception:pass
   threading.Thread(target=close_pipes,daemon=True,name='CYRA-offline-STT-dispose').start()
 def stop(self):
  self._discard_worker()
