"""Only direct user commands can schedule consultations or create tasks."""
import re
from core.work_memory import fold

HELP=('Central de agentes: /agentes, /agentes miembros, /agentes actualizar, /agentes debatir tema, '
      '/agentes agenda, /agentes campana iniciar, /agentes campana siguiente, /agentes convocatoria, /agentes candidatos, /agentes nominar nombre | función | origen. '
      '/agentes mejoras iniciar, /agentes mejoras siguiente, /agentes suplente, /agentes revisiones. '
      '/agentes sala [ID], /agentes propuestas, /agentes propuesta ID, /agentes tarea ID, '
      '/agentes cancelar [ID], /agentes automatico si o no. '
      'Modo sin facturación: Hermes/Harness permanecen registrados, con sus consultas bloqueadas hasta verificar una ruta local. '
      'Las propuestas son asesoramiento sin validar y nunca se aplican solas.')

def request(text):
    from core.speech_address import without_address,normalize_address
    raw=without_address(normalize_address(text)).strip();plain=fold(raw).strip(' ¿?!.,')
    if raw.lower().startswith('/agentes') and (len(raw)==8 or raw[8].isspace()):
        parts=raw[8:].strip().split(None,1)
        return (fold(parts[0]),parts[1] if len(parts)>1 else '') if parts else ('estado','')
    if plain in {'como trabajan los agentes','mostrame la central de agentes','mostrame el consejo de agentes','que agentes estan conectados'}:return ('estado','')
    if plain in {'mostrame las propuestas de los agentes','que propusieron los agentes'}:return ('propuestas','')
    match=re.fullmatch(r'debat[ií]\s+(?:con los agentes\s+)?(?:mejoras para cyra|en el consejo\s+(.+))',raw.strip(' ¿?!.,'),re.I)
    if match:return ('debatir',match[1] or 'Mejorar la fiabilidad de CYRA con pruebas verificables y prioridad al usuario.')
    return None

