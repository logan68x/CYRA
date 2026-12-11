"""Read-only desktop projections. Never starts a scheduler, scan or model."""
from __future__ import annotations
import json,re,sqlite3
from datetime import datetime,timezone
from pathlib import Path

def rows(path,sql,args=()):
    if not path.is_file():return None
    db=sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True,timeout=2);db.row_factory=sqlite3.Row
    try:return [dict(r) for r in db.execute(sql,args).fetchall()]
    finally:db.close()

def snapshot(root=None,state='UNKNOWN',volumes=None):
    if root is None:
        from core.vault_knowledge import ROOT
        root=ROOT
    root=Path(root);storage=root/'storage';errors=[]
    def read(name,sql,args=()):
        try:
            result=rows(storage/(name+'.sqlite3'),sql,args)
            if result is None:errors.append(name+': sin registro todavía')
            return result or []
        except (OSError,sqlite3.Error):
            errors.append(name+': datos temporalmente no disponibles');return []
    tasks=read('work_memory',"SELECT t.id,t.title,t.state,t.next_step,t.updated_at,(SELECT count(*) FROM work_steps s WHERE s.task_id=t.id AND s.done=0) pending_steps FROM work_tasks t WHERE state<>'archivada' ORDER BY updated_at DESC LIMIT 40")
    active=read('work_memory',"SELECT value FROM work_meta WHERE key='active_task'")
    for task in tasks:task['active']=bool(active and active[0]['value']==task['id'])
    totals=read('work_memory',"SELECT state,count(*) total FROM work_tasks GROUP BY state")
    member_data=read('agent_hub','SELECT id,data,seen FROM members ORDER BY id LIMIT 200')
    activity=read('agent_hub',"SELECT agent_id,status,ended FROM turns WHERE started IS NOT NULL ORDER BY started DESC,rowid DESC LIMIT 200")
    members=[]
    for row in member_data:
        try:
            m=json.loads(row['data']);last=next((t for t in activity if t['agent_id']==row['id']),None)
            members.append({'id':row['id'],'title':str(m.get('title',row['id']))[:160],'provider':m.get('provider','unknown'),'availability':m.get('availability','unknown'),'can_review':bool(m.get('can_review')),'detail':str(m.get('detail',''))[:600],'seen':row['seen'],'busy':bool(last and last['status']=='running'),'last_response':last['ended'] if last else None})
        except (ValueError,TypeError,AttributeError):errors.append('agent_hub: un participante no tiene datos válidos')
    runs=read('agent_hub','SELECT id,topic,state,automatic,created,ended FROM runs ORDER BY created DESC,rowid DESC LIMIT 6')
    turns=read('agent_hub','SELECT n,agent_id,stance,status,started,ended,content,error FROM turns WHERE run_id=? ORDER BY n LIMIT 20',(runs[0]['id'],)) if runs else []
    proposals=read('agent_hub','SELECT id,run_id,agent_id,content,work_id FROM proposals ORDER BY created DESC,rowid DESC LIMIT 12')
    agenda=read('agent_hub','SELECT a.id,a.topic,a.objective,a.run_id,r.state run_state FROM council_agenda a LEFT JOIN runs r ON r.id=a.run_id ORDER BY a.position LIMIT 50')
    invites=read('agent_hub','SELECT status,count(*) total FROM council_invites GROUP BY status')
    nominees=read('agent_hub','SELECT name,role,origin,status FROM council_nominees ORDER BY created DESC LIMIT 30')
    reviews=read('agent_hub','SELECT run_id,deputy,status,summary,checks,verdict,review_notes FROM council_reviews ORDER BY rowid DESC LIMIT 20')
    for review in reviews:
        try:review['summary']=json.loads(review['summary']);review['checks']=json.loads(review['checks'])
        except (ValueError,TypeError):review['summary']={};review['checks']=['Resumen ilegible; requiere revisión.']
    campaign_setting=read('agent_hub',"SELECT key,value FROM settings WHERE key IN ('campaign_active','campaign_wait','council_track')")
    campaign_settings={r['key']:r['value'] for r in campaign_setting}
    track=campaign_settings.get('council_track','presentacion')
    agenda=[a for a in agenda if a['id'].startswith('mejora-')==(track=='mejoras')]
    campaign={'track':track,'active':campaign_settings.get('campaign_active')=='true','wait':campaign_settings.get('campaign_wait',''),'agenda':agenda,'invites':invites,'nominees':nominees,'reviews':reviews,'deputy':'CYRA Orchestrator · coordinador suplente local'}
    for row in turns+proposals:
        try:
            value=json.loads(row['content']) if row['content'] else {}
            row['content']={key:str(value.get(key,''))[:1200] for key in ('idea','beneficio','riesgo','prueba','rollback')}
        except (ValueError,TypeError,AttributeError):row['content']={};errors.append('agent_hub: opinión ilegible')
    disks=read('disk_catalog','SELECT v.*,count(f.id) files FROM volumes v LEFT JOIN files f ON f.volume_id=v.id GROUP BY v.id ORDER BY v.label')
    try:
        if volumes is None:
            from core.disk_catalog import discover_volumes
            volumes=discover_volumes()
        connected={v.id:v.root for v in volumes}
    except Exception:connected=None;errors.append('discos: conexión actual sin confirmar')
    for disk in disks:
        disk['connected']=None if connected is None else disk['id'] in connected
        disk['root']=connected.get(disk['id']) if connected is not None else None
        # GUIDs are the identity. Show a short serial rather than internal paths.
        disk.pop('id',None)
    knowledge=read('vault_knowledge','SELECT status,count(*) files,sum(chunks) chunks FROM files GROUP BY status')
    automatic=True;cfg={}
    try:cfg=json.loads((root/'config/agent_hub.json').read_text(encoding='utf-8-sig'))
    except (OSError,ValueError):pass
    if not isinstance(cfg,dict):cfg={}
    settings=read('agent_hub',"SELECT value FROM settings WHERE key='automatic_reviews'")
    automatic=settings[0]['value']=='true' if settings else bool(cfg.get('automatic_reviews',True))
    return {'ok':True,'updated_at':datetime.now(timezone.utc).isoformat(),'time_zone':'America/Argentina/Buenos_Aires','session':{'state':state if state in {'MUTED','LISTENING','SPEAKING','THINKING'} else 'UNKNOWN'},'council':{'no_billing':True,'automatic':automatic,'model':cfg.get('local_model','qwen2.5vl:3b'),'daily_reviews':cfg.get('max_daily_automatic_reviews',1),'daily_turns':cfg.get('max_daily_turns',12),'members':members,'runs':runs,'turns':turns,'proposals':proposals,'campaign':campaign},'tasks':tasks,'task_totals':totals,'disks':disks,'knowledge':knowledge,'warnings':list(dict.fromkeys(errors))}

def command(action,value=''):
    """Only user button actions, never commands provided by an agent's text."""
    value=str(value).strip()
    fixed={'improvement_next':'/agentes mejoras siguiente','agents':'/agentes','tasks':'/tareas','disks':'/discos','vault':'/vault estado','room':'/agentes sala','auto_on':'/agentes automatico si','auto_off':'/agentes automatico no','agenda':'/agentes agenda','invites':'/agentes convocatoria','candidates':'/agentes candidatos','campaign_start':'/agentes campana iniciar','campaign_next':'/agentes campana siguiente','reviews':'/agentes revisiones','deputy':'/agentes suplente'}
    if action in fixed:return fixed[action]
    if action in ('task','proposal_task'):
        if not re.fullmatch(r'[a-z0-9-]{4,80}',value):raise ValueError('Identificador inválido.')
        return ('/tareas retomar ' if action=='task' else '/agentes tarea ')+value
    if action=='debate':
        from core.agent_hub_adapters import public_text
        return '/agentes debatir '+public_text(value)
    raise ValueError('Acción no disponible en esta central.')
