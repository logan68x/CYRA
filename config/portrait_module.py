"""Independent signed entitlement for the purchasable CYRA live portrait."""
from __future__ import annotations
import base64, json, os, sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse
from config.license_manager import BASE_DIR, _public_key_bytes, installed_plan

MODULE_ID='cyra-retrato-vivo'
MODULE_DIR=BASE_DIR/'modules'/MODULE_ID
LICENSE_PATH=((Path(os.environ.get('LOCALAPPDATA') or Path.home())/'CYRA') if getattr(sys,'frozen',False) else BASE_DIR/'config')/'module_licenses'/f'{MODULE_ID}.json'
def _decode(value):return base64.urlsafe_b64decode(value+'='*(-len(value)%4))

def verify(token,session,expected_module=MODULE_ID):
    parts=str(token or '').strip().split('.')
    if len(parts)!=3 or parts[0]!='CYRAM1':raise ValueError('Formato de clave de módulo no válido.')
    from cryptography.hazmat.primitives import serialization
    try:
        raw=_decode(parts[1]);signature=_decode(parts[2])
        serialization.load_pem_public_key(_public_key_bytes()).verify(signature,raw)
        data=json.loads(raw)
    except Exception as exc:raise ValueError('No se pudo verificar la firma de la clave.') from exc
    if expected_module not in ('cyra-retrato-vivo','cyra-realista') or data.get('module_id')!=expected_module:raise ValueError('La clave corresponde a otro módulo.')
    identity=str(data.get('identity') or '').strip().lower()
    accounts={str(session.get(k) or '').strip().lower() for k in ('uid','email')}-{''}
    if not identity or identity not in accounts:raise ValueError('La clave no corresponde a la cuenta iniciada.')
    expires=data.get('expires_at')
    if expires:
        expiry=datetime.fromisoformat(str(expires).replace('Z','+00:00'))
        if expiry.tzinfo is None:expiry=expiry.replace(tzinfo=timezone.utc)
        if expiry<=datetime.now(timezone.utc):raise ValueError('La licencia del módulo venció.')
    return data

def status(session=None):
    if session is None:
        from config.session import load_session
        session=load_session() or {}
    preview=not getattr(sys,'frozen',False) and installed_plan()=='Enterprise'
    installed=(MODULE_DIR/'module.yaml').is_file() and (BASE_DIR/'assets/avatar-portrait/poses.json').is_file()
    licensed=False;error=''
    if LICENSE_PATH.is_file():
        try:verify(json.loads(LICENSE_PATH.read_text(encoding='utf-8')).get('token'),session);licensed=True
        except Exception as exc:error=str(exc)
    commercial={}
    try:commercial=json.loads((MODULE_DIR/'commercial.json').read_text(encoding='utf-8'))
    except (OSError,ValueError):pass
    links={}
    for region,url in commercial.get('checkout_urls',{}).items():
        parsed=urlparse(str(url));host=(parsed.hostname or '').lower()
        domains=('mercadopago.com.ar','mercadopago.com','mpago.la') if region=='AR' else ('paypal.com','paypal.me')
        if region in ('AR','INTL') and commercial.get('published') and parsed.scheme=='https' and not parsed.username and not parsed.password and any(host==d or host.endswith('.'+d) for d in domains):links[region]=str(url)
    return {'ok':True,'module_id':MODULE_ID,'name':'CYRA Retrato Vivo','installed':installed,
        'enabled':installed and (preview or licensed),'licensed':licensed,'development_preview':preview,
        'price':commercial.get('price'),'currency':commercial.get('currency','ARS'),
        'billing':commercial.get('billing'),'purchase_available':bool(links),'checkout_urls':links,
        'error':error}

def activate(token):
    from config.session import load_session
    session=load_session() or {}
    verify(token,session)
    LICENSE_PATH.parent.mkdir(parents=True,exist_ok=True)
    temp=LICENSE_PATH.with_suffix('.tmp')
    temp.write_text(json.dumps({'token':str(token).strip()}),encoding='utf-8')
    temp.replace(LICENSE_PATH)
    return status(session)

def authorize_appearance(theme,animation):
    if 'cyra-relief-preview' in (str(theme).strip(),str(animation).strip()):
        from config.realistic_module import status as realistic_status
        if not realistic_status()['preview_available']:
            return {'ok':False,'error':'El estudio de relieve sólo está disponible en el entorno de desarrollo.'}
    if 'cyra-realista' in (str(theme).strip(),str(animation).strip()):
        return {'ok':False,'module_id':'cyra-realista','error':'CYRA Realista está en desarrollo; el modelo y su visor aún no están disponibles.'}
    if (str(theme).strip()=='cyra-portrait' or str(animation).strip()=='cyra-portrait') and not status()['enabled']:
        return {'ok':False,'license_required':True,'module_id':MODULE_ID,'error':'Activá el módulo CYRA Retrato Vivo para usar esta animación.'}
    return {'ok':True}
