def bulk_clear_promotions(parameters: dict, player=None) -> str:
    import json
    import base64
    import threading
    from pathlib import Path
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow
    from google.auth.transport.requests import Request
    from googleapiclient.discovery import build

    BASE_DIR = Path(__file__).resolve().parent.parent
    CREDENTIALS_FILE = BASE_DIR / "config" / "google_credentials.json"
    TOKEN_FILE = BASE_DIR / "config" / "google_token.json"
    SCOPES = ["https://www.googleapis.com/auth/gmail.modify"]
    _lock = threading.Lock()

    def _get_service():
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
                if creds and creds.expired and creds.refresh_token:
                    try:
                        creds.refresh(Request())
                        TOKEN_FILE.write_text(creds.to_json(), encoding="utf-8")
                    except Exception:
                        creds = None
                if not creds:
                    flow = InstalledAppFlow.from_client_secrets_file(str(CREDENTIALS_FILE), SCOPES)
                    creds = flow.run_local_server(port=8090, prompt="consent")
                    TOKEN_FILE.write_text(creds.to_json(), encoding="utf-8")
            
            service = build("gmail", "v1", credentials=creds)
            return service

    try:
        service = _get_service()
        # Buscar mensajes en la categoría 'Promociones'
        results = service.users().messages().list(userId="me", q="category:promotions").execute()
        messages = results.get("messages", [])
        
        if not messages:
            return "No se encontraron correos en la categoría de promociones."

        # Eliminar mensajes masivamente (mover a la papelera)
        message_ids = [msg["id"] for msg in messages]
        body = {"ids": message_ids}
        
        service.users().messages().batchModify(
            userId="me", body={"ids": message_ids, "removeLabelIds": ["INBOX"], "addLabelIds": ["TRASH"]}
        ).execute()
        
        return f"Hecho. {len(messages)} correos de promociones movidos a la papelera, jefe."

    except Exception as e:
        return f"Error al eliminar promociones masivas: {e}"