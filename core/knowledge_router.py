"""Choose a source before any cloud history, prompt or tool sees user input."""
from __future__ import annotations
import re
from core import vault_knowledge as vk
from core import messaging_knowledge as mk

def general_tool_request(question):
 from core.speech_address import without_address
 q=' '.join(vk.tokens(without_address(question)))
 if re.search(r'\b(vault|documento|documentos|archivo|archivos|informe|analisis|grupo|grupos|whatsapp|telegram|chat|chats|hablaron|dijeron|comentaron|acordaron|escribieron|mensajes|hablamos|conversamos|mostraste|dijiste|mencionaste|recordas|recuerdas|acuerdas)\b',q):return False
 return bool(re.search(r'\b(clima|temperatura|pronostico|noticias|titulares|correo|correos|gmail|email|emails|hora|fecha|recordatorios)\b',q))

class KnowledgeRouter:
 def __init__(self,index):self.index=index;self._rows=[];self._rows_at=0
 def groups(self):
  import time
  if time.monotonic()-self._rows_at>15:self._rows=mk.records();self._rows_at=time.monotonic()
  return self._rows
 def choose(self,question,last_question='',last_fragments=None):
  from core.speech_address import without_address,contact_check
  from core.disk_catalog import request as disk_request
  from core.current_capabilities import requested as asks_capabilities
  from core.work_memory_commands import request as work_request
  from core.agent_hub_commands import request as hub_request
  hub=hub_request(question)
  if hub:return {'route':'agent_hub','fragments':[],'hub_action':hub[0],'hub_argument':hub[1]}
  work=work_request(question)
  if work:return {'route':'work_memory','fragments':[],'work_action':work[0],'work_argument':work[1]}
  if asks_capabilities(question):return {'route':'capabilities','fragments':[]}
  if str(question).strip().lower().startswith('/discos'):
   action,query=disk_request(question);return {'route':'disks','fragments':[],'disk_action':action,'disk_query':query}
  if contact_check(question) or general_tool_request(question):return {'route':'general','fragments':[]}
  question=without_address(question);last_question=without_address(last_question)
  q=' '.join(vk.tokens(question));raw=str(question).lower().strip(' ¿?¡!.');plain=mk.fold(raw)
  if last_question and plain in {'repeti la respuesta','repite la respuesta','repetir la respuesta'}:return {'route':'vault','fragments':last_fragments or []}
  if raw.startswith('/vault '):return {'route':'vault','fragments':[]}
  rows=self.groups()
  if last_fragments and last_fragments[0].get('channel') and re.search(r'\b(ese grupo|ese chat|mismo grupo|respondio|dijo|propuso|acordaron)\b',raw) and not mk.candidates(question,rows)[0]:
   return {'route':'messages','fragments':last_fragments,'followup':True}
  if mk.is_message_question(question,rows):return {'route':'messages','fragments':[],'groups':rows}
  disk=disk_request(question)
  if disk:return {'route':'disks','fragments':[],'disk_action':disk[0],'disk_query':disk[1]}
  if re.search(r'\b(clima|temperatura|pronostico|noticias|titulares|correos|gmail|emails|hora|fecha|recordatorios)\b',q) and not re.search(r'\b(vault|documentos?|archivos?|informes?|analisis)\b',q):
   return {'route':'general','fragments':[]}
  explicit=bool(re.search(r'\b(vault|indexados|indexaste|indexado|indexacion|documento|documentos|archivos|archivo|analisis|clinicos|clinico|laboratorio|contrato|factura|glucosa|colesterol|hemoglobina|creatinina|hba1c|clinica|historia clinica|grupo sanguineo|sangre|cliente|clientes)\b',q))
  # A new independent question never inherits a previous document/group.
  followup=bool(last_fragments and re.match(r'^(?:y\s+(?:es[eoas]|cu[aá]l|cu[aá]nto)|es[eoas]\b|el anterior|la anterior|compar[aá]|seg[uú]n es)',raw))
  fragments=self.index.search((last_question+' '+question) if followup else question,limit=6)
  terms=set(vk.tokens(question))-vk.STOP-set(vk.tokens('hablar saber explica explicar modificaciones hicieron estuvieron puede podemos tenes entiendes gracias hola'))
  anchor_question=(last_question+' '+question) if followup else question
  project=re.search(r'\bproyecto\s+([\w-]+)',mk.fold(anchor_question))
  anchor=project[1] if project and project[1] not in {'de','del','el','la','actual','anterior','nuevo','que','se','esta','es'} else ''
  if anchor:
   fragments=[f for f in fragments if set(vk.tokens(anchor)) <= set(vk.tokens(f['title']+' '+f['path']+' '+f['text']))]
  relevant=[]
  for item in fragments:
   title=set(vk.tokens(item['title']+' '+item['path']));body=set(vk.tokens(item['text']))
   if len(terms&title)>=1 or len(terms&body)>=2:relevant.append(item)
  if followup and not relevant and not anchor:return {'route':'messages' if (last_fragments[0].get('channel')) else 'vault','fragments':last_fragments,'followup':True}
  personal=bool(re.search(r'\b(mi|mis|mio|mia|personal|personales)\b',raw) and fragments)
  if explicit or anchor or relevant or personal:return {'route':'vault','fragments':relevant or fragments,'followup':followup,'reference_question':last_question if followup else ''}
  return {'route':'general','fragments':[]}
