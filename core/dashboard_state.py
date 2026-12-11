"""Fast local dashboard facts; never probe providers while rendering the HUD."""
from pathlib import Path
import json,re

ROOT=Path(__file__).resolve().parents[1]

def agents_snapshot(root=None,activity=None,specs=None):
    root=Path(root or ROOT)
    try:
        building=json.loads((root/'config/cognitive_building.json').read_text(encoding='utf8'))
        if not isinstance(building.get('floors'),list):raise ValueError('floors')
        if specs is None:
            from agent.company_orchestrator import AGENTS
            specs={s.agent_id:s for s in AGENTS}
        activity_known=True
        if activity is None:
            try:
                from agent.office_chat import activity_snapshot
                activity=activity_snapshot()
            except Exception:activity={};activity_known=False
        agents=[];seen=set()
        for floor in building['floors']:
            for office in floor.get('agents',[]):
                aid=str(office.get('agent_id',''))
                if not re.fullmatch(r'[A-Za-z0-9_-]{1,80}',aid) or aid in seen:continue
                seen.add(aid);spec=specs.get(aid)
                configured=spec is not None and office.get('enabled',True) is not False
                live=activity.get(aid,{})
                executing=live.get('state')=='working' and live.get('execution_verified') is True
                external=str(office.get('origin','local')) in {'hermes','hybrid'}
                label='TRABAJANDO' if executing else ('ROL CONFIGURADO' if configured else 'REQUIERE CONFIGURACIÓN')
                description=str(office.get('responsibility') or getattr(spec,'responsibility',''))[:1200]
                name=str(office.get('display_name') or getattr(spec,'name',aid))[:100]
                tools=list(getattr(spec,'tools',()))
                state='working' if executing else ('available' if configured else 'offline')
                agents.append({'id':aid,'name':name,'category':str(floor.get('name',''))[:100],
                    'active':configured,'configured':configured,'execution_verified':executing,
                    'provider_verified':False,'status_label':label,'description':description,
                    'usage':'Rol registrado. La disponibilidad del proveedor se comprueba al atender un pedido.',
                    'tools':tools,'external_dependency':external,
                    'office':{'agent_id':aid,'display_name':name,'responsibility':description,'tools':tools,
                              'state':state,'status_known':True,'execution_verified':executing,
                              'floor_name':str(floor.get('name','')),'floor_level':floor.get('level',0)}})
        configured=sum(a['configured'] for a in agents);executing=sum(a['execution_verified'] for a in agents)
        return {'ok':True,'agents':agents,'total':len(agents),'active_count':configured,
                'inactive_count':len(agents)-configured,'executing_count':executing if activity_known else None,
                'message':f'{len(agents)} oficinas registradas · '+(f'{executing} ejecuciones verificadas.' if activity_known else 'Actividad actual sin verificar.')+' Un rol configurado no acredita que su proveedor responda.'}
    except (OSError,ValueError,TypeError,KeyError):
        return {'ok':False,'agents':[],'error':'No se pudo leer el registro local de oficinas.'}
