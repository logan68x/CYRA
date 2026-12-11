"""Private Vault voice/chat session: local recognition and reasoning; consented Kore TTS."""
from __future__ import annotations
import asyncio,inspect,json,queue,re,threading,time,wave,tempfile
from pathlib import Path
from core import vault_knowledge as vk
_TTS_SLOT=threading.Semaphore(1)


def _call_with_supported_kwargs(fn,*args,**kwargs):
 """Llama a fn pasando sólo los kwargs que su firma acepta (compatibilidad con callbacks simples)."""
 if not kwargs:
  return fn(*args)
 try:
  sig=inspect.signature(fn)
  params=sig.parameters
  if any(p.kind==inspect.Parameter.VAR_KEYWORD for p in params.values()):
   filtered=kwargs
  else:
   filtered={k:v for k,v in kwargs.items() if k in params}
 except (TypeError,ValueError):
  filtered={}
 return fn(*args,**filtered)

class PrivateVaultSession:
 def __init__(self,owner):
  self.owner=owner;self.index=vk.VaultIndex();self.running=threading.Event();self.working=threading.Event()
  self.state_lock=threading.Lock();self.answer_lock=threading.Lock();self.generation=0;self.last_question='';self.last_answer='';self.last_fragments=[];self.index_thread=None;self.cancelled=threading.Event();self.local_active=False;self.last_scan=0.;self._scan_report=None
  from core.knowledge_router import KnowledgeRouter
  self.router=KnowledgeRouter(self.index)
  from core.disk_catalog import DiskCatalog
  self.disks=DiskCatalog(should_pause=lambda:self.working.is_set() or
      getattr(self.owner,'_is_speaking',False) or getattr(self.owner,'_live_turn_active',False),
      logger=self.owner.ui.write_log)
  self.disks.start()
 def _agent_hub(self):
  from core.agent_hub import get_hub
  from agent.task_queue import get_queue
  hub=get_hub()
  hub.start(get_queue().scheduler,busy=lambda:self.working.is_set() or getattr(self.owner,'_is_speaking',False) or getattr(self.owner,'_live_turn_active',False) or getattr(self.owner,'_text_turn_pending',False))
  return hub
 def _start_agent_hub(self):
  try:self._agent_hub()
  except Exception as exc:self.owner.ui.write_log('SYS: Central de agentes pendiente de iniciar: '+type(exc).__name__)
 def _work_memory(self):
  if not hasattr(self,'work_memory'):
   from core.work_memory import WorkMemory
   self.work_memory=WorkMemory()
  return self.work_memory
 def _latency_log(self,message):
  try:
   logger=getattr(self.owner.ui,'write_log',None)
   if logger:logger('DBG: Latencia '+message)
  except Exception:pass
 def scan(self,force=False):
  if self.index_thread and self.index_thread.is_alive():return
  if not force and time.monotonic()-self.last_scan<90:return
  def work():
   try:
    if not self.last_scan or force:self.owner.ui.write_log('SYS: Actualizando el conocimiento local del Vault...')
    result=self.index.sync(force=force,should_pause=lambda:self.working.is_set() or
        getattr(self.owner,'_text_turn_pending',False) or getattr(self.owner,'_live_turn_active',False) or
        getattr(self.owner,'_is_speaking',False))
    self.last_scan=time.monotonic()
    if result.get("changed",0) or self._scan_report is None:
     self.owner.ui.write_log(f"SYS: Vault local: {result['files']} archivos registrados; {result['chunks']} fragmentos de contenido. Escribí /vault estado para ver la cobertura.")
    self._scan_report=result
   except Exception as error:self.owner.ui.write_log('SYS: No se pudo completar el índice local: '+type(error).__name__)
  self.index_thread=threading.Thread(target=work,daemon=True,name='CYRA-private-vault-index');self.index_thread.start()
 def submit(self,text,source='chat',transcription=None):
  self.owner._user_interacted=True
  from core import agent_hub
  if agent_hub._hub is not None:agent_hub._hub.touch()
  with self.state_lock:self.generation+=1;generation=self.generation
  self.cancelled.set()
  self.owner._stop_requested.set()
  return self.owner._human_attention.start_text(lambda ticket:self._handle(text,generation,source,ticket,transcription))
 def _config(self):
  cfg={}
  try:cfg=json.loads((vk.ROOT/'config/cyra_config.json').read_text(encoding='utf-8'))
  except (OSError,ValueError):pass
  custom=vk.settings()
  speaker_note=self.owner._speaker_context_note() if hasattr(self.owner,'_speaker_context_note') else ''
  return {**cfg,**custom,'model':custom.get('model') or cfg.get('ollama_model_cognitive'),'speaker_context':speaker_note}
 def _handle(self,text,generation,source,human_ticket=None,transcription=None):
  with self.answer_lock:
   if generation!=self.generation:return
   self.owner._stop_requested.clear();self.cancelled.clear();self.working.set();question=str(text).strip();forwarded=False
   request_started=time.perf_counter()
   try:
    if not question:return
    if source=='voice':
     from core.speech_address import normalize_voice_contact
     voice_receipt={'origin':'local_voice_transcription','input_type':'voice','raw_transcript':str(text).strip(),**dict(transcription or {})}
     question=normalize_voice_contact(question)
     voice_receipt['interpreted_text']=question
     self.owner.ui.add_chat_message(question,role='usuario')
    from core.speaker_identity import identity_reply
    pending_gate=getattr(getattr(self.owner,'_speaker_identity',None),'pending',None)
    if (source=='voice' or (pending_gate and identity_reply(question))) and hasattr(self.owner,'_check_voice_identity'):
     self.local_active=True
     if getattr(self.owner,'_live_turn_active',False) or getattr(self.owner,'_text_turn_pending',False):self.owner._discard_live_until_turn_done=True
     loop=getattr(self.owner,'_loop',None)
     if loop and loop.is_running():asyncio.run_coroutine_threadsafe(self.owner._drain_audio_queue(),loop)
     identity_question='' if source=='voice' and voice_receipt.get('needs_confirmation') else question
     stage_started=time.perf_counter();verdict=self.owner._check_voice_identity(identity_question)
     self._latency_log(f"identidad={time.perf_counter()-stage_started:.3f}s")
     if verdict.get('changed') or not verdict.get('identity'):
      self.last_question='';self.last_answer='';self.last_fragments=[]
     deferred=getattr(self,'_identity_deferred',None)
     from core.speaker_identity import identity_reply
     if verdict.get('identity_pending'):
      token=verdict.get('dialogue_id')
      if not deferred or deferred['token']!=token or not verdict.get('identity_reply'):
       from core.speech_address import contact_check
       self._identity_deferred=({'token':token,'question':question,'at':time.monotonic()} if not identity_reply(question) and not contact_check(question) and not (source=='voice' and voice_receipt.get('needs_confirmation')) else None)
     elif verdict.get('allow') and not verdict.get('identity_complete'):
      self._identity_deferred=None
     if not verdict.get('allow'):
      self.local_active=True
      message=verdict['message']
      resume=bool(verdict.get('identity_complete') and deferred and deferred['token']==verdict.get('dialogue_id') and time.monotonic()-deferred['at']<=120)
      if resume:
       self._identity_deferred=None
       question=deferred['question']
       self.owner.ui.add_chat_message(message+' Retomo tu consulta anterior.',role='asistente')
      else:
       if not verdict.get('identity_pending'):self._identity_deferred=None
       if message:self.owner.ui.add_chat_message(message,role='asistente')
       if message and getattr(self.owner.ui,'tts_enabled',True):
        try:self.speak(message,generation)
        except Exception as error:
         self.owner.ui.add_chat_message('El aviso está disponible en texto. No pude generar el audio de Kore: '+str(error)[:320],role='asistente')
       return

    from core.speaker_identity import declared_name
    name=declared_name(question) if not (source=='voice' and voice_receipt.get('needs_confirmation')) else None
    if name:
     self.last_question='';self.last_answer='';self.last_fragments=[]
     reply=f'Gracias, {name}. Recibí tu nombre declarado; no lo tomo como verificación facial ni como autorización para guardar fotos.'
     self.owner.ui.add_chat_message(reply,role='asistente')
     if getattr(self.owner.ui,'tts_enabled',True):
      try:self.speak(reply,generation)
      except Exception as error:self.owner.ui.add_chat_message('El nombre quedó recibido en texto. No pude generar la voz: '+str(error)[:180],role='asistente')
     return

    from core.user_service import get_service
    service=get_service()
    reply=None
    if source=='voice' and voice_receipt.get('needs_confirmation'):
     uncertain_count=getattr(self,'_voice_uncertain_count',0)+1;self._voice_uncertain_count=uncertain_count
     reply='Entendí «'+question+'». La transcripción no es segura. Podés escribir la consulta en el chat o volver a hablar cuando el micrófono esté listo.'
     if uncertain_count==1:self.owner.ui.write_log('SYS: Verificación de voz pendiente: '+str(voice_receipt.get('failure') or voice_receipt.get('reason') or 'uncertain')+'. El chat sigue disponible.')
    else:
     self._voice_uncertain_count=0
     reply=service.answer(question,catalog=getattr(self,'disks',None))
    if reply is not None:
     if not (source=='voice' and voice_receipt.get('needs_confirmation')):service.observe_answer(question,reply)
     from memory import qa_board
     entry=qa_board.add_question(question,source=source,origin='local_voice_transcription' if source=='voice' else 'local_user_service',provenance=voice_receipt if source=='voice' else None)
     if hasattr(self.owner.ui,'notify_qa_question'):self.owner.ui.notify_qa_question(entry)
     self.owner.ui.add_chat_message(reply,role='asistente')
     answered=qa_board.mark_answered(reply,entry['id'])
     if hasattr(self.owner.ui,'notify_qa_answered'):self.owner.ui.notify_qa_answered(answered)
     self.last_question=question;self.last_answer=reply;self.last_fragments=[]
     if getattr(self.owner.ui,'tts_enabled',True) and not (source=='voice' and voice_receipt.get('needs_confirmation') and getattr(self,'_voice_uncertain_count',0)>1):self.speak(reply,generation)
     return

    from core.skill_packages import command as skill_command
    skill_reply=skill_command(question)
    if skill_reply is not None:
     self.owner.ui.add_chat_message(skill_reply,role='asistente')
     return

    from core.agent_activity_status import requested as activity_requested,respond as activity_reply
    from core.agent_direction import request as direction_request,dispatch as direction_dispatch
    directed=direction_request(question)
    if activity_requested(question) or directed:
     reply=activity_reply() if activity_requested(question) else direction_dispatch(*directed)
     self.last_question=question;self.last_answer=reply;self.last_fragments=[]
     self.owner.ui.add_chat_message(reply,role='asistente');self.speak(reply,generation)
     return

    decision={'route':'vault','fragments':[]}
    from core.disk_catalog import request as disk_request
    disk=disk_request(question)
    from core.current_capabilities import requested as asks_capabilities
    if asks_capabilities(question):decision={'route':'capabilities','fragments':[]}
    from core.work_memory_commands import request as work_request
    work=work_request(question)
    if work:decision={'route':'work_memory','fragments':[],'work_action':work[0],'work_argument':work[1]}
    from core.agent_hub_commands import request as hub_request
    hub_command=hub_request(question)
    if hub_command:decision={'route':'agent_hub','fragments':[],'hub_action':hub_command[0],'hub_argument':hub_command[1]}
    if vk.exclusive_session() and disk and not work:
     decision={'route':'disks','fragments':[],'disk_action':disk[0],'disk_query':disk[1]}
    if not vk.exclusive_session() and not asks_capabilities(question) and not work and not hub_command:
     stage_started=time.perf_counter();decision=self.router.choose(question,self.last_question,self.last_fragments)
     self._latency_log(f"selección={time.perf_counter()-stage_started:.3f}s; fuente={decision['route']}")
     if decision['route']=='general' and getattr(self.owner,'session',None):
      self.last_question='';self.last_answer='';self.last_fragments=[];self.local_active=False;self.working.clear();forwarded=True
      result=(_call_with_supported_kwargs(self.owner._handle_text_command,question,human_ticket,input_receipt=voice_receipt,input_source='voice')
              if source=='voice' else self.owner._handle_text_command(question,human_ticket))
      self._latency_log(f"preparación general={time.perf_counter()-request_started:.3f}s")
      return result
    self.local_active=True
    self._pending_local={'question':question,'at':time.monotonic(),'generation':generation,'local_only':decision['route'] in {'vault','messages'},'notified':False}
    if getattr(self.owner,'_live_turn_active',False) or getattr(self.owner,'_text_turn_pending',False):
     self.owner._discard_live_until_turn_done=True
    loop=getattr(self.owner,'_loop',None)
    if loop and loop.is_running():asyncio.run_coroutine_threadsafe(self.owner._drain_audio_queue(),loop)
    self.owner.ui.set_state('THINKING')
    command=question.lower().strip(' .!?¿')
    from core.messaging_knowledge import fold
    if fold(command) in {'repeti la respuesta','repite la respuesta','repetir la respuesta'}:command='/vault repetir'
    from core.response_grounding import asks_recent_indexed
    if asks_recent_indexed(question):command='/vault ultimos'
    if decision['route']=='agent_hub':
     from core.agent_hub_commands import respond as hub_response
     reply=hub_response(self._agent_hub(),decision['hub_action'],decision['hub_argument'],self._work_memory());fragments=[]
    elif decision['route']=='work_memory':
     from core.work_memory_commands import respond as work_response
     reply=work_response(self._work_memory(),decision['work_action'],decision['work_argument']);fragments=[]
    elif decision['route']=='capabilities':
     from core.current_capabilities import response as capabilities_response
     reply=capabilities_response();fragments=[]
    elif decision['route']=='disks':
     from core.disk_catalog import respond as disk_respond
     reply=disk_respond(self.disks,decision['disk_action'],decision['disk_query']);fragments=[]
    elif command in {'/vault estado','estado del vault','estado de indexacion del vault','estado de indexación del vault'}:
     state=self.index.status();reply=f"Tengo registrados {state['files']} archivos y {state['chunks']} fragmentos de contenido. Cobertura: "+', '.join(f'{vk.STATUS_LABELS.get(key,key)}: {value}' for key,value in state['statuses'].items())
     if self.index.scanning:reply+=' La lectura inicial sigue en curso.'
     semantic=self.index.semantic_status()
     if semantic['enabled']:
      reply+=f" Búsqueda por significado: {semantic['ready']} de {semantic['total']} fragmentos preparados."
      if semantic.get('error'):reply+=' El motor por significado no está disponible; sigo usando la búsqueda por palabras.'
     fragments=[]
    elif command in {'/vault reindexar','reindexar el vault','actualiza el conocimiento del vault','actualizá el conocimiento del vault'}:
     self.scan(force=True);reply='Estoy actualizando el índice local del Vault. Podés seguir consultando lo que ya está leído.';fragments=[]
    elif command in {'/vault ultimos','/vault últimos'}:
     from datetime import datetime
     rows=self.index.recent();reply='Últimos archivos leídos por el índice local:\n'+'\n'.join(item['path']+' — '+datetime.fromtimestamp(item['indexed_at']).strftime('%d/%m/%Y %H:%M')+'\n'+item['summary'] for item in rows);fragments=[]
    elif command in {'/vault salir','salir del modo vault privado'}:
     if vk.exclusive_session():vk.configure_mode(False)
     self.last_question='';self.last_fragments=[]
     reply='Listo. Podés preguntarme por cualquier otro tema; consultaré el Vault solamente cuando corresponda.';fragments=[]
    elif command in {'/vault repetir','repeti la respuesta','repetí la respuesta'}:
     reply=self.last_answer or 'Todavía no hay una respuesta para repetir.';fragments=[]
    else:
     answer_config=self._config()
     if decision.get('followup'):
      answer_config={**answer_config,'reference_question':decision.get('reference_question') or self.last_question}
     if decision['route']=='messages':
      if decision.get('followup'):
       fragments=decision['fragments'];notice=''
      else:
       from core.messaging_knowledge import retrieve
       fragments,notice=retrieve(question,decision.get('groups'))
      if notice:reply=notice
      else:reply=vk.local_answer(question,fragments,answer_config,cancelled=lambda:generation!=self.generation or self.cancelled.is_set())
     else:
      fragments=decision.get('fragments') or (self.index.search(question,limit=6) if vk.exclusive_session() else [])
      reply=vk.local_answer(question,fragments,answer_config,cancelled=lambda:generation!=self.generation or self.cancelled.is_set())
     if not reply:reply='El modelo local no devolvió una respuesta. No voy a completar información por suposición.'
    if generation!=self.generation or self.cancelled.is_set():return
    self._latency_log(f"respuesta local={time.perf_counter()-request_started:.3f}s")
    self.last_question=(decision.get('reference_question') or self.last_question) if decision.get('followup') else question
    self.last_answer=reply;self.last_fragments=fragments
    sources=[];seen=set()
    for item in fragments:
     label=f"[{item['id']}] {item['path']} — {item['location']}"
     sources.append(label)
     if item.get('absolute_path') and item['path'] not in seen:
      seen.add(item['path'])
      try:self.owner.ui.add_file_card(item['absolute_path'],Path(item['path']).name)
      except Exception:pass
    rendered=reply+('\n\nFuentes consultadas:\n'+'\n'.join(sources) if sources else '')
    service.observe_answer(question,reply,target={'local_only':decision['route'] in {'vault','messages'}})
    # Private document text is never inserted into the general Live history or QA prompt.
    self.owner.ui.add_chat_message(rendered,role='asistente')
    if getattr(self.owner.ui,'tts_enabled',True):
     try:
      spoken=reply
      if decision['route']=='agent_hub' and len(reply)>900:
       spoken='Te dejé el detalle de la central de agentes en pantalla. Los debates registran quién respondió y sus propuestas siguen pendientes de validación.'
      if decision['route']=='work_memory':
       from core.work_memory_commands import spoken_reply
       spoken=spoken_reply(self._work_memory(),decision['work_action'],decision['work_argument'],reply)
      if decision['route']=='disks':
       from core.disk_catalog import spoken_summary
       spoken=spoken_summary(self.disks,decision['disk_action'],decision['disk_query'])
      self.speak(spoken,generation)
     except Exception as error:
      self.owner.ui.add_chat_message('La consulta está respondida en texto. No pude generar el audio de Kore: '+str(error)[:320],role='asistente')
   except Exception as error:
    from core.user_service import publish
    publish('local-error-'+str(time.time_ns()),'Detecté un problema al resolver la consulta local: '+type(error).__name__+'. La consulta no quedó completada.')
    self.owner.ui.add_chat_message('No pude completar la consulta local. '+type(error).__name__+': '+str(error)[:180],role='asistente')
   finally:
    self._pending_local=None
    self.working.clear();self.local_active=False
    if not forwarded:self.owner.set_speaking(False);self.owner.ui.set_state('MUTED' if self.owner.ui.muted else 'LISTENING')
 def speak(self,reply,generation,cancelled=None):
  cancelled=getattr(self,'cancelled',None) if cancelled is None else cancelled
  cfg=self._config()
  if not cfg.get('allow_cloud_tts'):
   self.owner.ui.write_log('SYS: La respuesta quedó en texto: falta autorizar el envío del texto a Google para la voz Kore.');return False
  from core.config_registry import get_registry
  from core.tts_service import gemini_tts_kore_with_fallback
  import sounddevice as sd
  key=get_registry().get_secret('gemini_api_key')
  if not key:raise RuntimeError('Falta la clave de Gemini para generar Kore; el contenido se mantiene local.')
  # A TTS request is not playback: a new voice request can cancel the wait.
  sentences=re.split(r'(?<=[.!?])\s+',re.sub(r'\[\d+\]','',reply));segments=[];buffer=''
  for sentence in sentences:
   if len(buffer)+len(sentence)>850 and buffer:segments.append(buffer);buffer=''
   buffer=(buffer+' '+sentence).strip()
  if buffer:segments.append(buffer)
  for segment in segments:
   if generation!=self.generation or (cancelled is not None and cancelled.is_set()):return False
   result=queue.Queue(maxsize=1)
   def generate(text=segment,results=result):
    with _TTS_SLOT:
     if generation!=self.generation or (cancelled is not None and cancelled.is_set()):return
     try:
      # The worker owns its temporary file even if the user cancels the wait.
      with tempfile.TemporaryDirectory(prefix='cyra-vault-kore-') as td:
       filename=Path(td)/'respuesta.wav'
       gemini_tts_kore_with_fallback(text,'Kore',filename,{'gemini_api_key':key, 'gemini_tts_model':cfg.get('gemini_tts_model')},'Leé únicamente el texto siguiente en español latinoamericano, con voz Kore clara, cálida y natural. No agregues palabras ni cambies cifras, nombres, unidades ni fechas.')
       with wave.open(str(filename)) as audio:
        results.put((True,(audio.getframerate(),audio.getnchannels(),audio.getsampwidth(),audio.readframes(audio.getnframes()))))
     except Exception as error:results.put((False,error))
   threading.Thread(target=generate,daemon=True,name='CYRA-private-Kore').start()
   while True:
    if generation!=self.generation or (cancelled is not None and cancelled.is_set()):return False
    try:ok,value=result.get(timeout=.05);break
    except queue.Empty:continue
   if not ok:raise value
   if generation!=self.generation or (cancelled is not None and cancelled.is_set()):return False
   rate,channels,width,pcm=value;block_size=960*channels*width
   self.owner.set_speaking(True)
   try:
    with sd.RawOutputStream(samplerate=rate,channels=channels,dtype='int16',device=cfg.get('output_device')) as output:
     for position in range(0,len(pcm),block_size):
      if generation!=self.generation or cancelled.is_set():return False
      output.write(pcm[position:position+block_size])
   finally:self.owner.set_speaking(False)
  return True
 def _mic_blocked(self):
  # A pending answer is not sound: keep listening while local/cloud models think.
  return self.owner.ui.muted or getattr(self.owner,'_is_speaking',False)
 def listen(self):
  try:
   import vosk,sounddevice as sd
   from core.local_transcription import SpeechAudio,LocalTranscriber
   from core.speech_address import normalize_address
   from core.speech_turn import SpeechTurn
   cfg=self._config();device=cfg.get('mic_device');info=sd.query_devices(device,'input');rate=int(info['default_samplerate'])
   recognizer=vosk.KaldiRecognizer(vk.vosk_model(),rate);audio=queue.Queue(maxsize=250)
   captured=SpeechAudio(rate);turn=SpeechTurn(rate);loss=threading.Event();recovering=False;quiet=0.;interrupted=False
   from core.local_transcription import speech_settings
   refine=speech_settings().get('enabled',cfg.get('local_whisper_refinement',False)) is True
   if not hasattr(self,'transcriber'):self.transcriber=LocalTranscriber()
   if refine:self.transcriber.start()
   def callback(data,frames,time_info,status):
    if self._mic_blocked():return
    if getattr(status,'input_overflow',False):loss.set()
    try:audio.put_nowait(bytes(data))
    except queue.Full:loss.set()
   self.owner.ui.write_log('SYS: Micrófono local activo: consultas generales a CYRA; Vault y grupos se resuelven localmente.')
   with sd.RawInputStream(samplerate=rate,blocksize=max(320,int(rate*.04)),dtype='int16',channels=1,device=device,callback=callback):
    while self.running.is_set():
     if self._mic_blocked():
      self.voice_input_active=False
      recognizer.Reset();captured.reset();turn.reset();loss.clear();recovering=False;quiet=0.;interrupted=False
      if hasattr(self.owner,'_speaker_identity'):self.owner._speaker_identity.presence.reset_utterance()
      while not audio.empty():
       try:audio.get_nowait()
       except queue.Empty:break
      time.sleep(.1);continue
     try:block=audio.get(timeout=.3)
     except queue.Empty:continue
     if loss.is_set():
      loss.clear();recognizer.Reset();captured.reset();turn.reset();recovering=True;quiet=0.;interrupted=False
      self.owner.ui.write_log('SYS: Se perdieron bloques de micrófono. Espero una pausa; repetí la frase para evitar una orden incompleta.')
      while not audio.empty():
       try:audio.get_nowait()
       except queue.Empty:break
      continue
     if self._mic_blocked():recognizer.Reset();captured.reset();turn.reset();continue
     captured.feed(block)
     complete=recognizer.AcceptWaveform(block)
     partial='' if complete else json.loads(recognizer.PartialResult()).get('partial','').strip()
     text=json.loads(recognizer.Result()).get('text','').strip() if complete else ''
     # Empty Vosk endpoints delimit idle/background audio, not a user turn.
     # Do not let that idle audio exhaust the 25-second capture before speech.
     if complete and not text and not turn.parts:captured.reset()
     turn.feed(block,partial=partial,final_text='' if recovering else text,complete=complete)
     self.voice_input_active=bool(turn.voiced or partial or turn.parts)
     if recovering:
      quiet=0. if turn.voiced or partial else quiet+len(block)/(rate*2)
      if quiet>=.8:recovering=False;quiet=0.;recognizer.Reset();captured.reset();turn.reset()
      continue
     if hasattr(self.owner,'_observe_voice_audio'):self.owner._observe_voice_audio(block,rate,partial)
     if (partial or text) and not interrupted and (self.working.is_set() or getattr(self.owner,'_text_turn_pending',False)):
      stop=getattr(self.owner,'_on_stop_pressed',None)
      presence=getattr(getattr(self.owner,'_speaker_identity',None),'presence',None)
      background=presence and presence.background_unaddressed(partial or text)
      if stop and not background:stop();interrupted=True
     if turn.ready():
      text=turn.finish();interrupted=False
      if hasattr(self.owner,'_voice_utterance_finished'):self.owner._voice_utterance_finished()
      pcm=captured.finish();recognizer.Reset()
      if text:
       result=self.transcriber.transcribe(pcm,rate,text) if refine else {'text':normalize_address(text),'engine':'vosk','refinementSeconds':0.}
       self.owner.ui.write_log(f"DBG: Transcripción {result['engine']}: segunda pasada {result['refinementSeconds']:.3f}s")
       _call_with_supported_kwargs(self.submit,result['text'],source='voice',transcription={'raw_transcript':text,'engine':result['engine'],'refinementSeconds':result['refinementSeconds'],'refined_transcript':result.get('refined_transcript',''),'needs_confirmation':result.get('needs_confirmation',False),'quality':result.get('quality',{}),'reason':result.get('reason',''),'failure':result.get('failure',''),'cleanup_failure':result.get('cleanup_failure',''),'audio_seconds':round(len(pcm)/(rate*2),3),'audio_missing':not bool(pcm)})
      self.voice_input_active=False
  except Exception as error:self.owner.ui.write_log('SYS: No pude iniciar el micrófono local. El chat del Vault sigue disponible. '+type(error).__name__)
 def _service_tick(self):
  try:
   from core.user_service import get_service
   get_service().tick(self.owner)
  except Exception as exc:
   if time.monotonic()-getattr(self,'_last_service_error',0)>30:
    self.owner.ui.write_log('SYS: Avisos al usuario pendientes: '+type(exc).__name__);self._last_service_error=time.monotonic()
 async def listen_integrated(self):
  self.running.set();self.scan()
  self._start_agent_hub()
  listener=threading.Thread(target=self.listen,daemon=True,name='CYRA-local-router-voice');listener.start()
  last_scan=time.monotonic()
  try:
   while vk.private_enabled():
    await asyncio.sleep(1)
    self._service_tick()
    if not listener.is_alive():
     self.owner.ui.write_log('SYS: El micrófono local no está disponible; podés seguir escribiendo.');return
    if time.monotonic()-last_scan>=90:self.scan();last_scan=time.monotonic()
  finally:
   self.running.clear();self.cancelled.set();await asyncio.to_thread(listener.join,3)
 async def run(self):
  self.owner.session=None;self.running.set();self.scan()
  self._start_agent_hub()
  self.owner.ui.write_log('SYS: Vault local activo: preguntas y documentos se procesan en esta PC; solo el texto de respuesta va a Google para Kore.')
  self.owner.ui.set_state('LISTENING')
  listener=threading.Thread(target=self.listen,daemon=True,name='CYRA-private-vault-voice');listener.start()
  last_scan=time.monotonic()
  try:
   while vk.private_enabled():
    await asyncio.sleep(1)
    self._service_tick()
    if time.monotonic()-last_scan>=90:self.scan();last_scan=time.monotonic()
  finally:self.running.clear();self.owner._stop_requested.set();await asyncio.to_thread(listener.join,3)
