"""Short local camera checks, conversation inactivity and uncertain voice origin."""
from __future__ import annotations
import collections,json,re,threading,time
from pathlib import Path
import numpy as np
from core import face_identity as faces

def settings():
 cfg={}
 for name in ['cyra_config.json','api_keys.json']:
  try:
   data=json.loads((faces.ROOT/'config'/name).read_text(encoding='utf-8'))
   if isinstance(data,dict):cfg.update(data)
  except (OSError,ValueError):pass
 return cfg

def close_camera():
 from actions.camera_vision import release_camera
 release_camera()
 # Also release a preview opened through the older registration UI.
 from actions.face_identifier import get_face_system
 system=get_face_system()
 cleanup=getattr(system,'cleanup',None)
 if cleanup:cleanup()

def mouth_evidence(samples):
 """Motion cue, never proof of who produced a voice or of a TV source."""
 usable=[s for s in samples if s.get('voiced') and s.get('mouth') is not None and s.get('cheeks') is not None]
 if len(usable)<5 or usable[-1]['at']-usable[0]['at']<.45:return 'insufficient'
 def normalized(patch):
  patch=np.asarray(patch,dtype=float);return (patch-patch.mean())/max(float(patch.std()),12.)
 mouth=[];cheeks=[]
 for previous,current in zip(usable,usable[1:]):
  mouth.append(float(np.mean(np.abs(normalized(current['mouth'])-normalized(previous['mouth'])))))
  cheeks.append(float(np.mean(np.abs(normalized(current['cheeks'])-normalized(previous['cheeks'])))))
 m=float(np.median(mouth));c=float(np.median(cheeks))
 if m<.055 and c<.10:return 'not_moving'
 if m>.14 and m>c*1.4+.025:return 'moving'
 return 'uncertain'

def acoustic_signature(pcm,rate):
 samples=np.frombuffer(pcm,np.int16).astype(float)
 if len(samples)<rate*.6:return None
 # Transient spectral shape is only a reason to look, not voice identification.
 window=max(256,int(rate*.025));hop=max(128,int(rate*.0125));bands=np.geomspace(100,min(4500,rate*.45),21)
 rows=[];freq=np.fft.rfftfreq(window,1/rate)
 for start in range(0,len(samples)-window,hop):
  frame=samples[start:start+window]
  if np.sqrt(np.mean(frame*frame))<220:continue
  power=np.abs(np.fft.rfft(frame*np.hanning(window)))**2
  rows.append([np.log1p(power[(freq>=low)&(freq<high)].mean()) if np.any((freq>=low)&(freq<high)) else 0 for low,high in zip(bands,bands[1:])])
 if len(rows)<15:return None
 value=np.median(rows,axis=0);value-=value.mean();norm=np.linalg.norm(value)
 return value/norm if norm else None

