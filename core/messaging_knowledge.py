"""Read-only, local group knowledge. Never sends messages or cloud prompts."""
from __future__ import annotations
import re,time,unicodedata
from core.vault_knowledge import tokens,STOP

def fold(value):
 text=''.join(c for c in unicodedata.normalize('NFKD',str(value).lower()) if not unicodedata.combining(c))
 return ' '.join(re.findall(r'[a-z0-9]+',text))

def records():
 rows=[]
 try:
  from actions.whatsapp_secretary import load_conversation_log,load_config
  log=load_conversation_log()
  for chat_id,chat in log.items():
   if not isinstance(chat,dict) or not chat.get('is_group'):continue
   rows.append({'channel':'whatsapp','id':chat_id,'name':str(chat.get('name') or chat_id),'updated':chat.get('updated',''),'messages':chat.get('messages',[])})
  cfg=load_config();known={fold(r['name']) for r in rows}
  for name in cfg.get('authorized_groups',[]):
   if fold(name) not in known:rows.append({'channel':'whatsapp','id':'','name':name,'updated':'','messages':[]})
 except Exception:pass
 try:
  from actions.telegram_history import list_history
  for chat in list_history():
   if chat.get('legacy') or not (chat.get('scope') or {}).get('is_group'):continue
   topic=str(chat['scope'].get('thread_id') or '')
   label=chat['title']+(f' (tema {topic})' if topic else '')
   rows.append({'channel':'telegram','id':chat['id'],'name':label,'base_name':chat['title'],'updated':chat.get('updated_at',''),'messages':None})
 except Exception:pass
 return rows

def candidates(question,rows):
 q=fold(question);channel='telegram' if 'telegram' in q else ('whatsapp' if any(x in q for x in ['whatsapp','guasap','wasap']) else '')
 available=[r for r in rows if not channel or r['channel']==channel]
 named=[r for r in available if fold(r['name']) and (' '+fold(r['name'])+' ') in (' '+q+' ')]
 if not named:named=[r for r in available if r.get('base_name') and (' '+fold(r['base_name'])+' ') in (' '+q+' ')]
 return named,available

def is_message_question(question,rows):
 q=fold(question)
 named,_=candidates(question,rows)
 terms=set(q.split())
 if named or terms&{'whatsapp','telegram','guasap','wasap','chat','chats'}:return True
 return bool(terms&{'grupo','grupos'} and (terms&{'hablaron','hablando','hablo','dijeron','dijo','comentaron','acordaron','conversacion','mensajes','resumen','resumi','tema','temas','hablame','paso','sucedio','novedades','conoces','tenes','lista','listame'} or 'que grupos' in q or 'cuales grupos' in q))

def _refresh_whatsapp(row):
 # Refresh only a configured group. This path intentionally avoids media
 # enrichers that can upload audio/images to cloud models.
 try:
  import requests
  from actions import whatsapp_secretary as wa
  cfg=wa.load_config()
  if not wa._is_group_authorized(row['name'],cfg):return row
  from core.vault_knowledge import local_url
  with requests.Session() as session:
   session.trust_env=False
   response=session.post(local_url(wa.SERVICE_URL)+'/read-chat',json={'target':row['id'] or row['name']},headers=wa._get_headers(),timeout=4,allow_redirects=False)
  if response.status_code!=200:return row
  data=response.json();chat=data.get('chat') or {}
  if not chat.get('isGroup'):return row
  if row['id'] and str(chat.get('id'))!=str(row['id']):return row
  if fold(chat.get('name'))!=fold(row['name']):return row
  messages=[]
  for m in (data.get('messages') or [])[-100:]:
   if not isinstance(m,dict):continue
   m={**m,'chatId':chat['id'],'chatName':chat['name'],'isGroup':True}
   if m.get('content'):wa.log_conversation_message(m)
   messages.append(m)
  return {**row,'id':chat['id'],'messages':messages,'fresh':True}
 except Exception:return row

def retrieve(question,rows=None,refresh=True):
 rows=records() if rows is None else rows;named,available=candidates(question,rows)
 if len(named)>1:
  return [],'Hay más de un grupo que coincide. Indicá el canal y el grupo: '+', '.join(r['channel']+' / '+r['name'] for r in named)
 # Never silently answer about a different group when an unknown name was asked.
 q=fold(question)
 if re.search(r'\b(que grupos|cuales grupos|lista(?:me)? (?:los )?grupos|grupos conoces|grupos tenes)\b',q) and available:
  text='\n'.join(row['channel'].title()+' / '+row['name'] for row in available)
  return [{'id':1,'path':'Grupos disponibles','title':'Inventario de grupos','location':'integraciones e historiales locales registrados','text':text}],''
 if not named and re.search(r'\bgrupo\s+(?:de\s+|del\s+|llamado\s+)?\w+',q) and not any(x in q for x in ['mis grupos','los grupos','todos los grupos','que grupos','cuales grupos']):
  return [],'No pude identificar ese grupo de forma inequívoca. Indicá su nombre tal como aparece y si es de WhatsApp o Telegram.'
 chosen=named or sorted(available,key=lambda r:r['updated'],reverse=True)[:4]
 if not chosen:return [],'No hay historial de grupos disponible para esa consulta. CYRA solo puede consultar los mensajes que recibió o que la integración vinculada le permite leer.'
 terms=set(tokens(question))-STOP-set(tokens('grupo grupos whatsapp telegram hablaron dijeron hablar hablado ultimos recientes mensajes tema temas resumen resumi resume hoy ayer saber'))
 fragments=[]
 for row in chosen:
  if row['channel']=='whatsapp' and refresh:row=_refresh_whatsapp(row)
  if row['channel']=='telegram':
   try:
    from actions.telegram_history import load_history
    messages=[m for m in load_history(row['id'],500)['messages'] if m.get('in_context')]
   except Exception:messages=[]
  else:messages=row.get('messages') or []
  # Named group requests see its recent thread plus topic hits farther back.
  ranked=[]
  for position,m in enumerate(messages):
   text=str(m.get('content') or m.get('body') or '').strip()
   if not text:continue
   score=len(terms&set(tokens(text)))
   ranked.append((score,position,m,text))
  tail=list(reversed(ranked[-12:]));hits=sorted([r for r in ranked if r[0]],key=lambda r:(r[0],r[1]),reverse=True)[:12]
  selected={};used=0;budget=10000 if len(chosen)==1 else 3200
  for score,position,m,text in hits+tail:
   if position in selected:continue
   stamp=str(m.get('timestamp') or m.get('sendTime') or '')
   author=str(m.get('participant_name') or m.get('sender') or ('CYRA' if m.get('role')=='assistant' or m.get('fromMe') else 'participante no identificado'))
   line=f'{stamp} | {author}: {text[:1200]}'
   if used+len(line)>budget:continue
   selected[position]=line;used+=len(line)+1
  lines=[line for position,line in sorted(selected.items())]
  if lines:
   text='\n'.join(lines)[-10000:]
   fragments.append({'id':len(fragments)+1,'path':row['channel'].title()+' / '+row['name'],'title':row['name'],'location':('mensajes leídos ahora' if row.get('fresh') else 'historial local disponible; puede no incluir mensajes recientes'),'text':text,'channel':row['channel'],'conversation_id':row['id']})
 if not fragments:return [],'El grupo está identificado, pero no hay mensajes legibles disponibles. Vinculá la integración o esperá a que CYRA reciba mensajes; no puedo reconstruir mensajes que no recibió.'
 return fragments,''
