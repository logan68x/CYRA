"""Per-utterance identity and explicit local name/photo consent dialogue."""
from __future__ import annotations
import json,re,time,unicodedata,uuid
from core import face_identity as faces

def plain(value):return ''.join(c for c in unicodedata.normalize('NFKD',str(value).lower()) if not unicodedata.combining(c)).strip(' ¿?¡!.')

def given_name(text):
 match=re.search(r'(?:me llamo|mi nombre es|soy)\s+(.+)',str(text),re.I)
 value=match.group(1) if match else str(text).strip()
 if not match and (re.search(r'[¿?]',value) or plain(value).split()[:1] in [[word] for word in ('contame','decime','mostra','mostrame','busca','buscame','quiero','necesito','retoma','seguimos','terminamos','lee','explica','explicame','resumi')]):return ''
 value=re.split(r'\s+(?:y\s+)?(?:(?:si|sí)\s+)?(?:autorizo|acepto|permito|no quiero|no autorizo)\b|[,;.!?]',value,flags=re.I)[0].strip()
 value=re.sub(r'\s+y\s+(?:si|sí|no)$','',value,flags=re.I).strip()
 if not 2<=len(value)<=60 or len(value.split())>5:return ''
 if plain(value) in {'si','no','hola','gracias','si autorizo','no gracias','no quiero','no autorizo'}:return ''
 if any(word in plain(value).split() for word in ['clima','noticias','como','que','quien','autorizo','acepto','permito','fotos','fotografias','registrar','registro','guardar']):return ''
 return value if all(c.isalpha() or c in " '-" for c in value) else ''

def declared_name(text):
 from core.speech_address import without_address
 value=without_address(text)
 value=re.sub(r'^(?:shakira|ira)\b[\s,;:]+(?=(?:soy|me llamo|mi nombre es)\b)','',value,flags=re.I)
 return given_name(value) if re.match(r'^(?:no[, ]+)?(?:soy|me llamo|mi nombre es)\s+',value,flags=re.I) else ''

def identity_reply(text):
 value=plain(text)
 return bool(declared_name(text)) or bool(re.fullmatch(r'(?:si|si por favor|dale|de acuerdo|no|no gracias|no quiero|no autorizo|prefiero no|(?:si[, ]+)?(?:autorizo|acepto|permito)(?: las fotos| el registro)?)',value))

