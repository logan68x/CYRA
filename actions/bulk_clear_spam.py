def bulk_clear_spam(parameters: dict, player=None) -> str:
    import threading
    from googleapiclient.discovery import build
    from google.oauth2.credentials import Credentials
    from google.auth.transport.requests import Request
    from pathlib import Path
    import json
    import os

    BASE_DIR = Path(__file__).resolve().parent.parent
    TOKEN_FILE = BASE_DIR / "config" / "google_token.json"
    SCOPES = ["https://www.googleapis.com/auth/gmail.modify", "https://www.googleapis.com/auth/gmail.settings"]
    _lock = threading.Lock()

    with _lock:
        creds = None
        if TOKEN_FILE.exists():
            try:
                token_data = json.loads(TOKEN_FILE.read_text(encoding="utf-8"))
                if token_data.get("refresh_token"):
                    creds = Credentials.from_authorized_user_file(str(TOKEN_FILE), SCOPES)
            except Exception:
                creds = None

        if not creds or not creds.valid:
            return "Error de autenticación: Vuelva a autorizar Gmail."
        
        try:
            service = build("gmail", "v1", credentials=creds)
            
            # 1. Listar mensajes en SPAM
            results = service.users().messages().list(userId="me", labelIds=["SPAM"]).execute()
            messages = results.get("messages", [])
            
            if not messages:
                return "La carpeta de spam ya está vacía, jefe."

            # 2. Eliminar mensajes masivamente usando batchModify para mover a la papelera y luego eliminar permanentemente si es posible o solo mover a papelera que es la eliminación por defecto.
            
            message_ids = [m['id'] for m in messages]
            body = {'ids': message_ids, 'addLabelIds': ['TRASH'], 'removeLabelIds': ['SPAM']}
            
            # Mover a la papelera (equivalente a eliminar para el usuario)
            service.users().messages().batchModify(userId='me', body=body).execute()

            deleted_count = len(message_ids)
            
            return f"Hecho. Eliminados {deleted_count} correos de la carpeta de spam."

        except Exception as e:
            return f"Error al intentar vaciar el spam de forma masiva: {e}"