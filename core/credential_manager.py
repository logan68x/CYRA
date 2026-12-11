"""Windows Credential Manager integration para CYRA.

Provee acceso seguro a credenciales almacenadas en el Windows Credential Manager
en lugar de archivos de texto plano como config/api_keys.json.

Credenciales se almacenan con el formato: CYRA:<servicio>
Ejemplo: CYRA:gemini_api_key, CYRA:openrouter_api_key, CYRA:telegram_bot_token
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
from typing import Any, Optional
import logging
import json

_LOG = logging.getLogger(__name__)

# Constantes de Windows Credential Manager
CRED_ENUMERATE_ALL_CREDENTIALS = 0x1
CRED_MAX_GENERIC_TARGET_NAME_LENGTH = 256
CRED_MAX_CREDENTIAL_BLOB_SIZE = 512
CRED_TYPE_GENERIC = 1
CRED_PERSIST_LOCAL_MACHINE = 2
CRED_PERSIST_DOMAIN = 3
CRED_PERSIST_ENTERPRISE = 4

# Prefijos para credenciales biométricas
BIOMETRIC_PREFIX = "CYRA:biometric:"

# Estructuras de Windows
class CREDENTIAL_ATTRIBUTECT(ctypes.Structure):
    _fields_ = [
        ("Keyword", wintypes.LPWSTR),
        ("Flags", wintypes.DWORD),
        ("ValueSize", wintypes.DWORD),
        ("Value", wintypes.LPBYTE),
    ]

class CREDENTIAL(ctypes.Structure):
    _fields_ = [
        ("Flags", wintypes.DWORD),
        ("Type", wintypes.DWORD),
        ("TargetName", wintypes.LPWSTR),
        ("Comment", wintypes.LPWSTR),
        ("LastWritten", wintypes.FILETIME),
        ("CredentialBlobSize", wintypes.DWORD),
        ("CredentialBlob", wintypes.LPBYTE),
        ("Persist", wintypes.DWORD),
        ("AttributeCount", wintypes.DWORD),
        ("Attributes", ctypes.POINTER(CREDENTIAL_ATTRIBUTECT)),
        ("TargetAlias", wintypes.LPWSTR),
        ("UserName", wintypes.LPWSTR),
    ]

# Funciones de Windows API
advapi32 = ctypes.WinDLL('Advapi32.dll')

# Credential management functions
CredReadW = advapi32.CredReadW
CredReadW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(ctypes.POINTER(CREDENTIAL))]
CredReadW.restype = wintypes.BOOL

CredWriteW = advapi32.CredWriteW
CredWriteW.argtypes = [ctypes.POINTER(CREDENTIAL), wintypes.DWORD]
CredWriteW.restype = wintypes.BOOL

CredDeleteW = advapi32.CredDeleteW
CredDeleteW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD]
CredDeleteW.restype = wintypes.BOOL

CredFree = advapi32.CredFree
CredFree.argtypes = [wintypes.LPVOID]
CredFree.restype = wintypes.BOOL

def _get_last_error() -> str:
    """Obtiene el último error de Windows API como string."""
    return ctypes.FormatError(ctypes.GetLastError())

def get_credential(target: str) -> Optional[str]:
    """
    Obtiene una credencial del Windows Credential Manager.
    
    Args:
        target: Nombre del objetivo (ej: "CYRA:gemini_api_key")
        
    Returns:
        El valor de la credencial como string, o None si no existe o hay error.
    """
    try:
        target_wide = ctypes.c_wchar_p(target)
        credential_ptr = ctypes.POINTER(CREDENTIAL)()
        
        if CredReadW(target_wide, CRED_TYPE_GENERIC, 0, ctypes.byref(credential_ptr)):
            try:
                cred = credential_ptr.contents
                if cred.CredentialBlobSize > 0 and cred.CredentialBlob:
                    # Convertir el blob a string UTF-8
                    blob = ctypes.string_at(cred.CredentialBlob, cred.CredentialBlobSize)
                    return blob.decode('utf-8')
                return None
            finally:
                CredFree(credential_ptr)
        else:
            error = _get_last_error()
            _LOG.debug(f"CredReadW failed for {target}: {error}")
            return None
    except Exception as e:
        _LOG.error(f"Error reading credential {target}: {e}")
        return None

def set_credential(target: str, value: str, user: str = "CYRA") -> bool:
    """
    Almacena una credencial en el Windows Credential Manager.
    
    Args:
        target: Nombre del objetivo (ej: "CYRA:gemini_api_key")
        value: Valor de la credencial
        user: Nombre de usuario asociado (por defecto "CYRA")
        
    Returns:
        True si se almacenó correctamente, False en caso de error.
    """
    try:
        cred = CREDENTIAL()
        cred.Flags = 0
        cred.Type = CRED_TYPE_GENERIC
        cred.TargetName = ctypes.c_wchar_p(target)
        cred.Comment = None
        cred.LastWritten.dwLowDateTime = 0
        cred.LastWritten.dwHighDateTime = 0
        value_bytes = value.encode('utf-8')
        cred.CredentialBlobSize = len(value_bytes)
        cred.CredentialBlob = ctypes.cast(ctypes.create_string_buffer(value_bytes), ctypes.POINTER(ctypes.c_ubyte))
        cred.Persist = CRED_PERSIST_LOCAL_MACHINE
        cred.AttributeCount = 0
        cred.Attributes = None
        cred.TargetAlias = None
        cred.UserName = ctypes.c_wchar_p(user)
        
        if CredWriteW(ctypes.byref(cred), 0):
            return True
        else:
            error = _get_last_error()
            _LOG.error(f"CredWriteW failed for {target}: {error}")
            return False
    except Exception as e:
        _LOG.error(f"Error setting credential {target}: {e}")
        return False

def delete_credential(target: str) -> bool:
    """
    Elimina una credencial del Windows Credential Manager.
    
    Args:
        target: Nombre del objetivo (ej: "CYRA:gemini_api_key")
        
    Returns:
        True si se eliminó correctamente, False en caso de error.
    """
    try:
        target_wide = ctypes.c_wchar_p(target)
        if CredDeleteW(target_wide, CRED_TYPE_GENERIC, 0):
            return True
        else:
            error = _get_last_error()
            _LOG.error(f"CredDeleteW failed for {target}: {error}")
            return False
    except Exception as e:
        _LOG.error(f"Error deleting credential {target}: {e}")
        return False

def list_credentials(prefix: str = "CYRA:") -> list[str]:
    """
    Lista todas las credenciales que comienzan con el prefijo especificado.

    Args:
        prefix: Prefijo para filtrar credenciales (por defecto "CYRA:")

    Returns:
        Lista de nombres de objetivos que coinciden con el prefijo.
    """
    try:
        # Enumerar todas las credenciales
        enum_handle = ctypes.c_void_p()
        count = wintypes.DWORD()

        # 0 = enumera credenciales del usuario actual (más confiable en Windows)
        if not advapi32.CredEnumerateW(
            None,
            0,
            ctypes.byref(count),
            ctypes.byref(enum_handle)
        ):
            # Intentar con CRED_ENUMERATE_ALL_CREDENTIALS
            if not advapi32.CredEnumerateW(
                None,
                CRED_ENUMERATE_ALL_CREDENTIALS,
                ctypes.byref(count),
                ctypes.byref(enum_handle)
            ):
                _LOG.debug(f"CredEnumerateW failed: {_get_last_error()}")
                return []

        try:
            credentials = []
            ptr = ctypes.cast(enum_handle, ctypes.POINTER(ctypes.POINTER(CREDENTIAL)))

            for i in range(count.value):
                cred_ptr = ptr[i]
                if cred_ptr:
                    cred = cred_ptr.contents
                    # Convertir el LPWSTR a string Python
                    target_name = None
                    if cred.TargetName:
                        try:
                            target_name = ctypes.wstring_at(cred.TargetName)
                        except Exception:
                            pass
                    if target_name and target_name.startswith(prefix):
                        credentials.append(target_name)

            return credentials
        finally:
            if enum_handle:
                advapi32.CredFree(enum_handle)
    except Exception as e:
        _LOG.error(f"Error listing credentials: {e}")
        return []

def credential_exists(target: str) -> bool:
    """
    Verifica si existe una credencial en el Windows Credential Manager.
    
    Args:
        target: Nombre del objetivo
        
    Returns:
        True si existe, False en caso contrario.
    """
    return get_credential(target) is not None

# Funciones de conveniencia para CYRA
def get_cyra_credential(service: str) -> Optional[str]:
    """
    Obtiene una credencial de CYRA del Windows Credential Manager.
    
    Args:
        service: Nombre del servicio (ej: "gemini_api_key", "telegram_bot_token")
        
    Returns:
        El valor de la credencial o None si no existe.
    """
    return get_credential(f"CYRA:{service}")

def set_cyra_credential(service: str, value: str) -> bool:
    """
    Almacena una credencial de CYRA en el Windows Credential Manager.
    
    Args:
        service: Nombre del servicio
        value: Valor de la credencial
        
    Returns:
        True si se almacenó correctamente.
    """
    return set_credential(f"CYRA:{service}", value)

def delete_cyra_credential(service: str) -> bool:
    """
    Elimina una credencial de CYRA del Windows Credential Manager.
    
    Args:
        service: Nombre del servicio
        
    Returns:
        True si se eliminó correctamente.
    """
    return delete_credential(f"CYRA:{service}")

def list_cyra_credentials() -> list[str]:
    """
    Lista todas las credenciales de CYRA almacenadas.
    
    Returns:
        Lista de nombres de servicios para los cuales hay credenciales.
    """
    full_targets = list_credentials("CYRA:")
    # Eliminar el prefijo "CYRA:" para devolver solo el nombre del servicio
    return [target[5:] for target in full_targets if target.startswith("CYRA:")]


# ============================================================
# Funciones para Credenciales Biométricas
# ============================================================

def get_biometric_credential(biometric_type: str, user_id: str) -> Optional[dict]:
    """
    Obtiene una credencial biométrica del Windows Credential Manager.
    
    Args:
        biometric_type: Tipo de biométrico ("voice" o "face")
        user_id: ID del usuario
        
    Returns:
        Diccionario con la plantilla biométrica o None si no existe.
    """
    target = f"{BIOMETRIC_PREFIX}{biometric_type}:{user_id}"
    return get_credential(target)

def set_biometric_credential(biometric_type: str, user_id: str, template: dict) -> bool:
    """
    Almacena una plantilla biométrica en el Windows Credential Manager.
    
    Args:
        biometric_type: Tipo de biométrico ("voice" o "face")
        user_id: ID del usuario
        template: Diccionario con la plantilla biométrica
        
    Returns:
        True si se almacenó correctamente.
    """
    target = f"{BIOMETRIC_PREFIX}{biometric_type}:{user_id}"
    data = {"type": f"{biometric_type}_template", "template": template}
    return set_credential(target, json.dumps(data, ensure_ascii=False))

def delete_biometric_credential(biometric_type: str, user_id: str) -> bool:
    """
    Elimina una credencial biométrica del Windows Credential Manager.
    
    Args:
        biometric_type: Tipo de biométrico ("voice" o "face")
        user_id: ID del usuario
        
    Returns:
        True si se eliminó correctamente.
    """
    target = f"{BIOMETRIC_PREFIX}{biometric_type}:{user_id}"
    return delete_credential(target)

def list_biometric_credentials(biometric_type: Optional[str] = None) -> list[str]:
    """
    Lista todas las credenciales biométricas almacenadas.
    
    Args:
        biometric_type: Tipo de biométrico para filtrar ("voice", "face", o None para todos)
        
    Returns:
        Lista de IDs de usuario que tienen credenciales biométricas.
    """
    prefix = BIOMETRIC_PREFIX
    if biometric_type:
        prefix = f"{BIOMETRIC_PREFIX}{biometric_type}:"
    
    full_targets = list_credentials(prefix)
    users = []
    for target in full_targets:
        # Formato: CYRA:biometric:voice:user_id
        parts = target.split(":")
        if len(parts) >= 4:
            user_id = parts[3]
            users.append(user_id)
    return users