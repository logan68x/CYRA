"""memory_manager.py — Long-term memory manager."""
import sys
import json
import re
import threading
from pathlib import Path

def get_base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent.parent

BASE_DIR = get_base_dir()
MEMORY_PATH = BASE_DIR / "memory" / "long_term.json"
PRIVATE_MEMORY_PATH = BASE_DIR / "memory" / "long_term_private.local.json"

MAX_VALUE_LENGTH = 1200
MEMORY_MAX_CHARS = 12000
_lock = threading.RLock()

_SENSITIVE_KEY_TOKENS = (
    "medical", "medico", "médico", "diagnost", "estudio_", "ecograf", "dni", "cuit",
    "cuil", "passport", "pasaporte", "birth_year", "dob", "fecha_nacimiento",
    "crime_event", "gossip_fragment", "attack_strategy", "assumed_name",
)
_SENSITIVE_VALUE_RE = re.compile(
    r"(?:\bDNI\b\s*[:#]?\s*\d{7,8}\b|\b\d{2}-\d{7,8}-\d\b|informe_ECO|ecograf[ií]a)",
    re.IGNORECASE,
)


_CATEGORY_ALIASES = {
    "identidad": "identity",
    "proyectos": "projects",
    "preferencias": "preferences",
    "preference": "preferences",
    "habit": "habits",
    "relations": "relationships",
    "long-term-memory": "notes",
}


def _canonical_category(category: str) -> str:
    raw = str(category or "").strip()
    return _CATEGORY_ALIASES.get(raw.lower(), raw)


def _is_sensitive_entry(category: str, key: str, value: str) -> bool:
    """Detecta PII o datos médicos sensibles que no deben enviarse a prompts cloud."""
    cat_l = str(category or "").lower()
    key_l = str(key or "").lower()
    val_s = str(value or "")
    if any(tok in key_l or tok in cat_l for tok in _SENSITIVE_KEY_TOKENS):
        return True
    if _SENSITIVE_VALUE_RE.search(val_s):
        return True
    return False


def open_operational_memory(path: str | Path | None = None):
    """Separate operational namespace; no trimming or automatic cloud/Vault sync.

    Task checkpoints must not enter long-term prompt memory, nor be evicted by
    its character limit. Existing conversation and Firebase APIs are unchanged.
    """
    from memory.operational_memory import OperationalMemory
    return OperationalMemory(path or (BASE_DIR / "memory" / "operational.sqlite3"))

def _empty_memory() -> dict:
    return {
        "notes": {},
        "habits": {},
        "preferences": {},
        "context": {}
    }

def load_memory() -> dict:
    """Load long term memory file safely."""
    with _lock:
        if not MEMORY_PATH.exists():
            return _empty_memory()
        try:
            return json.loads(MEMORY_PATH.read_text(encoding="utf-8"))
        except Exception:
            return _empty_memory()

def save_memory(memory: dict) -> None:
    """Save the memory state to disk and sync with Obsidian Vault if available."""
    with _lock:
        try:
            MEMORY_PATH.parent.mkdir(parents=True, exist_ok=True)
            MEMORY_PATH.write_text(json.dumps(memory, indent=2), encoding="utf-8")
        except Exception as e:
            print(f"[Memory] Error saving: {e}")

    # Sincronizar automáticamente con Obsidian en un hilo de fondo
    try:
        from actions.obsidian_brain import sync_memory_to_obsidian
        import threading
        threading.Thread(target=sync_memory_to_obsidian, daemon=True).start()
    except Exception:
        pass

def _recursive_update(d: dict, u: dict) -> dict:
    for k, v in u.items():
        if isinstance(v, dict) and k in d and isinstance(d[k], dict):
            _recursive_update(d[k], v)
        else:
            d[k] = v
    return d

def _truncate_value(val: str) -> str:
    if len(val) > MAX_VALUE_LENGTH:
        return val[:MAX_VALUE_LENGTH] + "... [truncated]"
    return val

def _all_entries(mem: dict) -> list[tuple[str, str, str]]:
    entries = []
    for cat, keys in mem.items():
        if not isinstance(keys, dict):
            continue
        for k, v in keys.items():
            if isinstance(v, dict) and "value" in v:
                entries.append((cat, k, str(v["value"])))
            else:
                entries.append((cat, k, str(v)))
    return entries

def _trim_to_limit(mem: dict) -> dict:
    # Estimate size
    entries = _all_entries(mem)
    total_len = sum(len(c) + len(k) + len(v) for c, k, v in entries)
    if total_len <= MEMORY_MAX_CHARS:
        return mem
    
    # Simple FIFO trimming
    while total_len > MEMORY_MAX_CHARS and entries:
        cat, k, _ = entries.pop(0)
        if cat in mem and k in mem[cat]:
            del mem[cat][k]
        entries = _all_entries(mem)
        total_len = sum(len(c) + len(k) + len(v) for c, k, v in entries)
    return mem