class SpeakerIdentity:
 def __init__(self,owner):
  self.owner=owner;self.pending=None;self.current=None;self.guest=None
  from core.conversation_presence import ConversationPresence
  self.presence=ConversationPresence(owner)
 def clear(self):
  self.current=None
  tracker=getattr(self.owner,'interlocutor_tracker',None)
  if tracker:tracker.clear_current('Nueva verificación facial')
  engine=getattr(self.owner,'context_injection',None)
  if engine:engine.set_current_interlocutor(None)
  self.owner._current_voice_identity=None
 def publish(self,identity):
  self.current=identity;self.owner._current_voice_identity=identity
  tracker=getattr(self.owner,'interlocutor_tracker',None)
  if tracker:tracker._set_interlocutor(identity)
  elif getattr(self.owner,'context_injection',None):self.owner.context_injection.set_current_interlocutor(identity)
 def check(self,text):
  before=(self.current or {}).get('id')
  result=self.presence.take_result()
  environment_reply=self.presence.environment_reply(text,plain(text))
  if environment_reply is not None:
   if result is not None:
    if result.get('status')=='identified':self._check_fresh(text,result);self.presence.accepted_identity()
    else:self.clear();self.presence.identity_cached=False
   elif self.presence.due():self.clear();self.presence.identity_cached=False
   return environment_reply
  if result is None and self.pending is None and self.current and self.presence.cached():
   if declared_name(text):return {'allow':False,'identity':self.current,'identity_statement':True,'message':f"Te tengo identificado como {self.current['name']}."}
   if self.presence.background_unaddressed(text):return {'allow':False,'message':''}
   self.presence.voice_origin='direct_addressed' if self.presence.tv_confirmed else 'conversation_session'
   self.presence.activity()
   return {'allow':True,'identity':self.current,'changed':False,'camera_reused':True}
  old_pending=self.pending
  verdict=self._check_fresh(text,result)
  if self.pending and not verdict.get('allow'):
   reply=identity_reply(text) or bool(old_pending and given_name(text))
   verdict.update(identity_pending=True,dialogue_id=self.pending['dialogue_id'],identity_reply=bool(reply))
  elif old_pending and self.current and (not verdict.get('allow') or identity_reply(text)):
   verdict.update(identity_complete=True,dialogue_id=old_pending['dialogue_id'])
   if verdict.get('allow'):
    verdict.update(allow=False,message=f"Te identifiqué como {self.current['name']}.")
  elif verdict.get('allow') and declared_name(text):
   name=declared_name(text)
   message=(f"Te identifiqué como {self.current['name']}." if self.current and self.current.get('verified') else
            f"Gracias, {name}. Recibí tu nombre declarado; no lo tomo como una verificación facial ni como autorización para guardar fotos.")
   verdict.update(allow=False,message=message,identity_statement=True)
  if self.current:
   self.presence.accepted_identity()
   if result is not None:
    self.presence.learn_signature(result)
    source=self.presence.source_question(result)
    if source is not None:return source
  if verdict.get('allow'):
   visible_speech=bool(result and result.get('status')=='identified' and result.get('mouth_state')=='moving')
   if visible_speech:self.presence.voice_origin='visible_mouth_motion'
   if self.presence.background_unaddressed(text) and not visible_speech:return {'allow':False,'message':''}
   self.presence.activity()
  return verdict
 def _check_fresh(self,text,result=None):
  before=(self.current or {}).get('id');self.clear()
  result=faces.verify_camera() if result is None else result;status=result.get('status')
  if status=='identified':
   identity={'id':result['uid'],'name':result['name'],'type':'face','verified':True,'similarity':result.get('similarity'),'at':time.time()}
   self.pending=None;self.guest=None;self.publish(identity)
   return {'allow':True,'identity':identity,'changed':before!=identity['id']}
  probe=result.get('probe')
  if status!='unregistered' or not probe:
   pending=self.pending
   if pending and time.monotonic()-pending['at']<=120 and status in {'error','no_face'} and identity_reply(text):
    name=declared_name(text)
    if name:pending['name']=name
    normalized=plain(text)
    if re.search(r'\b(no|no autorizo|no quiero|prefiero no)\b',normalized):
     identity={'id':'guest:'+uuid.uuid4().hex[:12],'name':pending['name'] or 'Persona no identificada','type':'declared','verified':False,'at':time.time()}
     self.publish(identity);self.pending=None
     return {'allow':False,'message':'De acuerdo. No guardaré fotos ni un perfil facial. Podemos conversar sin atribuirte la identidad de otra persona.'}
    consent=bool(re.search(r'\b(autorizo|acepto|permito)\b',normalized)) or normalized in {'si','si por favor','dale','de acuerdo'}
    pending['consent']=pending['consent'] or consent
    message=(f"Gracias, {pending['name']}. " if pending['name'] else '')
    message+='La cámara no permitió verificar tu rostro. No guardé fotos. '
    message+=('La autorización queda pendiente de una comprobación del mismo rostro.' if pending['consent'] else '¿Autorizás que tome y guarde cinco fotos para el registro? Podés decir que no.')
    return {'allow':False,'message':message}
   self.pending=None;self.guest=None
   if status=='multiple':return {'allow':False,'message':'Veo más de un rostro y no puedo determinar quién está hablando. Acercate vos a la cámara, por favor.'}
   return {'allow':True,'identity':None,'changed':bool(before),'notice':'No pude verificar la identidad por cámara; responderé sin asumir quién habla.'}
  now=time.monotonic()
  if self.guest and now-self.guest['at']<90 and faces.similarity(probe,self.guest['probe'])>=.60:
   identity=self.guest['identity'];self.publish(identity);return {'allow':True,'identity':identity,'changed':before!=identity['id']}
  pending=self.pending
  if not pending or now-pending['at']>120 or faces.similarity(probe,pending['probe'])<.60:
   self.pending={'probe':probe,'name':'','at':now,'consent':False,'dialogue_id':uuid.uuid4().hex};self.guest=None
   return {'allow':False,'message':'Hola. No pude reconocerte y no voy a asumir que sos la persona anterior. ¿Cómo te llamás? ¿Me autorizás a tomar y guardar cinco fotos de tu rostro en esta PC para reconocerte la próxima vez?'}
  normalized=plain(text)
  declined=bool(re.search(r'\b(no|no autorizo|no quiero|prefiero no)\b',normalized))
  consent=not declined and (bool(re.search(r'\b(autorizo|acepto|permito)\b',normalized)) or normalized in {'si','si por favor','dale','de acuerdo'})
  name=given_name(text)
  if name:pending['name']=name
  pending['consent']=pending['consent'] or consent
  if declined:
   identity={'id':'guest:'+uuid.uuid4().hex[:12],'name':pending['name'] or 'Persona no identificada','type':'declared','verified':False,'at':time.time()}
   self.guest={'probe':probe,'identity':identity,'at':now};self.pending=None;self.publish(identity)
   return {'allow':False,'message':'De acuerdo. No guardaré fotos ni un perfil facial. Podemos conversar sin atribuirte la identidad de otra persona.'}
  if not pending['name']:return {'allow':False,'message':'¿Cómo te llamás? Todavía no tomé fotos para guardarlas.'}
  if not pending['consent']:return {'allow':False,'message':f"Gracias, {pending['name']}. ¿Autorizás que tome y guarde cinco fotos de tu rostro en esta PC? Podés decir que no."}
  registered=faces.enroll(pending['name'],consent=True,expected_probe=probe)
  if not registered.get('ok'):return {'allow':False,'message':registered.get('error','No pude completar el registro.')}
  identity={'id':registered['uid'],'name':registered['name'],'type':'face','verified':True,'at':time.time()}
  self.publish(identity);self.pending=None
  return {'allow':False,'message':f"Gracias, {identity['name']}. Guardé cinco fotos localmente y registré tu perfil facial. Podés repetir tu consulta."}
 def note(self):
  return self._identity_note()+'\n'+self.presence.note()
 def _identity_note(self):
  person=self.current
  if self.presence.voice_origin in {'background_suspected','television_confirmed'}:return '[La persona visible no está confirmada como fuente de las voces de fondo. No le atribuyas esos mensajes.]'
  if not person:return '[IDENTIDAD ACTUAL: no verificada. No asumas que habla el propietario ni uses el nombre de una persona anterior.]'
  return '[INTERLOCUTOR ACTUAL: '+json.dumps({'name':person['name'],'verification':'facial local' if person.get('verified') else 'nombre declarado, sin verificación biométrica'},ensure_ascii=False)+'. El propietario y el interlocutor pueden ser personas distintas. Este perfil no cambia permisos ni autentica una cuenta.]'
