"""Offline STT worker. PCM arrives through pipes; no recordings are saved."""
from __future__ import annotations
import base64,io,json,os,sys,time,wave,argparse
from pathlib import Path
sys.stdin.reconfigure(encoding='utf-8');sys.stdout.reconfigure(encoding='utf-8')
os.environ['HF_HUB_OFFLINE']='1';os.environ['TOKENIZERS_PARALLELISM']='false'
import numpy as np
from faster_whisper import WhisperModel
root=Path(__file__).resolve().parents[1]
parser=argparse.ArgumentParser();parser.add_argument('--model-dir',default=str(root/'models/speech-whisper-tiny'))
options=parser.parse_args()
model=WhisperModel(options.model_dir,device='cpu',compute_type='int8',cpu_threads=4,num_workers=1,local_files_only=True)
print(json.dumps({'ready':True}),flush=True)
for line in sys.stdin:
 request={}
 try:
  request=json.loads(line);pcm=base64.b64decode(request['pcm']);rate=int(request['rate']);started=time.monotonic()
  samples=np.frombuffer(pcm,np.int16).reshape(1,-1)
  if rate!=16000:
   import av
   frame=av.AudioFrame.from_ndarray(samples,format='s16',layout='mono');frame.sample_rate=rate
   resampler=av.AudioResampler(format='s16',layout='mono',rate=16000)
   frames=resampler.resample(frame)+resampler.resample(None)
   samples=np.concatenate([item.to_ndarray().reshape(-1) for item in frames])
  audio=samples.reshape(-1).astype(np.float32)/32768.
  segments,info=model.transcribe(audio,language='es',task='transcribe',beam_size=3,condition_on_previous_text=False,temperature=0,initial_prompt='Zaira. CYRA. Kore. Conversación en español rioplatense.',vad_filter=False)
  # Reject uncertain/no-speech segments rather than invent words over background noise.
  segments=list(segments)
  accepted=[s for s in segments if s.no_speech_prob<.7 and s.avg_logprob> -1]
  text=' '.join(s.text.strip() for s in accepted).strip()
  quality={'avg_logprob':min((s.avg_logprob for s in accepted),default=-99),'no_speech_prob':max((s.no_speech_prob for s in accepted),default=1),'segments_total':len(segments),'segments_accepted':len(accepted),'audio_seconds':round(len(audio)/16000.,3)}
  print(json.dumps({'id':request['id'],'text':text,'quality':quality,'seconds':round(time.monotonic()-started,3)},ensure_ascii=False),flush=True)
 except Exception as error:print(json.dumps({'id':request.get('id'),'error':type(error).__name__}),flush=True)
