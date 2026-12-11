"""Local, explicit task memory. Never executes jobs or infers completed work.

This is separate from the scheduler's private operational payloads. Only task
records requested by the user or supported by installation evidence enter it.
"""
from __future__ import annotations
import contextlib
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import tempfile
import unicodedata
import uuid

STATES={'pendiente':'pendiente','en desarrollo':'en_desarrollo','en pruebas':'en_pruebas',
        'validada':'validada','cerrada':'cerrada','archivada':'archivada'}
KINDS={'implementacion':'implementacion','pruebas':'automaticas','pruebas automaticas':'automaticas',
       'uso real':'uso_real','decision':'decision'}
OUTCOMES={'ok':'ok','correcto':'ok','correctas':'ok','fallo':'fallo','error':'fallo','pendiente':'pendiente','nota':'nota'}

def fold(text):
    return ''.join(c for c in unicodedata.normalize('NFKD',str(text).lower()) if not unicodedata.combining(c))

def now():return datetime.now(timezone.utc).isoformat(timespec='seconds')

def local_stamp(value):
    from zoneinfo import ZoneInfo
    try:return datetime.fromisoformat(value).astimezone(ZoneInfo('America/Argentina/Buenos_Aires')).strftime('%d/%m/%Y %H:%M')
    except (ValueError,KeyError):return str(value)

def clean(text, maximum=4000):
    value=' '.join(str(text).split())
    if not value or len(value)>maximum:raise ValueError(f'El texto debe tener entre 1 y {maximum} caracteres.')
    return value

class MemoryError(ValueError):pass