def update_memory(updates: dict) -> None:
    """Recursively update the memory with updates, truncating and trimming size limits."""
    with _lock:
        mem = load_memory()
        truncated_updates = {}
        for raw_cat, items in updates.items():
            cat = _canonical_category(raw_cat)
            bucket = truncated_updates.setdefault(cat, {})
            if isinstance(items, dict):
                for k, val_info in items.items():
                    if isinstance(val_info, dict) and "value" in val_info:
                        val_str = _truncate_value(str(val_info["value"]))
                        bucket[k] = {"value": val_str}
                    else:
                        bucket[k] = _truncate_value(str(val_info))
            else:
                truncated_updates[cat] = items

        mem = _recursive_update(mem, truncated_updates)
        mem = _trim_to_limit(mem)
        save_memory(mem)

        # Sincronizar con DeepMemory (Mem0 + Graphiti) en almacenamiento canónico
        if MEMORY_PATH == BASE_DIR / "memory" / "long_term.json":
            try:
                from memory.deep_memory import get_deep_memory
                dm = get_deep_memory()
                for cat, items in truncated_updates.items():
                    if isinstance(items, dict):
                        for k, v in items.items():
                            val = v.get("value") if isinstance(v, dict) and "value" in v else v
                            dm.add_or_reconcile_fact(cat, k, str(val), source="update_memory")
            except Exception:
                pass


def consolidate_memory_categories() -> int:
    """Consolida alias duplicados ES/EN de categorías en memory/long_term.json sin perder entradas."""
    with _lock:
        mem = load_memory()
        if not isinstance(mem, dict) or not mem:
            return 0
        merged_count = 0
        for raw_cat in list(mem.keys()):
            canon = _canonical_category(raw_cat)
            if canon == raw_cat or not isinstance(mem.get(raw_cat), dict):
                continue
            target_bucket = mem.setdefault(canon, {})
            if not isinstance(target_bucket, dict):
                continue
            for k, v in mem[raw_cat].items():
                if k not in target_bucket:
                    target_bucket[k] = v
                merged_count += 1
            del mem[raw_cat]
        if merged_count:
            save_memory(mem)
        return merged_count

def remember(category: str, key: str, value: str) -> None:
    """Store a single memory value."""
    update_memory({category: {key: {"value": value}}})

def forget(category: str, key: str) -> None:
    """Remove a single memory value."""
    with _lock:
        mem = load_memory()
        if category in mem and key in mem[category]:
            del mem[category][key]
            save_memory(mem)

def forget_memory() -> None:
    """Clear all memory."""
    save_memory(_empty_memory())


def quarantine_sensitive_memory() -> int:
    """Mueve datos médicos/PII desde long_term.json hacia almacenamiento local privado."""
    with _lock:
        mem = load_memory()
        if not isinstance(mem, dict) or not mem:
            return 0
        private_data: dict = {}
        if PRIVATE_MEMORY_PATH.exists():
            try:
                loaded_priv = json.loads(PRIVATE_MEMORY_PATH.read_text(encoding="utf-8"))
                if isinstance(loaded_priv, dict):
                    private_data = loaded_priv
            except Exception:
                private_data = {}

        moved = 0
        for cat in list(mem.keys()):
            items = mem.get(cat)
            if not isinstance(items, dict):
                continue
            for key in list(items.keys()):
                raw_entry = items[key]
                val_str = str(raw_entry.get("value") if isinstance(raw_entry, dict) else raw_entry)
                if _is_sensitive_entry(cat, key, val_str):
                    private_data.setdefault(cat, {})[key] = raw_entry
                    del items[key]
                    moved += 1
        if moved:
            PRIVATE_MEMORY_PATH.parent.mkdir(parents=True, exist_ok=True)
            PRIVATE_MEMORY_PATH.write_text(
                json.dumps(private_data, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
            save_memory(mem)
        return moved


def format_memory_for_prompt(memory: dict, include_sensitive: bool = False) -> str:
    """Format memory dict into a system prompt segment (filtering PII/medical by default)."""
    entries = _all_entries(memory)
    if not include_sensitive:
        entries = [(cat, k, v) for cat, k, v in entries if not _is_sensitive_entry(cat, k, v)]
    if not entries:
        return ""
    
    lines = [
        "[LONG-TERM MEMORY & USER CONTEXT]",
        "(Datos estables del usuario. Son contexto de FONDO: no cambies de tema ni "
        "repitas estos datos por iniciativa propia. La petición más reciente del "
        "usuario tiene prioridad absoluta.)",
    ]
    current_cat = None
    for cat, k, v in sorted(entries, key=lambda x: x[0]):
        if cat != current_cat:
            lines.append(f"\n* {cat.upper()}:")
            current_cat = cat
        lines.append(f"  - {k}: {v}")
    return "\n".join(lines) + "\n"


def format_enriched_memory_for_prompt(
    memory: dict,
    *,
    query: str = "",
    user_id: str = "default",
    include_sensitive: bool = False,
) -> str:
    """Combina memoria tradicional filtrada con bloques/grafo de DeepMemory."""
    base_txt = format_memory_for_prompt(memory, include_sensitive=include_sensitive)
    deep_txt = ""
    try:
        from memory.deep_memory import get_deep_memory
        deep_txt = get_deep_memory().format_for_prompt(
            query=query,
            user_id=user_id,
            include_sensitive=include_sensitive,
        )
    except Exception:
        deep_txt = ""
    if base_txt and deep_txt:
        return f"{base_txt}\n{deep_txt}"
    return base_txt or deep_txt
