/* CYRA Control Center. Local snapshots; user actions use the existing chat path. */
(() => {
 'use strict';
 if (window.cyraControlCenter) return;
 const labels={MUTED:'Micrófono en pausa',LISTENING:'Escuchando',SPEAKING:'Hablando',THINKING:'Pensando',UNKNOWN:'Estado sin confirmar',queued:'En espera',running:'En curso',completed:'Finalizado',partial:'Parcial',failed:'Con fallos',interrupted:'Interrumpido',cancelled:'Cancelado',pending:'Pendiente',ok:'Respondió',error:'Sin respuesta válida',pendiente:'Pendiente',en_pruebas:'En pruebas',en_desarrollo:'En desarrollo',validada:'Validada',cerrada:'Cerrada',complete:'Revisión completa',scanning:'Catalogando',documentado:'Documentado',listo_local:'Modelo local disponible',sin_conexion:'Sin conexión',instalado_sin_validar:'Instalado · sin validar',no_disponible:'No disponible',no_detectado:'No detectado',servidor_disponible:'Servidor detectado'};
 const navs=[['overview','◈','Resumen'],['council','◎','Consejo'],['tasks','☑','Tareas'],['disks','▤','Discos'],['knowledge','◇','Conocimiento'],['reports','▥','Informes']];
 let root,main,nav,feedback,updated,refreshButton,lastFocus,background,previousInert=false,timer,inFlight=false,actionBusy=false,view='overview',data=null,draft='',composerOpen=false;
 const openDetails=new Set();
 const el=(tag,cls,text)=>{const n=document.createElement(tag);if(cls)n.className=cls;if(text!==undefined)n.textContent=String(text);return n;};
 const text=value=>labels[value]||value||'Sin confirmar';
 const number=n=>Number(n||0).toLocaleString('es-AR');
 const stamp=value=>{if(!value)return 'Sin registro';const d=new Date(typeof value==='number'?value*1000:value);return Number.isNaN(d.getTime())?'Sin registro':d.toLocaleString('es-AR',{timeZone:data?.time_zone||'America/Argentina/Buenos_Aires',day:'2-digit',month:'2-digit',hour:'2-digit',minute:'2-digit',hour12:false});};
 function button(label,fn,primary=false){const b=el('button','cc-btn'+(primary?' primary':''),label);b.type='button';b.dataset.ccFocus=fn.ccFocus||label;b.addEventListener('click',fn);return b;}
 function pill(label,kind=''){return el('span','cc-pill '+kind,label);}
 function change(next){view=next;render();main.scrollTop=0;}
 function heading(kicker,title,description){const wrap=el('div','cc-heading'),left=el('div');left.append(el('div','cc-eyebrow',kicker),el('h1','',title),el('p','',description));wrap.append(left,pill('Consejo local · Sin facturación'));main.append(wrap);return wrap;}
 function card(title,badge){const c=el('section','cc-card'),h=el('div','cc-card-head');h.append(el('h2','',title));if(badge)h.append(badge);c.append(h);return c;}
 function empty(parent,message){parent.append(el('div','cc-empty',message));}
 function actions(parent,...buttons){const a=el('div','cc-actions');a.append(...buttons);parent.append(a);}
 function go(action,value=''){const send=async()=>{
   if(actionBusy)return;actionBusy=true;
   try{const api=window.pywebview?.api;if(!api?.control_center_action)throw Error('La conexión con CYRA no está disponible.');
     const response=await api.control_center_action(action,value);
     if(!response?.ok)throw Error(response?.error||'No se pudo enviar la solicitud.');
     feedback.textContent='Solicitud enviada al chat. La respuesta de CYRA confirmará el resultado.';
   }catch(e){feedback.textContent=e.message||'No se pudo completar la solicitud.';}finally{actionBusy=false;}
 };send.ccFocus=action+'|'+value;return send;}
 function stats(){const c=data.council,wrap=el('div','cc-stats');const openTasks=data.task_totals.filter(t=>!['cerrada','archivada','validada'].includes(t.state)).reduce((n,t)=>n+t.total,0);
   for(const [value,title,note] of [[c.members.length,'Participantes registrados','Roles y conectores'],[c.runs.filter(r=>['running','queued'].includes(r.state)).length,'Debates en curso','Un turno a la vez'],[openTasks,'Tareas abiertas','Con próximos pasos'],[data.disks.length,'Discos catalogados','También fuera de línea']]){const s=el('div','cc-stat');s.append(el('small','',title),el('b','',number(value)),el('span','',note));wrap.append(s);}main.append(wrap);
 }
 function overview(){heading('Central de control','Todo, a la vista.','Qué está haciendo CYRA, qué quedó pendiente y dónde está tu información.');stats();
   const grid=el('div','cc-grid'),task=data.tasks.find(t=>t.active)||data.tasks[0],work=card('Tu trabajo',pill(task?text(task.state):'Sin tarea','neutral'));
   if(task){work.append(el('h3','',task.title),el('p','',task.next_step||'Próximo paso sin definir.'),el('div','cc-caption',number(task.pending_steps)+(task.pending_steps===1?' paso pendiente · ':' pasos pendientes · ')+(task.active?'Tarea activa':'Última tarea actualizada')));actions(work,button('Ver tareas →',()=>change('tasks')),button('Retomar en el chat',go('task',task.id)));}else empty(work,'Todavía no hay tareas registradas. Podés crear una desde el chat.');
   const council=card('Consejo de agentes',pill(data.council.automatic?'Revisión activada':'Revisión en pausa',data.council.automatic?'':'neutral')),run=data.council.runs[0];
   if(run)council.append(el('h3','',run.topic),el('p','',text(run.state)+' · '+stamp(run.created)));else council.append(el('h3','','Un equipo, varias miradas.'),el('p','','Propuesta, crítica, pruebas y síntesis. Cada aporte conserva su autor y sus pendientes.'));
   council.append(el('div','cc-caption','Roles locales sobre un modelo compartido. Las propuestas requieren revisión.'));actions(council,button('Entrar al consejo →',()=>change('council'),true),button('Ver informes →',()=>change('reports')));grid.append(work,council);main.append(grid);
   const attention=data.disks.filter(d=>d.status!=='complete');if(attention.length){const n=el('div','cc-notice'),message=el('div');message.append(el('strong','','Hay información por revisar'),el('span','',attention.map(d=>d.label||'Disco').join(' · ')+' tienen catalogación parcial o pendiente.'));n.append(message,button('Revisar discos',()=>change('disks')));main.append(n);}
   if(data.warnings.length){const n=el('div','cc-notice');n.append(el('span','',data.warnings.join(' · ')));main.append(n);}
 }
 function debateComposer(){
   const c=card('Nuevo debate'),form=el('form','cc-form cc-compose-form'),label=el('label','cc-caption','Tema del debate');label.htmlFor='ccDebateTopic';
   const input=el('textarea');input.id='ccDebateTopic';input.rows=3;input.placeholder='¿Qué querés que evalúe el consejo?';input.setAttribute('aria-label','Tema para el consejo');input.maxLength=1200;input.value=draft;input.addEventListener('input',()=>draft=input.value);
   const submit=button('Enviar al consejo',()=>{},true);submit.type='submit';form.append(label,input);actions(form,submit,button('Cerrar',()=>{composerOpen=false;render();}));form.addEventListener('submit',e=>{e.preventDefault();if(input.value.trim())go('debate',input.value.trim())();else input.focus();});
   c.append(form,el('p','cc-caption','La solicitud se envía al chat. CYRA confirmará si pudo abrir la sala; se mantienen los límites diarios.'));c.classList.add('cc-compose-card');main.append(c);
 }
 function campaignPanel(){
   const campaign=data.council.campaign;if(!campaign)return;
   const c=card('Dirección, agenda y suplente',pill(campaign.active?'Campaña local activa':'Campaña por iniciar',campaign.active?'':'neutral'));
   c.style.marginBottom='18px';c.append(el('p','',(campaign.track==='mejoras'?'Agenda de mejoras funcionales. ':'Agenda de presentación. ')+'CYRA ejecuta los turnos localmente; las conclusiones requieren revisión.'),el('h3','',campaign.deputy||'Coordinador suplente local'),el('div','cc-caption','Compara utilidad, evidencia, esfuerzo, riesgo, privacidad y costo. Sus resúmenes quedan pendientes de revisión final de Codex.'));
   for(const [index,item] of campaign.agenda.entries()){
     const row=el('div','cc-step'),body=el('div');const state=!item.run_id?'Planificado':['queued','running'].includes(item.run_state)?'En turnos':'Por evaluar';
     body.append(el('strong','',(index+1)+'. '+item.topic),el('div','cc-caption',state+(item.run_id?' · '+item.run_id:'')));row.append(body);c.append(row);
   }
   const invitationCount=campaign.invites.reduce((n,r)=>n+r.total,0),answered=campaign.invites.find(r=>r.status==='respondio')?.total||0;
   c.append(el('p','cc-caption',invitationCount+' convocatorias registradas · '+answered+' respuestas desde la convocatoria · '+campaign.nominees.length+' candidatos por evaluar. Registrar una invitación no acredita entrega.'));
   const pending=(campaign.reviews||[]).filter(r=>r.status==='pending_codex');
   c.append(el('div','cc-caption',pending.length+' resúmenes pendientes de revisión final de Codex.'));
   if(campaign.wait){const notice=el('div','cc-notice');notice.append(el('span','',campaign.wait));c.append(notice);}
   actions(c,button(campaign.active?'Pedir siguiente debate':'Activar campaña',go(campaign.active?(campaign.track==='mejoras'?'improvement_next':'campaign_next'):'campaign_start'),true),button('Ver convocatoria',go('invites')),button('Ver revisiones',go('reviews')));
   main.append(c);
 }
 function council(){const councilHeading=heading('Inteligencia coordinada','El consejo de CYRA','Cada rol aporta al mismo objetivo: mejorar CYRA con propuestas, crítica y pruebas.');
   councilHeading.classList.add('cc-council-heading');const tools=el('div','cc-header-tools');tools.append(councilHeading.lastElementChild,button('Iniciar debate',()=>{composerOpen=true;render();main.scrollTop=0;main.querySelector('#ccDebateTopic')?.focus();},true));councilHeading.append(tools);
   if(composerOpen)debateComposer();
   campaignPanel();
   const grid=el('div','cc-grid'),session=card('Sala de debate'),policy=card('Actividad y conexiones');const run=data.council.runs[0];
   if(run){session.append(pill(text(run.state),['failed','partial','interrupted'].includes(run.state)?'warn':'neutral'),el('h3','',run.topic),el('p','cc-caption',run.id+' · '+stamp(run.created)));
     for(const t of data.council.turns){const detail=el('details','cc-turn');detail.open=openDetails.has('turn'+t.n);detail.addEventListener('toggle',()=>detail.open?openDetails.add('turn'+t.n):openDetails.delete('turn'+t.n));const summary=el('summary');summary.append(el('span','',t.stance+' · '+t.agent_id),pill(text(t.status),t.status==='error'?'warn':'neutral'));detail.append(summary);const dl=el('dl');for(const [k,v] of Object.entries(t.content||{})){if(v)dl.append(el('dt','',k),el('dd','',v));}detail.append(dl);if(t.error)detail.append(el('p','',t.error));session.append(detail);}
   }else empty(session,'La sala todavía no tiene debates. Proponé un tema para abrir el primero.');

   policy.append(el('h3','',data.council.automatic?'Revisiones locales activadas':'Revisiones locales en pausa'),el('p','',data.council.daily_reviews+' revisión automática al día · '+data.council.daily_turns+' turnos diarios en total.'),el('div','cc-caption','Tu atención tiene prioridad. Los roles comparten '+data.council.model+'.'));
   for(const m of data.council.members.filter(m=>m.provider!=='cyra')){const row=el('div','cc-actor'),body=el('div','cc-actor-body');body.append(el('strong','',m.title),el('small','',text(m.availability)),el('small','',m.detail));row.append(el('span','cc-avatar',m.provider==='hermes'?'H':'D'),body);policy.append(row);}
   actions(policy,button(data.council.automatic?'Pausar revisiones':'Activar revisiones',go(data.council.automatic?'auto_off':'auto_on')));grid.append(session,policy);main.append(grid);
   const title=el('div','cc-section-title');title.append(el('h2','','Propuestas para revisar'),el('span','cc-caption','Sin aplicar automáticamente'));main.append(title);
   const proposals=el('div','cc-grid');for(const p of data.council.proposals){const c=card(p.id,pill('Sin validar','warn'));c.append(el('h3','',p.content.idea||'Propuesta sin texto'),el('p','',p.content.beneficio||''),el('div','cc-caption','Origen: '+p.agent_id));const d=el('details','cc-turn');d.append(el('summary','','Riesgo, prueba y reversión'));const dl=el('dl');for(const k of ['riesgo','prueba','rollback'])dl.append(el('dt','',k),el('dd','',p.content[k]||'Sin especificar'));d.append(dl);c.append(d);actions(c,p.work_id?button('Retomar tarea',go('task',p.work_id)):button('Crear tarea pendiente',go('proposal_task',p.id)));proposals.append(c);}if(!data.council.proposals.length)empty(proposals,'Todavía no hay propuestas registradas.');main.append(proposals);
   const local=card('Roles locales · '+data.council.members.filter(m=>m.provider==='cyra').length);local.style.marginTop='18px';const list=el('div','cc-grid');for(const m of data.council.members.filter(m=>m.provider==='cyra')){const row=el('div','cc-actor'),body=el('div','cc-actor-body');body.append(el('strong','',m.title),el('small','',m.busy?'Turno en curso':text(m.availability)),el('small','',m.last_response?'Última respuesta: '+stamp(m.last_response):'Sin respuesta registrada en el consejo'));row.append(el('span','cc-avatar',m.title.replace(/^CYRA[- ]*/i,'').slice(0,1).toUpperCase()),body);list.append(row);}local.append(list);main.append(local);
 }
 function tasks(){heading('Memoria de trabajo','Que nada quede en el aire.','Objetivos, próximos pasos y estados conservados entre reinicios.');const grid=el('div','cc-grid');for(const t of data.tasks){const c=card(text(t.state),pill(t.active?'Tarea activa':number(t.pending_steps)+' pendientes','neutral'));c.append(el('h3','',t.title),el('p','',t.next_step||'Próximo paso sin definir.'),el('div','cc-caption','Actualizada '+stamp(t.updated_at)));actions(c,button('Retomar en el chat',go('task',t.id)));grid.append(c);}if(!data.tasks.length)empty(grid,'Todavía no hay tareas registradas.');main.append(grid);}
 function disks(){heading('Tu archivo, conectado','Sabés dónde está.','El catálogo recuerda las ubicaciones aunque el disco no esté conectado.');const grid=el('div','cc-grid');for(const d of data.disks){const online=d.connected===true,c=card(d.label||'Disco sin nombre',pill(online?'Conectado':d.connected===false?'Desconectado':'Conexión sin confirmar',online?'':'neutral'));c.append(el('h3','',number(d.files)+' archivos catalogados'),el('p','',online?'Disponible en '+d.root:d.connected===false?'Conectá '+(d.label||'este disco')+' para acceder a sus archivos.':'No pude comprobar la conexión actual.'),pill(text(d.status),d.status==='complete'?'neutral':'warn'),el('p','cc-caption','Última revisión completa: '+stamp(d.last_complete)),el('div','cc-caption',number(d.errors)+' errores de lectura · Identificador '+(d.serial||'sin registro')));grid.append(c);}if(!data.disks.length)empty(grid,'Todavía no hay discos catalogados.');main.append(grid);const note=el('div','cc-notice');note.append(el('span','','El catálogo guarda nombres y rutas. La cantidad de archivos no significa que su contenido esté leído.'));main.append(note);}
 function knowledge(){heading('Conocimiento local','Las fuentes, con contexto.','Cobertura del Vault y límites de lo que CYRA tiene preparado para consultar.');const c=card('Lectura del Vault'),names={indexed:'Con texto leído',ocr_indexed:'Leídos con OCR',transcribed:'Con voz transcrita',partial:'Lectura parcial',no_text:'Sin texto reconocido',metadata_only:'Solo nombre y ubicación',error:'Pendientes por error',retry:'Pendientes de nueva lectura'};for(const r of data.knowledge){const row=el('div','cc-actor'),body=el('div','cc-actor-body');body.append(el('strong','',names[r.status]||text(r.status)),el('small','',number(r.chunks)+' fragmentos registrados'));row.append(el('span','cc-avatar',number(r.files)),body);c.append(row);}if(!data.knowledge.length)empty(c,'Todavía no hay un índice disponible.');c.append(el('p','cc-caption','Cobertura de lectura; no es una medición de precisión. Las respuestas siguen necesitando fuentes pertinentes.'));actions(c,button('Consultar estado en el chat',go('vault')));main.append(c);}
 const reportState={rows:[],topics:{},kinds:{},loaded:false,loading:false,error:'',query:'',topic:'',kind:'documents',limit:30,selected:null,content:'',reading:false};
 async function fetchReports(force=false){
   if(reportState.loading)return;reportState.loading=true;reportState.error='';
   try{const api=window.pywebview?.api;if(!api?.reports_catalog)throw Error('Reiniciá CYRA para cargar el catálogo de informes.');
     const result=await api.reports_catalog(force);if(!result?.ok)throw Error(result?.error||'No se pudo leer el catálogo.');
     reportState.rows=result.reports||[];reportState.topics=result.topics||{};reportState.kinds=result.kinds||{};reportState.loaded=true;
   }catch(e){reportState.error=e.message;}finally{reportState.loading=false;if(view==='reports'){main.replaceChildren();reports();}}
 }
 async function readReport(row){
   reportState.selected=row;reportState.content='';reportState.reading=true;drawReportReader();
   try{const response=await window.pywebview.api.reports_read(row.id);if(reportState.selected?.id!==row.id)return;
     reportState.content=response?.ok?response.content+(response.truncated?'\n\n[Vista parcial; abrí el archivo para leerlo completo.]':''):response?.error||'No se pudo leer el informe.';
   }catch(e){if(reportState.selected?.id===row.id)reportState.content='No se pudo leer el informe.';}finally{if(reportState.selected?.id===row.id){reportState.reading=false;drawReportReader();}}
 }
 function drawReportReader(){
   const host=main.querySelector('.cc-report-reader');if(!host)return;host.replaceChildren();
   const row=reportState.selected;if(!row){empty(host,'Elegí un informe para leerlo aquí.');return;}
   host.append(el('div','cc-eyebrow',row.topic+' · '+row.kind),el('h2','',row.title),el('p','cc-caption',row.author+' · '+stamp(row.modified)),el('p','cc-caption',row.relative_path));
   const open=async()=>{try{const response=await window.pywebview.api.reports_open(row.id);if(!response?.ok)throw Error(response?.error||'No se pudo abrir el archivo.');}catch(e){feedback.textContent=e.message;}};
   actions(host,button('Abrir archivo',open));
   const content=el('pre','cc-report-text',reportState.reading?'Leyendo el informe…':reportState.content);content.tabIndex=0;content.setAttribute('aria-label','Contenido del informe');host.append(content);
 }
 function drawReportList(){
   const host=main.querySelector('.cc-report-results');if(!host)return;host.replaceChildren();
   const normalized=value=>String(value).normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase();const query=normalized(reportState.query);
   const rows=reportState.rows.filter(r=>(!reportState.topic||r.topic===reportState.topic)&&(!reportState.kind||(reportState.kind==='documents'?!['Alerta','Registro de actividad'].includes(r.kind):r.kind===reportState.kind))&&(!query||normalized([r.title,r.topic,r.author,r.relative_path].join(' ')).includes(query)));
   host.append(el('p','cc-caption',number(rows.length)+(rows.length===1?' documento':' documentos')+' · por fecha de modificación, más recientes primero'));
   for(const row of rows.slice(0,reportState.limit)){const b=button(row.title,()=>readReport(row));b.className='cc-report-item';b.setAttribute('aria-label','Leer '+row.title);b.append(el('small','',row.topic+' · '+row.kind+' · '+stamp(row.modified)));host.append(b);}
   if(!rows.length)empty(host,'No hay informes que coincidan con estos filtros.');
   if(rows.length>reportState.limit)host.append(button('Mostrar más',()=>{reportState.limit+=30;drawReportList();}));
 }
 function reports(){
   heading('Informes de CYRA','Tus informes, por tema.','Investigaciones, auditorías, propuestas y comprobantes guardados. Un documento no acredita por sí solo que su contenido esté verificado.');
   const workspace=el('div','cc-report-workspace');main.append(workspace);
   const filters=el('div','cc-report-filters');
   const search=el('input');search.type='search';search.placeholder='Buscar informe, tema o autor…';search.setAttribute('aria-label','Buscar informes');search.value=reportState.query;
   search.addEventListener('input',()=>{reportState.query=search.value;reportState.limit=30;drawReportList();});filters.append(search);
   for(const [field,label,values] of [['topic','Todos los temas',reportState.topics],['kind','Todos los tipos',reportState.kinds]]){
     const select=el('select');select.setAttribute('aria-label',field==='topic'?'Tema del informe':'Tipo de documento');const first=el('option','',label);first.value='';select.append(first);
     if(field==='kind'){const documents=el('option','','Informes y revisiones');documents.value='documents';select.append(documents);}
     for(const [value,count] of Object.entries(values)){const option=el('option','',value+' ('+number(count)+')');option.value=value;select.append(option);}select.value=reportState[field];
     select.addEventListener('change',()=>{reportState[field]=select.value;reportState.limit=30;drawReportList();});filters.append(select);
   }
   filters.append(button(reportState.loading?'Actualizando…':'Actualizar informes',()=>fetchReports(true)));workspace.append(filters);
   if(reportState.error)empty(workspace,reportState.error);
   if(!reportState.loaded){empty(workspace,reportState.loading?'Buscando documentos guardados…':'Preparando catálogo…');if(!reportState.loading&&!reportState.error)fetchReports();return;}
   const layout=el('div','cc-report-layout');layout.append(el('div','cc-report-results'),el('article','cc-report-reader'));workspace.append(layout);drawReportList();drawReportReader();
 }

 function render(){if(!root||!data)return;if(view==='reports'&&main.querySelector('.cc-report-workspace'))return;if(main.contains(document.activeElement)&&document.activeElement.matches('input,textarea'))return;const scroll=main.scrollTop,focusKey=main.contains(document.activeElement)?document.activeElement.dataset.ccFocus:null;main.replaceChildren();nav.querySelectorAll('button').forEach(b=>b.setAttribute('aria-current',b.dataset.view===view?'page':'false'));({overview,council,tasks,disks,knowledge,reports}[view]||overview)();main.scrollTop=scroll;if(focusKey)[...main.querySelectorAll('[data-cc-focus]')].find(n=>n.dataset.ccFocus===focusKey)?.focus({preventScroll:true});updated.textContent='Actualizado '+stamp(data.updated_at);root.querySelector('.cc-live-text').textContent=text(data.session.state);root.querySelector('.cc-live').dataset.state=data.session.state;}
 async function load(){if(inFlight||root.hidden)return;inFlight=true;refreshButton.disabled=true;try{const api=window.pywebview?.api;if(!api?.control_center_snapshot)throw Error('Esperando conexión con CYRA. No se muestran datos simulados.');const result=await api.control_center_snapshot();if(!result?.ok)throw Error(result?.error||'No pude obtener el estado.');data=result;feedback.textContent='';render();}catch(e){feedback.textContent=e.message||'No pude actualizar los datos.';updated.textContent=data?'Datos anteriores · actualización fallida':'Sin conexión';}finally{inFlight=false;refreshButton.disabled=false;}}
 function build(){root=el('section');root.id='cyraControlCenter';root.hidden=true;root.setAttribute('role','dialog');root.setAttribute('aria-modal','true');root.setAttribute('aria-label','Central de control de CYRA');const shell=el('div','cc-shell'),side=el('aside','cc-side'),brand=el('div','cc-brand');brand.append(el('span','cc-mark','C'),el('span','','CYRA'));nav=el('nav','cc-nav');nav.setAttribute('aria-label','Secciones de la central');for(const [id,symbol,title] of navs){const b=el('button');b.type='button';b.dataset.view=id;b.append(el('span','cc-symbol',symbol),el('span','',title));b.addEventListener('click',()=>change(id));nav.append(b);}const foot=el('div','cc-side-foot');foot.append(el('strong','','Un solo equipo.'),el('span','','Cada rol aporta. Mejora continua, con pruebas y prioridad para vos.'));side.append(brand,el('div','cc-eyebrow','Tu espacio de trabajo'),nav,foot);
   const content=el('div','cc-content'),top=el('header','cc-top'),state=el('div','cc-live');state.append(el('span','cc-dot'),el('span','cc-live-text','Estado sin confirmar'));const tools=el('div','cc-top-actions');refreshButton=button('↻ Actualizar',load);refreshButton.className='cc-refresh';const close=button('×',hide);close.className='cc-close';close.setAttribute('aria-label','Volver a CYRA');tools.append(refreshButton,close);top.append(state,tools);main=el('div','cc-main');main.tabIndex=-1;main.append(el('div','cc-empty','Leyendo el estado local de CYRA…'));feedback=el('p','cc-feedback');feedback.setAttribute('role','status');feedback.setAttribute('aria-live','polite');const footer=el('footer','cc-footer');updated=el('span','','Sin actualizar');footer.append(updated,el('span','','Central de control · CYRA'));content.append(top,main,feedback,footer);shell.append(side,content);root.append(shell);document.body.append(root);
   root.addEventListener('click',e=>{if(e.target===root)hide();});root.addEventListener('keydown',e=>{if(e.key==='Escape'){e.preventDefault();e.stopPropagation();hide();}if(e.key==='Tab'){const focusable=[...root.querySelectorAll('button,input,select,summary,[tabindex="0"]')].filter(n=>!n.disabled&&n.getClientRects().length);const first=focusable[0],last=focusable.at(-1);if(e.shiftKey&&document.activeElement===first){e.preventDefault();last?.focus();}else if(!e.shiftKey&&document.activeElement===last){e.preventDefault();first?.focus();}}});
 }
 function show(){if(!root)build();if(!root.hidden)return;lastFocus=document.activeElement;background=document.getElementById('appMain');if(background){previousInert=background.inert;background.inert=true;}root.hidden=false;root.querySelector('.cc-close').focus();load();timer=setInterval(load,8000);}
 function hide(){root.hidden=true;clearInterval(timer);if(background)background.inert=previousInert;lastFocus?.focus();}
 function init(){for(const id of ['btnControlCenter','btnControlCenterSidebar'])document.getElementById(id)?.addEventListener('click',show);}
 window.cyraControlCenter={open:show,close:()=>root&&hide(),refresh:load};
 if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',init);else init();
})();
