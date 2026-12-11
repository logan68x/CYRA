"""Local WhatsApp service authentication; credentials are never logged."""
import json
import sys
from pathlib import Path
ROOT = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent.parent

def service_headers(base=None):
    headers = {"Content-Type": "application/json"}
    try:
        cfg = json.loads((Path(base) if base else ROOT).joinpath("config", "whatsapp_auth.json").read_text(encoding="utf-8"))
        token = cfg.get("bearer_token")
        if cfg.get("enabled", True) and isinstance(token, str) and token.strip():
            headers["Authorization"] = "Bearer " + token.strip()
    except (OSError, ValueError, AttributeError):
        pass
    return headers
