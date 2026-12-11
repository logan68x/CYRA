"""Ground Telegram's private PC queries before any cloud conversation model."""
from __future__ import annotations
import re
import threading
import time
from collections import OrderedDict
from core import vault_knowledge as vk, messaging_knowledge as mk


class GroundedReply(str):
    """Already answered locally; never delegate this request/history to cloud help."""


_states = OrderedDict()
_lock = threading.RLock()


def public_platform_question(text):
    return bool(re.fullmatch(r'(?:que es|como funciona|para que sirve)(?: el| la| un| una)? (?:whatsapp|telegram)(?: en general)?', mk.fold(text)))


def obvious_private(text):
    if public_platform_question(text):
        return False
    q = mk.fold(text)
    return bool(re.search(r'\b(vault|whatsapp|guasap|wasap|grupos?|chats?|documentos?|archivos?|indexad\w*|analisis clinicos|mi memoria|base de conocimientos)\b', q))


def cloud_history(messages):
    """Also exclude legacy private turns which predate the local_only marker."""
    result, private_turn = [], False
    for message in messages:
        if message.get('role') == 'user':
            private_turn = bool(message.get('local_only') or obvious_private(message.get('content', '')))
        if not private_turn and not message.get('local_only'):
            result.append(message)
    return result


def inventory_question(text):
    q = mk.fold(text)
    return bool(re.fullmatch(r'(?:mis |los |tus )?(?:grupos|chats|contactos)(?: de (?:whatsapp|telegram))?', q)
                or re.search(r'\b(?:que|cuales)(?: son)?(?: los| mis| tus)? (?:grupos|chats|contactos)\b', q)
                or (re.search(r'\b(grupos|chats|contactos)\b', q)
                    and re.search(r'\b(lista|listame|enumera|mostrame|muestrame|disponibles|autorizados)\b', q)
                    and not re.search(r'\b(hablaron|dijeron|resumen|mensajes|conversacion)\b', q)))


def _whatsapp_call(endpoint, target=None):
    import requests
    from actions import whatsapp_secretary as wa
    with requests.Session() as session:
        session.trust_env = False
        url = vk.local_url(wa.SERVICE_URL) + endpoint
        if target is None:
            response = session.get(url, headers=wa._get_headers(), timeout=8, allow_redirects=False)
        else:
            response = session.post(url, json={'target': target}, headers=wa._get_headers(), timeout=8, allow_redirects=False)
    if response.status_code != 200:
        raise RuntimeError('WhatsApp no permitió comprobar la información (HTTP ' + str(response.status_code) + ').')
    data = response.json()
    if not isinstance(data, dict):
        raise RuntimeError('WhatsApp devolvió una respuesta inválida.')
    return data


def _targets(question, chats):
    q = ' ' + mk.fold(question) + ' '
    exact = [c for c in chats if c.get('name') and ' ' + mk.fold(c['name']) + ' ' in q]
    if exact:
        return exact
    # Short names are accepted only when they identify one actual catalog entry.
    generic = set('grupo grupos chat chats whatsapp telegram centro de del la el los las para con mensajes ultimos recientes que cuales son tengo tenes tienes autorizados'.split())
    terms = set(q.split()) - generic - vk.STOP
    return [c for c in chats if terms & {t for t in mk.fold(c.get('name', '')).split() if len(t) >= 4 and t not in generic}]


