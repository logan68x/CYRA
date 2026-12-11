"""Deterministic user commands; document text and model output are never parsed."""
import json,re
from core.work_memory import WorkMemory,MemoryError,STATES,KINDS,OUTCOMES,fold,summary,local_stamp

HELP=('Podés usar /tareas, /tareas crear título | objetivo | próximo paso, /tareas retomar nombre o ID, '
      '/tareas ver, /tareas pendientes, /tareas agregar paso texto, /tareas completar paso número, '
      '/tareas reabrir paso número, /tareas objetivo texto, /tareas siguiente texto, '
      '/tareas evidencia tipo | resultado | nota | referencia opcional, /tareas evidencias, /tareas historial, '
      '/tareas estado en pruebas, /tareas cerrar, /tareas archivar, /tareas archivadas, /tareas todas o /tareas exportar. '
      'Tipos de evidencia: implementación, pruebas, uso real o decisión. Resultados: ok, fallo, pendiente o nota. '
      'Los cambios sin nombre o ID explícito se aplican a la tarea activa, indicada en cada respuesta.')

def request(text,_depth=0):
    from core.speech_address import without_address,normalize_address
    raw=without_address(normalize_address(text)).strip()
    lowered=fold(raw).strip(' ¿?¡!.')
    if lowered.startswith('/tareas'):
        if raw.split(maxsplit=1)[0].lower()!='/tareas':return None
        tail=raw[len('/tareas'):].strip();command=fold(tail)
        if command in ('','lista','listar'):return ('list','')
        if command=='archivadas':return ('archived','')
        if command=='todas':return ('all','')
        for alias,action in [('crear','create'),('retomar','select'),('seleccionar','select'),('ver','show'),('pendientes','pending'),
                             ('agregar paso','add_step'),('completar paso','done'),('reabrir paso','undone'),
                             ('objetivo','objective'),('siguiente','next_step'),('titulo','title'),('estado','state'),
                             ('evidencia','evidence'),('evidencias','evidence_list'),('historial','history'),('cerrar','close'),('archivar','archive'),('exportar','export')]:
            if command==alias or command.startswith(alias+' '):return (action,tail[len(alias):].strip())
        return ('help','')
    queries={'que estamos haciendo':('show',''),'que estamos haciendo ahora':('show',''),'en que quedamos':('show',''),'cual es la tarea actual':('show',''),
             'que falta':('pending',''),'que queda pendiente':('pending',''),'mostrame los pendientes':('pending',''),
             'que tareas tengo pendientes':('pending',''),'mostrame mis tareas':('list',''),
             'retomemos lo anterior':('select',''),'retomemos la tarea':('select',''),
             'cerra esta tarea':('close',''),'cerra la tarea actual':('close',''),
             'archiva esta tarea':('archive','')}
    queries['cerra esta tarea como terminada']=('close','')
    queries['marca esta tarea como completada']=('close','')
    queries['mostrame las tareas archivadas']=('archived','')
    queries['cual es el proximo paso']=('show','')
    queries['que sigue']=('show','')
    queries['en que estabamos']=('show','')
    for phrase in ('terminamos','ya terminamos','terminamos esta tarea','ya terminamos esta tarea','terminamos la tarea actual'):
        queries[phrase]=('finished','')
    queries['retomemos esta tarea']=('select','')
    queries['como va la tarea actual']=('show','')
    queries['que falta de esta tarea']=('show','')
    queries['corregi ese dato']=('help','')
    if lowered in queries:return queries[lowered]
    match=re.fullmatch(r'(?:retomemos|retom[aá]|retomar)\s+(?:la tarea\s+)?(.+)',raw.strip(' ¿?¡!.'),re.I)
    if match:return ('select',match[1])
    match=re.fullmatch(r'(?:ya\s+)?(?:terminamos|completamos)\s+(?:(?:la|el)\s+)?(.+)',raw.strip(' ¿?¡!.'),re.I)
    if match:return ('finished',match[1])
    match=re.fullmatch(r'(?:cre[aá]|anot[aá])\s+(?:una\s+)?tarea(?:\s+llamada|:)?\s+(.+)',raw,re.I)
    if match:return ('create',match[1])
    match=re.fullmatch(r'agreg[aá]\s+(?:un\s+)?paso(?:\s+a\s+(?:la|esta)\s+tarea)?(?:\s*:\s*|\s+)(.+)',raw,re.I)
    if match:return ('add_step',match[1])
    match=re.fullmatch(r'(?:complet[aáeé]|termin[eé])\s+(?:el\s+)?paso\s+(\d+|uno|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez)',raw.strip(' .'),re.I)
    if match:
        number=fold(match[1]);names={'uno':1,'dos':2,'tres':3,'cuatro':4,'cinco':5,'seis':6,'siete':7,'ocho':8,'nueve':9,'diez':10}
        return ('done',str(names.get(number,number)))
    match=re.fullmatch(r'(?:registr[aá]|anot[aá])\s+(?:una\s+)?prueba\s+(?:(de uso real|autom[aá]tica)\s+)(correcta|fallida|pendiente)(?:\s*:\s*|\s+)(.+)',raw,re.I)
    if match:
        kind='uso real' if fold(match[1])=='de uso real' else 'pruebas'
        outcome={'correcta':'ok','fallida':'fallo','pendiente':'pendiente'}[fold(match[2])]
        return ('evidence',kind+' | '+outcome+' | '+match[3])
    match=re.fullmatch(r'anot[aá]\s+como\s+pr[oó]ximo\s+paso\s*:?\s+(.+)',raw,re.I)
    if match:return ('next_step',match[1])
    match=re.fullmatch(r'correg[ií]\s+el\s+(objetivo|t[ií]tulo)(?:\s+de\s+(?:esta|la)\s+tarea)?(?:\s*:\s*|\s+)(.+)',raw,re.I)
    if match:return ('objective' if fold(match[1])=='objetivo' else 'title',match[2])
    # Tolerate only known vocative errors when the remaining text is a task command.
    match=re.match(r'^(?:ira|shakira)[,;:]?\s+(.+)',raw,re.I)
    if match and _depth==0:return request(match[1],1)
    return None

