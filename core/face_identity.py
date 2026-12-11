"""Local YuNet/SFace recognition. Legacy histogram vectors are never identities."""
from __future__ import annotations
import hashlib,json,re,sys,threading,time,uuid
from pathlib import Path
import numpy as np
ROOT=Path(sys.executable).parent if getattr(sys,'frozen',False) else Path(__file__).resolve().parents[1]
MODEL_ID='opencv-sface-2021dec'
_LOCK=threading.RLock();_ENGINE=None

class FaceIdentityEngine:
 def __init__(self):
  import cv2
  folder=ROOT/'models/face_identity'
  if not folder.exists():folder=ROOT/'_internal/models/face_identity'
  manifest=json.loads((folder/'MODELS.json').read_text(encoding='utf-8'))
  for item in manifest:
   path=folder/item['file']
   if hashlib.sha256(path.read_bytes()).hexdigest()!=item['sha256']:raise RuntimeError('Modelo facial local incompleto o modificado')
  self.detector=cv2.FaceDetectorYN.create(str(folder/'face_detection_yunet_2023mar.onnx'),'',(320,320),0.9,0.3,5000)
  self.recognizer=cv2.FaceRecognizerSF.create(str(folder/'face_recognition_sface_2021dec.onnx'),'')
 def extract(self,jpeg,*,with_mouth=False):
  import cv2
  image=cv2.imdecode(np.frombuffer(jpeg,np.uint8),cv2.IMREAD_COLOR)
  if image is None:return {'status':'error','error':'Imagen de cámara ilegible'}
  with _LOCK:
   self.detector.setInputSize((image.shape[1],image.shape[0]));_,faces=self.detector.detect(image)
   count=0 if faces is None else len(faces)
   if count!=1:return {'status':'multiple' if count>1 else 'no_face','face_count':count}
   aligned=self.recognizer.alignCrop(image,faces[0]);feature=self.recognizer.feature(aligned).reshape(-1).astype(float)
  norm=np.linalg.norm(feature)
  if not norm or not np.isfinite(feature).all():return {'status':'error','error':'Rostro sin características válidas'}
  result={'status':'face','embedding':(feature/norm).tolist()}
  if with_mouth:
   gray=cv2.GaussianBlur(cv2.cvtColor(aligned,cv2.COLOR_BGR2GRAY),(3,3),0)
   result['mouth']=gray[78:110,24:88].copy()
   result['cheeks']=np.concatenate([gray[55:78,8:30],gray[55:78,82:104]],axis=1).copy()
  return result

def engine():
 global _ENGINE
 with _LOCK:
  if _ENGINE is None:_ENGINE=FaceIdentityEngine()
  return _ENGINE

def similarity(left,right):
 a=np.asarray(left,dtype=float).reshape(-1);b=np.asarray(right,dtype=float).reshape(-1)
 if len(a)!=128 or len(b)!=128 or not np.isfinite(a).all() or not np.isfinite(b).all():return -1.
 scale=np.linalg.norm(a)*np.linalg.norm(b)
 return float(np.dot(a,b)/scale) if scale else -1.

def match(embedding,gallery,threshold=.55,margin=.08):
 scores=[]
 for uid,profile in gallery.items():
  if profile.get('face_model')!=MODEL_ID:continue
  score=max((similarity(embedding,p) for p in profile.get('sface_embeddings',[])),default=-1.)
  scores.append((score,uid,profile.get('name') or 'Persona registrada'))
 scores.sort(reverse=True)
 if not scores:return {'status':'unregistered'}
 score,uid,name=scores[0];runner=scores[1][0] if len(scores)>1 else -1.
 if score<threshold or score-runner<margin:return {'status':'unregistered','similarity':round(score,4)}
 return {'status':'identified','uid':uid,'name':name,'similarity':round(score,4),'confidence':round(score*100,1),'backend':MODEL_ID}

def gallery():
 from actions.face_identifier import get_face_system
 system=get_face_system()
 with system._lock:return dict(system._db)