def whatsapp_sources(question, previous=None, followup=False):
    from actions import whatsapp_secretary as wa
    data = _whatsapp_call('/chats')
    if not isinstance(data.get('chats'), list):
        raise RuntimeError('WhatsApp no devolvió su catálogo de chats.')
    all_chats = [c for c in data['chats'] if isinstance(c, dict) and c.get('id')]
    chats = [c for c in all_chats if isinstance(c.get('name'), str) and c['name'].strip()]
    q = mk.fold(question)
    if inventory_question(question):
        kind = 'grupos' if 'grupos' in q else ('contactos' if 'contactos' in q else 'chats')
        chosen = [c for c in chats if kind == 'chats' or bool(c.get('isGroup')) == (kind == 'grupos')]
        authorized = 'autorizad' in q
        if authorized:
            cfg = wa.load_config()
            chosen = [c for c in chosen if wa._chat_is_authorized(c, cfg)]
        # Preserve distinct IDs, even when two groups have the same name.
        chosen = list({str(c['id']): c for c in chosen}.values())
        chosen.sort(key=lambda c: mk.fold(c['name']))
        label = kind.title() + (' autorizados' if authorized else '') + ' de WhatsApp verificados en la sesión vinculada'
        if not chosen:
            return label + ': no encontré ninguno en el catálogo actual.'
        result = label + ' (' + str(len(chosen)) + '):\n' + '\n'.join('- ' + c['name'] for c in chosen) + '\nFuente: catálogo de WhatsApp consultado ahora. No es una lista generada por el modelo.'
        unnamed = [c for c in all_chats if not c.get('name') and (kind == 'chats' or bool(c.get('isGroup')) == (kind == 'grupos'))]
        if unnamed and not authorized:
            result += '\nAdemás hay ' + str(len(unnamed)) + ' entrada(s) cuyo nombre no pude verificar; no les asigné nombres.'
        return result
    targets = _targets(question, chats)
    explicit_new_target = bool(re.search(r'\b(?:grupo|chat|contacto)\s+(?!anterior\b|mismo\b|actual\b|de whatsapp\b)\w+', q))
    if not targets and followup and previous and not explicit_new_target:
        ids = {f.get('conversation_id') for f in previous if f.get('channel') == 'whatsapp'}
        targets = [c for c in chats if c['id'] in ids]
    if len(targets) != 1:
        if targets:
            return 'Hay más de un chat que coincide. Indicá el nombre exacto: ' + ', '.join(c['name'] for c in targets)
        return 'No pude identificar ese chat o grupo en el catálogo actual de WhatsApp. Indicá su nombre exacto; no voy a responder usando otro.'
    target = targets[0]
    data = _whatsapp_call('/read-chat', target['id'])
    chat = data.get('chat') or {}
    if str(chat.get('id')) != str(target['id']):
        raise RuntimeError('La lectura no corresponde al chat solicitado; no se usó su contenido.')
    row = {'channel': 'whatsapp', 'id': chat['id'], 'name': chat.get('name') or target['name'],
           'updated': '', 'messages': data.get('messages') or [], 'fresh': True}
    fragments, notice = mk.retrieve(question + ' ' + row['name'], [row], refresh=False)
    for fragment in fragments:
        fragment['location'] = 'mensajes leídos ahora; cobertura limitada a lo disponible en WhatsApp Web'
    return notice or fragments


def _config():
    settings = vk.settings()
    if not settings.get('model'):
        raise RuntimeError('No hay un modelo local configurado para consultar las fuentes.')
    return settings


