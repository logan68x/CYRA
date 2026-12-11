"""Evidence-based agent activity; read-only and independent of model replies."""
import json,re,sqlite3,unicodedata
from contextlib import closing
from pathlib import Path

def requested(text):
    q=''.join(c for c in unicodedata.normalize('NFKD',str(text).lower()) if not unicodedata.combining(c))
    return q.strip()=='/equipo actividad' or bool(re.search(r'\bagentes?\b',q) and re.search(r'actividad|trabaj|haciendo|que hacen|que hicieron|estado|ocupad|dirigiendo|coordinando',q))

def snapshot(root=None,vault=None,activity=None):
    root=Path(root) if root else Path(__file__).resolve().parents[1]
    if vault is None:
        from actions.obsidian_brain import get_vault_dir
        vault=get_vault_dir()
    vault=Path(vault)
    if activity is None:
        from agent.office_chat import activity_snapshot
        activity=activity_snapshot()
    try:building=json.loads((root/'config/cognitive_building.json').read_text(encoding='utf8'));offices=[a for f in building['floors'] for a in f.get('agents',[])]
    except (OSError,ValueError,KeyError):offices=[]
    names={a['agent_id']:a.get('display_name',a['agent_id']) for a in offices}
    active=[names.get(a,a) for a,e in activity.items() if e.get('state')=='working' and e.get('execution_verified')]
    runs=[];reviews=[]
    path=root/'storage/agent_hub.sqlite3'
    if path.exists():
        try:
            with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True)) as db:
                db.row_factory=sqlite3.Row
                runs=[dict(r) for r in db.execute('select id,topic,state,ended from runs order by created desc limit 3')]
                reviews=[dict(r) for r in db.execute('select run_id,verdict from council_reviews where verdict is not null order by rowid desc limit 3')]
        except sqlite3.Error:pass
    directed=[];direction_db=root/'storage/agent_direction.sqlite3'
    if direction_db.exists():
        try:
            with closing(sqlite3.connect(direction_db.resolve().as_uri()+'?mode=ro',uri=True)) as db:
                db.row_factory=sqlite3.Row
                directed=[dict(r) for r in db.execute('select id,objective,state,updated from directed_runs order by created desc limit 3')]
        except sqlite3.Error:pass
    help_runs=[];help_db=root/'storage/user_service.sqlite3'
    if help_db.exists():
        try:
            from core.user_service import active_help
            verified=active_help()
            with closing(sqlite3.connect(help_db.resolve().as_uri()+'?mode=ro',uri=True)) as db:
                db.row_factory=sqlite3.Row
                help_runs=[{**dict(r),'execution_verified':r['id'] in verified} for r in db.execute('select id,state,created from help order by created desc limit 3')]
        except sqlite3.Error:pass
    receipts=[]
    from core.agent_direction import active_runs
    verified_directed=active_runs()
    for run in directed:run['execution_verified']=run['id'] in verified_directed
    for p in sorted((vault/'CYRA_Agents/Reports').glob('office_*.jsonl'))[-7:]:
        if p.is_symlink() or p.stat().st_size>5000000:continue
        for line in p.read_text(encoding='utf8',errors='replace').splitlines():
            try:
                row=json.loads(line)
                if row.get('event')=='request_finished':receipts.append(row)
            except ValueError:pass
    return {'ok':True,'office_count':len(offices),'active_offices':active,'council_runs':runs,'reviews':reviews,'directed_runs':directed,'help_runs':help_runs,'recent_requests':receipts[-4:],'names':names}

def format_activity(data):
    lines=[f"Actividad comprobada: {data['office_count']} oficinas registradas."]
    lines.append('Oficinas ejecutando una solicitud ahora: '+(', '.join(data['active_offices']) or 'ninguna verificada en este proceso')+'.')
    active=[r for r in data['council_runs'] if r['state'] in {'queued','running'}]
    lines.append('Consejo en curso: '+(', '.join(r['id'] for r in active) or 'ninguno')+'.')
    for run in data.get('help_runs',[]):
        lines.append('Apoyo a consulta '+run['id']+' · '+run['state']+(' (en ejecución ahora)' if run.get('execution_verified') else ' (estado guardado; no acredita ejecución actual)')+'.')
    for run in data.get('directed_runs',[]):lines.append('Encargo dirigido '+run['id']+' · '+run['state']+(' (ejecución actual sin verificar)' if run['state']=='RUNNING' and not run.get('execution_verified') else '')+' · '+run['objective'][:160]+'.')
    if data['council_runs']:
        latest=data['council_runs'][0];review=next((r['verdict'] for r in data['reviews'] if r['run_id']==latest['id']),None)
        lines.append('Última sala: '+latest['id']+'; estado '+latest['state']+('; dictamen '+review if review else '')+'.')
    for row in reversed(data['recent_requests']):
        name=data['names'].get(row['agent_id'],row['agent_id']);tools=[e for e in row.get('evidence',[]) if e.get('tool')]
        detail='; '.join(e['tool']+(': con fuentes' if e.get('has_sources') else ': sin fuentes utilizables') for e in tools) or 'respuesta de asesoramiento, sin herramientas'
        lines.append(name+' · '+row.get('timestamp','sin fecha')+' · '+row.get('outcome','sin resultado')+' · '+detail+'.')
    lines.append('Un rol registrado o un mensaje respondido no demuestra trabajo continuo ni una tarea completada. Los comprobantes e informes están en Centro de Control → Informes.')
    return '\n'.join(lines)

def respond():return format_activity(snapshot())
