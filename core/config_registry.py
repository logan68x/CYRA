# -*- coding: utf-8 -*-
"""
core/config_registry.py — Fachada única de configuración CYRA (v1.0)

OBJETIVO
========
CYRA lee configuración desde al menos 8 orígenes distintos (cyra_config.json,
api_keys.json, plans.py, session.json, long_term.json, .env-like hardcodes,
google_credentials.json, license.json). Esto es frágil: nadie sabe qué archivo
manda, los secretos viven en plano, y migrar de versión es manual.

Este módulo expone UNA sola API:

    from core.config_registry import ConfigRegistry

    # Lectura/escritura tipada con notación de puntos
    cfg = ConfigRegistry()
    plan  = cfg.get("feature_flags.plan", "Free")
    voice = cfg.get("cyra_voice", "Kore")
    cfg.set("theme", "purple")

    # Secretos cifrados en disco (Fernet + clave en .encryption.key)
    gemini = cfg.get_secret("gemini_api_key")
    cfg.set_secret("gemini_api_key", "...")

COMPATIBILIDAD
==============
- NO reemplaza api_keys.json / cyra_config.json en el primer pase.
- Si api_keys.json existe, se MIGRACIÓN automática a api_keys.enc en el
  primer get_secret/set_secret; el JSON plano queda como respaldo.
- cyra_config.json se lee/escribe directamente (es archivo no-secreto).
- Si cryptography no está disponible, get_secret degrada a lectura plana
  con WARNING y log. Esto preserva el arranque en entornos rotos.

CONTRATO DE NO-REGRESIÓN
========================
- main.py y modules/*/handler.py siguen funcionando sin importar este módulo.
- Importar este módulo nunca debe tirar excepción por imports faltantes.
"""
from __future__ import annotations

import json
import logging
import os
import sys
import threading
from pathlib import Path
from typing import Any, Optional

_LOG = logging.getLogger("cyra.config_registry")
if not _LOG.handlers:
    _h = logging.StreamHandler()
    _h.setFormatter(logging.Formatter("[config_registry] %(levelname)s %(message)s"))
    _LOG.addHandler(_h)
    _LOG.propagate = False
    _LOG.setLevel(logging.INFO)

BASE_DIR = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent.parent
CONFIG_DIR = BASE_DIR / "config"

API_KEYS_PLAIN = CONFIG_DIR / "api_keys.json"
API_KEYS_ENC = CONFIG_DIR / "api_keys.enc"
CYRA_CONFIG = CONFIG_DIR / "cyra_config.json"
SECRET_KEY_FILE = CONFIG_DIR / ".encryption.key"

CURRENT_VERSION = "1.0.0"

_lock = threading.RLock()
_plain_secrets_migrated = False


# ---------------------------------------------------------------------------
# Backend de cifrado (Fernet). Degradar si cryptography no está disponible.
# ---------------------------------------------------------------------------
try:
    from cryptography.fernet import Fernet, InvalidToken  # type: ignore
    _FERNET_OK = True
except Exception:  # pragma: no cover
    Fernet = None  # type: ignore
    InvalidToken = Exception  # type: ignore
    _FERNET_OK = False


def _ensure_secret_key() -> Optional[bytes]:
    """Devuelve la clave Fernet persistida, o None si no se puede generar."""
    if not _FERNET_OK:
        return None
    try:
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        if SECRET_KEY_FILE.exists():
            return SECRET_KEY_FILE.read_bytes()
        if API_KEYS_ENC.exists():
            _LOG.warning("Falta .encryption.key para api_keys.enc; se conserva el archivo cifrado.")
            return None
        key = Fernet.generate_key()  # type: ignore[misc]
        SECRET_KEY_FILE.write_bytes(key)
        try:
            os.chmod(SECRET_KEY_FILE, 0o600)
        except Exception:
            # Windows: icacls sería lo correcto; el chmod falla silenciosamente.
            pass
        _LOG.info("Generada nueva clave de cifrado en %s", SECRET_KEY_FILE)
        return key
    except Exception as e:
        _LOG.warning("No se pudo persistir la clave de cifrado: %s", e)
        return None


def _fernet():
    key = _ensure_secret_key()
    if not key or Fernet is None:
        return None
    try:
        return Fernet(key)  # type: ignore[misc]
    except Exception as e:
        _LOG.warning("Fernet no se pudo inicializar: %s", e)
        return None


# ---------------------------------------------------------------------------
# Carga/guardado JSON tolerante a fallos.
# ---------------------------------------------------------------------------
def _load_json(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as e:
        _LOG.warning("No se pudo leer %s: %s — se trata como vacío", path.name, e)
        return {}


def _save_json(path: Path, data: dict) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, path)
    except Exception as e:
        _LOG.error("No se pudo escribir %s: %s", path.name, e)
        raise


# ---------------------------------------------------------------------------
# Migración única del api_keys.json plano → api_keys.enc cifrado.
# ---------------------------------------------------------------------------
_SECRET_KEYS_HINT = (
    "api_key", "token", "secret", "password", "key",
    "openrouter", "gemini", "ollama", "telegram", "weather", "spotify",
    "google_client", "google_token", "anthropic", "openai", "deepseek",
    "groq", "instagram", "billing", "whatsapp",
)


