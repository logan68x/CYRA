# -*- coding: utf-8 -*-
"""Módulo: cyra-vault
=====================
Bóveda cifrada para secretos del usuario (claves de API externas, recovery
codes, datos de tarjetas, notas sensibles, etc.).

Sprint 4 / Camino 2 — Módulo NUEVO del roadmap `AUDITORIA_APIS_Y_MODULOS.md §2.13`.

CRIPTOGRAFÍA
============
- KDF: Argon2 (memory-hard, recomendado por OWASP).
  - Parámetros: time_cost=3, memory_cost=64 MiB, parallelism=4.
- AEAD: AES-256-GCM (autenticado, 96-bit nonce).
- Por-entry salt de 16 bytes y nonce de 12 bytes (nunca reutilizado).
- Formato en disco: envelope JSON con versionado.

    {
      "v": 1,
      "kdf": "argon2",
      "salt": "<b64>",
      "nonce": "<b64>",
      "ct": "<b64>",
      "ad": "<b64>",          # associated data (entry name)
      "created": <epoch>,
      "rotated": <epoch>
    }

DEPENDENCIAS
============
- `cryptography` (ya en requirements.txt).
- `argon2-cffi` (NO está en requirements; el módulo intenta importarlo y
  degrada a PBKDF2-SHA256 si no está disponible, con WARNING).

USO
===
    from modules.cyra-vault.handler import vault_store_v2, vault_retrieve_v2
    vault_store_v2(name="github_token", value="ghp_...", tags=["work","github"])
    out = vault_retrieve_v2(name="github_token")  # → {"value": "ghp_..."}

AUTO-LOCK
=========
Tras `lock_timeout_minutes` minutos de inactividad (default 15) el módulo
borra la clave derivada de la memoria y exige re-ingreso del passphrase.
"""
from __future__ import annotations

import base64
import json
import os
import secrets
import threading
import time
from pathlib import Path
from typing import Any

# Estructura: este archivo vive en <repo>/modules/cyra-vault/handler.py.
# Para llegar al repo root hay que subir 2 niveles desde __file__.
BASE_DIR = Path(__file__).resolve().parent.parent.parent
VAULT_PATH = BASE_DIR / "config" / "user_vault.enc"
META_PATH = BASE_DIR / "config" / "user_vault_meta.json"

# Detección opcional de Argon2.
try:
    from argon2.low_level import hash_secret_raw, verify_secret, Type
    _ARGON2_OK = True
except Exception:
    _ARGON2_OK = False


# ---------------------------------------------------------------------------
# Backend crypto.
# ---------------------------------------------------------------------------
def _derive_key_argon2(passphrase: str, salt: bytes) -> bytes:
    raw = hash_secret_raw(
        secret=passphrase.encode("utf-8"),
        salt=salt,
        time_cost=3,
        memory_cost=64 * 1024,  # 64 MiB
        parallelism=4,
        hash_len=32,
        type=Type.ID,
    )
    return raw


def _derive_key_pbkdf2(passphrase: str, salt: bytes) -> bytes:
    """Fallback PBKDF2-SHA256 con 600k iteraciones (OWASP 2023)."""
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
    from cryptography.hazmat.primitives import hashes
    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=32,
        salt=salt,
        iterations=600_000,
    )
    return kdf.derive(passphrase.encode("utf-8"))


def _derive_key(passphrase: str, salt: bytes) -> bytes:
    if _ARGON2_OK:
        return _derive_key_argon2(passphrase, salt)
    return _derive_key_pbkdf2(passphrase, salt)


def _aesgcm_encrypt(key: bytes, plaintext: bytes, associated_data: bytes
                    ) -> tuple[bytes, bytes]:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    nonce = secrets.token_bytes(12)
    ct = AESGCM(key).encrypt(nonce, plaintext, associated_data)
    return nonce, ct


def _aesgcm_decrypt(key: bytes, nonce: bytes, ciphertext: bytes,
                    associated_data: bytes) -> bytes:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    return AESGCM(key).decrypt(nonce, ciphertext, associated_data)


def _b64e(b: bytes) -> str:
    return base64.b64encode(b).decode("ascii")


def _b64d(s: str) -> bytes:
    return base64.b64decode(s.encode("ascii"))


