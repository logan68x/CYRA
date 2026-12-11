"""Local wake-word matching for CYRA's offline sleep mode."""

from __future__ import annotations

import re
import unicodedata


_WAKE_ALIASES = frozenset({"cyra", "sira", "cira", "syra", "zira"})


def is_cyra_wake_phrase(text: str) -> bool:
    """Return True when a Vosk transcript contains CYRA's spoken name."""

    normalized = unicodedata.normalize("NFKD", str(text).casefold())
    normalized = "".join(ch for ch in normalized if not unicodedata.combining(ch))
    words = set(re.findall(r"[a-z]+", normalized))
    return bool(words & _WAKE_ALIASES)