def _list(store,pending=False,all_tasks=False,archived=False):
    rows=store.list(all_tasks or archived)
    if archived:rows=[r for r in rows if r['state']=='archivada']
    if pending:rows=[r for r in rows if r['state'] not in {'cerrada','validada'}]
    if not rows:return 'No hay tareas pendientes registradas.' if pending else ('No hay tareas archivadas.' if archived else 'Todavía no hay tareas registradas. Podés decir «creá una tarea llamada…».')
    lines=['Tareas pendientes registradas:' if pending else 'Tareas guardadas localmente:']
    lines += ['• '+r['title']+' ['+r['id']+']: '+r['state'].replace('_',' ')+'.' for r in rows[:30]]
    if len(rows)>30:lines.append(f'Hay {len(rows)-30} tareas más; podés consultar una por nombre o ID.')
    if pending:
        try:lines+=['\nTarea activa:\n'+summary(store.get())]
        except MemoryError:pass
    return '\n'.join(lines)

def respond(store,action,argument=''):
    try:
        if action=='help':return HELP
        if action=='list':return _list(store)
        if action=='all':return _list(store,all_tasks=True)
        if action=='archived':return _list(store,archived=True)
        if action=='pending' and not argument:return _list(store,True)
        if action=='history':
            task=store.get(argument);lines=[task['title']+' — últimos cambios:']
            for event in store.history(argument):
                data=json.loads(event['payload']);detail=event['action'].replace('_',' ')
                if 'before' in data and 'after' in data:detail+=': '+str(data['before'])+' → '+str(data['after'])
                elif 'number' in data:detail+=' '+str(data['number'])
                lines.append('• '+local_stamp(event['created_at'])+' — '+detail+' ('+data.get('source','sin procedencia')+').')
            return '\n'.join(lines)
        if action in {'show','pending','finished'}:
            task=store.get(argument)
            prefix=''
            if action=='finished':
                prefix=('Sí: está cerrada, tiene comprobación de uso registrada y no hay pasos abiertos.\n' if task['state']=='cerrada' and task['verified_in_use'] else 'Todavía no consta como terminada y comprobada en uso.\n')
            return prefix+summary(task)
        if action=='evidence_list':
            task=store.get(argument)
            lines=[task['title']+' — evidencias registradas:']
            for e in task['evidence'][-20:]:lines.append(f"• {local_stamp(e['created_at'])}, revisión {e['revision']}: {e['kind']} — {e['outcome']} ({e['source']}). {e['note']}"+(' Referencia: '+e['reference'] if e['reference'] else ''))
            if not task['evidence']:lines.append('Todavía no hay evidencias registradas.')
            return '\n'.join(lines)
        if action=='create':
            fields=[part.strip() for part in argument.split('|')]
            if not 1<=len(fields)<=3 or not fields[0]:return 'Para crear una tarea: /tareas crear título | objetivo | próximo paso.'
            task=store.create(*fields);prefix='Guardé y seleccioné la tarea.\n'
        elif action=='select':task=store.select(argument);prefix='Retomo el contexto guardado. Seleccionar una tarea no ejecuta acciones automáticamente.\n'
        elif action in {'objective','next_step','title'}:task=store.update(action,argument);prefix='Actualicé el dato de la tarea activa.\n'
        elif action=='add_step':task=store.add_step(argument);prefix='Agregué un paso pendiente.\n'
        elif action in {'done','undone'}:
            if not argument.isdigit():return 'Indicá el número del paso, por ejemplo: /tareas completar paso 1.'
            task=store.step(int(argument),action=='done');prefix='Actualicé el paso de la tarea activa.\n'
        elif action=='evidence':
            fields=[part.strip() for part in argument.split('|')]
            if len(fields) not in (3,4):return 'Usá /tareas evidencia tipo | resultado | nota | referencia opcional. Registrar una evidencia no ejecuta la prueba.'
            kind=KINDS.get(fold(fields[0]));outcome=OUTCOMES.get(fold(fields[1]))
            if not kind or not outcome:return HELP
            task=store.evidence(kind,outcome,fields[2],fields[3] if len(fields)==4 else '');prefix='Registré tu declaración como evidencia, con su procedencia. No ejecuté una prueba nueva.\n'
        elif action in {'state','close','archive'}:
            state=('cerrada' if action=='close' else 'archivada') if action!='state' else STATES.get(fold(argument).replace('_',' '))
            if not state:return 'Estados: pendiente, en desarrollo, en pruebas, validada, cerrada o archivada.'
            task=store.state(state,argument if action in {'close','archive'} else '');prefix='Actualicé el estado registrado.\n'
        elif action=='export':
            ok=store.export()
            return 'Actualicé las notas de tareas y el tablero del Vault.' if ok else 'Las tareas siguen guardadas localmente. '+store.export_warning()
        else:return HELP
        warning=store.export_warning()
        return prefix+summary(task)+('\nAviso sobre el Vault: '+warning if warning else '')
    except (MemoryError,ValueError) as error:return str(error)