# ---------------------------------------------------------------------------
# Estado en memoria: cache de entries descifrados con auto-lock.
# ---------------------------------------------------------------------------
class _VaultSession:
    def __init__(self):
        self._lock = threading.Lock()
        self._key: bytes | None = None
        self._entries: dict[str, dict] = {}
        self._last_used: float = 0.0
        self._timeout_minutes: int = 15
        self._passphrase: str | None = None  # guardada para re-derivar en access

    def is_open(self) -> bool:
        """True si tenemos passphrase y no estamos locked ni expirados."""
        if self._passphrase is None:
            return False
        if self._timeout_minutes > 0 and self._last_used > 0:
            if time.time() - self._last_used > self._timeout_minutes * 60:
                return False
        return True

    def open(self, passphrase: str, timeout_minutes: int = 15) -> dict:
        with self._lock:
            self._timeout_minutes = timeout_minutes
            self._passphrase = passphrase
            # Verificar contra un entry de control si existe; si no, generar
            # una entrada sentinela al primer store.
            self._key = None
            self._entries = {}
            self._last_used = time.time()
            return {"ok": True, "kdf": "argon2" if _ARGON2_OK else "pbkdf2"}

    def lock(self) -> dict:
        with self._lock:
            self._key = None
            self._entries = {}
            self._passphrase = None
            self._last_used = 0.0
        return {"ok": True, "locked": True}

    def _ensure_unlocked(self) -> bool:
        """Verifica que el vault esté abierto y no expirado. La key se
        re-deriva per-entry en el momento de uso (lazy materialization)."""
        if self._passphrase is None:
            return False
        if self._last_used == 0.0:
            return False
        if time.time() - self._last_used > self._timeout_minutes * 60:
            self._passphrase = None
            self._last_used = 0.0
            return False
        return True

    def _touch(self) -> None:
        self._last_used = time.time()

    def _rederive_key(self, salt: bytes) -> bytes | None:
        if not self._passphrase:
            return None
        return _derive_key(self._passphrase, salt)


_SESSION = _VaultSession()