def _looks_like_secret(key: str) -> bool:
    k = key.lower()
    return any(h in k for h in _SECRET_KEYS_HINT)


def _migrate_plain_secrets_once() -> None:
    """Si existe api_keys.json plano y aún no hay api_keys.enc cifrado, migra."""
    global _plain_secrets_migrated
    if _plain_secrets_migrated:
        return
    with _lock:
        if _plain_secrets_migrated:
            return
        if not API_KEYS_PLAIN.exists():
            _plain_secrets_migrated = True
            return
        if API_KEYS_ENC.exists():
            _plain_secrets_migrated = True
            return
        f = _fernet()
        if f is None:
            _LOG.warning(
                "api_keys.json existe pero Fernet no está disponible. "
                "Los secretos quedan en plano."
            )
            _plain_secrets_migrated = True
            return
        try:
            plain = _load_json(API_KEYS_PLAIN)
            enc_bytes = f.encrypt(json.dumps(plain).encode("utf-8"))
            API_KEYS_ENC.write_bytes(enc_bytes)
            _LOG.info(
                "Migradas %d claves de api_keys.json a api_keys.enc (cifrado). "
                "El archivo plano se conserva como respaldo.",
                len(plain),
            )
        except Exception as e:
            _LOG.warning("Migración de secretos falló: %s", e)
        finally:
            _plain_secrets_migrated = True


