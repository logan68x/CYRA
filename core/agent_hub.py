"""Persistent advisory council: bounded turns, provenance, no self-application."""
from __future__ import annotations
import contextlib,hashlib,json,sqlite3,threading,time,uuid
from datetime import datetime,timezone
from pathlib import Path
from core.agent_hub_adapters import Adapters,public_text

def now():return datetime.now(timezone.utc).isoformat(timespec='seconds')
def packed(value):return json.dumps(value,ensure_ascii=False)

class AgentHub:
    KIND='agent_council_turn'
    def __init__(self,root=None,vault=None,adapter=None):
        from core.vault_knowledge import ROOT
        from actions.obsidian_indexer import get_vault_dir
        self.root=Path(root or ROOT);self.vault=Path(vault or get_vault_dir())
        self.database=self.root/'storage/agent_hub.sqlite3';self.database.parent.mkdir(parents=True,exist_ok=True)
        self.lock=threading.RLock();self.scheduler=None;self.started=False;self.last_activity=time.monotonic()
        self.adapters=adapter or Adapters(self.config,self.root,self.vault)
        with self.connect() as db:db.executescript('''
          CREATE TABLE IF NOT EXISTS members(id TEXT PRIMARY KEY,data TEXT NOT NULL,seen TEXT NOT NULL);
          CREATE TABLE IF NOT EXISTS runs(id TEXT PRIMARY KEY,topic TEXT,state TEXT,automatic INTEGER,created TEXT,ended TEXT,task_id TEXT);
          CREATE UNIQUE INDEX IF NOT EXISTS one_active ON runs((1)) WHERE state IN ('queued','running');
          CREATE TABLE IF NOT EXISTS turns(run_id TEXT,n INTEGER,agent_id TEXT,stance TEXT,status TEXT,started TEXT,ended TEXT,content TEXT,error TEXT,PRIMARY KEY(run_id,n));
          CREATE TABLE IF NOT EXISTS proposals(id TEXT PRIMARY KEY,run_id TEXT,agent_id TEXT,content TEXT,fingerprint TEXT UNIQUE,created TEXT,work_id TEXT);
          CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value TEXT);
          CREATE TABLE IF NOT EXISTS exports(path TEXT PRIMARY KEY,hash TEXT);
        ''')
        from core.agent_campaign import Campaign
        self.campaign=Campaign(self)
    @contextlib.contextmanager
    def connect(self):
        db=sqlite3.connect(self.database,timeout=15);db.row_factory=sqlite3.Row
        try:
            with db:yield db
        finally:db.close()
    def config(self):
        defaults={'enabled':True,'automatic_reviews':True,'automatic_external':False,'idle_seconds':300,'max_daily_automatic_reviews':1,'max_daily_turns':12,'max_participants':4,'local_model':'qwen2.5vl:3b','local_url':'http://127.0.0.1:11434','turn_timeout_seconds':45,'max_output_tokens':450}
        try:defaults.update(json.loads((self.root/'config/agent_hub.json').read_text(encoding='utf-8-sig')))
        except (OSError,ValueError):pass
        # External connectors are manual. A config file cannot grant API spending.
        defaults['automatic_external']=False
        defaults['no_billing']=True
        with self.connect() as db:row=db.execute("SELECT value FROM settings WHERE key='automatic_reviews'").fetchone()
        if row:defaults['automatic_reviews']=row[0]=='true'
        return defaults
    def automatic(self,enabled):
        with self.connect() as db:db.execute('INSERT OR REPLACE INTO settings VALUES (?,?)',('automatic_reviews',packed(bool(enabled))))
    def touch(self):self.last_activity=time.monotonic()
    def automatic_topic(self):
        from core.agent_team import REVIEW_TOPICS
        with self.connect() as db:count=db.execute('SELECT count(*) FROM runs WHERE automatic=1').fetchone()[0]
        return 'Equipo CYRA: '+REVIEW_TOPICS[count%len(REVIEW_TOPICS)]+' Proponer un cambio pequeño con prueba verificable y rollback, sin ejecutarlo.'
    def refresh(self):
        members=self.adapters.discover()
        with self.lock,self.connect() as db:
            seen=now()
            for row in db.execute('SELECT id,data FROM members').fetchall():
                old=json.loads(row['data']);old.update(availability='no_detectado',can_review=False)
                db.execute('UPDATE members SET data=? WHERE id=?',(packed(old),row['id']))
            for member in members:db.execute('INSERT OR REPLACE INTO members VALUES (?,?,?)',(member['id'],packed(member),seen))
        if self.campaign.active():self.campaign.invite(members)
        self.export();return members
    def members(self):
        with self.connect() as db:
            rows=[dict(json.loads(row['data']),last_seen=row['seen']) for row in db.execute('SELECT * FROM members ORDER BY id')]
            for row in rows:
                last=db.execute("SELECT status,started,ended FROM turns WHERE agent_id=? AND started IS NOT NULL ORDER BY started DESC,rowid DESC LIMIT 1",(row['id'],)).fetchone()
                row['busy']=bool(last and last['status']=='running');row['last_response']=last['ended'] if last else None;row['last_result']=last['status'] if last else 'sin_consulta'
            return rows
    def runs(self):
        with self.connect() as db:return [dict(r) for r in db.execute('SELECT * FROM runs ORDER BY created DESC,rowid DESC LIMIT 30')]
    def room(self,identity=''):
        with self.connect() as db:
            run=db.execute('SELECT * FROM runs WHERE id=?',(identity,)).fetchone() if identity else db.execute('SELECT * FROM runs ORDER BY created DESC,rowid DESC LIMIT 1').fetchone()
            if not run:raise ValueError('Todavía no hay una sesión con ese identificador.')
            turns=[dict(r) for r in db.execute('SELECT * FROM turns WHERE run_id=? ORDER BY n',(run['id'],))]
        for turn in turns:turn['content']=json.loads(turn['content']) if turn['content'] else None
        return dict(run),turns
    def proposals(self):
        with self.connect() as db:rows=[dict(r) for r in db.execute('SELECT * FROM proposals ORDER BY created DESC,rowid DESC LIMIT 100')]
        for row in rows:
            row['content']=json.loads(row['content'])
            _,turns=self.room(row['run_id']);ok=[t for t in turns if t['status']=='ok']
            unique=len({packed(t['content']) for t in ok})
            row['quality']=f'{len(ok)} respuestas válidas en formato; {unique} aportes distintos. Roles locales comparten modelo; las opiniones requieren revisión humana.'
            if unique<len(ok):row['quality']+=' Hay aportes repetidos; no se infiere consenso.'
        return rows
    def request(self,topic,external=None,automatic=False,campaign_id=None):
        topic=public_text(topic)
        if not self.config()['enabled']:raise ValueError('La central está desactivada en la configuración.')
        if self.scheduler is None:raise ValueError('La central aún no inició su cola. Reiniciá CYRA para activarla.')
        if external:raise ValueError('Consejo sin facturación: Hermes y Harness quedan bloqueados hasta validar un adaptador de inferencia local, sin proveedores externos.')
        self.refresh();members=[m for m in self.members() if m['can_review'] and m['provider']=='cyra']
        with self.connect() as db:counts={r[0]:r[1] for r in db.execute('SELECT agent_id,count(*) FROM turns GROUP BY agent_id')}
        members.sort(key=lambda m:(counts.get(m['id'],0),m['id']))
        # Rotate the proposer, retain independent critical/testing responsibilities.
        selected=members[:1]
        for role in ('cyra:constitution-guard','cyra:tester','cyra:orchestrator'):
            item=next((m for m in members if m['id']==role),None)
            if item and item not in selected:selected.append(item)
        for item in members:
            if len(selected)>=4:break
            if item not in selected:selected.append(item)
        if external:
            if automatic:raise ValueError('Las consultas externas requieren una petición explícita.')
            item=next((m for m in self.members() if m['id']==external+':coordinator' and m['can_review']),None)
            if not item:raise ValueError('Ese conector no está disponible para consulta; revisá /agentes.')
            selected.insert(0,item);selected=selected[:3]+[m for m in selected[3:] if m['id']=='cyra:orchestrator'][:1]
        selected=selected[:min(6,max(1,int(self.config()['max_participants'])))]
        if campaign_id:
            if int(self.config()['max_participants'])<4:raise ValueError('La campaña requiere habilitar cuatro participantes por sala; no se amplía tu límite automáticamente.')
            entry=self.campaign.get(campaign_id)
            if entry['run_id']:raise ValueError('Ese tema de campaña ya tiene una sala registrada.')
            topic=entry['topic'];selected=self.campaign.select(members,campaign_id)
        if not selected:raise ValueError('No hay participantes disponibles: comprobá Ollama y el modelo local.')
        identity='consejo-'+uuid.uuid4().hex[:10]
        with self.lock,self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            if db.execute("SELECT 1 FROM runs WHERE state IN ('queued','running')").fetchone():raise ValueError('Ya hay un debate activo; consultá /agentes sala antes de abrir otro.')
            from core.agent_campaign import day_window
            window=day_window()
            count=db.execute('SELECT count(*) FROM turns WHERE started>=? AND started<?',window).fetchone()[0]
            if count+len(selected)>int(self.config()['max_daily_turns']):raise ValueError('Se alcanzó el presupuesto diario de turnos del consejo.')
            if automatic and db.execute('SELECT count(*) FROM runs WHERE automatic=1 AND created>=? AND created<?',window).fetchone()[0]>=int(self.config()['max_daily_automatic_reviews']):raise ValueError('La revisión automática diaria ya está registrada.')
            db.execute('INSERT INTO runs VALUES (?,?,?,?,?,?,?)',(identity,topic,'queued',int(automatic),now(),None,None))
            if campaign_id:
                linked=db.execute('UPDATE council_agenda SET run_id=? WHERE id=? AND run_id IS NULL',(identity,campaign_id)).rowcount
                if not linked:raise ValueError('El tema ya fue registrado por otra solicitud.')
            for n,member in enumerate(selected):
                stance='síntesis' if n==len(selected)-1 and len(selected)>1 else ('propuesta','crítica','pruebas')[min(n,2)]
                if campaign_id:stance=('alternativa A','alternativa B','crítica y pruebas','síntesis')[n]
                db.execute('INSERT INTO turns VALUES (?,?,?,?,?,?,?,?,?)',(identity,n,member['id'],stance,'pending',None,None,None,None))
        try:
            from core.priority_manager import Priority
            task_id=self.scheduler.submit('Consejo de agentes: '+topic[:80],self.KIND,priority=Priority.BACKGROUND,metadata={'run_id':identity},source='agent_hub')
            with self.connect() as db:db.execute('UPDATE runs SET task_id=? WHERE id=?',(task_id,identity))
        except Exception:
            with self.connect() as db:db.execute("UPDATE runs SET state='interrupted',ended=? WHERE id=?",(now(),identity))
            raise
        self.export();return identity
    def step(self,task):
        from core.task_queue import StepResult
        identity=task.metadata['run_id']
        with self.lock,self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            run=db.execute('SELECT * FROM runs WHERE id=?',(identity,)).fetchone()
            if not run or run['state'] not in ('queued','running'):return StepResult(completed=True)
            if db.execute("SELECT 1 FROM turns WHERE run_id=? AND status='running'",(identity,)).fetchone():
                db.execute("UPDATE turns SET status='interrupted',ended=?,error='Turno interrumpido; no se repite automáticamente.' WHERE run_id=? AND status='running'",(now(),identity))
                db.execute("UPDATE runs SET state='interrupted',ended=? WHERE id=?",(now(),identity));return StepResult(completed=True)
            turn=db.execute("SELECT * FROM turns WHERE run_id=? AND status='pending' ORDER BY n LIMIT 1",(identity,)).fetchone()
            if not turn:return StepResult(completed=True)
            db.execute("UPDATE turns SET status='running',started=? WHERE run_id=? AND n=?",(now(),identity,turn['n']))
            db.execute("UPDATE runs SET state='running' WHERE id=?",(identity,))
        _,previous=self.room(identity);member=next((m for m in self.members() if m['id']==turn['agent_id']),None)
        content=None;error=None
        try:
            if not member or not member['can_review']:raise RuntimeError('Participante no disponible.')
            context=list(previous)
            with self.connect() as db:
                prior=db.execute('SELECT p.agent_id,p.content,p.run_id FROM proposals p JOIN runs r ON r.id=p.run_id WHERE r.topic=? AND p.run_id<>? ORDER BY p.created DESC,p.rowid DESC LIMIT 1',(run['topic'],identity)).fetchone()
            if prior:
                context.insert(0,{'agent_id':prior['agent_id'],'stance':'antecedente sin validar de '+prior['run_id'],'status':'ok','content':json.loads(prior['content'])})
            campaign=self.campaign.for_run(identity)
            if campaign:
                member=dict(member,directive=self.campaign.directive(campaign))
                if turn['agent_id']=='cyra:orchestrator':member['directive']+='\nActuás como coordinador suplente: resumí las alternativas, sus diferencias y mejoras necesarias según utilidad, evidencia, esfuerzo, riesgo, privacidad y costo. Tus conclusiones quedan PENDIENTES DE REVISIÓN FINAL DE CODEX; no afirmes aprobación ni conexión permanente de Codex.'
                if turn['n']<2:context=[]  # independent alternatives see the same brief, not each other
            content=self.adapters.generate(member,run['topic'],turn['stance'],context)
            from core.agent_hub_adapters import parse_opinion
            content=parse_opinion(content)
            if any(t['status']=='ok' and t['content']==content for t in previous):
                error='Observación de calidad: aporte idéntico a un turno anterior; no cuenta como una opinión independiente.'
        except Exception as exc:
            # Do not persist arbitrary provider errors: they can contain credentials.
            error=type(exc).__name__+': no se obtuvo una opinión válida; no se atribuye un aporte.'
        with self.lock,self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            db.execute('UPDATE turns SET status=?,ended=?,content=?,error=? WHERE run_id=? AND n=?',('ok' if content else 'error',now(),packed(content) if content else None,error,identity,turn['n']))
            current=db.execute('SELECT state FROM runs WHERE id=?',(identity,)).fetchone()[0]
            done=current=='cancelled' or not db.execute("SELECT 1 FROM turns WHERE run_id=? AND status='pending'",(identity,)).fetchone()
            if done and current!='cancelled':
                successes=db.execute("SELECT * FROM turns WHERE run_id=? AND status='ok' ORDER BY n DESC",(identity,)).fetchall()
                if successes:
                    final=successes[0];value=json.loads(final['content']);fingerprint=hashlib.sha256(value['idea'].casefold().strip().encode()).hexdigest()
                    db.execute('INSERT OR IGNORE INTO proposals VALUES (?,?,?,?,?,?,?)',('idea-'+uuid.uuid4().hex[:10],identity,final['agent_id'],final['content'],fingerprint,now(),None))
                db.execute('UPDATE runs SET state=?,ended=? WHERE id=?',('completed' if len(successes)==len(previous) else 'partial' if successes else 'failed',now(),identity))
        if content and self.campaign.active():self.campaign.answered(turn['agent_id'])
        if done and self.campaign.for_run(identity):self.campaign.record_summary(identity)
        self.export();return StepResult(checkpoint={'run_id':identity,'turn':turn['n']},completed=done)
    def to_task(self,identity,memory=None):
        from core.work_memory import WorkMemory,MemoryError
        memory=memory or WorkMemory()
        with self.lock,self.connect() as db:
            proposal=db.execute('SELECT * FROM proposals WHERE id=?',(identity,)).fetchone()
            if not proposal:raise ValueError('Propuesta no encontrada.')
            work_id='agentes-'+identity
            try:memory.get(work_id)
            except MemoryError:
                content=json.loads(proposal['content'])
                memory.create(content['idea'][:150],objective=content['beneficio'],next_step='Revisar la propuesta y definir alcance antes de implementar.',identity=work_id,source='consejo de agentes; propuesta sin validar',activate=False)
                memory.add_step('Revisar riesgo: '+content['riesgo'],selector=work_id,source='consejo de agentes')
                memory.add_step('Implementar y probar: '+content['prueba'],selector=work_id,source='consejo de agentes')
                memory.add_step('Confirmar uso real y rollback: '+content['rollback'],selector=work_id,source='consejo de agentes')
            db.execute('UPDATE proposals SET work_id=? WHERE id=?',(work_id,identity))
        self.export();return work_id
    def cancel(self,identity=''):
        run,_=self.room(identity)
        if run['state'] not in ('queued','running'):return 'Ese debate ya terminó.'
        if run['task_id'] and self.scheduler:self.scheduler.cancel(run['task_id'])
        with self.connect() as db:
            db.execute("UPDATE runs SET state='cancelled',ended=? WHERE id=?",(now(),run['id']))
            db.execute("UPDATE turns SET status='cancelled' WHERE run_id=? AND status='pending'",(run['id'],))
        if self.campaign.for_run(run['id']):self.campaign.record_summary(run['id'])
        self.export();return 'Cancelación registrada. Si hay una consulta en curso, su turno termina antes de liberar recursos; no se iniciarán otros.'
    def start(self,scheduler,busy=lambda:False):
        with self.lock:
            if self.started:return
            with self.connect() as db:
                # An interrupted inference is never replayed, including a first
                # turn that had no scheduler checkpoint before the crash.
                interrupted=[r[0] for r in db.execute("SELECT DISTINCT run_id FROM turns WHERE status='running'")]
                for identity in interrupted:
                    db.execute("UPDATE turns SET status='interrupted',ended=?,error='Reinicio durante una consulta; no se repite.' WHERE run_id=? AND status='running'",(now(),identity))
                    db.execute("UPDATE runs SET state='interrupted',ended=? WHERE id=?",(now(),identity))
                for run in db.execute("SELECT id,task_id FROM runs WHERE state IN ('queued','running')").fetchall():
                    try:job=scheduler.get(run['task_id']) if run['task_id'] else None
                    except (KeyError,ValueError):job=None
                    if not job or job.state in ('FAILED','CANCELLED','WAITING','COMPLETED'):
                        db.execute("UPDATE runs SET state='interrupted',ended=? WHERE id=?",(now(),run['id']))
            for entry in self.campaign.entries():
                if entry['run_id'] and entry['run_state'] not in ('queued','running'):self.campaign.record_summary(entry['run_id'])
            self.scheduler=scheduler;scheduler.register(self.KIND,self.step);self.started=True;scheduler.start()
        def observer():
            while True:
                try:
                    if busy():self.touch()
                    cfg=self.config()
                    if cfg['enabled'] and cfg['automatic_reviews'] and time.monotonic()-self.last_activity>=max(60,int(cfg['idle_seconds'])):
                        from core.agent_campaign import day_window
                        window=day_window()
                        with self.connect() as db:
                            used=db.execute('SELECT count(*) FROM runs WHERE automatic=1 AND created>=? AND created<?',window).fetchone()[0]
                        if used<int(cfg['max_daily_automatic_reviews']):
                            if self.campaign.active():
                                if any(not r['run_id'] for r in self.campaign.entries()):self.campaign.run_next()
                            else:self.request(self.automatic_topic(),automatic=True)
                except Exception:pass
                time.sleep(60)
        threading.Thread(target=observer,name='CYRA-agent-council',daemon=True).start()
    def export(self):
        """Only council records; preserve user-edited snapshots by reporting a conflict."""
        target=self.vault/'15-Projects/CYRA - Central de agentes';target.mkdir(parents=True,exist_ok=True)
        from core.agent_team import TEAM_PURPOSE
        docs={'Central.md':'# Central de agentes de CYRA\n\n## Un solo equipo, mejora continua\n\n'+TEAM_PURPOSE+'\n\nRoles locales comparten un modelo. Conectores y presets no equivalen a procesos ejecutándose. Las opiniones no autorizan cambios.\n\n'+ '\n'.join('- '+m['id']+' — '+m['title']+' — '+m['availability']+' — '+m['detail'] for m in self.members())}
        if self.campaign.active():
            from core.agent_campaign import INVITATION
            campaign=self.campaign.summary()
            docs['Convocatoria.md']='# Convocatoria al equipo CYRA\n\n'+INVITATION+'\n\nUna convocatoria registrada no acredita entrega ni respuesta. Los candidatos no reciben permisos por ser propuestos.\n\n'+'\n'.join('- '+i['agent_id']+' — '+i['status'] for i in campaign['invites'])
            docs['Agenda.md']='# Agenda activa del consejo\n\n'+campaign['direction']+'\n\n'+('\nEspera: '+campaign['wait']+'\n' if campaign['wait'] else '')+'\n\n'.join('## '+e['id']+' — '+e['state']+'\n\n'+e['topic']+'\n\nObjetivo: '+e['objective']+'\n\nSala: '+str(e['run_id'] or 'todavía sin turno') for e in campaign['agenda'])+'\n\n## Candidatos sin incorporar\n\n'+'\n'.join('- '+n['name']+' — '+n['role']+' — '+n['origin']+' — '+n['status'] for n in campaign['nominees'])
            docs['Suplente y revisiones.md']='# Coordinador suplente y revisión final\n\n'+campaign['deputy']['authority']+'\n\n'+campaign['deputy']['availability']+'\n\n'+'\n\n'.join('## '+r['run_id']+' — '+r['status']+'\n\n'+'\n'.join(k+': '+v for k,v in r['summary'].items())+'\n\nObservaciones automáticas orientativas: '+'; '.join(r['checks'])+'\n\nRevisión final: '+str(r['review_notes'] or 'pendiente de Codex') for r in campaign['reviews'])
        for run in self.runs():
            _,turns=self.room(run['id'])
            body='# '+run['id']+'\n\nTema: '+run['topic']+'\n\nEstado: '+run['state']+'\n'
            for turn in turns:
                body+='\n## '+turn['agent_id']+' · '+turn['stance']+' · '+turn['status']+'\n\n'
                body+='\n'.join('**'+k+'**: '+v for k,v in (turn['content'] or {}).items())+'\n'
                if turn['error']:body+=turn['error']+'\n'
            docs[run['id']+'.md']=body
        docs['Propuestas.md']='# Propuestas sin validar\n\n'+'\n\n'.join('## '+p['id']+'\n\nOrigen: '+p['run_id']+' / '+p['agent_id']+'\n\nCalidad: '+p['quality']+'\n\n'+'\n'.join('**'+k+'**: '+v for k,v in p['content'].items())+'\n\nTarea: '+str(p['work_id'] or 'todavía sin crear') for p in self.proposals())
        conflicts=[]
        with self.lock,self.connect() as db:
            for name,body in docs.items():
                path=target/name;digest=hashlib.sha256(body.encode()).hexdigest();old=db.execute('SELECT hash FROM exports WHERE path=?',(str(path),)).fetchone()
                if path.exists() and hashlib.sha256(path.read_text(encoding='utf8').encode('utf8')).hexdigest()!=digest and (not old or hashlib.sha256(path.read_text(encoding='utf8').encode('utf8')).hexdigest()!=old[0]):
                    conflicts.append(name);continue
                temp=path.with_suffix('.tmp');temp.write_bytes(body.encode('utf8'));temp.replace(path)
                db.execute('INSERT OR REPLACE INTO exports VALUES (?,?)',(str(path),digest))
            db.execute('INSERT OR REPLACE INTO settings VALUES (?,?)',('export_conflicts',packed(conflicts)))
    def export_warning(self):
        with self.connect() as db:row=db.execute("SELECT value FROM settings WHERE key='export_conflicts'").fetchone()
        conflicts=json.loads(row[0]) if row else []
        return 'Notas del Vault con ediciones manuales preservadas, sin sobrescribir: '+', '.join(conflicts) if conflicts else ''

_hub=None
_hub_lock=threading.Lock()
def get_hub():
    global _hub
    with _hub_lock:
        if _hub is None:_hub=AgentHub()
        return _hub