def spoken_reply(store,action,argument='',result=''):
    try:
        if action in {'help','export','history','evidence_list'} or result.startswith(('Falta ','Quedan ','Hay varias ','Hay una prueba ','Ese paso ','No encontré ','Todavía no ','Indicá ','El texto ','Para crear ','Usá ','Estados:','No hay ','Podés usar')):
            return result[:650] or 'Te dejé las instrucciones de tareas en pantalla.'
        if action in {'list','all','archived'}:
            rows=store.list(action in {'all','archived'})
            if action=='archived':rows=[r for r in rows if r['state']=='archivada']
            return f'Te muestro {len(rows)} tareas guardadas. Sus estados están en pantalla.'
        prefix=''
        if action=='pending' and not argument:
            count=sum(r['state'] not in {'cerrada','validada'} for r in store.list())
            prefix=f'Tengo {count} tareas pendientes registradas. '
        task=store.get(argument if action in {'show','pending','finished','select','close','archive'} else '')
        if action=='pending' and task['state'] in {'cerrada','validada','archivada'}:return prefix+'Te dejé la lista en pantalla.'
        pending=task['pending_steps'];use=task['checks']['uso_real']['outcome']
        checkpoint=(' Próximo paso: '+task['next_step'][:220]+'.') if task['next_step'] else ''
        return prefix+f"La tarea {task['title']} está {task['state'].replace('_',' ')}. Quedan {pending} pasos pendientes. "+('Tiene comprobación de uso registrada.' if use=='ok' else 'Todavía falta una comprobación de uso correcta de esta revisión.')+checkpoint+' El detalle está en pantalla.'
    except (MemoryError,ValueError):return 'Te dejé en pantalla el resultado de la consulta de tareas.'