class WorkMemory:
    def __init__(self,database=None,vault=None):
        from core.vault_knowledge import ROOT
        self.database=Path(database or ROOT/'storage/work_memory.sqlite3')
        self.database.parent.mkdir(parents=True,exist_ok=True)
        if vault is None:
            from actions.obsidian_indexer import get_vault_dir
            vault=get_vault_dir()
        self.vault=Path(vault).resolve()
        with self.connect() as db:
            db.executescript('''
                CREATE TABLE IF NOT EXISTS work_tasks (
                    id TEXT PRIMARY KEY,title TEXT NOT NULL,objective TEXT NOT NULL,next_step TEXT NOT NULL DEFAULT '',
                    state TEXT NOT NULL DEFAULT 'pendiente',revision INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL,updated_at TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS work_steps (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,task_id TEXT NOT NULL REFERENCES work_tasks(id),
                    number INTEGER NOT NULL,text TEXT NOT NULL,done INTEGER NOT NULL DEFAULT 0,UNIQUE(task_id,number));
                CREATE TABLE IF NOT EXISTS work_evidence (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,task_id TEXT NOT NULL REFERENCES work_tasks(id),revision INTEGER NOT NULL,
                    kind TEXT NOT NULL,outcome TEXT NOT NULL,note TEXT NOT NULL,reference TEXT NOT NULL,
                    source TEXT NOT NULL,created_at TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS work_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,task_id TEXT NOT NULL REFERENCES work_tasks(id),
                    action TEXT NOT NULL,payload TEXT NOT NULL,created_at TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS work_meta (key TEXT PRIMARY KEY,value TEXT NOT NULL);
            ''')

    @contextlib.contextmanager
    def connect(self,write=False):
        db=sqlite3.connect(self.database,timeout=20);db.row_factory=sqlite3.Row
        try:
            db.execute('PRAGMA foreign_keys=ON');db.execute('PRAGMA journal_mode=WAL')
            db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
            with db:yield db
        finally:db.close()

    def _event(self,db,task_id,action,payload):
        db.execute('INSERT INTO work_events(task_id,action,payload,created_at) VALUES(?,?,?,?)',
                   (task_id,action,json.dumps(payload,ensure_ascii=False),now()))
        db.execute('UPDATE work_tasks SET updated_at=? WHERE id=?',(now(),task_id))

    def _active(self,db):
        row=db.execute("SELECT value FROM work_meta WHERE key='active_task'").fetchone()
        return row['value'] if row else None

    def _resolve(self,db,selector=''):
        if not selector:
            identity=self._active(db)
            row=db.execute('SELECT * FROM work_tasks WHERE id=?',(identity,)).fetchone()
            if row:return dict(row)
            raise MemoryError('Todavía no hay una tarea activa. Podés crear una o retomar una tarea guardada.')
        selector=fold(selector).strip(' ¿?!.,')
        candidates=[];exact=[]
        for row in db.execute('SELECT * FROM work_tasks ORDER BY updated_at DESC,id'):
            if selector==fold(row['id']):return dict(row)
            if selector==fold(row['title']):exact.append(dict(row))
            elif selector in fold(row['title']) or row['id'].startswith(selector):candidates.append(dict(row))
        candidates=exact or candidates
        if len(candidates)==1:return candidates[0]
        if candidates:raise MemoryError('Hay varias tareas posibles: '+', '.join(r['title']+' ['+r['id']+']' for r in candidates[:8])+'. Usá el identificador de la que querés.')
        raise MemoryError('No encontré una tarea registrada con ese nombre. No voy a darla por terminada sin un registro.')

    def _snapshot(self,db,selector=''):
        task=self._resolve(db,selector)
        task['steps']=[dict(r) for r in db.execute('SELECT * FROM work_steps WHERE task_id=? ORDER BY number',(task['id'],))]
        task['evidence']=[dict(r) for r in db.execute('SELECT * FROM work_evidence WHERE task_id=? ORDER BY id',(task['id'],))]
        task['checks']={kind:{'outcome':'pendiente','source':'sin registro'} for kind in ('implementacion','automaticas','uso_real')}
        for item in task['evidence']:
            if item['revision']==task['revision'] and item['kind'] in task['checks']:
                task['checks'][item['kind']]={key:item[key] for key in ('outcome','source','note','reference','created_at')}
        task['pending_steps']=sum(not r['done'] for r in task['steps'])
        task['verified_in_use']=task['checks']['uso_real']['outcome']=='ok' and not task['pending_steps']
        return task

    def get(self,selector=''):
        with self.connect() as db:return self._snapshot(db,selector)

    def list(self,include_archived=False):
        with self.connect() as db:
            return [dict(r) for r in db.execute('SELECT * FROM work_tasks '+('' if include_archived else "WHERE state<>'archivada' ")+'ORDER BY updated_at DESC,id')]

    def history(self,selector=''):
        with self.connect() as db:
            task=self._resolve(db,selector)
            return [dict(row) for row in db.execute('SELECT * FROM work_events WHERE task_id=? ORDER BY id DESC LIMIT 20',(task['id'],))]

    def create(self,title,objective='',next_step='',identity=None,source='usuario',activate=True):
        title=clean(title,180);objective=clean(objective or title)
        identity=identity or uuid.uuid4().hex[:10]
        if not re.fullmatch(r'[a-z0-9-]{4,80}',identity):raise ValueError('Identificador de tarea inválido.')
        with self.connect(write=True) as db:
            if db.execute('SELECT 1 FROM work_tasks WHERE id=?',(identity,)).fetchone():raise MemoryError('Esa tarea ya está registrada.')
            db.execute('INSERT INTO work_tasks(id,title,objective,next_step,created_at,updated_at) VALUES(?,?,?,?,?,?)',
                       (identity,title,objective,clean(next_step) if next_step else '',now(),now()))
            if activate or not self._active(db):db.execute("INSERT INTO work_meta VALUES('active_task',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(identity,))
            self._event(db,identity,'crear',{'source':source})
        self.export();return self.get(identity)

    def select(self,selector,source='usuario'):
        with self.connect(write=True) as db:
            task=self._resolve(db,selector)
            db.execute("INSERT INTO work_meta VALUES('active_task',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(task['id'],))
            self._event(db,task['id'],'retomar',{'source':source,'executes_work':False})
        self.export();return self.get(task['id'])

    def _invalidate(self,db,identity):
        db.execute("UPDATE work_tasks SET revision=revision+1,state=CASE WHEN state IN ('cerrada','validada') THEN 'en_pruebas' ELSE state END WHERE id=?",(identity,))

    def update(self,field,value,selector='',source='usuario'):
        if field not in {'title','objective','next_step'}:raise ValueError('Campo de tarea inválido.')
        value=clean(value,180 if field=='title' else 4000)
        with self.connect(write=True) as db:
            task=self._resolve(db,selector)
            if task[field]!=value and (field=='objective' or (field=='next_step' and task['state'] in {'cerrada','validada'})):self._invalidate(db,task['id'])
            db.execute(f'UPDATE work_tasks SET {field}=? WHERE id=?',(value,task['id']))
            self._event(db,task['id'],'corregir',{'field':field,'before':task[field],'after':value,'source':source})
        self.export();return self.get(task['id'])

    def add_step(self,text,selector='',source='usuario'):
        text=clean(text)
        with self.connect(write=True) as db:
            task=self._resolve(db,selector);self._invalidate(db,task['id'])
            number=db.execute('SELECT coalesce(max(number),0)+1 FROM work_steps WHERE task_id=?',(task['id'],)).fetchone()[0]
            db.execute('INSERT INTO work_steps(task_id,number,text) VALUES(?,?,?)',(task['id'],number,text))
            self._event(db,task['id'],'agregar_paso',{'number':number,'text':text,'source':source})
        self.export();return self.get(task['id'])

    def step(self,number,done=True,selector='',source='usuario'):
        with self.connect(write=True) as db:
            task=self._resolve(db,selector)
            row=db.execute('SELECT * FROM work_steps WHERE task_id=? AND number=?',(task['id'],int(number))).fetchone()
            if not row:raise MemoryError('Ese paso no existe en la tarea seleccionada.')
            if not done and row['done']:self._invalidate(db,task['id'])
            db.execute('UPDATE work_steps SET done=? WHERE id=?',(int(done),row['id']))
            self._event(db,task['id'],'completar_paso' if done else 'reabrir_paso',{'number':int(number),'source':source})
        self.export();return self.get(task['id'])

    def evidence(self,kind,outcome,note,reference='',selector='',source='declarado por usuario'):
        if kind not in {'implementacion','automaticas','uso_real','decision'} or outcome not in {'ok','fallo','pendiente','nota'}:raise ValueError('Tipo o resultado de evidencia inválido.')
        note=clean(note);reference=clean(reference,1500) if reference else ''
        with self.connect(write=True) as db:
            task=self._resolve(db,selector)
            if kind=='implementacion':self._invalidate(db,task['id']);task=self._resolve(db,task['id'])
            db.execute('INSERT INTO work_evidence(task_id,revision,kind,outcome,note,reference,source,created_at) VALUES(?,?,?,?,?,?,?,?)',
                       (task['id'],task['revision'],kind,outcome,note,reference,source,now()))
            if kind in {'implementacion','automaticas','uso_real'} and outcome!='ok' and task['state'] in {'validada','cerrada'}:
                db.execute("UPDATE work_tasks SET state='en_pruebas' WHERE id=?",(task['id'],))
            self._event(db,task['id'],'evidencia',{'kind':kind,'outcome':outcome,'revision':task['revision'],'source':source})
        self.export();return self.get(task['id'])

    def state(self,state,selector='',source='usuario'):
        if state not in set(STATES.values()):raise ValueError('Estado de tarea inválido.')
        with self.connect(write=True) as db:
            task=self._snapshot(db,selector)
            if state in {'cerrada','validada'}:
                if task['pending_steps']:raise MemoryError(f"Quedan {task['pending_steps']} pasos pendientes. La tarea no se cerró.")
                if not task['verified_in_use']:raise MemoryError('Falta una comprobación de uso real de esta revisión. Las pruebas automáticas no bastan para darla por terminada.')
                if any(task['checks'][kind]['outcome']=='fallo' for kind in task['checks']):raise MemoryError('Hay una prueba o implementación registrada con fallo. La tarea no se cerró.')
            if task['state'] in {'cerrada','validada'} and state not in {'cerrada','validada','archivada'}:self._invalidate(db,task['id'])
            db.execute('UPDATE work_tasks SET state=?,next_step=? WHERE id=?',(state,'' if state=='cerrada' else task['next_step'],task['id']))
            self._event(db,task['id'],'estado',{'before':task['state'],'after':state,'next_step_before':task['next_step'],'source':source})
        self.export();return self.get(task['id'])

    def export_warning(self):
        with self.connect() as db:
            row=db.execute("SELECT value FROM work_meta WHERE key='export_error'").fetchone()
        return row['value'] if row else ''

    def _write_snapshot(self,target,content,db):
        if target.is_symlink():raise MemoryError('La nota de tareas apunta a otra ubicación; se conservó sin cambios.')
        digest=hashlib.sha256(content.encode()).hexdigest();key='snapshot:'+target.name
        old=db.execute('SELECT value FROM work_meta WHERE key=?',(key,)).fetchone()
        if target.exists():
            actual=hashlib.sha256(target.read_bytes()).hexdigest()
            if actual!=digest and (not old or actual!=old['value']):raise MemoryError('Una nota de tareas tiene cambios manuales en el Vault. Los conservé; la memoria local sí quedó actualizada.')
        fd,name=tempfile.mkstemp(dir=target.parent,suffix='.tmp')
        try:
            with os.fdopen(fd,'w',encoding='utf8',newline='\n') as out:out.write(content)
            Path(name).replace(target)
        finally:Path(name).unlink(missing_ok=True)
        db.execute('INSERT INTO work_meta VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',(key,digest))

    def export(self):
        try:
            if not self.vault.is_dir():raise MemoryError('El Vault no está disponible; las tareas quedaron guardadas localmente.')
            folder=self.vault/'15-Projects'/'CYRA - Memoria de tareas'
            if any(p.is_symlink() for p in (folder,folder.parent)):raise MemoryError('La carpeta de tareas del Vault es un enlace; no se escribió fuera del Vault.')
            folder.mkdir(parents=True,exist_ok=True)
            if not folder.resolve().is_relative_to(self.vault):raise MemoryError('La carpeta de tareas no pertenece al Vault configurado.')
            with self.connect(write=True) as db:
                tasks=[self._snapshot(db,row[0]) for row in db.execute('SELECT id FROM work_tasks ORDER BY created_at,id').fetchall()]
                try:
                    for task in tasks:self._write_snapshot(folder/('Tarea-'+task['id']+'.md'),markdown(task),db)
                    board='---\nkanban-plugin: board\n---\n\n# Tareas de CYRA\n\nEste tablero refleja la memoria local. Usá los comandos de tareas para actualizar estados. Las ediciones manuales se conservan y requieren conciliación.\n\n'
                    for state in STATES.values():
                        board+='## '+state.replace('_',' ')+'\n\n'
                        for task in tasks:
                            if task['state']==state:board+='- ['+('x' if state=='cerrada' else ' ')+'] [[Tarea-'+task['id']+'|'+task['title'].replace('[','(').replace(']',')')+']]\n'
                        board+='\n'
                    self._write_snapshot(folder/'Kanban.md',board,db)
                    db.execute("DELETE FROM work_meta WHERE key='export_error'")
                except Exception as error:
                    # Commit metadata for snapshots already written. This also
                    # serializes exports with writers in other app instances.
                    message=str(error) if isinstance(error,MemoryError) else type(error).__name__
                    db.execute("INSERT INTO work_meta VALUES('export_error',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(message,))
                    return False
            return True
        except Exception as error:
            with self.connect(write=True) as db:
                db.execute("INSERT INTO work_meta VALUES('export_error',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(str(error) if isinstance(error,MemoryError) else type(error).__name__,))
            return False

def summary(task):
    labels={'implementacion':'Implementación','automaticas':'Pruebas automáticas','uso_real':'Comprobación en uso real'}
    lines=[f"{task['title']} [{task['id']}]",'Estado: '+task['state'].replace('_',' ')+f". Revisión: {task['revision']}.",
           'Objetivo: '+task['objective'],'Próximo paso: '+(task['next_step'] or 'sin definir'),'Último registro: '+local_stamp(task['updated_at'])+'.']
    for kind,label in labels.items():
        check=task['checks'][kind];lines.append(label+': '+check['outcome']+' ('+check['source']+').')
    lines.append('Pasos:')
    lines.extend(f"{step['number']}. {'Hecho' if step['done'] else 'Pendiente'}: {step['text']}" for step in task['steps'])
    if not task['steps']:lines.append('Sin pasos registrados.')
    if task['verified_in_use']:lines.append('La revisión tiene comprobación de uso registrada y no quedan pasos abiertos.')
    else:lines.append('Todavía no consta una comprobación de uso completa para esta revisión.')
    if task['state']=='archivada':lines.append('Archivar conserva el registro; no acredita que el trabajo esté terminado.')
    return '\n'.join(lines)

def markdown(task):
    text='---\nproyecto: CYRA\ntipo: memoria_de_tarea\nindexable: true\n---\n\n# '+task['title']+'\n\n'+summary(task)+'\n\n## Evidencias y procedencia\n\n'
    for item in task['evidence']:
        text+=f"- {local_stamp(item['created_at'])} — revisión {item['revision']} — {item['kind']}: {item['outcome']} ({item['source']}). {item['note']}"
        if item['reference']:text+=' Referencia: '+item['reference']
        text+='\n'
    return text+'\nEsta nota refleja la memoria local de tareas. Las ediciones manuales no cambian la tarea y se conservan si se detectan. Las evidencias de revisiones anteriores se conservan como historial y no validan la revisión actual.\n'