class ConversationPresence:
 def __init__(self,owner,clock=time.monotonic):
  self.owner=owner;self.clock=clock;self.lock=threading.RLock();self.last_activity=None;self.identity_cached=False;self.last_verified=None;self.last_signature=None
  self.last_probe=-1e9;self.thread=None;self.result=None;self.ready=threading.Event();self.last_voice=-1e9
  self.audio=bytearray();self.rate=16000;self.speech_start=None;self.last_partial='';self.signatures=collections.deque(maxlen=4)
  self.pending_environment=False;self.tv_confirmed=False;self.nearby_people=False;self.voice_origin='unknown';self.mouth_state='not_observed';self.last_question=-1e9;self.last_face_count=None;self.last_seen=None;self.tv_state=None;self.people_state=None;self.environment_reported_at=None
  self.options={'idle_seconds':180,'brief_check_on_doubt':True,'probe_seconds':1.25,'doubt_cooldown_seconds':30}
  self.configure()
 def configure(self):
  custom=settings().get('camera_presence') or {}
  for key in self.options:
   if key in custom:self.options[key]=custom[key]
  # This user's idle interval is three minutes; bound invalid configuration.
  self.options['idle_seconds']=max(1,float(self.options['idle_seconds']))
 def activity(self):
  with self.lock:self.last_activity=self.clock()
 def accepted_identity(self):
  with self.lock:self.identity_cached=True;self.last_verified=self.clock()
 def due(self):
  with self.lock:
   stamps=[value for value in [self.last_activity,self.last_verified] if value is not None]
   return not self.identity_cached or not stamps or self.clock()-max(stamps)>self.options['idle_seconds']
 def cached(self):return not self.due()
 def reset_utterance(self):
  with self.lock:self.audio.clear();self.speech_start=None;self.last_partial=''
 def finish_utterance(self):
  with self.lock:self.last_signature=acoustic_signature(bytes(self.audio),self.rate)
  self.reset_utterance()
 def feed_audio(self,pcm,rate,partial=''):
  now=self.clock();samples=np.frombuffer(pcm,np.int16).astype(float)
  voiced=bool(samples.size and np.sqrt(np.mean(samples*samples))/32768>.008)
  with self.lock:
   self.rate=rate;self.audio.extend(pcm)
   maximum=int(rate*1.6)*2
   if len(self.audio)>maximum:del self.audio[:-maximum]
   if voiced:self.last_voice=now
   if not partial:return
   if self.speech_start is None:self.speech_start=now
   self.last_partial=partial;duration=now-self.speech_start
   addressed=bool(re.search(r'\b(cyra|cira|saira|zaira|zayra)\b',partial.lower()))
   signature=acoustic_signature(bytes(self.audio),rate) if duration>.8 and self.signatures else None
   novel=signature is not None and max(float(np.dot(signature,base)) for base in self.signatures)<.45
   doubtful=(novel or duration>8) and not addressed
  if self.due():self.start_probe('idle_or_first_voice')
  elif doubtful and self.options['brief_check_on_doubt'] and now-self.last_probe>=self.options['doubt_cooldown_seconds']:self.start_probe('uncertain_voice')
 def start_probe(self,reason):
  if settings().get('face_enabled',True) is False:return False
  with self.lock:
   if self.thread and self.thread.is_alive():return False
   # A completed observation is consumed once by the identity gate.
   if self.result is not None:return False
   self.last_probe=self.clock();self.ready.clear()
   if hasattr(self.owner,'_camera_streaming_enabled'):self.owner._camera_streaming_enabled=False
   self.thread=threading.Thread(target=self._observe,args=(reason,),daemon=True,name='CYRA-short-presence-check')
   self.thread.start();return True
 def _observe(self,reason):
  from actions.camera_vision import capture_camera_frame
  result={'ok':False,'status':'error'};samples=[];matches=[];probe=None
  try:
   db=faces.gallery();started=None
   for number in range(10):
    jpeg,_=capture_camera_frame(camera_index=0,max_width=640,quality=85)
    sample=faces.engine().extract(jpeg,with_mouth=True);now=self.clock()
    if started is None:started=now
    if sample.get('status')!='face':result={'ok':True,**{k:v for k,v in sample.items() if k not in {'mouth','cheeks'}}};break
    probe=sample['embedding'];matches.append(faces.match(probe,db))
    with self.lock:voiced=now-self.last_voice<.28
    samples.append({'at':now,'voiced':voiced,'mouth':sample.get('mouth'),'cheeks':sample.get('cheeks')})
    result={'ok':True,'status':'unregistered','probe':probe,'face_count':1}
    if len(matches)>=2 and all(m['status']=='identified' and m['uid']==matches[0].get('uid') for m in matches):result={'ok':True,**matches[-1],'probe':probe,'face_count':1}
    if now-started>=self.options['probe_seconds']:break
    time.sleep(.10)
   result['mouth_state']=mouth_evidence(samples);result['reason']=reason
  except Exception as error:result={'ok':False,'status':'error','error':type(error).__name__,'mouth_state':'insufficient','reason':reason}
  finally:
   try:close_camera()
   except Exception:pass
   finally:
    with self.lock:
     self.result=result;self.mouth_state=result.get('mouth_state','insufficient');self.last_face_count=result.get('face_count');self.last_seen=self.clock();self.ready.set()
 def take_result(self):
  with self.lock:thread=self.thread
  if thread and thread.is_alive():
   if not self.ready.wait(4):return {'ok':False,'status':'error','error':'Visual check still pending','mouth_state':'insufficient'}
  with self.lock:result=self.result;self.result=None
  return result
 def learn_signature(self,visual_result):
  if visual_result.get('status')!='identified' or visual_result.get('mouth_state')!='moving':return
  with self.lock:signature=self.last_signature if self.last_signature is not None else acoustic_signature(bytes(self.audio),self.rate)
  if signature is not None:self.signatures.append(signature)
 def source_question(self,visual_result):
  if visual_result.get('status')!='identified' or visual_result.get('mouth_state')!='not_moving':return None
  self.voice_origin='background_suspected'
  if self.tv_confirmed:return {'allow':False,'message':''}
  self.pending_environment=True;self.last_question=self.clock()
  return {'allow':False,'message':'Te veo frente a la cámara, pero no pude asociar el movimiento de tu boca con las voces que escuché. ¿Hay otra persona hablando cerca o está encendido el televisor?'}
 def environment_reply(self,text,normalized):
  if '?' in text or '¿' in text:return None
  if re.search(r'\b(ya apague el televisor|ya apague la tele|ya apague la television|lo apague|televisor esta apagado|televisor apagado|tele esta apagada)\b',normalized):
   self.tv_confirmed=False;self.tv_state='off';self.environment_reported_at=self.clock();self.pending_environment=False;self.voice_origin='unknown';self.activity()
   return {'allow':False,'message':'Entendido. Registro que el televisor está apagado; seguimos conversando normalmente.'}
  if re.search(r'\b(estoy solo|estoy sola|ya se fueron|no hay otras personas)\b',normalized):
   self.nearby_people=False;self.people_state=False;self.environment_reported_at=self.clock();self.pending_environment=False;self.voice_origin='direct_confirmed';self.activity()
   return {'allow':False,'message':'Entendido. Registro que ahora no hay otras personas cerca.'}
  explicit_report=bool(re.search(r'\b(es el televisor|es la tele|el televisor esta encendido|el televisor esta prendido|tengo el televisor encendido|hay otras personas cerca|hay otra persona cerca)\b',normalized))
  if not self.pending_environment and not explicit_report:return None
  self.pending_environment=False
  if re.search(r'\b(televisor|television|tele|tv)\b',normalized) and not re.search(r'\b(no|apagado|apagada)\b',normalized):
   self.tv_confirmed=True;self.tv_state='on';self.environment_reported_at=self.clock();self.voice_origin='television_confirmed';self.activity()
   return {'allow':False,'message':'Entendido. Hay un televisor encendido y consideraré esas voces como fondo. Para dirigirte a mí mientras siga encendido, empezá diciendo CYRA. Si lo apagás, avisame.'}
  if re.search(r'\b(otra persona|otras personas|mi esposa|mi esposo|mi senora|mi marido|hay gente)\b',normalized):
   self.nearby_people=True;self.people_state=True;self.environment_reported_at=self.clock();self.voice_origin='nearby_people_confirmed';self.activity()
   return {'allow':False,'message':'Gracias. Registro que hay otras personas cerca. No voy a atribuirte automáticamente lo que digan; cuando se dirijan a mí, pueden presentarse.'}
  if re.search(r'\b(soy yo|yo te habl|te estoy hablando|te hablo)\b',normalized):
   self.voice_origin='direct_confirmed';self.activity();return {'allow':False,'message':'Entendido, me estabas hablando vos. La observación de los labios fue inconclusa; seguimos.'}
  self.voice_origin='unknown';return None
 def background_unaddressed(self,text):return self.tv_confirmed and not re.search(r'\b(cyra|cira|saira|zaira|zayra)\b',text.lower())
 def note(self):
  television={'on':'última confirmación: encendida','off':'última confirmación: apagada'}.get(self.tv_state,'sin confirmar')
  people='presencia confirmada' if self.people_state is True else ('ausencia indicada por el usuario' if self.people_state is False else 'sin confirmar')
  state={'television':television,'otras_personas':people,'rostros_en_ultima_observacion':self.last_face_count,
         'ultima_observacion_hace_segundos':round(self.clock()-self.last_seen,1) if self.last_seen is not None else None,
         'confirmacion_entorno_hace_segundos':round(self.clock()-self.environment_reported_at,1) if self.environment_reported_at is not None else None,
         'ultima_observacion_boca':self.mouth_state,'origen_voz':self.voice_origin,'camara':'uso breve; apagada entre comprobaciones'}
  return '[ENTORNO: '+json.dumps(state,ensure_ascii=False)+'. Son observaciones o confirmaciones anteriores, no certeza sobre quien produjo cada voz ni monitoreo continuo. No inventes objetos, personas ni sonidos.]'