def respond(hub,action,argument='',memory=None):
    try:
        if action=='mejoras':
            if fold(argument)=='iniciar':
                hub.campaign.activate('mejoras');return 'Agenda de mejoras activada: investigación y estrategia, crítica/pruebas y síntesis. Presentación conservada por separado. No se amplían límites ni se inicia inferencia con este comando.'
            if fold(argument)=='siguiente':
                if hub.campaign.track()!='mejoras':return 'Primero activá /agentes mejoras iniciar.'
                return 'Sala de mejora registrada por pedido manual: '+hub.campaign.run_next(automatic=False)+'. Respeta el presupuesto diario total y la atención humana; falta revisión de resultados.'
            return HELP
        if action=='suplente':
            deputy=hub.campaign.summary()['deputy'];return deputy['title']+' ['+deputy['id']+']\n'+deputy['authority']+'\n'+deputy['availability']
        if action=='revisiones':
            reviews=hub.campaign.reviews()
            return '\n\n'.join(r['run_id']+' · '+('Pendiente de revisión final de Codex' if r['status']=='pending_codex' else 'Revisado por Codex: '+str(r['verdict']))+'\n'+r['summary'].get('idea','Sin síntesis válida')+'\nObservaciones: '+'; '.join(r['checks']) for r in reviews) or 'Todavía no hay resúmenes de campaña preparados para revisión. El suplente los registra al terminar cada sala.'
        if action=='campana':
            if fold(argument)=='iniciar':
                hub.campaign.activate();return 'Campaña local registrada con cinco temas y convocatoria al equipo. La agenda se ejecuta mientras CYRA está abierta, respetando la pausa automática, la atención humana y los límites diarios. Consultá /agentes agenda. Codex no queda conectado permanentemente.'
            if fold(argument)=='siguiente':return 'Sala de campaña registrada: '+hub.campaign.run_next()+'. La propuesta y su evaluación siguen pendientes de revisión.'
            return HELP
        if action=='agenda':
            state=hub.campaign.summary()
            return state['direction']+'\nCampaña: '+('activa' if state['active'] else 'sin iniciar')+'\n'+'\n'.join(e['id']+' · '+e['state']+' · '+e['topic']+' · '+str(e['run_id'] or 'sin sala') for e in state['agenda'])+('\nEspera: '+state['wait'] if state['wait'] else '')+'\nLos resultados quedan por evaluar; no autorizan cambios ni publicación.'
        if action=='convocatoria':
            from core.agent_campaign import INVITATION
            return INVITATION+'\n\n'+'\n'.join(i['agent_id']+' · '+i['status'] for i in hub.campaign.summary()['invites'])+'\nConvocatoria registrada no equivale a entrega ni respuesta. Los conectores externos siguen sujetos al modo sin facturación.'
        if action=='nominar':
            parts=[s.strip() for s in argument.split('|')]
            if len(parts)!=3:return 'Usá /agentes nominar nombre | función que aportaría | origen local o entorno.'
            hub.campaign.nominate(*parts);return 'Candidato registrado para evaluación local. No fue contactado ni recibió permisos.'
        if action=='candidatos':return '\n'.join(n['name']+' · '+n['role']+' · '+n['origin']+' · '+n['status'] for n in hub.campaign.summary()['nominees']) or 'No hay candidatos propuestos todavía.'
        if action in ('estado','actualizar'):
            if action=='actualizar' or not hub.members():hub.refresh()
            members=hub.members();local=[m for m in members if m['provider']=='cyra'];cfg=hub.config()
            text=f"Central de agentes: {len(local)} roles locales documentados; {sum(m['can_review'] for m in local)} listos para consultar el modelo compartido {cfg['local_model']}. No son procesos independientes.\n"
            text+='\n'.join('• '+m['title']+': '+m['availability']+'. '+m['detail'] for m in members if m['provider']!='cyra')
            active=[r for r in hub.runs() if r['state'] in ('queued','running')]
            text+='\nDebate activo: '+(', '.join(r['id'] for r in active) or 'ninguno')
            text+='\nTurno en ejecución: '+(', '.join(m['id'] for m in members if m['busy']) or 'ninguno')
            text+='\nRevisión automática local: '+('activada' if cfg['automatic_reviews'] else 'desactivada')+f"; máximo {cfg['max_daily_automatic_reviews']} al día, {cfg['max_daily_turns']} turnos totales diarios y cuatro participantes por defecto. Cede prioridad a la atención humana. Modo sin facturación: consultas de Hermes/Harness bloqueadas hasta validar inferencia local."
            return text+'\n'+hub.export_warning()+'\n'+HELP
        if action=='miembros':
            if not hub.members():hub.refresh()
            return '\n'.join(m['id']+' · '+m['title']+' · '+m['availability']+' · '+('ocupado' if m['busy'] else m['last_result'])+' · última respuesta: '+str(m['last_response'] or 'ninguna registrada') for m in hub.members())
        if action in ('debatir','consultar'):
            external=None;topic=argument
            if action=='consultar':
                parts=argument.split(None,1)
                if len(parts)!=2 or parts[0].lower() not in ('hermes','harness'):return HELP
                external=parts[0].lower();topic=parts[1]
            identity=hub.request(topic,external=external)
            return 'Debate registrado: '+identity+'. Propuesta, crítica, pruebas y síntesis se procesarán por turnos. Consultá /agentes sala; los errores también quedan registrados.'
        if action=='sala':
            run,turns=hub.room(argument.strip())
            text=run['id']+' · '+run['state']+'\nTema: '+run['topic']
            for turn in turns:
                text+='\n\n'+turn['agent_id']+' · '+turn['stance']+' · '+turn['status']
                if turn['content']:text+='\n'+'\n'.join(k+': '+v for k,v in turn['content'].items())
                if turn['error']:text+='\n'+turn['error']
            return text+'\n\nLas opiniones son propuestas sin validar; no constituyen pruebas ejecutadas ni aprobación humana.'
        if action=='propuestas':
            rows=hub.proposals()
            return '\n'.join(p['id']+' · '+p['content']['idea']+' · '+('tarea '+p['work_id'] if p['work_id'] else 'sin validar, sin tarea') for p in rows) or 'Todavía no hay propuestas válidas registradas.'
        if action=='propuesta':
            item=next((p for p in hub.proposals() if p['id']==argument.strip()),None)
            if not item:raise ValueError('No encontré esa propuesta.')
            return item['id']+' · sin validar\nOrigen: '+item['run_id']+' / '+item['agent_id']+'\nCalidad: '+item['quality']+'\n'+'\n'.join(k+': '+v for k,v in item['content'].items())
        if action=='tarea':return 'Propuesta registrada como tarea pendiente: '+hub.to_task(argument.strip(),memory)+'. Crear la tarea no implementa ni aprueba cambios.'
        if action=='cancelar':return hub.cancel(argument.strip())
        if action=='automatico' and fold(argument) in ('si','no'):
            hub.automatic(fold(argument)=='si');return 'Revisiones automáticas locales '+('activadas.' if fold(argument)=='si' else 'desactivadas. Un debate ya iniciado se cancela con /agentes cancelar.')
        return HELP
    except (ValueError,MemoryError) as exc:return str(exc)
    except Exception:return 'La central no pudo completar la operación. Revisá su disponibilidad con /agentes actualizar; no se confirma ninguna mejora como implementada.'
