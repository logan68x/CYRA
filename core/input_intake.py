"""Local provenance receipts; UI events are diagnostic evidence, not identity proof."""
import contextvars,hashlib,json,threading,uuid
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

_current=contextvars.ContextVar('cyra_input_receipt',default=None)
_lock=threading.Lock()

def current_receipt():return dict(_current.get() or {})

@contextmanager
def receipt_context(receipt):
    token=_current.set(dict(receipt))
    try:yield
    finally:_current.reset(token)

def record(text,metadata=None,root=None):
    metadata=metadata if isinstance(metadata,dict) else {}
    trigger=metadata.get('trigger','unidentified')
    trusted=metadata.get('trusted') is True
    accepted=trusted and trigger in {'chat_button','chat_enter','tool_shortcut'}
    result={'id':uuid.uuid4().hex,'timestamp':datetime.now().isoformat(timespec='milliseconds'),'origin':'desktop_chat_api','trigger':str(trigger)[:40],'trusted_event':trusted,'accepted':accepted,'input_type':str(metadata.get('inputType','not_recorded'))[:60],'sha256':hashlib.sha256(str(text).encode()).hexdigest(),'length':len(str(text))}
    if not accepted:result['caller_stack']=str(metadata.get('callerStack',''))[:1200]
    base=Path(root) if root else Path(__file__).resolve().parents[1]
    path=base/'logs/input_provenance.jsonl';path.parent.mkdir(parents=True,exist_ok=True)
    with _lock,path.open('a',encoding='utf8') as f:f.write(json.dumps(result,ensure_ascii=False)+'\n')
    return result