def verify_camera():
 from actions.camera_vision import capture_camera_frame
 try:
  outcomes=[];last=None;db=gallery()
  for number in range(2):
   jpeg,_=capture_camera_frame(camera_index=0,max_width=640,quality=85)
   sample=engine().extract(jpeg)
   if sample['status']!='face':return {'ok':True,**sample}
   last=sample['embedding'];outcomes.append(match(last,db))
   if number==0:time.sleep(.08)
  if all(r['status']=='identified' for r in outcomes) and outcomes[0]['uid']==outcomes[1]['uid']:
   return {'ok':True,**outcomes[-1],'probe':last}
  return {'ok':True,'status':'unregistered','probe':last}
 except Exception as error:return {'ok':False,'status':'error','error':type(error).__name__}
 finally:
  from core.conversation_presence import close_camera
  close_camera()

def enroll(name,*,consent=False,expected_probe=None,uid=''):
 if consent is not True:return {'ok':False,'error':'Falta autorización para guardar fotos y biometría facial.'}
 name=' '.join(str(name).split())
 if not 2<=len(name)<=80:return {'ok':False,'error':'Indicá un nombre de 2 a 80 caracteres.'}
 from actions.camera_vision import capture_camera_frame
 from actions.face_identifier import get_face_system
 captures=[];features=[]
 try:
  for number in range(5):
   jpeg,_=capture_camera_frame(camera_index=0,max_width=640,quality=90);sample=engine().extract(jpeg)
   if sample['status']!='face':return {'ok':False,'error':'Debe verse un solo rostro con buena iluminación. No se guardaron fotos.'}
   baseline=expected_probe if expected_probe is not None else (features[0] if features else sample['embedding'])
   if similarity(sample['embedding'],baseline)<.60:return {'ok':False,'error':'Cambió la persona durante el registro. No se guardaron fotos.'}
   captures.append(jpeg);features.append(sample['embedding']);time.sleep(.12)
  uid=uid or 'person_'+uuid.uuid4().hex[:16]
  if not re.fullmatch(r'[A-Za-z0-9_-]{1,128}',uid):return {'ok':False,'error':'Identificador de perfil inválido.'}
  folder=ROOT/'config/face_profiles'/uid/uuid.uuid4().hex[:16];folder.mkdir(parents=True,exist_ok=False)
  for number,jpeg in enumerate(captures,1):(folder/f'capture-{number}.jpg').write_bytes(jpeg)
  system=get_face_system()
  with system._lock:
   from memory.conversation_manager import _atomic_json
   from actions.face_identifier import _FACE_DB_PATH
   updated={**system._db,uid:{'name':name,'face_model':MODEL_ID,'sface_embeddings':features,'registered_at':time.strftime('%Y-%m-%dT%H:%M:%S'),'consent':'local voice or explicit registration','photo_directory':str(folder)}}
   _atomic_json(_FACE_DB_PATH,updated);system._db=updated
  return {'ok':True,'uid':uid,'name':name,'captures':5,'message':'Perfil facial registrado localmente.'}
 except Exception as error:return {'ok':False,'error':'No se pudo completar el registro local: '+type(error).__name__}
 finally:
  from core.conversation_presence import close_camera
  close_camera()

def migrate_existing_photos():
 """Re-extract only already-enrolled photos; never take new pictures here."""
 from actions.face_identifier import get_face_system,_UNAUTHORIZED_DIR,_FACE_DB_PATH
 system=get_face_system();converted=0;pending=0
 with system._lock:
  updated=json.loads(json.dumps(system._db))
  for uid,profile in updated.items():
   if profile.get('face_model')==MODEL_ID:continue
   features=[]
   if _UNAUTHORIZED_DIR.is_dir():
    files=[p for p in _UNAUTHORIZED_DIR.iterdir() if p.is_file() and not p.is_symlink() and p.name.startswith('face_'+str(uid)+'_') and p.suffix.lower()=='.jpg']
    for path in sorted(files,key=lambda p:p.stat().st_mtime,reverse=True)[:3]:
     try:
      sample=engine().extract(path.read_bytes())
      if sample['status']=='face':features.append(sample['embedding'])
     except Exception:pass
   if features:profile.update(face_model=MODEL_ID,sface_embeddings=features);converted+=1
   else:pending+=1
  if converted:
   from memory.conversation_manager import _atomic_json
   _atomic_json(_FACE_DB_PATH,updated);system._db=updated
 return {'migrated':converted,'needNewEnrollment':pending}