# ---------------------------------------------------------------------------
# API pública.
# ---------------------------------------------------------------------------
class ConfigRegistry:
    """Fachada única para acceder a TODA la configuración de CYRA.

    Thread-safe. Idempotente. No rompe el arranque si cryptography falta.
    """

    _instance: Optional["ConfigRegistry"] = None
    _instance_lock = threading.Lock()

    def __new__(cls):
        if cls._instance is None:
            with cls._instance_lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
                    cls._instance._init()
        return cls._instance

    def _init(self) -> None:
        # No I/O en __init__ — solo se prepara estado.
        self._cyra_config_cache: Optional[dict] = None
        self._secrets_cache: Optional[dict[str, str]] = None
        self._secrets_read_error = False
        _migrate_plain_secrets_once()

    # ---------- Config no-secreta (cyra_config.json) ----------
    def _load_cyra_config(self) -> dict:
        if self._cyra_config_cache is not None:
            return self._cyra_config_cache
        with _lock:
            if self._cyra_config_cache is None:
                self._cyra_config_cache = _load_json(CYRA_CONFIG)
            return self._cyra_config_cache

    def invalidate(self) -> None:
        """Fuerza recarga en el próximo get/set. Útil tras ediciones externas."""
        with _lock:
            self._cyra_config_cache = None
            self._secrets_cache = None
            self._secrets_read_error = False

    def get(self, key_path: str, default: Any = None) -> Any:
        """Lectura con notación de puntos. Ej: 'feature_flags.plan'."""
        cfg = self._load_cyra_config()
        cur: Any = cfg
        for part in key_path.split("."):
            if not isinstance(cur, dict):
                return default
            cur = cur.get(part)
            if cur is None:
                return default
        return cur

    def set(self, key_path: str, value: Any, *, persist: bool = True) -> None:
        with _lock:
            cfg = self._load_cyra_config()
            parts = key_path.split(".")
            cur = cfg
            for p in parts[:-1]:
                cur = cur.setdefault(p, {})
            cur[parts[-1]] = value
            self._cyra_config_cache = cfg
            if persist:
                _save_json(CYRA_CONFIG, cfg)

    # ---------- Secretos (cifrados en disco) ----------
    def _load_secrets(self) -> dict:
        if self._secrets_cache is not None:
            return self._secrets_cache
        with _lock:
            if self._secrets_cache is not None:
                return self._secrets_cache
            # Compatibility with installations still using the original JSON files.
            # Empty entries must not hide a configured value in another source.
            data = {}
            f = _fernet()
            # The secure loader also uses api_keys.json.enc. Recover entries
            # from that protected backup before applying current JSON values.
            protected_backup = API_KEYS_PLAIN.with_suffix(API_KEYS_PLAIN.suffix + ".enc")
            if f is not None and protected_backup.exists():
                try:
                    backup = json.loads(f.decrypt(protected_backup.read_bytes()).decode("utf-8"))
                    data.update({k: v for k, v in backup.items()
                                 if _looks_like_secret(k) and isinstance(v, str) and v.strip()})
                except Exception as e:
                    _LOG.warning("No se pudo leer api_keys.json.enc (%s).", type(e).__name__)
            for path in (CYRA_CONFIG, API_KEYS_PLAIN):
                for k, v in _load_json(path).items():
                    if _looks_like_secret(k) and isinstance(v, str) and v.strip():
                        data[k] = v
            if f is not None and API_KEYS_ENC.exists():
                try:
                    encrypted = json.loads(f.decrypt(API_KEYS_ENC.read_bytes()).decode("utf-8"))
                    if not isinstance(encrypted, dict):
                        raise ValueError("Expected a secret mapping")
                    data.update({k: v for k, v in encrypted.items()
                                 if isinstance(v, str) and v.strip()})
                except Exception as e:
                    self._secrets_read_error = True
                    _LOG.warning(
                        "api_keys.enc no se pudo descifrar (%s). "
                        "Se usan las credenciales disponibles en los JSON y su respaldo cifrado; "
                        "el archivo cifrado se conserva sin cambios.", type(e).__name__)
            elif API_KEYS_ENC.exists():
                self._secrets_read_error = True
            # ENV: entries are references, never credentials themselves.
            env_values = {}
            env_file = BASE_DIR / ".env"
            try:
                from dotenv import dotenv_values
                env_values = dotenv_values(env_file) if env_file.exists() else {}
            except ImportError:
                pass
            resolved = {}
            for k, v in data.items():
                if v.startswith("ENV:"):
                    name = v[4:].strip()
                    v = os.environ.get(name) or env_values.get(name) or ""
                if isinstance(v, str) and v.strip() and not v.startswith("ENV:"):
                    resolved[k] = v.strip()
            self._secrets_cache = resolved
            return self._secrets_cache

    def get_secret(self, service: str, default: Optional[str] = None) -> Optional[str]:
        """Devuelve un secreto descifrado. Sin red, sin I/O fuera del cache."""
        secrets = self._load_secrets()
        if service in secrets:
            return secrets[service]
        # Búsqueda difusa: cualquier clave que CONTENGA el nombre del servicio.
        for k, v in secrets.items():
            if service.lower() in k.lower():
                return v
        return default

    def _persist_secrets(self, secrets: dict[str, str]) -> None:
        f = _fernet()
        if f is None:
            _LOG.warning(
                "Fernet no disponible; el secreto queda sólo en memoria "
                "hasta el próximo reinicio."
            )
            return
        enc = f.encrypt(json.dumps(secrets).encode("utf-8"))
        tmp = API_KEYS_ENC.with_suffix(".enc.tmp")
        tmp.write_bytes(enc)
        os.replace(tmp, API_KEYS_ENC)

    def set_secret(self, service: str, value: str, *, persist: bool = True) -> None:
        if not isinstance(value, str):
            value = str(value)
        with _lock:
            secrets = self._load_secrets()
            if persist and self._secrets_read_error:
                raise RuntimeError(
                    "No se sobrescribe api_keys.enc porque no pudo descifrarse. "
                    "Restaurá su clave original antes de guardar secretos.")
            secrets[service] = value
            self._secrets_cache = secrets
            if not persist:
                return
            self._persist_secrets(secrets)

    def delete_secret(self, service: str, *, persist: bool = True) -> bool:
        """Elimina un secreto del caché y de api_keys.enc (si persist=True)."""
        with _lock:
            secrets = self._load_secrets()
            if persist and self._secrets_read_error:
                raise RuntimeError(
                    "No se sobrescribe api_keys.enc porque no pudo descifrarse. "
                    "Restaurá su clave original antes de borrar secretos.")
            existed = service in secrets
            secrets.pop(service, None)
            self._secrets_cache = secrets
            if persist and existed:
                self._persist_secrets(secrets)
            return existed

    # ---------- Helpers de plan / features ----------
    def plan(self) -> str:
        try:
            v = self.get("feature_flags.plan")
            if v:
                return str(v)
        except Exception:
            pass
        # Fallback: license_manager.installed_plan() si existe.
        try:
            from config.license_manager import installed_plan  # type: ignore
            return installed_plan()
        except Exception:
            return "Free"

    def has_feature(self, feature: str) -> bool:
        try:
            feats = self.get("feature_flags.features", {}) or {}
            if feature in feats and bool(feats.get(feature)):
                return True
        except Exception:
            pass
        # Si el gating está desactivado en config, todo pasa.
        try:
            if self.get("feature_flags.feature_gating_enabled") is False:
                return True
            if self.get("feature_flags.all_features_enabled") is True:
                return True
        except Exception:
            return True
        return False

    # ---------- Diagnóstico ----------
    def diagnostics(self) -> dict:
        """Estado del subsistema de configuración. Para UI/healthcheck."""
        enc_exists = API_KEYS_ENC.exists()
        ky_exists = SECRET_KEY_FILE.exists()
        plain_exists = API_KEYS_PLAIN.exists()
        return {
            "version": CURRENT_VERSION,
            "fernet_ok": _FERNET_OK,
            "api_keys_enc_exists": enc_exists,
            "api_keys_plain_exists": plain_exists,
            "encryption_key_exists": ky_exists,
            "cyra_config_exists": CYRA_CONFIG.exists(),
            "cached_secrets": len(self._secrets_cache or {}),
            "plan": self.plan(),
        }


# Singleton perezoso.
def get_registry() -> ConfigRegistry:
    return ConfigRegistry()


__all__ = ["ConfigRegistry", "get_registry", "CURRENT_VERSION"]
