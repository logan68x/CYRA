"""Independent Realista entitlement. Rendering is not yet implemented."""
import json
from config import portrait_module

MODULE_ID = 'cyra-realista'
LICENSE_PATH = portrait_module.LICENSE_PATH.with_name(MODULE_ID + '.json')

def status(session=None):
    if session is None:
        from config.session import load_session
        session = load_session() or {}
    licensed, error = False, ''
    if LICENSE_PATH.is_file():
        try:
            token = json.loads(LICENSE_PATH.read_text(encoding='utf-8')).get('token')
            portrait_module.verify(token, session, MODULE_ID)
            licensed = True
        except Exception as exc:
            error = str(exc)
    root = portrait_module.BASE_DIR
    preview_assets = all((root / file).is_file() for file in (
        'assets/avatar-realista/viewer.js', 'assets/avatar-realista/relief-geometry.json',
        'assets/avatar-portrait/poses.json'))
    preview_available = (preview_assets and not getattr(portrait_module.sys, 'frozen', False)
                         and portrait_module.installed_plan() == 'Enterprise')
    # The limited-angle study is not the commercial full-head product.
    return dict(ok=True, module_id=MODULE_ID, name='CYRA Realista',
                price=15, currency='USD', billing='one_time', licensed=licensed,
                installed=False, enabled=False, development_preview=False,
                preview_available=preview_available,
                availability='in_development', purchase_available=False,
                checkout_urls={}, error=error)

def activate(token):
    from config.session import load_session
    session = load_session() or {}
    portrait_module.verify(token, session, MODULE_ID)
    LICENSE_PATH.parent.mkdir(parents=True, exist_ok=True)
    temporary = LICENSE_PATH.with_suffix('.tmp')
    temporary.write_text(json.dumps({'token': str(token).strip()}), encoding='utf-8')
    temporary.replace(LICENSE_PATH)
    return status(session)
