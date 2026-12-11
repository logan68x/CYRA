#!/usr/bin/env python3
"""
core/secure_config_loader.py - Cargador seguro de configuración

Maneja:
- Descifrado automático de archivos .enc
- Carga de variables de entorno desde .env
- Resolución de referencias ENV: en JSON
- Caché en memoria de configuraciones descifradas

Uso:
    from core.secure_config_loader import load_config
    
    config = load_config("api_keys.json")
    api_key = config.get("gemini_api_key")  # Resuelve automáticamente ENV:GEMINI_API_KEY
"""
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, Optional
from cryptography.fernet import Fernet
from dotenv import load_dotenv
import logging

# Configurar logging
logger = logging.getLogger(__name__)

# Detectar directorio base (soporta ejecución normal y congelada PyInstaller)
if getattr(sys, "frozen", False):
    BASE_DIR = Path(sys.executable).resolve().parent
else:
    BASE_DIR = Path(__file__).resolve().parent.parent

CONFIG_DIR = BASE_DIR / "config"
ENV_FILE = BASE_DIR / ".env"
KEY_FILE = CONFIG_DIR / ".encryption.key"

# Caché de configuraciones en memoria
_config_cache: Dict[str, Dict[str, Any]] = {}
_cipher: Optional[Fernet] = None

def _load_encryption_key() -> Optional[Fernet]:
    """Carga la clave de cifrado una sola vez."""
    global _cipher
    
    if _cipher is not None:
        return _cipher
    
    if not KEY_FILE.exists():
        logger.warning(f"Encryption key not found at {KEY_FILE}")
        return None
    
    try:
        key = KEY_FILE.read_bytes().strip()
        _cipher = Fernet(key)
        logger.debug("Encryption key loaded successfully")
        return _cipher
    except Exception as e:
        logger.error(f"Failed to load encryption key: {e}")
        return None

def _load_env_variables():
    """Carga variables de entorno desde .env si existe."""
    if ENV_FILE.exists():
        load_dotenv(ENV_FILE)
        logger.debug(f"Environment variables loaded from {ENV_FILE}")
    else:
        logger.debug(f"No .env file found at {ENV_FILE}")

def _decrypt_file(filepath: Path) -> Optional[bytes]:
    """Descifra un archivo .enc y retorna su contenido."""
    cipher = _load_encryption_key()
    if not cipher:
        return None
    
    enc_path = filepath.with_suffix(filepath.suffix + ".enc")
    if not enc_path.exists():
        return None
    
    try:
        encrypted = enc_path.read_bytes()
        decrypted = cipher.decrypt(encrypted)
        logger.debug(f"Decrypted {enc_path.name}")
        return decrypted
    except Exception as e:
        logger.error(f"Failed to decrypt {enc_path.name}: {e}")
        return None

def _resolve_env_references(data: Any) -> Any:
    """Resuelve referencias ENV: en valores de diccionario recursivamente."""
    if isinstance(data, dict):
        return {key: _resolve_env_references(value) for key, value in data.items()}
    elif isinstance(data, list):
        return [_resolve_env_references(item) for item in data]
    elif isinstance(data, str) and data.startswith("ENV:"):
        # Resolver variable de entorno
        env_key = data.replace("ENV:", "")
        value = os.getenv(env_key)
        if value:
            logger.debug(f"Resolved {env_key} from environment")
            return value
        else:
            logger.warning(f"Environment variable {env_key} not found, keeping reference")
            return data
    else:
        return data

def load_config(filename: str, force_reload: bool = False) -> Dict[str, Any]:
    """
    Carga configuración desde archivo JSON con soporte para:
    - Archivos cifrados (.enc)
    - Referencias a variables de entorno (ENV:VARIABLE_NAME)
    - Caché en memoria
    
    Args:
        filename: Nombre del archivo (ej: "api_keys.json")
        force_reload: Forzar recarga ignorando caché
    
    Returns:
        Diccionario con la configuración cargada y resuelta
    """
    # Verificar caché
    if not force_reload and filename in _config_cache:
        logger.debug(f"Config loaded from cache: {filename}")
        return _config_cache[filename]
    
    # Cargar variables de entorno
    _load_env_variables()
    
    filepath = CONFIG_DIR / filename
    
    # Priorizar archivo cifrado (.enc); fallback controlado a texto plano si no existe .enc
    content = _decrypt_file(filepath)
    if content is not None:
        logger.debug(f"Loaded {filename}.enc (encrypted)")
    elif filepath.exists():
        try:
            content = filepath.read_bytes()
            logger.debug(f"Loaded {filename} (plaintext fallback)")
        except Exception as e:
            logger.error(f"Failed to read {filename}: {e}")
            return {}
    else:
        logger.error(f"Config file not found: {filename} (or {filename}.enc)")
        return {}
    
    # Parsear JSON
    try:
        config = json.loads(content.decode("utf-8"))
    except Exception as e:
        logger.error(f"Failed to parse JSON from {filename}: {e}")
        return {}
    
    # Resolver referencias a variables de entorno
    config = _resolve_env_references(config)
    
    # Guardar en caché
    _config_cache[filename] = config
    logger.info(f"Config loaded successfully: {filename}")
    
    return config

def get_api_key(service: str) -> Optional[str]:
    """
    Obtiene API key de un servicio específico.
    
    Args:
        service: Nombre del servicio (gemini, openrouter, weather, etc.)
    
    Returns:
        API key o None si no se encuentra
    """
    config = load_config("api_keys.json")
    key_name = f"{service}_api_key"
    
    value = config.get(key_name)
    if not value or value.startswith("ENV:"):
        # Si aún tiene referencia ENV: sin resolver, buscar directamente en entorno
        env_key = value.replace("ENV:", "") if value else f"{service.upper()}_API_KEY"
        value = os.getenv(env_key)
    
    if value:
        logger.debug(f"API key retrieved for: {service}")
    else:
        logger.warning(f"API key not found for: {service}")
    
    return value

def reload_config(filename: str) -> Dict[str, Any]:
    """Fuerza recarga de configuración ignorando caché."""
    return load_config(filename, force_reload=True)

def clear_cache():
    """Limpia el caché de configuraciones."""
    global _config_cache
    _config_cache.clear()
    logger.debug("Config cache cleared")

# Inicializar en import
_load_env_variables()
