"""CYRA directs bounded internal agent work and records actual results."""
import contextlib,json,re,sqlite3,threading,uuid
from datetime import datetime
from pathlib import Path

_running=threading.Lock()
_active_runs=set()
def active_runs():return set(_active_runs)
def stamp():return datetime.now().isoformat(timespec='seconds')

def request(text):
    raw=str(text).strip()
    if raw.startswith('/equipo investigar '):return ('research',raw[len('/equipo investigar '):].strip())
    direct=re.match(r'^\[ENCARGO DIRECTO[^\]]*agente=([a-zA-Z0-9_-]+)[^\]]*\]\s*(.+)',raw,re.S)
    if direct:return ('direct',(direct[1],direct[2]))
    match=re.match(r'^(?:cyra[, ]+)?(?:investig[aá]|investigue|investiga)\s+con\s+(?:tus|los)\s+agentes\s+(?:sobre\s+)?(.+)',raw,re.I|re.S)
    if match:return ('research',match[1].strip())
    return None

class AgentDirection:
    def __init__(self,root=None,vault=None,send=None):
        self.root=Path(root) if root else Path(__file__).resolve().parents[1]
        if vault is None:
            from actions.obsidian_brain import get_vault_dir
            vault=get_vault_dir()
        self.vault=Path(vault)
        if send is None:
            from agent.office_runtime import send_message
            send=lambda agent,message:send_message(agent,message,sender="CYRA Dirección")
        self.send=send;self.database=self.root/'storage/agent_direction.sqlite3';self.database.parent.mkdir(parents=True,exist_ok=True)
        with self.connect() as db:db.executescript('''
          CREATE TABLE IF NOT EXISTS directed_runs(id TEXT PRIMARY KEY,objective TEXT,state TEXT,created TEXT,updated TEXT,result TEXT);
          CREATE TABLE IF NOT EXISTS directed_steps(run_id TEXT,n INTEGER,agent_id TEXT,state TEXT,detail TEXT,evidence TEXT,PRIMARY KEY(run_id,n));
          CREATE TABLE IF NOT EXISTS directed_messages(id INTEGER PRIMARY KEY AUTOINCREMENT,run_id TEXT,sender TEXT,recipient TEXT,body TEXT,created TEXT);
        ''')
    @contextlib.contextmanager
    def connect(self):
        db=sqlite3.connect(self.database,timeout=10)
        try:
            with db:yield db
        finally:db.close()
    def message(self,rid,sender,recipient,body):
        with self.connect() as db:db.execute('INSERT INTO directed_messages(run_id,sender,recipient,body,created) VALUES (?,?,?,?,?)',(rid,sender,recipient,str(body)[:16000],stamp()))
    def step(self,rid,n,agent,state,detail,evidence=None):
        with self.connect() as db:db.execute('INSERT OR REPLACE INTO directed_steps VALUES (?,?,?,?,?,?)',(rid,n,agent,state,detail,json.dumps(evidence or [],ensure_ascii=False)))
    def finish(self,rid,state,result):
        with self.connect() as db:db.execute('UPDATE directed_runs SET state=?,updated=?,result=? WHERE id=?',(state,stamp(),result,rid))
    def export(self,rid):
        with self.connect() as db:
            run=db.execute('select objective,state,result from directed_runs where id=?',(rid,)).fetchone()
            messages=db.execute('select sender,recipient,body,created from directed_messages where run_id=? order by id',(rid,)).fetchall()
            steps=db.execute('select agent_id,state,detail,evidence from directed_steps where run_id=? order by n',(rid,)).fetchall()
        folder=self.vault/'CYRA_Agents/Informes';folder.mkdir(parents=True,exist_ok=True)
        body='---\ntema: Agentes y mejoras\nautor: CYRA Dirección\nestado: '+run[1]+'\n---\n# Coordinación '+rid+'\n\nObjetivo: '+run[0]+'\n\nResultado: '+run[2]+'\n\n## Pasos reales\n'
        for agent,state,detail,evidence in steps:body+='\n- '+agent+' · '+state+' · '+detail+'\n  Evidencia: '+evidence+'\n'
        for sender,recipient,text,created in messages:body+='\n## '+sender+' → '+recipient+' · '+created+'\n\n'+text+'\n'
        path=folder/(rid+'-coordinacion.md');path.write_text(body,encoding='utf8');return path
    def run_research(self,topic):
        topic=str(topic).strip()
        if not topic or len(topic)>1200:return {'ok':False,'error':'Indicá un tema público de hasta 1200 caracteres.'}
        if not _running.acquire(blocking=False):return {'ok':False,'error':'CYRA ya está coordinando un encargo. Consultá /equipo actividad.'}
        from agent import office_chat as chat
        rid='equipo-'+uuid.uuid4().hex[:10];state='BLOCKED';result='No se completó el encargo.';director_started=False;curator_started=False
        try:
            with self.connect() as db:db.execute('INSERT INTO directed_runs VALUES (?,?,?,?,?,?)',(rid,topic,'RUNNING',stamp(),stamp(),''))
            _active_runs.add(rid)
            chat.begin_request('chief_of_staff');director_started=True;chat.assign_task('chief_of_staff','Coordinar investigación y archivo: '+topic)
            self.message(rid,'CYRA Dirección','Investigación Web','Buscar fuentes públicas sobre: '+topic)
            self.step(rid,0,'research','RUNNING','Búsqueda pública solicitada')
            response=self.send('research','Buscá '+topic)
            self.message(rid,'Investigación Web','CYRA Dirección',response.get('reply') or response.get('error') or 'Sin respuesta')
            evidence=response.get('evidence') or []
            if not response.get('ok') or response.get('outcome')=='BLOCKED' or not any(e.get('tool')=='web_search' and e.get('has_sources') for e in evidence):
                self.step(rid,0,'research','BLOCKED','No se obtuvieron fuentes utilizables',evidence)
                self.step(rid,1,'knowledge_curator','NOT_STARTED','No se entrega un informe de hallazgos sin fuentes')
                result='Investigación Web no obtuvo fuentes utilizables. Conservé el intento; Curaduría no recibió un informe de hallazgos para validar. Encargo '+rid+'.'
                return {'ok':True,'state':state,'id':rid,'reply':result}
            notes=[]
            for e in evidence:
                p=Path(e.get('note','')).resolve()
                if p.is_file() and not p.is_symlink() and p.is_relative_to(self.vault.resolve()):notes.append(p)
            if not notes:raise ValueError('No existe evidencia persistida dentro del Vault')
            self.step(rid,0,'research','RESPONDED','Búsqueda con fuentes e informe persistido',evidence)
            self.message(rid,'CYRA Dirección','Curaduría de Conocimiento','Organizar el resultado de Investigación Web, conservar consultas, fechas, enlaces y límites. Origen: '+str(notes[0]))
            self.step(rid,1,'knowledge_curator','RUNNING','Organizar el informe y conservar su procedencia')
            chat.begin_request('knowledge_curator');curator_started=True;chat.assign_task('knowledge_curator','Organizar informe '+rid+': '+topic,author='CYRA Dirección')
            folder=self.vault/'CYRA_Agents/Informes';folder.mkdir(parents=True,exist_ok=True)
            final=folder/(rid+'.md')
            body='---\ntema: Investigaciones dirigidas\nautor: CYRA Dirección / Investigación Web / Curaduría\nestado: Fuentes encontradas; contenido pendiente de contrastación\n---\n# '+topic.replace('\n',' ')+'\n\nEncargo: '+rid+'\n\nFecha: '+stamp()+'\n\nCYRA Dirección solicitó la búsqueda; Investigación Web ejecutó web_search; Curaduría organizó el resultado preservando las fuentes. Esto no acredita novedades recientes ni hechos judiciales confirmados.\n\n'+notes[0].read_text(encoding='utf8')
            final.write_text(body,encoding='utf8')
            if final.read_text(encoding='utf8')!=body:raise OSError('El archivo no coincide')
            chat.append_message('knowledge_curator','Curaduría de Conocimiento','Informe organizado y comprobado: '+str(final))
            self.step(rid,1,'knowledge_curator','RESPONDED','Informe organizado, guardado y releído',[{'note':str(final),'source_note':str(notes[0])}])
            self.message(rid,'Curaduría de Conocimiento','CYRA Dirección','Informe guardado y releído: '+str(final))
            self.message(rid,'CYRA Dirección','Usuario','Encargo terminado en su alcance de búsqueda y organización; contrastación del contenido pendiente.')
            state='COMPLETED';result='Dirigí el encargo '+rid+': Investigación Web obtuvo fuentes y Curaduría organizó el informe. Verifiqué que el archivo existe y puede leerse. El contenido sigue pendiente de contrastación.\nInforme: '+str(final)+'\nPodés leerlo en Centro de Control → Informes → Investigaciones dirigidas.'
            chat.append_message('chief_of_staff','CYRA Dirección',result)
            return {'ok':True,'id':rid,'state':state,'reply':result,'report':str(final)}
        except Exception:
            result='El encargo '+rid+' quedó bloqueado. No confirmo archivo final ni tarea completa; revisá los comprobantes de dirección.'
            return {'ok':False,'id':rid,'state':'BLOCKED','error':result}
        finally:
            try:
                self.finish(rid,state,result)
                self.export(rid)
                from core.user_service import publish
                publish(rid,'Actividad de los agentes: '+result[:1200])
                if director_started:chat.finish_request('chief_of_staff','RESPONDED' if state=='COMPLETED' else 'BLOCKED')
                if curator_started:chat.finish_request('knowledge_curator','RESPONDED' if state=='COMPLETED' else 'BLOCKED')
            finally:_active_runs.discard(rid);_running.release()

def dispatch(action,argument):
    if action=='research':
        result=AgentDirection().run_research(argument);return result.get('reply') or result.get('error')
    if action=='direct':
        from agent.office_runtime import send_message
        agent,message=argument;result=send_message(agent,message)
        return result.get('reply') or result.get('error') or 'No se obtuvo resultado.'
    return 'Encargo no reconocido.'
