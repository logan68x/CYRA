"""Gemini function-call loop with actual CYRA tool results and no action replay."""
from __future__ import annotations
import copy
import json
import ssl
import urllib.error
import urllib.request


class AfterToolError(RuntimeError):
    """The action may have happened; another model must not replay the request."""


def _request(model, payload, key):
    request = urllib.request.Request(
        'https://generativelanguage.googleapis.com/v1beta/models/' + model + ':generateContent',
        data=json.dumps(payload).encode('utf-8'),
        headers={'Content-Type': 'application/json', 'x-goog-api-key': key}, method='POST')
    with urllib.request.urlopen(request, timeout=40, context=ssl.create_default_context()) as response:
        return json.loads(response.read().decode('utf-8'))


def generate(messages, system, key, models, declarations, execute, request=None, max_rounds=6):
    request = request or _request
    contents = []
    for message in messages:
        if message.get('role') == 'system':
            continue
        text = message.get('content') or ''
        if not isinstance(text, str) or not text.strip():
            continue
        role = 'user' if message.get('role') == 'user' else 'model'
        if contents and contents[-1]['role'] == role:
            contents[-1]['parts'].append({'text': text})
        else:
            contents.append({'role': role, 'parts': [{'text': text}]})
    if not contents or contents[-1]['role'] != 'user':
        return ''
    known = {d['name'] for d in declarations}
    base = {'systemInstruction': {'parts': [{'text': system}]},
            'generationConfig': {'maxOutputTokens': 1200, 'temperature': 0.3}}
    if declarations:
        base['tools'] = [{'functionDeclarations': declarations}]
    last_error = None
    for model in models:
        payload = {**base, 'contents': copy.deepcopy(contents)}
        results = {}
        attempted = False
        try:
            for _ in range(max_rounds):
                data = request(model, payload, key)
                candidates = data.get('candidates') or []
                if not candidates:
                    if attempted:
                        raise AfterToolError('La herramienta se procesó, pero el modelo no devolvió una respuesta final. No repetí la orden.')
                    return ''
                content = candidates[0].get('content') or {}
                parts = content.get('parts') or []
                calls = [p['functionCall'] for p in parts if isinstance(p.get('functionCall'), dict)]
                if not calls:
                    answer = ''.join(p.get('text', '') for p in parts if not p.get('thought')).strip()
                    if not answer and attempted:
                        raise AfterToolError('La herramienta se procesó sin respuesta final del modelo. No repetí la orden.')
                    return answer
                # Preserve the complete model content, including thoughtSignature.
                payload['contents'].append(content)
                responses = []
                for call in calls:
                    name, args = call.get('name', ''), call.get('args', {})
                    fingerprint = name + ':' + json.dumps(args, sort_keys=True, ensure_ascii=False)
                    if fingerprint not in results:
                        attempted = True
                        if name not in known or not isinstance(args, dict):
                            results[fingerprint] = {'error': 'Herramienta no declarada o parámetros inválidos; no se ejecutó.'}
                        else:
                            results[fingerprint] = execute(name, args, call.get('id', ''))
                    result = results[fingerprint]
                    response = {'name': name, 'response': result if isinstance(result, dict) else {'result': str(result)}}
                    if call.get('id'):
                        response['id'] = call['id']
                    responses.append({'functionResponse': response})
                payload['contents'].append({'role': 'user', 'parts': responses})
            raise AfterToolError('Se alcanzó el límite de pasos. No repetí ninguna herramienta ya ejecutada.')
        except AfterToolError:
            raise
        except Exception as error:
            if attempted:
                raise AfterToolError('La orden llegó al ejecutor, pero falló la continuación del modelo. No puedo confirmar el resultado final y no repetí la acción.') from error
            last_error = error
            if isinstance(error, urllib.error.HTTPError) and error.code not in {429, 500, 503, 404}:
                raise
    raise last_error or RuntimeError('No hay un modelo de conversación disponible.')
