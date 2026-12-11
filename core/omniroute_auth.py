"""Retrieve CYRA's scoped OmniRoute client token without exposing it."""
from __future__ import annotations

TARGET = "CYRA/omniroute/client"


def get_omniroute_token() -> str:
    try:
        from core.windows_credentials import read_credential
        return read_credential(TARGET)[1]
    except Exception:
        return ""