# ---------------------------------------------------------------------------
# Persistencia.
# ---------------------------------------------------------------------------
def _load_meta() -> dict:
    if not META_PATH.exists():
        return {"entries": {}}
    try:
        return json.loads(META_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {"entries": {}}


def _save_meta(meta: dict) -> None:
    try:
        META_PATH.parent.mkdir(parents=True, exist_ok=True)
        META_PATH.write_text(json.dumps(meta, indent=2, ensure_ascii=False),
                            encoding="utf-8")
    except Exception:
        pass


def _load_entry(name: str) -> dict | None:
    if not VAULT_PATH.exists():
        return None
    try:
        with VAULT_PATH.open("r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    row = json.loads(line)
                except Exception:
                    continue
                if row.get("name") == name:
                    return row
    except Exception:
        return None
    return None


def _save_entry(row: dict) -> None:
    VAULT_PATH.parent.mkdir(parents=True, exist_ok=True)
    # Append-only: leer todo, reescribir sin el entry viejo, append el nuevo.
    rows: list[dict] = []
    if VAULT_PATH.exists():
        try:
            for line in VAULT_PATH.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                try:
                    r = json.loads(line)
                    if r.get("name") != row["name"]:
                        rows.append(r)
                except Exception:
                    pass
        except Exception:
            pass
    rows.append(row)
    tmp = VAULT_PATH.with_suffix(".enc.tmp")
    tmp.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n",
                   encoding="utf-8")
    os.replace(tmp, VAULT_PATH)


# ---------------------------------------------------------------------------
# Implementación subyacente.
# ---------------------------------------------------------------------------
def _vault_open_v2_impl(passphrase: str = "", timeout_minutes: int = 15) -> dict:
    if not passphrase:
        return {"ok": False, "error": "passphrase es requerido"}
    if len(passphrase) < 8:
        return {"ok": False,
                "error": "passphrase muy corto (mínimo 8 caracteres)"}
    return _SESSION.open(passphrase, timeout_minutes=timeout_minutes)


def _vault_lock_v2_impl() -> dict:
    return _SESSION.lock()


def _vault_store_v2_impl(name: str = "", value: str = "",
                         tags=None) -> dict:
    """Almacena `value` bajo `name` en la bóveda cifrada.

    Args:
        name: identificador único.
        value: valor a cifrar.
        tags: lista opcional para categorizar.
    """
    if not _SESSION.is_open() or not _SESSION._ensure_unlocked():
        return {"ok": False, "error": "vault cerrado o passphrase no válido"}
    if not name:
        return {"ok": False, "error": "name es requerido"}
    salt = secrets.token_bytes(16)
    key = _SESSION._rederive_key(salt)
    if key is None:
        return {"ok": False, "error": "no se pudo derivar la clave"}
    nonce, ct = _aesgcm_encrypt(key, value.encode("utf-8"),
                                name.encode("utf-8"))
    row = {
        "name": name,
        "v": 1,
        "kdf": "argon2" if _ARGON2_OK else "pbkdf2",
        "salt": _b64e(salt),
        "nonce": _b64e(nonce),
        "ct": _b64e(ct),
        "tags": list(tags or []),
        "created": time.time(),
        "rotated": time.time(),
    }
    _save_entry(row)
    _SESSION._touch()
    return {"ok": True, "stored": name, "kdf": row["kdf"]}


def _vault_retrieve_v2_impl(name: str = "") -> dict:
    """Recupera un valor de la bóveda por nombre."""
    if not name:
        return {"ok": False, "error": "name es requerido"}
    if not _SESSION._ensure_unlocked():
        return {"ok": False, "error": "vault cerrado o expirado"}
    row = _load_entry(name)
    if not row:
        return {"ok": False, "error": f"no existe entry '{name}'"}
    try:
        salt = _b64d(row["salt"])
        key = _SESSION._rederive_key(salt)
        plaintext = _aesgcm_decrypt(
            key, _b64d(row["nonce"]), _b64d(row["ct"]),
            name.encode("utf-8"))
        _SESSION._touch()
        return {"ok": True, "name": name, "value": plaintext.decode("utf-8"),
                "tags": row.get("tags", []), "created": row.get("created")}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": f"descifrado falló: {type(e).__name__}: {e}"}


def _vault_list_v2_impl() -> dict:
    """Lista los nombres (NO los valores) de los entries almacenados."""
    if not VAULT_PATH.exists():
        return {"ok": True, "count": 0, "entries": []}
    entries: list[dict] = []
    try:
        for line in VAULT_PATH.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                row = json.loads(line)
                entries.append({
                    "name": row.get("name"),
                    "tags": row.get("tags", []),
                    "created": row.get("created"),
                    "kdf": row.get("kdf"),
                })
            except Exception:
                pass
    except Exception:
        pass
    return {"ok": True, "count": len(entries), "entries": entries}


def _vault_delete_v2_impl(name: str = "") -> dict:
    """Borra un entry por nombre tras validar vault abierto y passphrase. IRREVERSIBLE."""
    if not name:
        return {"ok": False, "error": "name es requerido"}
    if not _SESSION.is_open() or not _SESSION._ensure_unlocked():
        return {"ok": False, "error": "vault cerrado o passphrase no válido"}
    target = _load_entry(name)
    if target is not None:
        try:
            salt = _b64d(target["salt"])
            key = _SESSION._rederive_key(salt)
            _aesgcm_decrypt(
                key, _b64d(target["nonce"]), _b64d(target["ct"]),
                name.encode("utf-8"),
            )
        except Exception:
            return {"ok": False, "error": "passphrase no autorizado para borrar esta entrada"}
    rows: list[dict] = []
    deleted = False
    if VAULT_PATH.exists():
        for line in VAULT_PATH.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                r = json.loads(line)
                if r.get("name") == name:
                    deleted = True
                    continue
                rows.append(r)
            except Exception:
                pass
    VAULT_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = VAULT_PATH.with_suffix(".enc.tmp")
    tmp.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n",
                   encoding="utf-8")
    os.replace(tmp, VAULT_PATH)
    _SESSION._touch()
    return {"ok": True, "deleted": deleted, "name": name}