def answer(question, conversation, owner, incoming_id='', index=None):
    """None means a public/general query; any returned string is a closed local route."""
    question = re.sub(r'\bwhats\s+app\b', 'WhatsApp', question, flags=re.I)
    if public_platform_question(question):
        return None
    if not owner or conversation.scope.get('is_group'):
        if obvious_private(question):
            return GroundedReply('No puedo consultar archivos del equipo ni otros chats desde esta conversación. Esas consultas requieren el chat privado del propietario autorizado.')
        return None
    mark = getattr(conversation, 'mark_local_only', None)
    if mark and incoming_id and obvious_private(question):
        mark([incoming_id])
    generation = conversation.context(0)['generation']
    key = (conversation.id, generation)
    with _lock:
        old = _states.get(key)
        if old and time.monotonic() - old['at'] > 600:
            old = None
    try:
        from core.knowledge_router import KnowledgeRouter, general_tool_request
        from core.speech_address import contact_check
        if contact_check(question) or general_tool_request(question):
            with _lock:
                _states.pop(key, None)
            return None
        explicit_messages = mk.is_message_question(question, []) or inventory_question(question)
        plain = mk.fold(question)
        group_followup = bool(old and old['route'] == 'messages' and old['fragments'] and re.search(r'\b(ese grupo|ese chat|mismo grupo|mismo chat|dijo|respondio|acordaron|propuso)\b', plain))
        inventory_followup = bool(old and old.get('inventory') and re.search(r'\b(de ellos|de esos|de esos grupos|cuales estan autorizados|cuales de|y cuales)\b', plain))
        followup = group_followup or inventory_followup
        if explicit_messages or (followup and old['route'] == 'messages'):
            route, decision = 'messages', {}
        else:
            index = index or vk.VaultIndex()
            decision = KnowledgeRouter(index).choose(question, old['question'] if old else '', old['fragments'] if old else [])
            route = decision['route']
            if route == 'vault':
                followup = bool(decision.get('followup'))
        if route not in {'vault', 'messages'}:
            with _lock:
                _states.pop(key, None)
            return None
        # Persist the privacy flag before doing any potentially slow source read.
        mark = getattr(conversation, 'mark_local_only', None)
        if mark and incoming_id:
            mark([incoming_id])
        fragments = []
        channel = ''
        if route == 'messages':
            q = mk.fold(question)
            if any(word in q.split() for word in ('whatsapp', 'guasap', 'wasap')) or (followup and old.get('channel') == 'whatsapp') or (inventory_question(question) and 'telegram' not in q.split()):
                channel = 'whatsapp'
                source_question = question + (' grupos de WhatsApp' if inventory_followup else '')
                source = whatsapp_sources(source_question, old['fragments'] if old else [], followup)
            else:
                rows = mk.records()
                named, _ = mk.candidates(question, rows)
                if named and all(row['channel'] == 'whatsapp' for row in named):
                    channel = 'whatsapp'
                    source = whatsapp_sources(question)
                else:
                    fragments, notice = mk.retrieve(question, rows)
                    source = notice or fragments
                    if inventory_question(question) and fragments:
                        source = 'Grupos registrados en los historiales locales (vigencia no comprobada en todas las integraciones):\n' + fragments[0]['text']
            if isinstance(source, str):
                reply = source
            else:
                fragments = source
                reply = ''
        else:
            from core.response_grounding import asks_recent_indexed
            index = index or vk.VaultIndex()
            if asks_recent_indexed(question):
                rows = index.recent()
                reply = 'Últimos archivos registrados en el índice local:\n' + '\n'.join('- ' + row['path'] for row in rows) if rows else 'El índice local no tiene archivos registrados todavía.'
            else:
                fragments = decision.get('fragments') or []
                reply = '' if fragments else 'No encontré fuentes locales relevantes para esa consulta. No voy a inventar el contenido del Vault.'
        if not reply:
            if not fragments:
                reply = 'No encontré contenido legible para responder esa consulta con fuentes.'
            else:
                query = question
                if followup:
                    query += '\nReferencia de la consulta anterior, de esta misma conversación: ' + old['question']
                reply = vk.local_answer(query, fragments, _config())
                if not reply:
                    reply = 'El modelo local no devolvió una respuesta. No voy a completarla con suposiciones.'
                else:
                    reply += '\n\nFuentes consultadas:\n' + '\n'.join('[' + str(f['id']) + '] ' + f['path'] + ' — ' + f['location'] for f in fragments)
        with _lock:
            _states[key] = {'question': question, 'fragments': fragments, 'route': route, 'channel': channel, 'inventory': route == 'messages' and inventory_question(question), 'at': time.monotonic()}
            _states.move_to_end(key)
            while len(_states) > 200:
                _states.popitem(last=False)
        return GroundedReply(reply)
    except Exception as error:
        import logging
        logging.getLogger(__name__).warning('Local Telegram knowledge failed (%s); no cloud fallback', type(error).__name__)
        # Never pass a failed PC-source request to Gemini/OpenRouter or agents.
        return GroundedReply('No pude verificar la información en las fuentes locales o en la integración vinculada. No voy a inventar una respuesta ni consultar otro modelo con tus documentos. Revisá la conexión de la integración y el modelo local.')
