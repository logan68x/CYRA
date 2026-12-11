"""Shared grounded operations and durable help for desktop and authorized Telegram."""
from __future__ import annotations
import contextlib,contextvars,hashlib,json,re,sqlite3,threading,time,uuid
from pathlib import Path
from datetime import datetime

ROOT=Path(__file__).resolve().parents[1]
_principal=contextvars.ContextVar('cyra_channel_owner',default=None)
_singleton=None
_guard=threading.Lock()
_active_help=set()

def active_help():return set(_active_help)

@contextlib.contextmanager
def telegram_principal(owner):
 token=_principal.set(bool(owner))
 try:yield
 finally:_principal.reset(token)

def telegram_owner():return _principal.get() is True

def unresolved(text):
 from core.speech_address import fold
 return bool(re.search(r'\b(no (?:se|lo se|puedo (?:responder|resolver|confirmar)|tengo (?:informacion|registro|acceso)|encontre coincidencias)|sin respuesta|no devolvio una respuesta|error al conectar|no pude (?:generar|completar))\b',fold(text)))

class UserService:
 def __init__(self,root=None,vault=None,scheduler=None,providers=None):
  self.root=Path(root or ROOT);self.database=self.root/'storage/user_service.sqlite3'
  self.database.parent.mkdir(parents=True,exist_ok=True)
  if vault is None:
   from actions.obsidian_brain import get_vault_dir
   vault=get_vault_dir()
  self.vault=Path(vault);self.providers=providers
  self.scheduler=scheduler;self._registered=False;self._watch={};self._lock=threading.RLock()
  with self.connect() as db:db.executescript('''
   CREATE TABLE IF NOT EXISTS help(id TEXT PRIMARY KEY,scope TEXT,question TEXT,reason TEXT,state TEXT,task TEXT,created REAL,result TEXT,target TEXT);
   CREATE TABLE IF NOT EXISTS attempts(id TEXT,provider TEXT,state TEXT,result TEXT,created REAL);
   CREATE TABLE IF NOT EXISTS events(id TEXT PRIMARY KEY,scope TEXT,body TEXT,created REAL,delivered INTEGER DEFAULT 0,target TEXT);
   CREATE TABLE IF NOT EXISTS topics(scope TEXT PRIMARY KEY,topic TEXT,updated REAL);
   CREATE TABLE IF NOT EXISTS deliveries(event_id TEXT,channel TEXT,outcome TEXT,created REAL);
  ''')
 @contextlib.contextmanager
 def connect(self):
  db=sqlite3.connect(self.database,timeout=10);db.row_factory=sqlite3.Row
  try:
   with db:yield db
  finally:db.close()
 def ensure(self):
  with self._lock:
   if self._registered:return
   if self.scheduler is None:
    from agent.task_queue import get_queue
    self.scheduler=get_queue().scheduler
   self.scheduler.register('user_help',self.step);self._registered=True
 def event(self,key,body,scope='desktop',target=None):
  with self.connect() as db:db.execute('INSERT OR IGNORE INTO events(id,scope,body,created,target) VALUES (?,?,?,?,?)',(key,scope,str(body)[:6000],time.time(),json.dumps(target or {})))
 def pending(self,scope='desktop'):
  with self.connect() as db:return [dict(r) for r in db.execute('SELECT * FROM events WHERE scope=? AND delivered=0 ORDER BY created LIMIT 3',(scope,))]
 def acknowledge(self,eid):
  with self.connect() as db:db.execute('UPDATE events SET delivered=1 WHERE id=?',(eid,))
 def voice_receipt(self,events,outcome):
  with self.connect() as db:db.executemany('INSERT INTO deliveries VALUES (?,?,?,?)',[(e['id'],'voice',outcome,time.time()) for e in events])
 def document(self,hid):
  with self.connect() as db:
   row=db.execute('SELECT * FROM help WHERE id=?',(hid,)).fetchone()
   attempts=db.execute('SELECT provider,state,result FROM attempts WHERE id=? ORDER BY created',(hid,)).fetchall()
  folder=self.vault/'CYRA/Informes/Consultas con ayuda';folder.mkdir(parents=True,exist_ok=True)
  body='---\ntema: Atención al usuario\nautor: CYRA Dirección\nestado: '+row['state']+'\n---\n# Consulta '+hid+'\n\nConsulta: '+row['question']+'\n\nMotivo: '+row['reason']+'\n\nEstado: '+row['state']+'\n\n'
  for a in attempts:body+='## '+a['provider']+' · '+a['state']+'\n\n'+a['result']+'\n\n'
  body+='## Resultado\n\n'+str(row['result'] or 'Pendiente de apoyo. No se confirma una respuesta verificada.')+'\n'
  path=folder/(hid+'.md');tmp=path.with_suffix('.tmp');tmp.write_text(body,encoding='utf-8');tmp.replace(path)
  return path
 def request_help(self,question,reason,scope='desktop',target=None):
  from core.harness_bridge import _redact
  self.ensure();question=str(_redact(str(question)))[:3000]
  target_json=json.dumps(target or {},sort_keys=True)
  with self._lock:
   with self.connect() as db:
    old=db.execute("SELECT id FROM help WHERE scope=? AND question=? AND target=? AND created>? AND state IN ('QUEUED','RUNNING')",(scope,question,target_json,time.time()-600)).fetchone()
    if old:return old['id']
    hid='ayuda-'+uuid.uuid4().hex[:10]
    db.execute('INSERT INTO help VALUES (?,?,?,?,?,?,?,?,?)',(hid,scope,question,reason,'QUEUED','',time.time(),'',target_json))
   self.document(hid) # Do not announce an undocumented request.
   task=self.scheduler.submit('Ayuda para consulta del usuario','user_help',priority=2,metadata={'help_id':hid},source='telegram' if scope.startswith('telegram:') else 'desktop')
   with self.connect() as db:db.execute('UPDATE help SET task=? WHERE id=?',(task,hid))
   self.scheduler.start()
   return hid
 def provider(self,name,question):
  # Only the current request; never forward channel history, files, or credentials.
  from core.harness_bridge import _redact
  prompt='Asesorá a CYRA para responder esta consulta. Solo diagnóstico y orientación; no ejecutes acciones ni afirmes hechos sin evidencia. Si falta información, indicá qué verificar. Consulta: '+str(_redact(question))
  if name=='CYRA':
   from agent.office_runtime import send_message
   agent='knowledge_curator' if re.search(r'pel[ií]culas?',question,re.I) else 'chief_of_staff'
   r=send_message(agent,prompt,sender='CYRA Atención al usuario',local_advisor=True)
   receipt=next((e for e in r.get('evidence',[]) if e.get('kind')=='catalog'),None)
   return {'ok':r.get('ok') and r.get('outcome')!='BLOCKED','text':r.get('reply') or r.get('error',''),'catalog_receipt':receipt}
  if name=='Hermes':
   from actions.hermes_connector import hermes_query
   answer=hermes_query(prompt,context={'mode':'advisory','caller':'cyra-user-help'},timeout_seconds=15)
   return {'ok':bool(answer) and not re.search(r'no est[aá] (?:disponible|habilitado)|Error:',answer,re.I),'text':answer}
  from core.harness_bridge import delegate_to_harness
  return delegate_to_harness(prompt,context={'mode':'advisory'},allow_mutations=False,timeout_seconds=25)
 def step(self,task):
  hid=task.metadata['help_id'];_active_help.add(hid)
  try:return self._step(task)
  finally:_active_help.discard(hid)
 def _step(self,task):
  from core.task_queue import StepResult
  hid=task.metadata['help_id'];n=int((task.checkpoint or {}).get('provider',0))
  names=['CYRA','Hermes','Harness']
  with self.connect() as db:
   row=dict(db.execute('SELECT * FROM help WHERE id=?',(hid,)).fetchone())
   db.execute("UPDATE help SET state='RUNNING' WHERE id=?",(hid,))
  qa_id=json.loads(row['target']).get('qa_id')
  if qa_id:
   from memory.qa_board import get_board_entries
   qa=next((e for e in get_board_entries(60) if e['id']==qa_id),None)
   if qa and qa['status']=='answered':
    with self.connect() as db:db.execute("UPDATE help SET state='RESOLVED_FOREGROUND',result=? WHERE id=?",('La respuesta principal llegó antes de comenzar el apoyo.',hid))
    self.document(hid);return StepResult(completed=True)
  name=names[min(n,2)]
  try:
   if n>0 and json.loads(row['target']).get('local_only'):
    r={'ok':False,'error':'No se envió la consulta privada a un proveedor externo; se conserva la configuración de procesamiento local.'}
   else:r=(self.providers[name](row['question']) if self.providers else self.provider(name,row['question']))
   text=str(r.get('text') or r.get('error') or 'Sin respuesta')[:12000]
   catalog=r.get('catalog_receipt')
   valid=bool(r.get('ok')) and (bool(catalog) or not unresolved(text))
  except Exception as exc:text='No se completó la consulta: '+type(exc).__name__;valid=False;catalog=None
  with self.connect() as db:db.execute('INSERT INTO attempts VALUES (?,?,?,?,?)',(hid,name,'CATALOG' if catalog else ('ADVISORY' if valid else 'BLOCKED'),text,time.time()))
  if not valid and n<2:
   self.document(hid);return StepResult({'provider':n+1})
  state='ADVISORY' if valid else 'BLOCKED'
  result=('Recibí orientación de '+name+'. Requiere contrastación antes de afirmar resultados:\n'+text if valid else 'No obtuve una respuesta utilizable. Documenté los intentos y los límites encontrados; la consulta sigue sin resolver.')
  if catalog:
   state='CATALOG_CHECKED' if catalog['matches'] else 'NEEDS_INFORMATION'
   result='Curaduría de Conocimiento comprobó el catálogo local. '+('Encontró coincidencias registradas:\n' if catalog['matches'] else 'La ubicación sigue sin resolverse dentro de la cobertura actual:\n')+text
  with self.connect() as db:db.execute('UPDATE help SET state=?,result=? WHERE id=?',(state,result,hid))
  path=self.document(hid)
  self.event(hid,result+'\nRegistro: '+hid,row['scope'],json.loads(row['target']))
  return StepResult({'provider':n+1,'report':str(path)},completed=True)
 def observe_answer(self,question,reply,scope='desktop',target=None):
  if question and unresolved(reply):return self.request_help(question,'Respuesta insuficiente o fallo del proveedor',scope,target)
  return None
 def watch(self,qid,question,at=None):
  with self._lock:self._watch[qid]={'question':question,'at':time.monotonic() if at is None else at}
 def tick(self,owner):
  self.ensure()
  from memory.qa_board import get_board_entries
  entries={e['id']:e for e in get_board_entries(60)}
  for qid,item in list(self._watch.items()):
   entry=entries.get(qid)
   if not entry or entry['status']!='pending':self._watch.pop(qid,None);continue
   if time.monotonic()-item['at']>=12:
    self._watch.pop(qid,None)
    hid=self.request_help(item['question'],'Más de 12 segundos sin respuesta',target={'qa_id':qid})
    owner.ui.add_chat_message('Tu consulta está tardando. Registré '+hid+' para buscar apoyo; podés seguir hablando conmigo.',role='asistente')
  local=getattr(owner,'_private_vault_session',None)
  local_pending=getattr(local,'_pending_local',None) if local else None
  if local_pending and not local_pending['notified'] and time.monotonic()-local_pending['at']>=12:
   local_pending['notified']=True
   hid=self.request_help(local_pending['question'],'Más de 12 segundos esperando una consulta local',target={'local_only':local_pending['local_only']})
   owner.ui.add_chat_message('Tu consulta local está tardando. La documenté como '+hid+' y buscaré apoyo respetando su privacidad.',role='asistente')
  busy=any(bool(getattr(owner,k,False)) for k in ('_is_speaking','_text_turn_pending','_live_turn_active'))
  if busy or getattr(self,'_notice_waiting',False) or (local and (local.working.is_set() or getattr(local,'voice_input_active',False))) or time.monotonic()-getattr(self,'_last_notice',0)<20:return
  events=self.pending()
  if not events:return
  message='\n\n'.join(e['body'] for e in events)
  owner.ui.add_chat_message(message,role='asistente')
  if getattr(owner.ui,'tts_enabled',True):
   if local:
    generation=local.generation
    notice_cancelled=threading.Event();local._notice_cancelled=notice_cancelled
    self._notice_waiting=True
    def announce():
     try:
      played=local.speak(message[:650],generation,cancelled=notice_cancelled)
      self.voice_receipt(events,'PLAYED' if played else 'CANCELLED_OR_NOT_ALLOWED')
     except Exception as exc:
      self.voice_receipt(events,'FAILED:'+type(exc).__name__)
      owner.ui.write_log('SYS: Aviso disponible en texto; voz no completada: '+type(exc).__name__)
     finally:self._notice_waiting=False
    threading.Thread(target=announce,daemon=True,name='CYRA-user-notice').start()
   elif hasattr(owner.ui,'read_message_aloud'):owner.ui.read_message_aloud(message[:650])
  for e in events:self.acknowledge(e['id'])
  self._last_notice=time.monotonic()
 def answer(self,text,scope='desktop',catalog=None,target=None):
  from core.speech_address import fold,without_address
  q=fold(without_address(text)).strip(' ¿?¡!.')
  if q.startswith('/ayuda ') or re.match(r'^(?:pedi|pide|busca) ayuda (?:a |con )?(?:los agentes|tus agentes|hermes|harness)',q):
   hid=self.request_help(text[7:] if q.startswith('/ayuda ') else text,'Solicitud explícita del usuario',scope,target)
   return 'Registré la consulta '+hid+' y puse la búsqueda de ayuda en cola. Te avisaré del resultado; podés seguir hablando conmigo.'
  from core.agent_activity_status import requested,respond
  if requested(text):return respond()
  film=bool(re.search(r'\bpeliculas?\b',q))
  with self.connect() as db:
   if film:db.execute('INSERT OR REPLACE INTO topics VALUES (?,?,?)',(scope,'peliculas',time.time()))
   row=db.execute('SELECT topic FROM topics WHERE scope=? AND updated>?',(scope,time.time()-600)).fetchone()
  topic=row['topic'] if row else ''
  if topic=='peliculas' and re.search(r'\b(?:bizco|disgustan)\b',q):
   return 'La transcripción es ambigua. ¿Preguntaste en qué disco están las películas? No voy a asumir una ubicación.'
  if (film or topic=='peliculas') and re.match(r'^no (?:quiero|necesito|busques|averigues)\b',q):
   return 'Entendido, dejo de buscar la ubicación. Si la transcripción cambió lo que dijiste, repetí la consulta para aclararlo.'
  location=bool(re.search(r'\b(?:donde|ubicad[ao]s?|en que disco|en cual disco)\b',q))
  followup=bool(topic=='peliculas' and re.fullmatch(r'(?:y )?(?:(?:me (?:puedes|podes) decir|(?:quiero|necesito) saber|(?:puedes|podes) decirme) )?(?:en (?:que|cual) disco|donde) (?:estan(?: ubicadas| guardadas)?|las (?:tenes|tienes|guardaste|pusiste))',q))
  if (film and location) or followup:
   from core.disk_catalog import DiskCatalog,movie_locations
   catalog=catalog or DiskCatalog()
   return movie_locations(catalog)[0]
  if film and re.search(r'\b(?:tengo|hay|estan)\b',q) and not location:
   return 'Entendido: me decís que tenés películas en un disco. Esa información viene de tu mensaje; todavía no comprobé su ubicación. Si querés, la busco en el catálogo de discos.'
  return None

def get_service():
 global _singleton
 with _guard:
  if _singleton is None:_singleton=UserService()
  return _singleton

def publish(key,body,scope='desktop',target=None):
 try:get_service().event(key,body,scope,target)
 except Exception:pass