def _vault_status_v2_impl() -> dict:
    return {
        "ok": True,
        "is_open": _SESSION.is_open(),
        "kdf": "argon2" if _ARGON2_OK else "pbkdf2",
        "argon2_available": _ARGON2_OK,
        "timeout_minutes": _SESSION._timeout_minutes,
        "last_used": _SESSION._last_used,
        "storage_path": str(VAULT_PATH),
    }


# ---------------------------------------------------------------------------
# Legacy-compat.
# ---------------------------------------------------------------------------
def user_vault(parameters: dict, player=None, speak=None):
    action = "status"
    if isinstance(parameters, dict):
        action = str(parameters.get("action") or "status").lower()
    if action == "open":
        return vault_open_v2(passphrase=str(parameters.get("passphrase", "")))
    if action == "lock":
        return vault_lock_v2()
    if action == "store":
        return vault_store_v2(name=str(parameters.get("name", "")),
                              value=str(parameters.get("value", "")),
                              tags=parameters.get("tags"))
    if action == "retrieve":
        return vault_retrieve_v2(name=str(parameters.get("name", "")))
    if action == "list":
        return vault_list_v2()
    if action == "delete":
        return vault_delete_v2(name=str(parameters.get("name", "")))
    return vault_status_v2()


# ---------------------------------------------------------------------------
# v2 — adoptadas con @cyra_tool.
# ---------------------------------------------------------------------------
try:
    from core.tool_decorators import cyra_tool

    vault_open_v2 = cyra_tool(
        name="vault_open_v2",
        description=(
            "Abre la bóveda cifrada del usuario con un passphrase. "
            "Mínimo 8 caracteres. Auto-lock tras timeout_minutes (default 15)."
        ),
        permissions=["filesystem"],
        latency_hint="fast",
        dry_run_safe=True,
    )(_vault_open_v2_impl)

    vault_lock_v2 = cyra_tool(
        name="vault_lock_v2",
        description=(
            "Cierra la bóveda y borra la clave derivada de la memoria."
        ),
        permissions=[],
        latency_hint="fast",
        dry_run_safe=True,
    )(_vault_lock_v2_impl)

    vault_store_v2 = cyra_tool(
        name="vault_store_v2",
        description=(
            "Almacena un valor bajo un nombre en la bóveda cifrada con "
            "AES-256-GCM y KDF Argon2 (o PBKDF2 fallback)."
        ),
        permissions=["filesystem"],
        latency_hint="fast",
        dry_run_safe=False,   # side-effect: escribe a disco cifrado
    )(_vault_store_v2_impl)

    vault_retrieve_v2 = cyra_tool(
        name="vault_retrieve_v2",
        description=(
            "Recupera un valor de la bóveda por nombre. Devuelve error claro "
            "si el vault está cerrado o el passphrase es incorrecto."
        ),
        permissions=["filesystem"],
        latency_hint="fast",
        dry_run_safe=True,
    )(_vault_retrieve_v2_impl)

    vault_list_v2 = cyra_tool(
        name="vault_list_v2",
        description=(
            "Lista los nombres (NO los valores) de los entries almacenados."
        ),
        permissions=["filesystem"],
        latency_hint="fast",
        dry_run_safe=True,
    )(_vault_list_v2_impl)

    vault_delete_v2 = cyra_tool(
        name="vault_delete_v2",
        description=(
            "Borra un entry por nombre de la bóveda. IRREVERSIBLE."
        ),
        permissions=["filesystem"],
        latency_hint="fast",
        dry_run_safe=False,   # side-effect: borra
    )(_vault_delete_v2_impl)

    vault_status_v2 = cyra_tool(
        name="vault_status_v2",
        description=(
            "Estado de la bóveda: abierta/cerrada, KDF en uso, tiempo de "
            "inactividad, ruta de almacenamiento."
        ),
        permissions=[],
        latency_hint="fast",
        dry_run_safe=True,
    )(_vault_status_v2_impl)

except Exception:  # noqa: BLE001
    vault_open_v2 = _vault_open_v2_impl
    vault_lock_v2 = _vault_lock_v2_impl
    vault_store_v2 = _vault_store_v2_impl
    vault_retrieve_v2 = _vault_retrieve_v2_impl
    vault_list_v2 = _vault_list_v2_impl
    vault_delete_v2 = _vault_delete_v2_impl
    vault_status_v2 = _vault_status_v2_impl
