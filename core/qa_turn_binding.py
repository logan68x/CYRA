"""In-memory question/turn links. Never infer links from persisted history."""
import threading

class QuestionLinks:
    def __init__(self):
        self._lock=threading.RLock();self._pending={};self._active=None
    def register(self,ticket_id,question_id):
        if not ticket_id or not question_id:return
        with self._lock:
            self._pending[ticket_id]=question_id
            while len(self._pending)>100:self._pending.pop(next(iter(self._pending)))
    def sent(self,ticket_id=None):
        with self._lock:self._active=self._pending.pop(ticket_id,None) if ticket_id else None
    def complete(self,voice_question_id=None):
        with self._lock:
            identity=voice_question_id or self._active;self._active=None;return identity
    def clear_active(self):
        with self._lock:self._active=None
