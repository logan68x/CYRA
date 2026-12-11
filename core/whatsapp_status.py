"""Read-only WhatsApp status, separating service availability from readiness."""
import requests
from core.whatsapp_auth import service_headers


def whatsapp_status(config, base=None, http_get=None):
    session = requests.Session()
    session.trust_env = False
    get = http_get or session.get
    headers = service_headers(base)
    health, diagnostic = {}, {}
    running, status, error = False, None, None
    try:
        response = get('http://127.0.0.1:4000/health', headers=headers, timeout=4)
        health = response.json()
        if not isinstance(health, dict):
            health = {}
        running = response.status_code == 200 and isinstance(health.get('ready'), bool)
    except (requests.RequestException, ValueError, AttributeError):
        pass
    phase = health.get('phase') or ('ready' if health.get('ready') else 'starting')
    ready = bool(running and health.get('ready'))
    if ready:
        try:
            response = get('http://127.0.0.1:4000/diagnostics', headers=headers, timeout=12)
            status = response.status_code
            diagnostic = response.json()
            if not isinstance(diagnostic, dict):
                diagnostic = {}
            error = diagnostic.get('error') or diagnostic.get('message')
        except (requests.RequestException, ValueError, AttributeError):
            error = 'El diagnóstico no respondió correctamente.'
    checks = diagnostic.get('checks') or {}
    authenticated = bool(running and (ready or phase in {'synchronizing', 'ready'}))
    pending = bool(running and not ready and phase not in {'auth_failure', 'awaiting_qr'})
    if not running:
        detail = 'El servicio de WhatsApp no está corriendo. Usá el botón REINICIAR.'
    elif pending:
        detail = ('WhatsApp está vinculado y sincronizando. Esperá a que termine y volvé a comprobar.'
                  if authenticated else 'El servicio está iniciando o recuperando la conexión. Todavía no está listo para enviar.')
    elif phase == 'awaiting_qr':
        detail = 'El servicio está activo. Escaneá el QR para vincular WhatsApp.'
    elif phase == 'auth_failure':
        detail = 'El servicio está activo, pero no pudo restaurar la vinculación de WhatsApp.'
    elif status in {401, 403}:
        detail = 'El panel no pudo autenticarse con el servicio. Reiniciá la aplicación completa de CYRA para cargar la configuración actual.'
    elif status == 429:
        detail = 'El servicio está vinculado, pero recibió demasiadas consultas locales. Esperá un momento y volvé a comprobar.'
    elif all(checks.get(k) for k in ('read', 'sendPipeline', 'audioPipeline')):
        detail = 'Servicio vinculado. Lectura y canales de texto y audio disponibles. La generación de Kore depende además del proveedor de voz.'
    else:
        detail = 'Servicio vinculado; el diagnóstico no se completó.' + (' ' + str(error)[:240] if error else '')
    session.close()
    return {
        'ok': True, 'service_running': running, 'process_alive': running,
        'service_ready': ready, 'authenticated': authenticated, 'phase': phase,
        'pending': pending, 'qr_available': running and phase == 'awaiting_qr',
        'read_ready': bool(checks.get('read')), 'send_ready': bool(checks.get('sendPipeline')),
        'audio_ready': bool(checks.get('audioPipeline')), 'groups_detected': diagnostic.get('groups'),
        'groups_authorized': len(config.get('authorized_groups') or []),
        'contacts_authorized': len(config.get('authorized_contacts') or []),
        'auto_reply': bool(config.get('auto_reply_enabled')),
        'diagnostic_http_status': status, 'diagnostic_error': error,
        'diagnostic_latency_ms': diagnostic.get('latencyMs'), 'detail': detail,
    }
