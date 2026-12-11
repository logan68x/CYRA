"""
Ventana nativa ligera que renderiza assets/interfaz.html.
Comunicación bidireccional Python<->JS sin necesidad de PyQt6.
"""
from __future__ import annotations
import sys
import os
import re
import json
import shutil
import threading
from pathlib import Path

import webview

from memory.conversation_manager import (
    create_conversation, add_message, load_conversation,
    list_conversations, delete_conversation, delete_all_conversations,
)


def _data_dir() -> Path:
    """Carpeta de DATOS ESCRIBIBLES (config, sesión, caché del webview).
    Junto al .exe cuando está empaquetado, para que persistan; en desarrollo,
    la raíz del proyecto."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent.parent


def _assets_dir() -> Path:
    """Carpeta de RECURSOS DE SOLO LECTURA (los .html de la interfaz).
    Prioriza los assets sincronizados en _internal para reflejar siempre
    las fuentes más recientes."""
    p = Path(__file__).resolve().parent.parent / "assets"
    if p.exists():
        return p
    if getattr(sys, "frozen", False):
        exe_p = Path(sys.executable).parent / "_internal" / "assets"
        if exe_p.exists():
            return exe_p
        base = getattr(sys, "_MEIPASS", None)
        if base:
            return Path(base) / "assets"
    return p


def _config_dir() -> Path:
    """Carpeta config de datos escribibles (api_keys.json, tokens, .webview)."""
    path = _data_dir() / "config"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _generated_image_roots() -> list[tuple[str, Path]]:
    """Únicas carpetas que el visor visual puede enumerar o abrir."""
    home = Path.home()
    candidates = [
        ("Carpeta elegida", _selected_generated_storage()),
        ("ComfyUI compartido", home / "ComfyUI-Shared" / "output"),
        ("ComfyUI Desktop", home / "ComfyUI-Installs" / "ComfyUI" / "ComfyUI" / "output"),
        ("ComfyUI", home / "ComfyUI" / "output"),
        ("CYRA", _data_dir() / "generated_images"),
        ("Recursos CYRA", _assets_dir() / "img"),
    ]
    unique: list[tuple[str, Path]] = []
    seen: set[str] = set()
    for label, path in candidates:
        try:
            resolved = path.resolve()
        except OSError:
            continue
        key = os.path.normcase(str(resolved))
        if key not in seen:
            seen.add(key)
            unique.append((label, resolved))
    return unique


def _selected_generated_storage() -> Path:
    try:
        from actions.comfyui_bridge import generated_storage_dir
        return generated_storage_dir()
    except Exception:
        return Path.home() / "ComfyUI-Shared" / "output"


def _authorized_generated_image(path_value) -> tuple[Path | None, str]:
    try:
        path = Path(str(path_value or "")).expanduser().resolve(strict=True)
    except (OSError, ValueError):
        return None, "La imagen no existe."
    if not path.is_file() or path.suffix.lower() not in {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}:
        return None, "El archivo no es una imagen admitida."
    for _, root in _generated_image_roots():
        try:
            path.relative_to(root)
            return path, ""
        except ValueError:
            continue
    return None, "La imagen está fuera del archivo visual autorizado."


def _authorized_generated_media(path_value) -> tuple[Path | None, str]:
    """Autoriza imágenes y videos creados dentro de las carpetas de CYRA."""
    try:
        path = Path(str(path_value or "")).expanduser().resolve(strict=True)
    except (OSError, ValueError):
        return None, "El archivo multimedia no existe."
    allowed = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".mp4", ".mov", ".m4v", ".webm"}
    if not path.is_file() or path.suffix.lower() not in allowed:
        return None, "El formato multimedia no está admitido."
    for _, root in _generated_image_roots():
        try:
            path.relative_to(root)
            return path, ""
        except ValueError:
            continue
    return None, "El archivo está fuera del almacenamiento autorizado de CYRA."


def _installed_plan() -> str:
    from config.license_manager import installed_plan
    return installed_plan()


def _feature_enabled(feature: str) -> bool:
    from config.plans import has_feature
    return has_feature(_installed_plan(), feature)


def _license_denied(feature: str) -> dict:
    from config.plans import PLAN_DISPLAY
    return {
        "ok": False,
        "license_required": True,
        "feature": feature,
        "error": f"Esta opción no está disponible en CYRA {PLAN_DISPLAY[_installed_plan()] }.",
    }


_STARTUP_VALUE_NAME = "CYRA 2.0"


def _startup_command() -> str:
    """Comando estable para el inicio de sesión de Windows."""
    if getattr(sys, "frozen", False):
        return f'"{Path(sys.executable).resolve()}"'

    python_exe = Path(sys.executable).resolve()
    pythonw_exe = python_exe.with_name("pythonw.exe")
    launcher = pythonw_exe if pythonw_exe.exists() else python_exe
    main_script = Path(__file__).resolve().parent.parent / "main.py"
    return f'"{launcher}" "{main_script}"'


def _startup_registry_status() -> tuple[bool, str]:
    if sys.platform != "win32":
        return False, "Disponible únicamente en Windows."
    try:
        import winreg
        key_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_READ) as key:
            value, _ = winreg.QueryValueEx(key, _STARTUP_VALUE_NAME)
        return bool(str(value).strip()), ""
    except FileNotFoundError:
        return False, ""
    except Exception as exc:
        return False, str(exc)


def _set_startup_registry(enabled: bool) -> tuple[bool, str]:
    """Activa o desactiva CYRA en HKCU; nunca requiere permisos de administrador."""
    if sys.platform != "win32":
        return False, "Disponible únicamente en Windows."
    try:
        import winreg
        key_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
        with winreg.CreateKeyEx(
            winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_SET_VALUE
        ) as key:
            if enabled:
                winreg.SetValueEx(key, _STARTUP_VALUE_NAME, 0, winreg.REG_SZ, _startup_command())
            else:
                try:
                    winreg.DeleteValue(key, _STARTUP_VALUE_NAME)
                except FileNotFoundError:
                    pass
        return True, ""
    except Exception as exc:
        return False, str(exc)


def _sync_config_to_internal(cfg_path: Path) -> None:
    """Sincroniza los archivos de configuración (api_keys.json, users.json, face_db.json, session.json)
    con _internal/config si existe para evitar desajustes en ejecutables empaquetados/congelados.
    """
    try:
        if getattr(sys, "frozen", False):
            int_dir = Path(sys.executable).parent / "_internal" / "config"
            if int_dir.exists():
                import shutil
                config_files = ["api_keys.json", "users.json", "face_db.json", "session.json", "cyra_config.json"]
                cfg_dir = cfg_path.parent
                for fname in config_files:
                    src = cfg_dir / fname
                    if src.exists():
                        shutil.copy2(src, int_dir / fname)
    except Exception:
        pass


# Flag global: cuando es True, todas las llamadas a evaluate_js se ignoran
_shutting_down = False


def _purge_webview_cache(storage_path: str | None) -> None:
    """Elimina SOLO la caché (HTTP/código/GPU) de WebView2, conservando la
    sesión (cookies, localStorage, IndexedDB) para no cerrar el login.

    WebView2 mantiene una caché persistente en disco cuando se usa
    private_mode=False + storage_path fijo. Esa caché puede servir versiones
    viejas de CSS/JS y romper la interfaz. La limpiamos en cada arranque.
    """
    import shutil

    if not storage_path:
        return

    base = Path(storage_path) / "EBWebView" / "Default"
    if not base.exists():
        return

    # Directorios de caché seguros de borrar (NO contienen sesión/auth).
    cache_dirs = [
        "Cache",
        "Code Cache",
        "GPUCache",
        "DawnGraphiteCache",
        "DawnWebGPUCache",
        "GrShaderCache",
        "ShaderCache",
        "Service Worker/CacheStorage",
        "Service Worker/ScriptCache",
    ]

    for rel in cache_dirs:
        target = base / rel
        if target.exists():
            try:
                shutil.rmtree(target, ignore_errors=True)
            except Exception as e:
                print(f"[UI] No se pudo limpiar caché {rel}: {e}")

    print("[UI] Caché de WebView2 purgada (sesión conservada).")


class _Api:
    """Exposed to JavaScript as window.pywebview.api"""

    def __init__(self, ui: "CYRAUI"):
        self.ui = ui

    def reports_catalog(self, refresh=False):
        from core.report_catalog import list_reports
        try:return list_reports(refresh=bool(refresh))
        except Exception:return {'ok':False,'error':'No se pudo leer el catálogo de informes.'}

    def reports_read(self, identity):
        from core.report_catalog import read_report
        return read_report(str(identity))

    def reports_open(self, identity):
        from core.report_catalog import resolve_report
        try:
            path,_=resolve_report(str(identity))
            os.startfile(str(path))
            return {'ok':True}
        except Exception:return {'ok':False,'error':'No se pudo abrir el informe.'}

    def control_center_snapshot(self):
        """Local projection only: does not initialize workers or contact models."""
        from core.control_center import snapshot
        return snapshot(_data_dir(), getattr(self.ui, '_control_center_state', 'UNKNOWN'))

    def control_center_action(self, action, value=''):
        """Explicit clicks use the normal human-attention/chat command route."""
        from core.control_center import command
        try:
            message = command(action, value)
        except ValueError as exc:
            return {'ok': False, 'error': str(exc)}
        callback = getattr(self.ui, 'on_text_command', None)
        if not callback:
            return {'ok': False, 'error': 'CYRA todavía no está lista para recibir solicitudes.'}
        try:
            self.ui.add_chat_message(message, role='usuario')
            callback(message)
            return {'ok': True, 'submitted': True}
        except Exception:
            return {'ok': False, 'error': 'No se pudo enviar la solicitud al chat de CYRA.'}

    # ---- Autenticación / Sesión ----

    def local_register(self, email, password, name=""):
        """Registro local sin Firebase."""
        try:
            from config.local_auth import register_user_local
            return register_user_local(email, password, name)
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def local_login(self, email, password):
        """Inicio de sesión local sin Firebase."""
        try:
            from config.local_auth import login_user_local
            return login_user_local(email, password)
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def local_change_password(self, email, old_password, new_password):
        """Cambia la contraseña por defecto del usuario."""
        try:
            from config.local_auth import change_password_local
            return change_password_local(email, old_password, new_password)
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def navigate_to_app(self):
        """Navega a la interfaz principal del dashboard."""
        import threading
        threading.Timer(0.05, self.ui._show_app_window).start()
        return {"ok": True}

    def on_login_success(self, user):
        """Llamado desde login.html cuando el usuario inicia sesión correctamente.

        Guarda la sesión localmente y navega a la interfaz principal.
        `user` incluye: uid, email, name, photoURL, plan, provider.
        """
        try:
            if not isinstance(user, dict) or not str(user.get("uid") or "").strip():
                return {"ok": False, "error": "Datos de sesión inválidos."}

            # Nunca confiar en el plan enviado por una página del navegador.
            # La sesión externa comienza en Free y sólo se eleva tras verificar
            # el token contra el proyecto configurado por el dueño.
            external_user = dict(user)
            external_user["plan"] = "Free"
            refresh_token = str(external_user.get("refreshToken") or "").strip()
            if refresh_token:
                try:
                    from config.firebase_plan import fetch_plan
                    verified = fetch_plan(str(external_user.get("uid") or ""), refresh_token)
                    if verified.get("ok"):
                        external_user["plan"] = verified.get("plan", "Free")
                        external_user["refreshToken"] = verified.get("refresh_token", refresh_token)
                        external_user["nextRenewal"] = verified.get("next_renewal", "")
                        external_user["billingCycle"] = verified.get("billing_cycle", "")
                        external_user["modules"] = verified.get("modules", [])
                        external_user["moduleFeatures"] = verified.get("module_features", [])
                except Exception:
                    pass

            from config.session import save_session
            saved = save_session(external_user)
            if not isinstance(saved, dict) or saved.get("error") or not saved.get("uid"):
                return {"ok": False, "error": (saved or {}).get("error", "No se pudo guardar la sesión.")}
            import threading
            threading.Timer(0.05, self.ui._show_app_window).start()
            return {"ok": True}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    # ---- Reconocimiento Facial ----

    def face_detect_presence(self):
        """Detecta si hay una persona frente a la cámara (Nivel 1)."""
        try:
            from actions.face_identifier import get_face_system
            system = get_face_system()
            return system.detect_presence()
        except Exception as e:
            return {"ok": False, "error": str(e), "detected": False}

    def face_identify(self, tolerance=None):
        """Intenta identificar al usuario facialmente (Nivel 2)."""
        try:
            from actions.face_identifier import get_face_system
            cfg_path = _config_dir() / "api_keys.json"
            cfg = json.loads(cfg_path.read_text(encoding="utf-8")) if cfg_path.exists() else {}
            if not bool(cfg.get("face_enabled", True)):
                return {"ok": True, "identified": False, "disabled": True, "message": "Reconocimiento facial desactivado."}
            system = get_face_system()
            tol = float(tolerance) if tolerance is not None else None
            result = system.identify_user(tolerance=tol)
            threshold = max(60, min(int(cfg.get("face_threshold", 85)), 95))
            if result.get("identified") and float(result.get("confidence", 0)) < threshold:
                result["identified"] = False
                result["message"] = f"Confianza {result.get('confidence', 0)}%, inferior al umbral configurado de {threshold}%."
            result["required_confidence"] = threshold
            return result
        except Exception as e:
            return {"ok": False, "error": str(e), "identified": False}

    def face_register(self, uid="", name="", email=""):
        """Registra el rostro del usuario (captura 5 fotos)."""
        try:
            from config.session import load_session
            session = load_session()
            if not session:
                return {"ok": False, "error": "Debes haber iniciado sesión para registrar tu rostro."}
            uid = str(session.get("uid") or "").strip()
            name = str(session.get("name") or name or "Usuario").strip()
            email = str(session.get("email") or email or "").strip()
            if not uid:
                return {"ok": False, "error": "La sesión no contiene un usuario válido."}
            from actions.face_identifier import get_face_system
            system = get_face_system()
            return system.register_face(uid, name, email)
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def face_get_preview(self):
        """Retorna un frame de la webcam en base64 para preview."""
        try:
            from actions.face_identifier import get_face_system
            system = get_face_system()
            return system.get_camera_preview()
        except Exception as e:
            return {"ok": False, "image": "", "error": str(e)}

    def face_get_status(self):
        """Retorna el estado del sistema facial (cámara, usuarios registrados, libs)."""
        try:
            from actions.face_identifier import get_face_system
            system = get_face_system()
            return system.get_status()
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def face_delete_user(self, uid):
        """Elimina el rostro de un usuario de la base de datos."""
        try:
            from actions.face_identifier import get_face_system
            system = get_face_system()
            return system.delete_face(uid)
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def face_cleanup(self):
        """Libera la cámara y recursos faciales."""
        try:
            from actions.face_identifier import get_face_system
            system = get_face_system()
            system.cleanup()
            return {"ok": True}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    # ---- Integración con Obsidian (Segundo Cerebro) ----

    # ---- Identidad vocal y acceso root ----

    def speaker_guard_status(self):
        try:
            from actions.speaker_guard import get_speaker_guard
            return get_speaker_guard().status()
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def speaker_guard_set_enabled(self, enabled=False):
        try:
            from actions.speaker_guard import get_speaker_guard
            return get_speaker_guard().set_enabled(bool(enabled))
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def speaker_guard_set_threshold(self, threshold=0.74):
        try:
            from actions.speaker_guard import get_speaker_guard
            return get_speaker_guard().set_threshold(float(threshold))
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def speaker_guard_set_root_password(self, password=""):
        try:
            from actions.speaker_guard import get_speaker_guard
            return get_speaker_guard().set_root_password(str(password or ""))
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def speaker_guard_unlock_root(self, password=""):
        try:
            from actions.speaker_guard import get_speaker_guard
            return get_speaker_guard().unlock_root(str(password or ""))
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def speaker_guard_enroll(self):
        try:
            from config.session import load_session
            session = load_session()
            if not session or not str(session.get("uid") or "").strip():
                return {"ok": False, "error": "Debes iniciar sesion para registrar tu voz."}
            from actions.speaker_guard import get_speaker_guard
            return get_speaker_guard().enroll_from_microphone(
                str(session.get("uid")), str(session.get("name") or "Usuario"),
                str(session.get("email") or "")
            )
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def speaker_guard_verify_now(self):
        try:
            from actions.speaker_guard import get_speaker_guard
            return get_speaker_guard().verify_from_microphone()
        except Exception as e:
            return {"ok": False, "recognized": False, "error": str(e)}

    def speaker_guard_delete_current(self):
        try:
            from config.session import load_session
            session = load_session() or {}
            uid = str(session.get("uid") or "").strip()
            if not uid:
                return {"ok": False, "error": "No hay una sesion valida."}
            from actions.speaker_guard import get_speaker_guard
            return get_speaker_guard().delete_profile(uid)
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def obsidian_get_config(self):
        if not _feature_enabled("obsidian"):
            return _license_denied("obsidian")
        """Obtiene la configuración actual del Vault de Obsidian."""
        try:
            from actions.obsidian_brain import load_obsidian_config, get_vault_dir
            cfg = load_obsidian_config()
            cfg["active_vault"] = str(get_vault_dir())
            return {"ok": True, "config": cfg}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def obsidian_set_config(self, vault_path, auto_sync=True):
        if not _feature_enabled("obsidian"):
            return _license_denied("obsidian")
        """Guarda la configuración del Vault de Obsidian."""
        try:
            from actions.obsidian_brain import save_obsidian_config, ensure_vault_structure
            cfg = {"vault_path": str(vault_path).strip(), "auto_sync": bool(auto_sync)}
            save_obsidian_config(cfg)
            ensure_vault_structure()
            return {"ok": True}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def obsidian_get_stats(self):
        if not _feature_enabled("obsidian"):
            return _license_denied("obsidian")
        """Devuelve las estadísticas del Vault de Obsidian."""
        try:
            from actions.obsidian_brain import get_vault_stats
            return get_vault_stats()
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def obsidian_search(self, query="", tag="", folder=""):
        if not _feature_enabled("obsidian"):
            return _license_denied("obsidian")
        """Busca notas dentro del Vault de Obsidian."""
        try:
            from actions.obsidian_brain import search_vault
            results = search_vault(query=str(query), tag=str(tag), folder=str(folder))
            return {"ok": True, "results": results}
        except Exception as e:
            return {"ok": False, "error": str(e), "results": []}

    def obsidian_create_note(self, title, content, folder="03-Conocimiento", tags=None):
        if not _feature_enabled("obsidian"):
            return _license_denied("obsidian")
        """Crea una nota en el Vault de Obsidian."""
        try:
            from actions.obsidian_brain import create_or_update_note
            t_list = tags if isinstance(tags, list) else []
            res = create_or_update_note(title=str(title), content=str(content), folder=str(folder), tags=t_list)
            return res
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def obsidian_open_vault(self):
        if not _feature_enabled("obsidian"):
            return _license_denied("obsidian")
        """Abre la carpeta del Vault de Obsidian en el Explorador."""
        try:
            from actions.obsidian_brain import open_obsidian_vault
            return open_obsidian_vault()
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def obsidian_sync_memory(self):
        if not _feature_enabled("obsidian"):
            return _license_denied("obsidian")
        """Sincroniza la memoria de CYRA con el Vault de Obsidian."""
        try:
            from actions.obsidian_brain import sync_memory_to_obsidian
            return sync_memory_to_obsidian()
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def get_new_features(self):
        """Retorna las nuevas capacidades pendientes de anuncio.

        Usado por el frontend para mostrar una notificación visual
        cuando no hay sesión de audio activa.
        Retorna: {ok, pending: [{id, title, description, version, date}], count}
        """
        try:
            from core.feature_announcer import get_pending_features
            features = get_pending_features()
            return {
                "ok": True,
                "pending": features,
                "count": len(features),
                "has_new": len(features) > 0,
            }
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def dismiss_new_features(self):
        """Marca todas las features pendientes como anunciadas (descartarlas manualmente).

        Llámalo cuando el usuario cierra la notificación sin iniciar el audio.
        """
        try:
            from core.feature_announcer import get_pending_ids, mark_features_announced
            ids = get_pending_ids()
            if ids:
                mark_features_announced(ids)
            return {"ok": True, "dismissed": ids}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def face_auto_login(self, uid):
        """Auto-login tras reconocimiento facial exitoso.

        Carga la sesión del usuario identificado y navega a la app.
        """
        try:
            from config.local_auth import _load_users
            users = _load_users()

            # Buscar el usuario por UID
            target_user = None
            for email, udata in users.items():
                if udata.get("uid") == uid:
                    target_user = udata
                    break

            if not target_user:
                return {"ok": False, "error": "Usuario no encontrado en el sistema."}

            # Crear sesión
            from config.session import save_session
            from config.plans import normalize_plan
            session_data = {
                "uid": target_user["uid"],
                "email": target_user.get("email", ""),
                "name": target_user.get("name", ""),
                "plan": normalize_plan(target_user.get("plan", "Free")),
                "provider": "face_recognition",
            }
            saved = save_session(session_data)
            if not isinstance(saved, dict) or saved.get("error"):
                return {"ok": False, "error": saved.get("error", "Error guardando sesión.")}

            # Limpiar cámara antes de navegar
            try:
                from actions.face_identifier import get_face_system
                get_face_system().cleanup()
            except Exception:
                pass

            import threading
            threading.Timer(0.05, self.ui._show_app_window).start()
            return {"ok": True, "name": target_user.get("name", "")}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def start_browser_login(self, provider):
        """Inicia sesión con Google/GitHub abriendo el NAVEGADOR del sistema.

        Igual que la conexión de Gmail/Calendar: se abre el navegador por
        defecto, el usuario elige su cuenta ahí, y al terminar la sesión se
        entrega de vuelta a la app mediante un servidor local. Cuando llega,
        se guarda la sesión y se navega a la interfaz principal.
        """
        try:
            from config.auth_server import start_auth_login

            def _on_success(user):
                # Reutiliza el mismo flujo que el login por correo.
                self.on_login_success(user)

            def _on_error(mensaje):
                # Reactivar la pantalla de login para reintentar.
                import json as _json
                safe = _json.dumps(str(mensaje or "No se pudo iniciar sesión."))
                self._eval_js(
                    "if(window._authLoginError) window._authLoginError(" + safe + ");"
                )

            return start_auth_login(str(provider or "google"), _on_success, _on_error)
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def get_login_status(self):
        """Consultado por la pantalla de login (polling) para saber si el login
        por navegador terminó. Devuelve status: pending|success|error|idle."""
        try:
            from config.auth_server import get_auth_status
            return get_auth_status()
        except Exception as e:
            return {"status": "error", "error": str(e)}

    def get_session(self):
        """Devuelve la sesión actual + features del plan (para gating de UI)."""
        try:
            from config.session import load_session
            from config.plans import (
                features_for_plan, plan_display_name, sidebar_hidden_ids, all_sidebar_ids,
            )
            sess = load_session()
            if not sess:
                return {"ok": False, "logged_in": False}
            plan = _installed_plan()
            return {
                "ok": True,
                "logged_in": True,
                "user": sess,
                "uid": sess.get("uid", ""),
                "email": sess.get("email", ""),
                "name": sess.get("name", ""),
                "photoURL": sess.get("photoURL", ""),
                "provider": sess.get("provider", ""),
                "must_change_password": bool(sess.get("must_change_password", False)),
                "plan": plan,
                "plan_name": plan_display_name(plan),
                "features": features_for_plan(plan),
                "hidden_sidebar_ids": sidebar_hidden_ids(plan),
                "all_sidebar_ids": all_sidebar_ids(),
                "next_renewal": sess.get("nextRenewal", ""),
                "billing_cycle": sess.get("billingCycle", ""),
            }
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def refresh_plan(self):
        """Devuelve el plan efectivo de la sesión local."""
        try:
            from config.session import load_session
            from config.plans import features_for_plan, plan_display_name, sidebar_hidden_ids, all_sidebar_ids, normalize_plan
            sess = load_session()
            if not sess:
                return {"ok": False, "logged_in": False}
            plan = _installed_plan()
            return {
                "ok": True, "logged_in": True, "verified": True, "changed": False,
                "plan": plan, "plan_name": plan_display_name(plan),
                "features": features_for_plan(plan), "hidden_sidebar_ids": sidebar_hidden_ids(plan),
                "all_sidebar_ids": all_sidebar_ids(), "next_renewal": sess.get("nextRenewal", ""),
                "billing_cycle": sess.get("billingCycle", ""),
            }
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def obsidian_import_ai_notebook(self, data_url, filename, source_type="notebooklm"):
        if not _feature_enabled("obsidian"):
            return _license_denied("obsidian")
        """Importa una exportación de NotebookLM/Gemini al Vault local."""
        try:
            from actions.knowledge_importer import import_ai_notebook
            return import_ai_notebook(str(data_url), str(filename), str(source_type))
        except Exception as e:
            return {"ok": False, "error": str(e)}

    # ---- Centro multimedia local ----

    def media_get_library(self):
        try:
            from actions.media_center import list_sources
            return list_sources()
        except Exception as e:
            return {"ok": False, "error": str(e), "sources": []}

    def media_discover_nearby(self, force=False):
        try:
            from actions.media_center import discover_nearby_radios
            return discover_nearby_radios(bool(force))
        except Exception as e:
            return {"ok": False, "error": str(e), "sources": []}

    def media_add_source(self, source):
        try:
            from actions.media_center import add_discovered_source, add_source
            if not isinstance(source, dict):
                return {"ok": False, "error": "Fuente inválida."}
            if source.get("nearby") or source.get("id"):
                return add_discovered_source(source)
            return add_source(source.get("name", ""), source.get("url", ""), source.get("kind", "stream"), source.get("city", ""), source.get("country", ""))
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def media_search_sources(self, query="", kind="all", limit=30):
        try:
            from actions.media_center import search_media_sources
            return search_media_sources(str(query or ""), str(kind or "all"), int(limit or 30))
        except Exception as e:
            return {"ok": False, "error": str(e), "sources": []}

    def media_delete_source(self, source_id):
        try:
            from actions.media_center import delete_source
            return delete_source(str(source_id))
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def get_license_status(self):
        try:
            from config.session import load_session
            from config.license_manager import status
            return status(load_session() or {})
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def get_plan_catalog(self):
        """Información comercial que CYRA puede explicar sin consultar servicios pagos."""
        try:
            from config.plans import plan_catalog
            return {"ok": True, "plans": plan_catalog()}
        except Exception as e:
            return {"ok": False, "plans": {}, "error": str(e)}

    def activate_license(self, license_key="", requested_plan="Free"):
        try:
            from config.session import load_session
            from config.license_manager import activate
            session = load_session()
            if not session:
                return {"ok": False, "error": "Debe iniciar sesión antes de activar una licencia."}
            return activate(str(license_key or ""), str(requested_plan or "Free"), session)
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def acerca_identity(self):
        try:
            from core.acerca_db import identity
            return identity()
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def acerca_submit_report(self, tipo="", asunto="", mensaje=""):
        try:
            from core.acerca_db import submit_report
            return submit_report(str(tipo or ""), str(asunto or ""), str(mensaje or ""))
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def acerca_license_info(self):
        try:
            from core.acerca_db import license_info
            return license_info()
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def acerca_motor_status(self, task_type="chat"):
        """Diagnóstico del conmutador de modelos.

        Devuelve la cadena priorizada con el estado vivo de cada candidato
        para que el panel "Motor de IA" en Acerca de muestre qué modelos
        están disponibles y cuáles fallaron.
        """
        try:
            from core.ai_router import select_fallback_chain, _resolve_openrouter_endpoint
            from core.ai_router import _get_config as _router_cfg
            cfg = _router_cfg()
            chain = select_fallback_chain(cfg, str(task_type or "chat"))
            items = []
            for item in chain:
                items.append({
                    "id": item.get("id"),
                    "display": item.get("display_name") or item.get("id"),
                    "provider": item.get("provider"),
                    "available": bool(item.get("available")),
                    "free": bool(item.get("free_tier")),
                    "local": bool(item.get("is_local")),
                    "capability": int(item.get("capability") or 0),
                    "score": float(item.get("score") or 0),
                })
            endpoint = _resolve_openrouter_endpoint(cfg)
            return {
                "ok": True,
                "chain": items,
                "primary": items[0]["id"] if items else None,
                "openrouter_local": bool(endpoint),
                "openrouter_endpoint": (endpoint or {}).get("name"),
                "openrouter_base_url": (endpoint or {}).get("base_url"),
                "auto_routing": bool(cfg.get("auto_model_routing", True)),
            }
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def acerca_terms_status(self):
        try:
            from core.acerca_db import terms_status
            return terms_status()
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def acerca_accept_terms(self, version=""):
        try:
            from core.acerca_db import accept_terms
            return accept_terms(str(version or ""))
        except Exception as e:
            return {"ok": False, "error": str(e)}

    # ---- Hermes3D — Oficina / Mapa 3D de Agentes ----

    def open_hermes3d(self, path="/office", port=3000):
        """Abre la oficina 3D de agentes en ventana nueva de pywebview o navegador como fallback."""
        try:
            from actions.hermes3d_service import hermes3d_enabled, start_hermes3d_server, get_hermes3d_url
            if not hermes3d_enabled():
                return {"ok": False, "disabled": True, "message": "El mapa 3D de agentes está desactivado temporalmente."}
            start_hermes3d_server(web_port=int(port or 3000))
            url = get_hermes3d_url(path=str(path or "/office"), port=int(port or 3000))
            # Intentar abrir en ventana secundaria de pywebview
            try:
                import webview
                win = webview.create_window(
                    "Hermes3D — Mapa de Agentes",
                    url=url,
                    width=1400,
                    height=900,
                    frameless=False,
                )
                return {"ok": True, "url": url, "via": "window"}
            except Exception:
                import webbrowser
                webbrowser.open(url)
                return {"ok": True, "url": url, "via": "browser"}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def get_hermes3d_status(self, port=3000):
        """Verifica si el servidor 3D está activo."""
        try:
            from actions.hermes3d_service import is_hermes3d_running, get_hermes3d_url
            running = is_hermes3d_running(web_port=int(port or 3000))
            return {"ok": True, "running": running, "url": get_hermes3d_url(port=int(port or 3000))}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def start_hermes3d(self, port=3000):
        """Inicia el servidor Hermes3D en background y devuelve la URL cuando está listo."""
        try:
            from actions.hermes3d_service import start_hermes3d_server
            return start_hermes3d_server(web_port=int(port or 3000))
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def agent_city_snapshot(self):
        if not _feature_enabled("agents"):
            return _license_denied("agents")
        """Resumen local; la federación entre usuarios permanece desactivada."""
        try:
            base_dir = _data_dir()
            agents_dir, core_dir, actions_dir = base_dir / "agent", base_dir / "core", base_dir / "actions"
            agents = len([p for p in agents_dir.rglob("*.py") if p.name != "__init__.py"]) if agents_dir.exists() else 0
            skills = len([p for p in core_dir.rglob("*.py") if "skill" in p.name.lower()]) if core_dir.exists() else 0
            skills += len(list((base_dir / "config" / "skills").glob("*/SKILL.md")))
            flows = len([p for p in actions_dir.glob("*.py") if p.name != "__init__.py"]) if actions_dir.exists() else 0
            return {"ok": True, "agents": agents, "skills": skills, "flows": flows, "federation": False}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def cognitive_building_snapshot(self):
        if not _feature_enabled("building"):
            return _license_denied("building")
        """Plano operativo local de CYRA TECHNOLOGY."""
        try:
            from agent.cognitive_building import building_snapshot
            return building_snapshot()
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def cognitive_building_rename_agent(self, agent_id, display_name):
        if not _feature_enabled("agents"):
            return _license_denied("agents")
        """Edita el nombre visible sin cambiar permisos ni identidad técnica."""
        try:
            from agent.cognitive_building import rename_agent
            return rename_agent(str(agent_id or ""), str(display_name or ""))
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def cognitive_building_update_floor(self, floor_id, design):
        if not _feature_enabled("building_editor"):
            return _license_denied("building_editor")
        """Personaliza colores y estilo de un piso conservando la plantilla segura."""
        try:
            from agent.cognitive_building import update_floor_design
            return update_floor_design(str(floor_id or ""), design if isinstance(design, dict) else {})
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def cognitive_building_update_office(self, agent_id, design):
        if not _feature_enabled("building_editor"):
            return _license_denied("building_editor")
        """Personaliza la oficina de un agente sin modificar sus permisos."""
        try:
            from agent.cognitive_building import update_office_design
            return update_office_design(str(agent_id or ""), design if isinstance(design, dict) else {})
        except Exception as e:
            return {"ok": False, "error": str(e)}

    # ── Oficinas del Edificio Cognitivo: encargos y conversación ──

    def office_conversation(self, agent_id):
        """Últimos mensajes del hilo documentado del agente (historial en Obsidian)."""
        try:
            from agent.office_chat import conversation, thread_path
            return {"ok": True, "messages": conversation(str(agent_id or "")), "thread": thread_path(str(agent_id or ""))}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def office_send(self, agent_id, message):
        """Persist context and dispatch only explicitly implemented office tools."""
        from agent.office_runtime import send_message
        return send_message(str(agent_id or '').strip(),str(message or '').strip())

    def office_complete_task(self, agent_id):
        """Marca la tarea del agente como completada; la oficina vuelve a dormir."""
        try:
            from agent.office_chat import complete_task
            return complete_task(str(agent_id or ""))
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def get_agents_hud_status(self):
        from core.dashboard_state import agents_snapshot
        return agents_snapshot()

    def get_qa_board_state(self):
        from memory import qa_board
        return {"ok": True, "entries": qa_board.get_board_entries(limit=60)}

    def whatsapp_agent_summarize(self, group_name="general", search_web=True):
        """Ejecuta el agente de WhatsApp para resumir un grupo y buscar en la web si es necesario."""
        try:
            from actions.whatsapp_agent import get_whatsapp_agent
            agent = get_whatsapp_agent()
            res = agent.summarize_group_chat(group_name=group_name, search_web_if_needed=bool(search_web))
            return res
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def audio_agent_transcribe(self, file_path):
        """Ejecuta el agente de transcripción sobre un archivo de audio."""
        try:
            from actions.audio_transcriber_agent import get_audio_transcriber
            agent = get_audio_transcriber()
            return agent.transcribe_audio_file(str(file_path or ""))
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def get_audio_diagnostics(self):
        """Diagnóstico de dispositivos de audio y micrófono del sistema."""
        try:
            import pyaudio
            p = pyaudio.PyAudio()
            devices = []
            default_input = None
            default_output = None
            try:
                default_input = p.get_default_input_device_info().get("name")
            except Exception:
                pass
            try:
                default_output = p.get_default_output_device_info().get("name")
            except Exception:
                pass

            for i in range(p.get_device_count()):
                try:
                    info = p.get_device_info_by_index(i)
                    devices.append({
                        "index": i,
                        "name": info.get("name"),
                        "maxInputChannels": info.get("maxInputChannels", 0),
                        "maxOutputChannels": info.get("maxOutputChannels", 0),
                        "defaultSampleRate": info.get("defaultSampleRate", 44100),
                    })
                except Exception:
                    continue
            p.terminate()
            return {
                "ok": True,
                "default_input": default_input,
                "default_output": default_output,
                "devices": devices,
            }
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def agent_create(self, name="", office="", prompt="", floor_level=1):
        """Crea un agente personalizado con su propio prompt en el Edificio Cognitivo."""
        try:
            from agent.cognitive_building import create_custom_agent
            return create_custom_agent(name, office, prompt, floor_level)
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def agent_delete(self, agent_id=""):
        """Elimina un agente personalizado (los integrados no se eliminan)."""
        try:
            from agent.cognitive_building import delete_custom_agent
            return delete_custom_agent(agent_id)
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def comfyui_status(self):
        """Estado del motor visual compartido por CYRA y Hermes."""
        try:
            from actions.comfyui_bridge import comfyui_status
            return comfyui_status()
        except Exception as e:
            return {"ok": False, "api_online": False, "error": str(e)}

    def comfyui_open_desktop(self):
        """Abre ComfyUI Desktop; la generación sigue usando su API local."""
        try:
            from actions.comfyui_bridge import open_comfyui_desktop
            return open_comfyui_desktop()
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def generated_images_list(self, limit=120):
        """Lista únicamente imágenes generadas en carpetas locales autorizadas.
        Devuelve miniaturas base64 para evitar restricciones de file:// en pywebview."""
        import base64
        try:
            maximum = max(1, min(int(limit or 120), 300))
            extensions = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}
            rows = []
            sources = []
            seen_paths = set()

            # Mapa de extensión → mime type
            _mime = {
                ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
                ".webp": "image/webp", ".gif": "image/gif", ".bmp": "image/bmp",
            }

            def _make_thumbnail_b64(path_obj, max_px=200):
                """Genera miniatura base64 usando Pillow; fallback a imagen completa si es pequeña."""
                try:
                    from PIL import Image
                    import io
                    with Image.open(path_obj) as im:
                        im.thumbnail((max_px, max_px), Image.LANCZOS)
                        buf = io.BytesIO()
                        fmt = "PNG" if path_obj.suffix.lower() == ".png" else "JPEG"
                        im.save(buf, format=fmt)
                        raw = buf.getvalue()
                    mime = "image/png" if fmt == "PNG" else "image/jpeg"
                    return f"data:{mime};base64,{base64.b64encode(raw).decode()}"
                except Exception:
                    # Fallback: leer la imagen completa como base64
                    try:
                        mime = _mime.get(path_obj.suffix.lower(), "image/png")
                        raw = path_obj.read_bytes()
                        return f"data:{mime};base64,{base64.b64encode(raw).decode()}"
                    except Exception:
                        return ""

            for label, root in _generated_image_roots():
                if not root.is_dir():
                    continue
                sources.append(label)
                try:
                    files = root.rglob("*")
                    for path in files:
                        try:
                            if not path.is_file() or path.suffix.lower() not in extensions:
                                continue
                            resolved_str = str(path.resolve()).lower()
                            if resolved_str in seen_paths:
                                continue
                            seen_paths.add(resolved_str)
                            stat = path.stat()
                            size = int(stat.st_size)
                            if size >= 1024 * 1024:
                                size_label = f"{size / (1024 * 1024):.1f} MB"
                            else:
                                size_label = f"{max(1, round(size / 1024))} KB"
                            thumb = _make_thumbnail_b64(path, max_px=200)
                            prompt_text = ""
                            try:
                                from PIL import Image
                                with Image.open(path) as source_image:
                                    workflow_raw = source_image.info.get("prompt", "")
                                workflow = json.loads(workflow_raw) if isinstance(workflow_raw, str) and workflow_raw else workflow_raw
                                if isinstance(workflow, dict):
                                    prompt_text = str((((workflow.get("4") or {}).get("inputs") or {}).get("text") or ""))
                            except Exception:
                                prompt_text = ""
                            rows.append({
                                "name": path.name,
                                "path": str(path.resolve()),
                                "url": thumb,          # data: URI — funciona en pywebview
                                "source": label,
                                "modified_at": int(stat.st_mtime * 1000),
                                "size": size,
                                "size_label": size_label,
                                "prompt": prompt_text,
                            })
                        except (OSError, PermissionError):
                            continue
                except (OSError, PermissionError):
                    continue
            rows.sort(key=lambda item: item["modified_at"], reverse=True)
            return {"ok": True, "images": rows[:maximum], "sources": sources, "storage_dir": str(_selected_generated_storage())}
        except Exception as e:
            return {"ok": False, "images": [], "sources": [], "error": str(e)}

    def generated_videos_list(self, limit=120):
        """Lista Reels y videos creados dentro de las carpetas locales autorizadas."""
        try:
            maximum = max(1, min(int(limit or 120), 300))
            extensions = {".mp4", ".mov", ".m4v", ".webm"}
            rows = []
            sources = []
            seen_paths = set()
            for label, root in _generated_image_roots():
                if not root.is_dir():
                    continue
                source_used = False
                try:
                    for path in root.rglob("*"):
                        try:
                            if not path.is_file() or path.suffix.lower() not in extensions:
                                continue
                            resolved = path.resolve()
                            resolved_key = os.path.normcase(str(resolved))
                            if resolved_key in seen_paths:
                                continue
                            seen_paths.add(resolved_key)
                            source_used = True
                            stat = path.stat()
                            size = int(stat.st_size)
                            size_label = f"{size / (1024 * 1024):.1f} MB" if size >= 1024 * 1024 else f"{max(1, round(size / 1024))} KB"
                            prompt_text = ""
                            narration_text = ""
                            sidecar = path.with_suffix(path.suffix + ".json")
                            if sidecar.is_file():
                                try:
                                    metadata = json.loads(sidecar.read_text(encoding="utf-8"))
                                    prompt_text = str(metadata.get("prompt") or "")
                                    narration_text = str(metadata.get("narration_text") or "")
                                except (OSError, ValueError, TypeError):
                                    pass
                            rows.append({
                                "kind": "video",
                                "name": path.name,
                                "path": str(resolved),
                                "url": resolved.as_uri(),
                                "source": label,
                                "modified_at": int(stat.st_mtime * 1000),
                                "size": size,
                                "size_label": size_label,
                                "prompt": prompt_text,
                                "narration_text": narration_text,
                            })
                        except (OSError, PermissionError):
                            continue
                except (OSError, PermissionError):
                    continue
                if source_used:
                    sources.append(label)
            rows.sort(key=lambda item: item["modified_at"], reverse=True)
            return {"ok": True, "videos": rows[:maximum], "sources": sources, "storage_dir": str(_selected_generated_storage() / "Reels")}
        except Exception as e:
            return {"ok": False, "videos": [], "sources": [], "error": str(e)}

    def generated_images_storage_get(self):
        """Devuelve la carpeta principal elegida para nuevas imágenes."""
        selected = _selected_generated_storage()
        return {"ok": True, "storage_dir": str(selected), "exists": selected.is_dir()}

    def generated_images_storage_open(self):
        """Abre la carpeta principal de almacenamiento, no una imagen concreta."""
        try:
            selected = _selected_generated_storage()
            selected.mkdir(parents=True, exist_ok=True)
            os.startfile(str(selected))  # type: ignore[attr-defined]
            return {"ok": True, "storage_dir": str(selected)}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def generated_images_storage_choose(self):
        """Muestra el selector nativo y recuerda dónde guardar nuevas imágenes."""
        try:
            window = getattr(self.ui, "_window", None)
            if window is None:
                return {"ok": False, "error": "La ventana de CYRA todavía no está disponible."}
            selected = window.create_file_dialog(
                webview.FOLDER_DIALOG,
                directory=str(_selected_generated_storage()),
            )
            if not selected:
                return {"ok": False, "cancelled": True}
            path_value = selected[0] if isinstance(selected, (list, tuple)) else selected
            from actions.comfyui_bridge import set_generated_storage_dir
            return set_generated_storage_dir(str(path_value))
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def generated_image_load_full(self, path):
        """Carga la imagen completa en base64 para el panel de preview."""
        import base64
        _mime = {
            ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
            ".webp": "image/webp", ".gif": "image/gif", ".bmp": "image/bmp",
        }
        try:
            image, error = _authorized_generated_image(path)
            if not image:
                return {"ok": False, "error": error}
            mime = _mime.get(image.suffix.lower(), "image/png")
            raw = image.read_bytes()
            data_uri = f"data:{mime};base64,{base64.b64encode(raw).decode()}"
            return {"ok": True, "url": data_uri}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def generated_media_get_url(self, path):
        """Entrega una URL local segura para previsualizar imágenes o MP4 generados."""
        media, error = _authorized_generated_media(path)
        if not media:
            return {"ok": False, "error": error}
        return {"ok": True, "url": media.as_uri(), "kind": "video" if media.suffix.lower() in {".mp4", ".mov", ".m4v", ".webm"} else "image"}

    def generated_media_open(self, path):
        media, error = _authorized_generated_media(path)
        if not media:
            return {"ok": False, "error": error}
        try:
            os.startfile(str(media))  # type: ignore[attr-defined]
            return {"ok": True}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def generated_media_reveal(self, path):
        media, error = _authorized_generated_media(path)
        if not media:
            return {"ok": False, "error": error}
        try:
            import subprocess
            subprocess.Popen(["explorer", "/select,", str(media)])
            return {"ok": True}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def generated_media_delete(self, path):
        """Mueve una imagen o Reel autorizado a la papelera recuperable de CYRA."""
        media, error = _authorized_generated_media(path)
        if not media:
            return {"ok": False, "error": error}
        try:
            trash = _data_dir() / "trash" / ("generated_videos" if media.suffix.lower() in {".mp4", ".mov", ".m4v", ".webm"} else "generated_images")
            trash.mkdir(parents=True, exist_ok=True)
            destination = trash / media.name
            counter = 1
            while destination.exists():
                destination = trash / f"{media.stem}-{counter}{media.suffix}"
                counter += 1
            shutil.move(str(media), str(destination))
            sidecar = media.with_suffix(media.suffix + ".json")
            if sidecar.is_file():
                shutil.move(str(sidecar), str(destination.with_suffix(destination.suffix + ".json")))
            return {"ok": True, "recoverable": True, "trash_path": str(destination)}
        except Exception as e:
            return {"ok": False, "error": str(e)}


    def generated_image_open(self, path):
        image, error = _authorized_generated_image(path)
        if not image:
            return {"ok": False, "error": error}
        try:
            os.startfile(str(image))  # type: ignore[attr-defined]
            return {"ok": True}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def generated_image_reveal(self, path):
        image, error = _authorized_generated_image(path)
        if not image:
            return {"ok": False, "error": error}
        try:
            import subprocess
            subprocess.Popen(["explorer", "/select,", str(image)])
            return {"ok": True}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def generated_image_delete(self, path):
        """Mueve una imagen autorizada a la papelera recuperable de CYRA."""
        image, error = _authorized_generated_image(path)
        if not image:
            return {"ok": False, "error": error}
        try:
            trash = _data_dir() / "trash" / "generated_images"
            trash.mkdir(parents=True, exist_ok=True)
            destination = trash / image.name
            counter = 1
            while destination.exists():
                destination = trash / f"{image.stem}-{counter}{image.suffix}"
                counter += 1
            shutil.move(str(image), str(destination))
            return {"ok": True, "recoverable": True, "trash_path": str(destination)}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def generated_image_pick_reference(self):
        """Selector nativo: elige una imagen creada en otro lugar y la anexa como referencia."""
        try:
            window = getattr(self.ui, "_window", None)
            if window is None:
                return {"ok": False, "error": "La ventana de CYRA todavía no está disponible."}
            selected = window.create_file_dialog(
                webview.OPEN_DIALOG,
                directory=str(Path.home()),
                file_types=("Imágenes (*.png;*.jpg;*.jpeg;*.webp)",),
            )
            if not selected:
                return {"ok": False, "cancelled": True}
            path_value = selected[0] if isinstance(selected, (list, tuple)) else selected
            from actions.comfyui_bridge import import_reference_image
            imported = import_reference_image(str(path_value))
            if not imported.get("ok"):
                return imported
            import base64
            import io
            from PIL import Image
            with Image.open(imported["path"]) as thumb_source:
                thumb_source.thumbnail((240, 240), Image.LANCZOS)
                buffer = io.BytesIO()
                thumb_source.save(buffer, format="PNG")
                thumbnail = f"data:image/png;base64,{base64.b64encode(buffer.getvalue()).decode()}"
            return {**imported, "thumbnail": thumbnail}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def generated_image_create(self, parameters):
        """Crea una imagen desde el panel: prompt, tamaño, motor local y referencia opcional."""
        try:
            from actions.image_generation import image_generation
            payload = parameters if isinstance(parameters, dict) else {}
            return image_generation(payload, player=self.ui)
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def mobile_companion_start(self):
        if not _feature_enabled("mobile_companion"):
            return _license_denied("mobile_companion")
        """Inicia el compañero móvil local y lo enlaza con el canal de texto de CYRA."""
        try:
            from actions.mobile_companion import start_mobile_companion
            return start_mobile_companion(self.ui.on_text_command)
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def mobile_companion_status(self):
        if not _feature_enabled("mobile_companion"):
            return _license_denied("mobile_companion")
        try:
            from actions.mobile_companion import mobile_companion_status
            return mobile_companion_status()
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def mobile_companion_qr(self):
        if not _feature_enabled("mobile_companion"):
            return _license_denied("mobile_companion")
        """QR de descarga/vinculación: escanearlo abre CYRA Mobile con el token ya cargado."""
        try:
            from actions.mobile_companion import mobile_companion_qr_svg, mobile_companion_pair_url
            return {"ok": True, "qr_svg": mobile_companion_qr_svg(), "pair_url": mobile_companion_pair_url()}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def installer_requirements_scan(self):
        """Inventario de requisitos; nunca instala ni descarga automáticamente."""
        try:
            from config.system_requirements import scan_requirements
            return scan_requirements()
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def instagram_get_settings(self):
        if not _feature_enabled("instagram_drafts"):
            return _license_denied("instagram_drafts")
        try:
            from actions.social_media import get_instagram_config
            result = get_instagram_config()
            try:
                from actions.hermes_connector import hermes_status
                result["hermes"] = hermes_status()
            except Exception as exc:
                result["hermes"] = {"status": "offline", "error": str(exc)}
            return result
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def instagram_save_settings(self, values):
        if not _feature_enabled("instagram_drafts"):
            return _license_denied("instagram_drafts")
        try:
            from actions.social_media import save_instagram_config
            if not isinstance(values, dict):
                return {"ok": False, "error": "Configuración de Instagram inválida."}
            result = save_instagram_config(values)
            _sync_config_to_internal(_config_dir() / "api_keys.json")
            return result
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def instagram_test_connection(self, ig_user_id="", access_token=""):
        if not _feature_enabled("instagram_drafts"):
            return _license_denied("instagram_drafts")
        try:
            from actions.social_media import test_instagram_connection
            return test_instagram_connection(str(ig_user_id or ""), str(access_token or ""))
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def instagram_list_posts(self, status="", limit=25):
        if not _feature_enabled("instagram_drafts"):
            return _license_denied("instagram_drafts")
        try:
            from actions.social_media import list_posts
            return list_posts(str(status or ""), int(limit or 25))
        except Exception as e:
            return {"ok": False, "error": str(e), "posts": []}

    def instagram_get_schedule(self, view="today", date_str="", limit=120):
        if not _feature_enabled("instagram_drafts"):
            return _license_denied("instagram_drafts")
        try:
            from actions.social_media import list_instagram_schedule
            return list_instagram_schedule(str(view or "today"), str(date_str or ""), int(limit or 120))
        except Exception as e:
            return {"ok": False, "error": str(e), "items": [], "counts": {}}

    def instagram_prepare_plan_item(self, item_id):
        if not _feature_enabled("instagram_drafts"):
            return _license_denied("instagram_drafts")
        try:
            from actions.social_media import create_draft_from_plan_item
            return create_draft_from_plan_item(str(item_id or ""))
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def instagram_review_post(self, post_id, decision):
        if not _feature_enabled("instagram_drafts"):
            return _license_denied("instagram_drafts")
        try:
            from actions.social_media import social_media
            return social_media({"platform": "instagram", "action": str(decision), "post_id": str(post_id)})
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def instagram_reference_images(self, limit=24):
        """Referencias de CYRA disponibles dentro del widget de Instagram."""
        import base64
        import io
        try:
            maximum = max(1, min(int(limit or 24), 60))
            candidates = [
                _assets_dir() / "img" / "cyra-avatar-cyborg.png",
                _assets_dir() / "img" / "cyra-neural-avatar.png",
            ]
            curated_root = _assets_dir() / "img" / "cyra-references"
            if curated_root.is_dir():
                candidates.extend(sorted(
                    (path for path in curated_root.rglob("*") if path.is_file() and path.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}),
                    key=lambda path: path.stat().st_mtime,
                    reverse=True,
                )[:maximum])
            for _, root in _generated_image_roots():
                if root.is_dir():
                    candidates.extend(sorted(
                        (path for path in root.rglob("*") if path.is_file() and path.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}),
                        key=lambda path: path.stat().st_mtime,
                        reverse=True,
                    )[:maximum])
            images, seen = [], set()
            from PIL import Image
            for path in candidates:
                try:
                    resolved = path.resolve(strict=True)
                    key = str(resolved).lower()
                    if key in seen:
                        continue
                    seen.add(key)
                    with Image.open(resolved) as source:
                        source.thumbnail((180, 180), Image.LANCZOS)
                        if source.mode not in {"RGB", "RGBA"}:
                            source = source.convert("RGB")
                        buffer = io.BytesIO()
                        source.save(buffer, format="PNG")
                    images.append({
                        "name": resolved.name,
                        "path": str(resolved),
                        "url": f"data:image/png;base64,{base64.b64encode(buffer.getvalue()).decode()}",
                        "brand": resolved.parent == (_assets_dir() / "img").resolve(),
                    })
                    if len(images) >= maximum:
                        break
                except Exception:
                    continue
            return {"ok": True, "images": images}
        except Exception as e:
            return {"ok": False, "images": [], "error": str(e)}

    def instagram_post_images(self, post_id, limit=20):
        if not _feature_enabled("instagram_drafts"):
            return _license_denied("instagram_drafts")
        try:
            from actions.social_media import list_instagram_post_images
            return list_instagram_post_images(str(post_id or ""), int(limit or 20))
        except Exception as e:
            return {"ok": False, "images": [], "error": str(e)}

    def instagram_select_post_image(self, post_id, image_path):
        if not _feature_enabled("instagram_drafts"):
            return _license_denied("instagram_drafts")
        try:
            from actions.social_media import select_instagram_post_image
            return select_instagram_post_image(str(post_id or ""), str(image_path or ""))
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def instagram_remove_post_image(self, post_id, image_path):
        """Quita una imagen del post sin eliminarla del archivo visual general."""
        if not _feature_enabled("instagram_drafts"):
            return _license_denied("instagram_drafts")
        try:
            from actions.social_media import remove_instagram_post_image
            return remove_instagram_post_image(str(post_id or ""), str(image_path or ""))
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def instagram_attach_generated_image(self, post_id, image_path):
        """Asigna una imagen autorizada de la galería CYRA al borrador activo."""
        if not _feature_enabled("instagram_drafts"):
            return _license_denied("instagram_drafts")
        image, error = _authorized_generated_image(image_path)
        if not image:
            try:
                candidate = Path(str(image_path or "")).resolve(strict=True)
                brand_root = (_assets_dir() / "img").resolve()
                candidate.relative_to(brand_root)
                if candidate.is_file() and candidate.name in {"cyra-avatar-cyborg.png", "cyra-neural-avatar.png"}:
                    image, error = candidate, ""
            except (OSError, ValueError):
                pass
        if not image:
            return {"ok": False, "error": error}
        try:
            from actions.social_media import attach_instagram_post_image
            return attach_instagram_post_image(str(post_id or ""), str(image))
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def instagram_generate_image(self, post_id, prompt="", template="cyra_brand", reference_image=""):
        if not _feature_enabled("instagram_drafts"):
            return _license_denied("instagram_drafts")
        try:
            from actions.social_media import generate_comfyui_image_for_post
            return generate_comfyui_image_for_post(
                str(post_id),
                str(prompt or ""),
                str(template or "cyra_brand"),
                str(reference_image or ""),
            )
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def generated_reel_create(self, parameters):
        """Crea un Reel vertical desde el Archivo Multimedia y conserva prompt y narración."""
        try:
            from actions.instagram_reels import create_instagram_reel
            payload = dict(parameters) if isinstance(parameters, dict) else {}
            payload.setdefault("create_draft", True)
            payload.setdefault("wait", True)
            return create_instagram_reel(payload)
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def instagram_generate_reel(self, post_id, prompt="", duration_seconds=5, reference_image="", narration_text="", use_cyra_voice=True):
        if not _feature_enabled("instagram_drafts"):
            return _license_denied("instagram_drafts")
        try:
            from actions.social_media import generate_comfyui_reel_for_post
            return generate_comfyui_reel_for_post(
                str(post_id or ""),
                str(prompt or ""),
                float(duration_seconds or 5),
                str(reference_image or ""),
                str(narration_text or ""),
                bool(use_cyra_voice),
            )
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def instagram_publish_post(self, post_id):
        if not _feature_enabled("instagram_publish"):
            return _license_denied("instagram_publish")
        try:
            from actions.social_media import publish_post
            return publish_post(str(post_id), force=True)
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def instagram_update_caption(self, post_id, caption=""):
        if not _feature_enabled("instagram_drafts"):
            return _license_denied("instagram_drafts")
        try:
            from actions.social_media import update_instagram_post_caption
            return update_instagram_post_caption(str(post_id or ""), str(caption or ""))
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def instagram_create_post(self, caption="", media_url=""):
        if not _feature_enabled("instagram_drafts"):
            return _license_denied("instagram_drafts")
        try:
            from actions.social_media import create_draft
            return create_draft(caption=str(caption or "Nueva publicación"), media_url=str(media_url or ""), auto_generate_image=False)
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def instagram_delete_post(self, post_id):
        if not _feature_enabled("instagram_drafts"):
            return _license_denied("instagram_drafts")
        try:
            from actions.social_media import delete_instagram_post_or_item
            return delete_instagram_post_or_item(str(post_id or ""))
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def instagram_get_insights(self):
        if not _feature_enabled("instagram_drafts"):
            return _license_denied("instagram_drafts")
        try:
            from actions.social_media import instagram_insights
            return instagram_insights()
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def get_free_ad_slot(self):
        try:
            from config.session import load_session
            from config.plans import normalize_plan
            if normalize_plan((load_session() or {}).get("plan")) != "Free":
                return {"ok": True, "visible": False}
            from core.ad_policy import slot
            return {**slot(), "visible": True}
        except Exception as e:
            return {"ok": False, "visible": False, "error": str(e)}

    def record_free_ad_interest(self, query=""):
        try:
            from config.session import load_session
            from config.plans import normalize_plan
            if normalize_plan((load_session() or {}).get("plan")) != "Free":
                return {"ok": True, "visible": False}
            from core.ad_policy import record_interest
            return {**record_interest(str(query or "")), "visible": True}
        except Exception as e:
            return {"ok": False, "visible": False, "error": str(e)}

    def logout(self):
        """Cierra la sesión y vuelve a la pantalla de login."""
        try:
            from config.session import clear_session
            clear_session()
            import threading
            threading.Timer(0.05, self.ui._show_login_window).start()
            return {"ok": True}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def toggle_mute(self):
        self.ui.muted = not self.ui.muted
        if self.ui.muted:
            self.ui.set_state("MUTED")
            if self.ui.on_stop_command:
                self.ui.on_stop_command()
        else:
            self.ui.set_state("LISTENING")
            if hasattr(self.ui, "_CYRA_instance") and self.ui._CYRA_instance:
                self.ui._CYRA_instance._stop_requested.clear()

    def toggle_tts(self):
        self.ui.tts_enabled = not self.ui.tts_enabled
        # Guardar estado en config
        try:
            cfg_path = _config_dir() / "api_keys.json"
            cfg = {}
            if cfg_path.exists():
                cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
            cfg["tts_enabled"] = self.ui.tts_enabled
            cfg_path.write_text(json.dumps(cfg, indent=4, ensure_ascii=False), encoding="utf-8")
        except Exception:
            pass
        # Disparar reconexión para cambiar modalidad (AUDIO vs TEXT)
        if self.ui.on_config_saved:
            try:
                cfg_path = _config_dir() / "api_keys.json"
                cfg = json.loads(cfg_path.read_text(encoding="utf-8")) if cfg_path.exists() else {}
                self.ui.on_config_saved(cfg)
            except Exception:
                pass
        return {"enabled": self.ui.tts_enabled}

    def toggle_always_speak(self):
        """Activa/desactiva que CYRA SIEMPRE responda con audio (independiente del TTS)."""
        self.ui.always_speak = not self.ui.always_speak
        try:
            cfg_path = _config_dir() / "api_keys.json"
            cfg = {}
            if cfg_path.exists():
                cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
            cfg["always_speak"] = self.ui.always_speak
            cfg_path.write_text(json.dumps(cfg, indent=4, ensure_ascii=False), encoding="utf-8")
            if self.ui.on_config_saved:
                self.ui.on_config_saved(cfg)
        except Exception:
            pass
        return {"enabled": self.ui.always_speak}

    def get_voice_catalog(self):
        """Catálogo priorizado para el selector, sin exponer credenciales."""
        try:
            from core.voice_router import get_voice_catalog, load_voice_config
            cfg = load_voice_config()
            catalog = get_voice_catalog(cfg)
            if _installed_plan() == "Free" and catalog.get("ok"):
                gemini = next((item for item in catalog.get("providers", []) if item.get("id") == "gemini"), None)
                if gemini:
                    gemini["voices"] = [item for item in gemini.get("voices", []) if item.get("id") == "Kore"]
                    catalog["providers"] = [gemini]
                catalog["mode"] = "gemini"
                catalog["resolved"] = {"provider": "gemini", "voice": "Kore", "selection": "gemini"}
            return catalog
        except Exception as e:
            return {"ok": False, "error": str(e), "providers": []}

    def read_message_aloud(self, text):
        """Lee texto con el proveedor elegido o con el orden automático de Obsidian."""
        import threading

        # Detener lectura anterior si hay una
        self._stop_current_reading()

        def _play():
            try:
                import asyncio
                import tempfile
                import os
                import subprocess
                import time
                import base64

                from core.voice_router import load_voice_policy, resolve_voice

                from core.voice_router import load_voice_config
                cfg = load_voice_config()

                legacy_voice_map = {
                    "Aoede": "es-MX-DaliaNeural",      # Femenina cálida
                    "Kore": "es-MX-DaliaNeural",     # Fallback latino para Kore
                    "Leda": "es-AR-ElenaNeural",      # Femenina argentina
                    "Zephyr": "es-CO-SalomeNeural",   # Femenina dinámica
                    "Charon": "es-MX-JorgeNeural",    # Masculina profunda
                    "Puck": "es-ES-AlvaroNeural",     # Masculina ágil
                    "Fenrir": "es-AR-TomasNeural",    # Masculina grave argentina
                    "Orus": "es-CL-LorenzoNeural"     # Masculina equilibrada
                }
                policy = load_voice_policy()
                resolved = resolve_voice(cfg)
                requested_provider = resolved["provider"]
                selected_voice = resolved["voice"]
                ordered = [requested_provider] + [
                    p for p in policy["provider_priority"] if p != requested_provider
                ]

                if requested_provider == "gemini" and selected_voice.casefold() == "kore":
                    ordered = ["gemini"]

                def _generate_gemini(voice):
                    from core.tts_service import gemini_tts_kore_with_fallback
                    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".wav")
                    tmp_path = tmp.name
                    tmp.close()
                    try:
                        gemini_tts_kore_with_fallback(
                            str(text), voice, Path(tmp_path), cfg,
                            "Leé exactamente el texto en español latinoamericano claro y natural. No agregues palabras.",
                        )
                    except Exception:
                        Path(tmp_path).unlink(missing_ok=True)
                        raise
                    return tmp_path

                async def _generate_edge(voice):
                    import edge_tts
                    edge_voice = legacy_voice_map.get(voice, voice)
                    if "Neural" not in str(edge_voice):
                        edge_voice = "es-AR-ElenaNeural"
                    communicate = edge_tts.Communicate(text, voice=edge_voice)
                    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".mp3")
                    tmp_path = tmp.name
                    tmp.close()
                    await communicate.save(tmp_path)
                    return tmp_path

                def _generate_openai(voice):
                    import urllib.error
                    import urllib.request

                    api_key = str(cfg.get("openai_api_key") or "").strip()
                    if not api_key:
                        raise RuntimeError("OpenAI API key no configurada")
                    payload = json.dumps({
                        "model": "gpt-4o-mini-tts",
                        "voice": voice or "marin",
                        "input": str(text)[:12000],
                        "instructions": "Habla en español natural, cálido y claro, con ritmo conversacional.",
                        "response_format": "mp3",
                    }).encode("utf-8")
                    request = urllib.request.Request(
                        "https://api.openai.com/v1/audio/speech",
                        data=payload,
                        method="POST",
                        headers={
                            "Authorization": f"Bearer {api_key}",
                            "Content-Type": "application/json",
                        },
                    )
                    with urllib.request.urlopen(request, timeout=45) as response:
                        audio = response.read()
                    if not audio:
                        raise RuntimeError("OpenAI no devolvió audio")
                    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".mp3")
                    tmp.write(audio)
                    tmp.close()
                    return tmp.name

                def _generate_system():
                    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".wav")
                    tmp_path = tmp.name
                    tmp.close()
                    encoded_text = base64.b64encode(str(text).encode("utf-8")).decode("ascii")
                    script = (
                        "Add-Type -AssemblyName System.Speech; "
                        "$t=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($args[0])); "
                        "$s=New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                        "$s.SetOutputToWaveFile($args[1]); $s.Speak($t); $s.Dispose()"
                    )
                    completed = subprocess.run(
                        ["powershell", "-WindowStyle", "Hidden", "-Command", script, encoded_text, tmp_path],
                        creationflags=0x08000000,
                        timeout=60,
                        check=False,
                        capture_output=True,
                    )
                    if completed.returncode != 0 or not os.path.getsize(tmp_path):
                        raise RuntimeError("La voz del sistema no pudo generar audio")
                    return tmp_path

                tmp_path = None
                active_provider = None
                last_error = None
                for provider in ordered:
                    try:
                        if provider == "gemini":
                            voice = selected_voice if requested_provider == "gemini" else policy["default_voice"]["gemini"]
                            tmp_path = _generate_gemini(voice)
                        elif provider == "openai" and str(cfg.get("openai_api_key") or "").strip():
                            voice = selected_voice if requested_provider == "openai" else policy["default_voice"]["openai"]
                            tmp_path = _generate_openai(voice)
                        elif provider == "edge":
                            voice = selected_voice if requested_provider == "edge" else policy["default_voice"]["edge"]
                            loop = asyncio.new_event_loop()
                            try:
                                tmp_path = loop.run_until_complete(_generate_edge(voice))
                            finally:
                                loop.close()
                        elif provider == "system":
                            tmp_path = _generate_system()
                        else:
                            # Proveedor desconocido.
                            continue
                        active_provider = provider
                        break
                    except Exception as provider_error:
                        last_error = provider_error
                        print(f"[TTS] {provider} no disponible; probando siguiente proveedor: {provider_error}")

                if not tmp_path:
                    raise RuntimeError(f"No hay un proveedor TTS disponible: {last_error or 'sin motor local'}")

                print(f"[TTS] Proveedor activo: {active_provider}")

                # Notificar a JS que la reproducción va a iniciar
                self.ui._eval_js("if (window._onTTSStarted) window._onTTSStarted();")

                # Reproducir MP3 en Windows usando PowerShell + WPF MediaPlayer
                ps_cmd = (
                    f"Add-Type -AssemblyName presentationCore; "
                    f"$player = New-Object System.Windows.Media.MediaPlayer; "
                    f"$player.Open([Uri]'{tmp_path}'); "
                    f"Start-Sleep -Milliseconds 300; "
                    f"$player.Play(); "
                    f"while($player.NaturalDuration.HasTimeSpan -eq $false){{ Start-Sleep -Milliseconds 100 }}; "
                    f"Start-Sleep -Milliseconds ($player.NaturalDuration.TimeSpan.TotalMilliseconds); "
                    f"$player.Close()"
                )
                proc = subprocess.Popen(
                    ["powershell", "-WindowStyle", "Hidden", "-Command", ps_cmd],
                    creationflags=0x08000000
                )
                self.ui._reading_proc = proc
                self.ui._reading_tmp = tmp_path
                proc.wait()

                # Limpiar archivo temporal
                try:
                    time.sleep(0.3)
                    os.unlink(tmp_path)
                except Exception:
                    pass
                self.ui._reading_proc = None
                self.ui._reading_tmp = None

                # Notificar al frontend que la reproducción terminó
                self.ui._eval_js(
                    "document.querySelectorAll('.btn-leer-mensaje.leyendo').forEach(function(b) {"
                    "  b.classList.remove('leyendo');"
                    "  b.innerHTML = '<svg viewBox=\"0 0 24 24\" fill=\"none\" stroke=\"currentColor\" stroke-width=\"2\" stroke-linecap=\"round\" stroke-linejoin=\"round\"><polygon points=\"11 5 6 9 2 9 2 15 6 15 11 19 11 5\"/><path d=\"M15.54 8.46a5 5 0 0 1 0 7.07\"/><path d=\"M19.07 4.93a10 10 0 0 1 0 14.14\"/></svg>';"
                    "}); _isReadingAloud = false; if (window._onTTSFinished) window._onTTSFinished();"
                )

            except Exception as e:
                print(f"[TTS-READ] Error: {e}")
                self.ui._reading_proc = None
                self.ui._eval_js("if (window._onTTSFinished) window._onTTSFinished();")

        threading.Thread(target=_play, daemon=True).start()
        return {"ok": True}

    def _stop_current_reading(self):
        """Detiene el proceso de lectura actual si hay uno."""
        proc = getattr(self.ui, '_reading_proc', None)
        if proc and proc.poll() is None:
            try:
                proc.terminate()
            except Exception:
                pass
        tmp = getattr(self.ui, '_reading_tmp', None)
        if tmp:
            try:
                import os
                os.unlink(tmp)
            except Exception:
                pass
        self.ui._reading_proc = None
        self.ui._reading_tmp = None
        try:
            self.ui._eval_js("if (window._onTTSFinished) window._onTTSFinished();")
        except Exception:
            pass

    def stop_reading_aloud(self):
        """Detiene la lectura en voz alta actual."""
        self._stop_current_reading()
        return {"ok": True}

    def open_settings(self):
        # Use a short delay so the JS callback completes before page changes
        import threading
        threading.Timer(0.05, self.ui._show_settings_window).start()

    def go_back(self):
        import threading
        threading.Timer(0.05, self.ui._show_main_window).start()

    def minimize(self):
        if self.ui._window:
            self.ui._window.minimize()

    def toggle_maximize(self):
        if self.ui._window:
            if getattr(self.ui, "_is_maximized", False):
                self.ui._window.restore()
                self.ui._is_maximized = False
            else:
                self.ui._window.maximize()
                self.ui._is_maximized = True

    def close_window(self):
        try:
            from core.logger import log_shutdown
            log_shutdown("Ventana cerrada desde interfaz (close_window).")
        except Exception:
            pass
        os._exit(0)

    def save_settings(self, *args, **kwargs):
        try:
            gemini_key = args[0] if len(args) > 0 else kwargs.get("gemini_key", "")
            openrouter_key = args[1] if len(args) > 1 else kwargs.get("openrouter_key", "")
            voice = args[2] if len(args) > 2 else kwargs.get("voice", "Aoede")
            gpu = args[3] if len(args) > 3 else kwargs.get("gpu", False)
            timezone_str = args[4] if len(args) > 4 else kwargs.get("timezone_str", "")
            location = args[5] if len(args) > 5 else kwargs.get("location", "")
            mic_device = args[6] if len(args) > 6 else kwargs.get("mic_device", None)
            output_device = args[7] if len(args) > 7 else kwargs.get("output_device", None)
            lat = args[8] if len(args) > 8 else kwargs.get("lat", "")
            lon = args[9] if len(args) > 9 else kwargs.get("lon", "")
            weather_provider = args[10] if len(args) > 10 else kwargs.get("weather_provider", "open-meteo")
            weather_api_key = args[11] if len(args) > 11 else kwargs.get("weather_api_key", "")
            show_caption = args[12] if len(args) > 12 else kwargs.get("show_caption", True)
            voice_provider = args[13] if len(args) > 13 else kwargs.get("voice_provider", "auto")

            if _installed_plan() == "Free":
                openrouter_key = ""
                voice = "Kore"
                voice_provider = "gemini"

            cfg_path = _config_dir() / "api_keys.json"
            cyra_path = _config_dir() / "cyra_config.json"
            cfg = {}
            if cfg_path.exists():
                cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
            cfg["gemini_api_key"] = gemini_key
            cfg["openrouter_api_key"] = openrouter_key
            if _installed_plan() == "Free":
                for restricted_key in (
                    "groq_api_key", "openai_api_key", "anthropic_api_key", "deepseek_api_key",
                    "custom_model_providers", "task_routing", "hermes_agent", "omniroute",
                ):
                    cfg.pop(restricted_key, None)
                cfg["auto_model_routing"] = False
                cfg["ollama_enabled"] = False
                cfg["default_ai_model"] = "gemini-flash"
            cfg["weather_provider"] = weather_provider or "open-meteo"
            cfg["weather_api_key"] = weather_api_key or ""
            cfg["cyra_voice"] = voice
            cfg.pop("CYRA_voice", None)
            cfg["voice_provider"] = voice_provider if voice_provider in {"auto", "openai", "gemini", "edge", "system"} else "auto"
            cfg["show_caption"] = show_caption
            self.ui.show_caption = bool(show_caption)
            cfg["gpu_acceleration"] = gpu
            cfg["timezone"] = timezone_str or "America/Argentina/Buenos_Aires"
            cfg["user_location"] = location or ""
            if lat and lon:
                cfg["user_lat"] = str(lat)
                cfg["user_lon"] = str(lon)
                cfg["user_coords_precise"] = True
            cfg["mic_device"] = int(mic_device) if mic_device is not None and str(mic_device) != "-1" else None
            _out_dev = int(output_device) if output_device is not None and str(output_device) != "-1" else None
            if _out_dev is not None:
                try:
                    import sounddevice as sd
                    if int(sd.query_devices(_out_dev).get("max_output_channels", 0)) < 1:
                        _out_dev = None
                except Exception:
                    _out_dev = None
            cfg["output_device"] = _out_dev
            
            # Separar secretos (ConfigRegistry / api_keys.json) de preferencias (cyra_config.json)
            from core.model_settings import SECRET_KEYS, load_merged_model_config, save_model_preferences, save_provider_secrets

            secret_updates = {k: str(cfg.get(k) or "").strip() for k in SECRET_KEYS if k in cfg}
            pref_updates = {k: v for k, v in cfg.items() if k not in SECRET_KEYS}
            if secret_updates:
                save_provider_secrets(secret_updates, config_dir=_config_dir())
            save_model_preferences(pref_updates, config_dir=_config_dir())
            _sync_config_to_internal(cfg_path)
            if self.ui.on_config_saved:
                self.ui.on_config_saved(load_merged_model_config(_config_dir()))
            # Refrescar la caché de ubicación con la nueva config.
            try:
                from actions.geolocation import invalidate_cache
                invalidate_cache()
            except Exception:
                pass
            return {"ok": True}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def set_avatar_streaming(self, enabled=False, animation="cyra-portrait"):
        """Deliver output PCM only while the optional animated portrait is visible."""
        if not isinstance(enabled, bool):
            return {"ok": False, "error": "Se requiere un valor booleano"}
        if enabled:
            if animation not in ("cyra-portrait", "cyra-relief-preview"):
                return {"ok": False, "error": "Animación de avatar no disponible"}
            from config.portrait_module import authorize_appearance
            entitlement = authorize_appearance(animation, animation)
            if not entitlement["ok"]:
                return entitlement
        if getattr(self.ui, "_avatar_bridge", None) is None and enabled:
            from core.avatar_audio import AvatarAudioBridge
            self.ui._avatar_bridge = AvatarAudioBridge(self.ui._eval_js)
        bridge = getattr(self.ui, "_avatar_bridge", None)
        if bridge is not None:
            bridge.set_enabled(enabled)
        return {"ok": True}

    def get_portrait_module_status(self):
        from config.portrait_module import status
        return status()

    def get_realistic_module_status(self):
        from config.realistic_module import status
        return status()

    def activate_realistic_module(self, token=""):
        try:
            from config.realistic_module import activate
            return activate(token)
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def activate_portrait_module(self, token=""):
        try:
            from config.portrait_module import activate
            return activate(token)
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def open_portrait_module_purchase(self, region="AR"):
        from config.portrait_module import status
        state = status()
        if region not in state["checkout_urls"]:
            return {"ok": False, "error": "La compra de este módulo todavía no está publicada."}
        import webbrowser
        webbrowser.open(state["checkout_urls"][region])
        return {"ok": True}

    def save_appearance_settings(self, theme="default", animation="orb", personality=None):
        """Guarda la personalización del tema visual, animación y personalidad de CYRA."""
        try:
            from config.portrait_module import authorize_appearance, status as portrait_status
            entitlement = authorize_appearance(theme, animation)
            if not entitlement["ok"]:
                return entitlement
            cfg_path = _config_dir() / "api_keys.json"
            cyra_path = _config_dir() / "cyra_config.json"
            cfg = {}
            if cfg_path.exists():
                cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
            cfg["cyra_theme"] = (theme or ("purple" if _installed_plan() == "Free" else "default")).strip()
            allow_animation = _installed_plan() != "Free" or portrait_status()["enabled"]
            cfg["dashboard_animation"] = (animation or "cyra-6d").strip() if allow_animation else "cyra-6d"
            if personality:
                cfg["personality_profile"] = str(personality).strip().lower()
                try:
                    from core.personality_manager import set_active_profile
                    set_active_profile(personality)
                except Exception:
                    pass
            cfg_path.write_text(json.dumps(cfg, indent=4, ensure_ascii=False), encoding="utf-8")
            _sync_config_to_internal(cfg_path)

            if cyra_path.exists():
                try:
                    cyra_cfg = json.loads(cyra_path.read_text(encoding="utf-8"))
                    cyra_cfg["cyra_theme"] = cfg["cyra_theme"]
                    cyra_cfg["dashboard_animation"] = cfg["dashboard_animation"]
                    if personality:
                        cyra_cfg["personality_profile"] = cfg["personality_profile"]
                    cyra_path.write_text(json.dumps(cyra_cfg, indent=4, ensure_ascii=False), encoding="utf-8")
                except Exception:
                    pass

            if self.ui.on_config_saved:
                self.ui.on_config_saved(cfg)
            return {"ok": True}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def save_personality_profile(self, profile_id="british_dry"):
        """Guarda el perfil de personalidad activo de CYRA."""
        try:
            from core.personality_manager import set_active_profile
            ok = set_active_profile(profile_id)
            return {"ok": ok, "personality_profile": profile_id}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def get_personality_profiles(self):
        """Retorna la lista de personalidades disponibles y la activa."""
        try:
            from core.personality_manager import get_all_profiles, get_active_profile_id
            return {"ok": True, "active": get_active_profile_id(), "profiles": get_all_profiles()}
        except Exception as e:
            return {"ok": False, "error": str(e), "active": "british_dry", "profiles": []}

    def save_weather_settings(self, provider="open-meteo", api_key=""):
        """Guarda la configuracion del proveedor y clave del clima."""
        try:
            cfg_path = _config_dir() / "api_keys.json"
            cfg = {}
            if cfg_path.exists():
                cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
            cfg["weather_provider"] = (provider or "open-meteo").strip()
            cfg["weather_api_key"] = (api_key or "").strip()
            cfg_path.write_text(json.dumps(cfg, indent=4, ensure_ascii=False), encoding="utf-8")
            _sync_config_to_internal(cfg_path)
            if self.ui.on_config_saved:
                self.ui.on_config_saved(cfg)
            return {"ok": True}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def save_startup_routine(self, routine=None):
        """Guarda las preferencias de la Rutina de Inicio de CYRA.
        routine: dict con claves hora, clima, correos, noticias, tareas, profundizar (booleans).
        """
        try:
            if not routine or not isinstance(routine, dict):
                return {"ok": False, "error": "Rutina inválida"}
            cfg_path = _config_dir() / "cyra_config.json"
            cfg = {}
            if cfg_path.exists():
                cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
            cfg["startup_routine"] = {
                "hora":        bool(routine.get("hora", True)),
                "clima":       bool(routine.get("clima", True)),
                "correos":     bool(routine.get("correos", True)),
                "noticias":    bool(routine.get("noticias", True)),
                "tareas":      bool(routine.get("tareas", True)),
                "profundizar": bool(routine.get("profundizar", True)),
            }
            cfg_path.write_text(json.dumps(cfg, indent=4, ensure_ascii=False), encoding="utf-8")
            _sync_config_to_internal(cfg_path)
            return {"ok": True}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def check_ollama_status(self, ollama_url=None):

        if not _feature_enabled("local_models"):
            return _license_denied("local_models")
        """Verifica el estado de Ollama Local y retorna los modelos disponibles."""
        try:
            from core.ollama_client import check_ollama_status
            if ollama_url:
                from core.model_settings import save_model_preferences
                save_model_preferences({"ollama_url": ollama_url.strip()}, config_dir=_config_dir())
                _sync_config_to_internal(_config_dir() / "api_keys.json")
            return check_ollama_status()
        except Exception as e:
            return {"status": "offline", "error": str(e), "models": []}

    def save_ollama_settings(self, ollama_url="http://localhost:11434", ollama_enabled=True, ollama_model_cognitive="", ollama_model_coder="", ollama_model_reasoner="", default_ai_model="gemini-flash"):
        if not _feature_enabled("local_models"):
            return _license_denied("local_models")
        """Guarda la configuración de Ollama Local e IA preferida."""
        try:
            from core.model_settings import load_merged_model_config, save_model_preferences

            updates = {
                "ollama_url": (ollama_url or "http://localhost:11434").strip(),
                "ollama_enabled": bool(ollama_enabled),
            }
            if ollama_model_cognitive:
                updates["ollama_model_cognitive"] = ollama_model_cognitive.strip()
            if ollama_model_coder:
                updates["ollama_model_coder"] = ollama_model_coder.strip()
            if ollama_model_reasoner:
                updates["ollama_model_reasoner"] = ollama_model_reasoner.strip()
            if default_ai_model:
                updates["default_ai_model"] = default_ai_model.strip()

            save_model_preferences(updates, config_dir=_config_dir())
            _sync_config_to_internal(_config_dir() / "api_keys.json")
            if self.ui.on_config_saved:
                self.ui.on_config_saved(load_merged_model_config(_config_dir()))
            return {"ok": True}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def save_api_key(self, provider="", key=""):
        """Guarda la clave API de cualquier proveedor conocido vía ConfigRegistry (cifrado)."""
        if not _feature_enabled("local_models"):
            return _license_denied("local_models")
        from core.model_settings import PROVIDER_KEY_MAP, load_merged_model_config, save_provider_secrets

        pid = str(provider or "").strip().lower()
        cfg_key = PROVIDER_KEY_MAP.get(pid)
        if not cfg_key:
            return {"ok": False, "error": "Proveedor de clave desconocido."}
        try:
            clean_key = str(key or "").strip()
            save_provider_secrets({cfg_key: clean_key}, config_dir=_config_dir())
            _sync_config_to_internal(_config_dir() / "api_keys.json")
            if self.ui.on_config_saved:
                self.ui.on_config_saved(load_merged_model_config(_config_dir()))
            return {"ok": True, "provider": pid, "configured": bool(clean_key)}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def save_provider_keys(self, groq_key="", openai_key="", anthropic_key="", deepseek_key=""):
        if not _feature_enabled("local_models"):
            return _license_denied("local_models")
        """Guarda las claves API de proveedores adicionales vía ConfigRegistry (cifrado)."""
        try:
            from core.model_settings import load_merged_model_config, save_provider_secrets

            updates = {}
            if groq_key is not None:
                updates["groq_api_key"] = groq_key.strip()
            if openai_key is not None:
                updates["openai_api_key"] = openai_key.strip()
            if anthropic_key is not None:
                updates["anthropic_api_key"] = anthropic_key.strip()
            if deepseek_key is not None:
                updates["deepseek_api_key"] = deepseek_key.strip()
            save_provider_secrets(updates, config_dir=_config_dir())
            _sync_config_to_internal(_config_dir() / "api_keys.json")
            if self.ui.on_config_saved:
                self.ui.on_config_saved(load_merged_model_config(_config_dir()))
            return {"ok": True}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def save_task_routing(self, task_routing_dict=None):
        if not _feature_enabled("local_models"):
            return _license_denied("local_models")
        """Guarda la asignación de modelos por categoría de tarea."""
        try:
            if not isinstance(task_routing_dict, dict):
                return {"ok": False, "error": "Formato de enrutamiento inválido."}
            from core.model_settings import load_merged_model_config, save_model_preferences

            save_model_preferences({"task_routing": task_routing_dict}, config_dir=_config_dir())
            _sync_config_to_internal(_config_dir() / "api_keys.json")
            if self.ui.on_config_saved:
                self.ui.on_config_saved(load_merged_model_config(_config_dir()))
            return {"ok": True}
        except Exception as e:
            return {"ok": False, "error": str(e)}


    def delete_api_key(self, which):
        """Elimina por completo una API key de ConfigRegistry, api_keys.json y cyra_config.json."""
        try:
            from core.model_settings import delete_provider_secrets, load_merged_model_config

            claves = {
                "gemini": ["gemini_api_key"],
                "openrouter": ["openrouter_api_key"],
                "groq": ["groq_api_key"],
                "openai": ["openai_api_key"],
                "anthropic": ["anthropic_api_key"],
                "deepseek": ["deepseek_api_key"],
                "weather": ["weather_api_key", "weather_provider"],
                "all": ["gemini_api_key", "openrouter_api_key", "groq_api_key", "openai_api_key", "anthropic_api_key", "deepseek_api_key", "weather_api_key", "weather_provider"],
            }.get(str(which), [])

            if not claves:
                return {"ok": False, "error": "Clave inválida."}

            delete_provider_secrets(claves, config_dir=_config_dir())
            _sync_config_to_internal(_config_dir() / "api_keys.json")
            print(f"[CONFIG] API key(s) eliminada(s): {claves}")
            if self.ui.on_config_saved:
                self.ui.on_config_saved(load_merged_model_config(_config_dir()))
            return {"ok": True}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def save_location_coords(self, lat, lon):
        """Guarda las coordenadas GPS PRECISAS del usuario (desde el botón de config).

        priorice sobre la detección por IP y reporte la misma ubicación exacta.
        """
        try:
            cfg_path = _config_dir() / "api_keys.json"
            cfg = {}
            if cfg_path.exists():
                cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
            cfg["user_lat"] = str(lat)
            cfg["user_lon"] = str(lon)
            cfg["user_coords_precise"] = True
            import time as _t
            cfg["user_coords_updated"] = _t.strftime("%Y-%m-%dT%H:%M:%S")
            cfg_path.write_text(json.dumps(cfg, indent=4), encoding="utf-8")
            # Invalidar la caché en memoria de geolocation para que use las nuevas coords.
            try:
                from actions.geolocation import invalidate_cache
                invalidate_cache()
            except Exception:
                pass
            return {"ok": True}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def get_clima_data(self, ciudad=""):
        """Devuelve los datos del clima enriquecidos para el widget del sidebar.

        Usa clima_panel.obtener_clima() como fuente principal (Open-Meteo gratuito).
        Si hay API Key de OpenWeatherMap o WeatherAPI configurada, enriquece el
        pronóstico con datos del proveedor externo.
        Retorna el mismo dict que obtener_clima(): ok, ciudad, temp, condicion,
        sensacion, humedad, viento, uv, prob_lluvia, pronostico[], recomendaciones[].
        """
        try:
            # Cargar configuración de clima desde api_keys.json
            cfg_path = _config_dir() / "api_keys.json"
            cfg = {}
            if cfg_path.exists():
                cfg = json.loads(cfg_path.read_text(encoding="utf-8"))

            provider = (cfg.get("weather_provider") or "open-meteo").lower().strip()
            api_key = (cfg.get("weather_api_key") or "").strip()

            # Usar ciudad guardada como fallback si no se especificó una
            if not ciudad:
                saved_loc = cfg.get("user_location", "")
                if saved_loc:
                    parts = [p.strip() for p in saved_loc.split(",")]
                    for part in parts[1:]:
                        clean = part.strip()
                        if clean and not any(c.isdigit() for c in clean[:3]) and 3 <= len(clean) <= 30:
                            ciudad = clean
                            break
                    if not ciudad:
                        ciudad = parts[0].strip()
            if not ciudad:
                ciudad = "Rosario"

            # Si hay API Key de OpenWeatherMap, intentar enriquecer desde ahí
            if api_key and provider == "openweathermap":
                import urllib.request, urllib.parse
                try:
                    city_q = urllib.parse.quote(ciudad or "Rosario")
                    url = f"https://api.openweathermap.org/data/2.5/forecast?q={city_q}&appid={api_key}&units=metric&lang=es"
                    req = urllib.request.Request(url, headers={"User-Agent": "CYRA/2.0"})
                    with urllib.request.urlopen(req, timeout=7) as resp:
                        ow = json.loads(resp.read().decode("utf-8"))
                    if ow.get("cod") == "200":
                        lista = ow.get("list", [])
                        actual = lista[0] if lista else {}
                        main = actual.get("main", {})
                        from collections import defaultdict
                        from datetime import datetime as _dt
                        dias_map = defaultdict(list)
                        for item in lista:
                            f = item.get("dt_txt", "").split(" ")[0]
                            if f:
                                dias_map[f].append(item)
                        dias_nombres = ["Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom"]
                        pronostico = []
                        for i, (fecha, items) in enumerate(dias_map.items()):
                            if i >= 6:
                                break
                            temps = [it.get("main", {}).get("temp", 0) for it in items]
                            t_max = round(max(temps)) if temps else 0
                            t_min = round(min(temps)) if temps else 0
                            cond_item = items[len(items) // 2].get("weather", [{}])[0]
                            cond_txt = cond_item.get("description", "").capitalize()
                            try:
                                dia_obj = _dt.strptime(fecha, "%Y-%m-%d")
                                dia_nombre = "Hoy" if i == 0 else dias_nombres[dia_obj.weekday()]
                            except Exception:
                                dia_nombre = fecha
                            pronostico.append({
                                "dia": dia_nombre,
                                "max": t_max,
                                "min": t_min,
                                "cond": cond_txt,
                                "anim": "nube-sol",
                                "prob_lluvia": None,
                            })
                        return {
                            "ok": True,
                            "ciudad": ow.get("city", {}).get("name", ciudad) + " (OpenWeatherMap)",
                            "temp": round(main.get("temp", 0)),
                            "sensacion": round(main.get("feels_like", main.get("temp", 0))),
                            "condicion": actual.get("weather", [{}])[0].get("description", "").capitalize(),
                            "anim": "nube-sol",
                            "es_dia": True,
                            "humedad": main.get("humidity"),
                            "viento": round(actual.get("wind", {}).get("speed", 0) * 3.6),
                            "uv": None,
                            "prob_lluvia": None,
                            "pronostico": pronostico,
                            "recomendaciones": [],
                            "actualizado": json.loads(cfg_path.read_text(encoding="utf-8")).get("user_location_updated", ""),
                        }
                except Exception as e:
                    print(f"[Widget Clima] OpenWeatherMap falló: {e}")

            # Fuente principal: clima_panel.py con Open-Meteo (gratuito)
            from actions.clima_panel import obtener_clima
            resultado = obtener_clima(ciudad=ciudad)
            return resultado
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def get_settings(self):
        try:
            cfg_path = _config_dir() / "api_keys.json"
            if cfg_path.exists():
                cfg = self._models_cfg() if hasattr(self, "_models_cfg") else json.loads(cfg_path.read_text(encoding="utf-8"))
                # Normalizar clave de voz: siempre exponer CYRA_voice (camelCase)
                # por si fue guardada con formato antiguo
                if "CYRA_voice" not in cfg:
                    cfg["CYRA_voice"] = cfg.get("cyra_voice") or "Aoede"
                if _installed_plan() == "Free":
                    for key in (
                        "openrouter_api_key", "groq_api_key", "openai_api_key", "anthropic_api_key",
                        "deepseek_api_key", "custom_model_providers", "task_routing", "hermes_agent", "omniroute",
                    ):
                        cfg.pop(key, None)
                    saved_animation = cfg.get("dashboard_animation", "cyra-6d")
                    cfg.update({
                        "CYRA_voice": "Kore", "cyra_voice": "Kore", "voice_provider": "gemini",
                        "default_ai_model": "gemini-flash", "auto_model_routing": False,
                        "ollama_enabled": False, "dashboard_animation": "cyra-6d",
                    })
                    cfg.setdefault("cyra_theme", "purple")
                    from config.portrait_module import status as portrait_status
                    if portrait_status()["enabled"]:
                        cfg["dashboard_animation"] = saved_animation
                if cfg.get("dashboard_animation") == "cyra-relief-preview":
                    from config.realistic_module import status as realistic_status
                    if not realistic_status()["preview_available"]:
                        cfg["dashboard_animation"] = "cyra-6d"
                try:
                    from core.personality_manager import get_active_profile_id
                    cfg["personality_profile"] = get_active_profile_id()
                except Exception:
                    cfg.setdefault("personality_profile", "british_dry")
                # Incluir startup_routine desde cyra_config.json si existe
                try:
                    cyra_cfg_path = _config_dir() / "cyra_config.json"
                    if cyra_cfg_path.exists():
                        cyra_cfg = json.loads(cyra_cfg_path.read_text(encoding="utf-8"))
                        if "startup_routine" in cyra_cfg:
                            cfg["startup_routine"] = cyra_cfg["startup_routine"]
                except Exception:
                    pass
                return cfg
        except Exception:
            pass
        if _installed_plan() == "Free":
            return {
                "CYRA_voice": "Kore", "cyra_voice": "Kore", "voice_provider": "gemini",
                "default_ai_model": "gemini-flash", "auto_model_routing": False,
                "ollama_enabled": False, "cyra_theme": "purple", "dashboard_animation": "cyra-6d",
                "show_caption": True,
            }
        return {}

    def get_startup_settings(self):
        """Devuelve la preferencia y el estado real del inicio con Windows."""
        try:
            cfg_path = _config_dir() / "api_keys.json"
            cfg = json.loads(cfg_path.read_text(encoding="utf-8")) if cfg_path.exists() else {}
            registry_enabled, registry_error = _startup_registry_status()
            configured = bool(cfg.get("start_with_windows", False))
            return {
                "ok": True,
                "enabled": registry_enabled,
                "configured": configured,
                "prompt_seen": bool(cfg.get("startup_prompt_seen", False)),
                "prompt_required": not bool(cfg.get("startup_prompt_seen", False)),
                "error": registry_error,
            }
        except Exception as exc:
            return {"ok": False, "enabled": False, "prompt_required": False, "error": str(exc)}

    def set_start_with_windows(self, enabled, prompt_seen=True):
        """Aplica la elección explícita del usuario y la persiste en su configuración."""
        try:
            enabled = bool(enabled)
            ok, error = _set_startup_registry(enabled)
            if not ok:
                return {"ok": False, "enabled": False, "error": error}

            cfg_path = _config_dir() / "api_keys.json"
            cfg = json.loads(cfg_path.read_text(encoding="utf-8")) if cfg_path.exists() else {}
            cfg["start_with_windows"] = enabled
            cfg["startup_prompt_seen"] = bool(prompt_seen)
            cfg_path.write_text(json.dumps(cfg, indent=4, ensure_ascii=False), encoding="utf-8")
            _sync_config_to_internal(cfg_path)
            return {"ok": True, "enabled": enabled, "prompt_seen": bool(prompt_seen)}
        except Exception as exc:
            return {"ok": False, "enabled": False, "error": str(exc)}

    def get_free_setup_status(self):
        """Estado seguro del asistente inicial; nunca expone claves ni tokens."""
        try:
            is_free = _installed_plan() == "Free"
            cfg_path = _config_dir() / "api_keys.json"
            cfg = json.loads(cfg_path.read_text(encoding="utf-8")) if cfg_path.exists() else {}
            google_authorized = any(
                (_config_dir() / name).exists()
                for name in ("google_token.json", "google_token_calendar.json")
            )
            return {
                "ok": True,
                "is_free": is_free,
                "prompt_required": is_free and not bool(cfg.get("free_setup_guide_seen", False)),
                "gemini": bool(str(cfg.get("gemini_api_key") or "").strip()),
                "google_credentials": (_config_dir() / "google_credentials.json").exists(),
                "google": google_authorized,
                "telegram": bool(str(cfg.get("telegram_bot_token") or "").strip()),
            }
        except Exception as exc:
            return {"ok": False, "is_free": _installed_plan() == "Free", "error": str(exc)}

    def set_free_setup_seen(self, seen=True):
        try:
            cfg_path = _config_dir() / "api_keys.json"
            cfg = json.loads(cfg_path.read_text(encoding="utf-8")) if cfg_path.exists() else {}
            cfg["free_setup_guide_seen"] = bool(seen)
            cfg_path.write_text(json.dumps(cfg, indent=4, ensure_ascii=False), encoding="utf-8")
            _sync_config_to_internal(cfg_path)
            return {"ok": True}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def open_free_setup_guide(self):
        """Muestra la guía incluida en el paquete como documento local de solo lectura."""
        try:
            guide = _assets_dir() / "GUIA-CONFIGURACION-CYRA-FREE.html"
            if not guide.exists():
                return {"ok": False, "error": "La guía de configuración no está incluida."}
            import webbrowser
            webbrowser.open(guide.resolve().as_uri())
            return {"ok": True}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def get_telegram_settings(self):
        """Devuelve la configuracion actual del bot de Telegram."""
        try:
            cfg_path = _config_dir() / "api_keys.json"
            cfg = {}
            if cfg_path.exists():
                cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
            ids = cfg.get("telegram_allowed_chat_ids", [])
            if isinstance(ids, (int, str)):
                ids = [ids]
            return {
                "ok": True,
                "token": cfg.get("telegram_bot_token", "") or "",
                "allowed_ids": ", ".join(str(i) for i in ids),
                "model": cfg.get("telegram_model", "google/gemini-3.8-flash"),
            }
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def save_telegram_settings(self, token, allowed_ids, model=""):
        """Guarda la configuracion del bot de Telegram y lo arranca si hay token."""
        try:
            cfg_path = _config_dir() / "api_keys.json"
            cfg = {}
            if cfg_path.exists():
                cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
            cfg["telegram_bot_token"] = (token or "").strip()
            # Parsear ids separados por coma / espacio / salto de linea
            ids = []
            for chunk in re.split(r"[,\s]+", str(allowed_ids or "")):
                chunk = chunk.strip()
                if not chunk:
                    continue
                try:
                    ids.append(int(chunk))
                except ValueError:
                    pass
            cfg["telegram_allowed_chat_ids"] = ids
            cfg["telegram_model"] = (model or "").strip() or "google/gemini-3.8-flash"
            cfg_path.write_text(json.dumps(cfg, indent=4, ensure_ascii=False), encoding="utf-8")
            _sync_config_to_internal(cfg_path)

            # Reconectar el bot en caliente: si el token cambió o el bot ya estaba
            # corriendo, desconectar y volver a arrancar con la config nueva.
            started = False
            verified = None
            if cfg["telegram_bot_token"]:
                try:
                    from actions import telegram_bot as _tg
                    verified = _tg.verify_token(cfg["telegram_bot_token"])
                    # Si ya estaba iniciado, resetear para tomar el token nuevo.
                    if getattr(_tg, "_started", False):
                        _tg.reset_telegram_bot()
                    started = _tg.start_telegram_bot()
                except Exception as e:
                    return {"ok": True, "started": False, "warning": str(e)}
            else:
                # Token vacío: desconectar el bot.
                try:
                    from actions import telegram_bot as _tg
                    _tg.stop_telegram_bot()
                except Exception:
                    pass
            return {"ok": True, "started": started, "verified": verified}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def get_telegram_status(self):
        """Devuelve el estado del bot: configurado, corriendo, username y validez del token."""
        try:
            from actions import telegram_bot as _tg
            s = _tg.telegram_status()
            return {
                "ok": True,
                "configured": s.get("configured", False),
                "running": s.get("running", False),
                "username": s.get("username") or "",
                "token_preview": s.get("token_preview") or "",
                "bot_name_set": s.get("bot_name_set", False),
                "detail": (
                    f"Activo y escuchando como @{s.get('username')}" if s.get("running")
                    else ("Guardado, pero el token parece inválido." if s.get("configured") and not s.get("bot_name_set")
                          else "Inactivo. Configurá el token para activar el bot.")
                ),
            }
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def reset_telegram_bot(self):
        """Desconecta el bot actual y vuelve a conectar (mismo o nuevo token)."""
        try:
            from actions import telegram_bot as _tg
            res = _tg.reset_telegram_bot()
            return {"ok": True, "started": res.get("started", False),
                    "detail": "Bot de Telegram reiniciado." if res.get("started") else "No se pudo reiniciar (revisá el token)."}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def get_whatsapp_status(self):
        """Devuelve el estado de WhatsApp Web: configurado, contactos y disponibilidad."""
        try:
            from actions.whatsapp import load_contacts
            contacts = load_contacts()
            cfg_path = _config_dir() / "api_keys.json"
            cfg = {}
            if cfg_path.exists():
                cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
            phone = str(cfg.get("whatsapp_phone", "") or "").strip()
            enabled = bool(cfg.get("whatsapp_enabled", True))
            configured = bool(phone or contacts)
            active = bool(configured and enabled)
            detail = f"{len(contacts)} contacto(s) guardado(s)" if contacts else ("Número configurado" if phone else "Sin configurar")
            # Estado real del servicio Node (auto-arrancado por CYRA)
            service_running = False
            authenticated = False
            try:
                from actions.whatsapp_service_manager import is_whatsapp_service_running, get_whatsapp_qr_raw
                authenticated = is_whatsapp_service_running()
                service_running = authenticated or bool(get_whatsapp_qr_raw())
            except Exception:
                pass
            return {
                "ok": True,
                "configured": configured,
                "active": active,
                "phone": phone,
                "contacts_count": len(contacts),
                "contacts": contacts,
                "detail": detail,
                "service_running": service_running,
                "authenticated": authenticated,
                "qr_available": service_running and not authenticated,
            }
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def check_whatsapp_services(self):
        """Diagnóstico sin confundir servicio activo, vinculación y sincronización."""
        try:
            from actions.whatsapp_secretary import load_config
            from core.whatsapp_status import whatsapp_status
            return whatsapp_status(load_config(), _data_dir())
        except Exception as error:
            return {"ok": False, "error": str(error)}

    def restart_whatsapp_service(self):
        """Fuerza el reinicio del servicio Node de WhatsApp (botón REINICIAR).

        Mata el proceso y el Chrome huérfano, limpia marcadores stale y levanta el
        servicio de nuevo. Devuelve el estado tras el arranque.
        """
        try:
            from actions.whatsapp_service_manager import start_whatsapp_service
            result = start_whatsapp_service(wait=False, force=True)
            return {
                "ok": result.get("ok", True),
                "running": bool(result.get("running", False)),
                "authenticated": bool(result.get("authenticated", False)),
                "detail": (
                    "Servicio reiniciado. En línea y autenticado."
                    if result.get("authenticated") else
                    ("Servicio reiniciado. Escaneá el QR para vincular."
                     if result.get("running") else
                     "No se pudo reiniciar el servicio.")
                ),
            }
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def get_whatsapp_responses(self, days=7):
        """Devuelve el registro de a qué usuarios/grupos respondió CYRA (por día)."""
        try:
            from actions.whatsapp_secretary import get_response_log
            return {"ok": True, "log": get_response_log(days=int(days or 7))}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def get_whatsapp_inbox(self, limit=30):
        """Devuelve los mensajes nuevos de WhatsApp (bandeja) para mostrarlos en pantalla.

        Cada mensaje trae chatName, sender, content, isGroup y si está autorizado
        para que la interfaz pueda listar quién escribió y en qué chat/grupo.
        """
        try:
            from actions.whatsapp_secretary import fetch_inbox, load_config
            msgs = fetch_inbox(limit=int(limit or 30), live=True)
            cfg = load_config()
            return {"ok": True, "messages": msgs,
                    "groups_authorized": cfg.get("authorized_groups", []),
                    "contacts_authorized": cfg.get("authorized_contacts", [])}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def get_whatsapp_groups(self):
        """Lista todos los grupos de WhatsApp (con id y si están autorizados)."""
        try:
            from actions.whatsapp_secretary import fetch_chats, load_config, _is_group_authorized
            chats = fetch_chats()
            cfg = load_config()
            groups = [{
                "id": str(c.get("id") or ""),
                "name": str(c.get("name") or "(sin nombre)"),
                "archived": bool(c.get("archived")),
                "authorized": _is_group_authorized(c.get("name"), cfg),
            } for c in chats if c.get("isGroup")]
            groups.sort(key=lambda g: g["name"].lower())
            return {"ok": True, "groups": groups}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def get_chat_messages(self, chat_id="", limit=5):
        """Devuelve los últimos `limit` mensajes de un chat/grupo (por id o nombre)."""
        try:
            from actions.whatsapp_secretary import fetch_chat_messages, load_config, _is_group_authorized, _is_phone_authorized, _is_name_authorized
            res = fetch_chat_messages(chat_id)
            if not res.get("ok"):
                return {"ok": False, "error": res.get("error", "No se pudo leer el chat")}
            chat = res.get("chat") or {}
            msgs = res.get("messages") or []
            cfg = load_config()
            cname = chat.get("name") or chat_id
            return {"ok": True,
                    "chat": {"id": chat.get("id", chat_id), "name": cname, "isGroup": bool(chat.get("isGroup"))},
                    "authorized": (_is_group_authorized(cname, cfg) if chat.get("isGroup") else
                                   (_is_phone_authorized(chat.get("id", chat_id), cfg) or _is_name_authorized(cname, cfg))),
                    "messages": msgs[-int(limit or 5):]}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def get_contact_previews(self, limit=5):
        """Muestra los chats autorizados aunque no figuren en la bandeja reciente."""
        try:
            from actions.whatsapp_secretary import fetch_inbox, fetch_chats, load_config
            from core.whatsapp_previews import build_previews
            cfg = load_config()
            chats = fetch_chats()
            # Listing cards must not transcribe or send private media to a model.
            msgs = fetch_inbox(limit=200, live=True, enrich=False)
            return {"ok": True, "chats": build_previews(chats, msgs, cfg, limit)}
        except Exception as error:
            return {"ok": False, "error": str(error)}

    def authorize_whatsapp_target(self, target="", is_group=True):
        """Autoriza un grupo o contacto por nombre para que CYRA pueda responderle."""
        try:
            from actions.whatsapp_secretary import load_config, save_config, _norm_key
            target = str(target or "").strip()
            if not target:
                return {"ok": False, "error": "Falta el nombre a autorizar."}
            cfg = load_config()
            field = "authorized_groups" if is_group else "authorized_contacts"
            arr = cfg.setdefault(field, [])
            if any(_norm_key(x) == _norm_key(target) for x in arr):
                return {"ok": True, "already": True, "detail": f"'{target}' ya estaba autorizado."}
            arr.append(target)
            save_config(cfg)
            return {"ok": True, "already": False, "detail": f"'{target}' autorizado."}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def send_whatsapp_reply(self, receiver="", message="", force_text=False):
        """Envía una respuesta de WhatsApp desde la bandeja (respeta autorización)."""
        try:
            from actions.whatsapp_secretary import _resolve_destination, send_reply_by_preference, load_config
            receiver = str(receiver or "").strip()
            message = str(message or "").strip()
            if not receiver or not message:
                return {"ok": False, "error": "Faltan destinatario y mensaje."}
            cfg = load_config()
            dest, allowed = _resolve_destination(receiver, cfg)
            if not dest:
                return {"ok": False, "error": f"No pude resolver el destinatario '{receiver}'."}
            if not allowed:
                return {"ok": False, "error": f"'{receiver}' NO está autorizado. Autorizalo en la sección de grupos/contactos para que yo pueda responderle."}
            result = send_reply_by_preference(dest, message, as_audio=False if force_text else None)
            if result.get("ok"):
                mode = " como nota de voz" if result.get("format") == "audio" else ""
                return {"ok": True, "detail": f"Respuesta enviada{mode} a '{receiver}'."}
            return {"ok": False, "error": result.get("error", "No se pudo enviar.")}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def send_whatsapp_attachment(self, receiver="", filename="", data_url="", caption=""):
        """Envía desde el explorador de WhatsApp una imagen o documento de hasta 25 MB."""
        try:
            import base64
            import mimetypes
            import tempfile
            import time
            import requests

            from actions.whatsapp_secretary import _resolve_destination, load_config, SERVICE_URL, TIMEOUT_LONG

            receiver = str(receiver or "").strip()
            filename = Path(str(filename or "archivo")).name
            if not receiver or not data_url or "," not in data_url:
                return {"ok": False, "error": "Falta el destinatario o el archivo."}
            dest, allowed = _resolve_destination(receiver, load_config())
            if not dest or not allowed:
                return {"ok": False, "error": "El chat no está autorizado para envíos."}
            header, encoded = data_url.split(",", 1)
            raw = base64.b64decode(encoded, validate=True)
            if len(raw) > 25 * 1024 * 1024:
                return {"ok": False, "error": "El archivo supera el límite de 25 MB."}
            mime = "application/octet-stream"
            if header.startswith("data:"):
                mime = header[5:].split(";", 1)[0] or mime
            mime = mime or mimetypes.guess_type(filename)[0] or "application/octet-stream"
            temp_dir = Path(tempfile.gettempdir()) / "cyra_whatsapp_attachments"
            temp_dir.mkdir(parents=True, exist_ok=True)
            target = temp_dir / f"{int(time.time() * 1000)}_{filename}"
            target.write_bytes(raw)
            try:
                response = requests.post(
                    f"{SERVICE_URL}/send-file",
                    json={"receiver": dest, "file_path": str(target), "filename": filename,
                          "mime_type": mime, "caption": str(caption or "").strip()},
                    timeout=max(int(TIMEOUT_LONG), 60),
                )
                if response.status_code == 200:
                    return {"ok": True, "detail": f"'{filename}' enviado."}
                try:
                    detail = response.json().get("error", response.text)
                except Exception:
                    detail = response.text
                return {"ok": False, "error": detail or "No se pudo enviar el archivo."}
            finally:
                try:
                    target.unlink(missing_ok=True)
                except Exception:
                    pass
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def get_whatsapp_settings(self):
        """Devuelve la configuración y agenda de contactos de WhatsApp Web."""
        try:
            from actions.whatsapp import load_contacts
            contacts = load_contacts()
            cfg_path = _config_dir() / "api_keys.json"
            cfg = {}
            if cfg_path.exists():
                cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
            return {
                "ok": True,
                "phone": cfg.get("whatsapp_phone", "") or "",
                "enabled": bool(cfg.get("whatsapp_enabled", True)),
                "contacts": contacts,
            }
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def save_whatsapp_settings(self, phone="", enabled=True, contacts=None):
        """Guarda la configuración y contactos de WhatsApp Web."""
        try:
            cfg_path = _config_dir() / "api_keys.json"
            cfg = {}
            if cfg_path.exists():
                cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
            cfg["whatsapp_phone"] = str(phone or "").strip()
            cfg["whatsapp_enabled"] = bool(enabled)
            cfg_path.write_text(json.dumps(cfg, indent=4, ensure_ascii=False), encoding="utf-8")
            _sync_config_to_internal(cfg_path)

            if contacts is not None:
                from actions.whatsapp import save_contacts
                if isinstance(contacts, str):
                    try:
                        contacts = json.loads(contacts)
                    except Exception:
                        contacts = {}
                if isinstance(contacts, dict):
                    save_contacts(contacts)

            return {"ok": True}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def open_whatsapp_web(self, phone="", message=""):
        """Abre WhatsApp Web en el navegador del sistema."""
        import webbrowser
        try:
            webbrowser.open("https://web.whatsapp.com")
            return {"ok": True, "result": "Abriendo WhatsApp Web en el navegador."}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def whatsapp_qr(self):
        """Devuelve el QR de vinculación de WhatsApp (data URI PNG o SVG inline; vacío si no hace falta)."""
        try:
            from actions.whatsapp_service_manager import get_whatsapp_qr_png
            return {"ok": True, "qr_svg": get_whatsapp_qr_png()}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def get_whatsapp_secretary_config(self):
        """Devuelve la config de la secretaria de WhatsApp (grupos/contactos autorizados,
        respuestas programadas por palabra clave, mensajes programados por horario)."""
        try:
            from actions.whatsapp_secretary import load_config, fetch_chats
            cfg = load_config()
            grupos_detectados = []
            try:
                grupos_detectados = [
                    str(c.get("name") or "").strip()
                    for c in fetch_chats() if c.get("isGroup") and str(c.get("name") or "").strip()
                ]
            except Exception:
                pass
            return {
                "ok": True,
                "auto_reply_enabled": bool(cfg.get("auto_reply_enabled", False)),
                "reply_tone": cfg.get("reply_tone", "cordial, breve y profesional"),
                "reply_format": cfg.get("reply_format", "audio"),
                "max_auto_replies_per_hour": int(cfg.get("max_auto_replies_per_hour", 20)),
                "authorized_groups": list(cfg.get("authorized_groups", [])),
                "authorized_contacts": list(cfg.get("authorized_contacts", [])),
                "canned_responses": list(cfg.get("canned_responses", [])),
                "scheduled_messages": list(cfg.get("scheduled_messages", [])),
                "groups_detected": grupos_detectados,
                "service_ready": bool(fetch_chats()),  # hay que tocar /chats para detectar grupos
            }
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def save_whatsapp_secretary_config(self, config):
        """Guarda la config de la secretaria de WhatsApp desde la interfaz."""
        try:
            from actions.whatsapp_secretary import load_config, save_config
            if isinstance(config, str):
                config = json.loads(config)
            cfg = load_config()
            if isinstance(config, dict):
                for k in ("auto_reply_enabled", "reply_tone", "reply_format", "max_auto_replies_per_hour",
                          "authorized_groups", "authorized_contacts",
                          "canned_responses", "scheduled_messages"):
                    if k in config:
                        cfg[k] = config[k]
                cfg["auto_reply_enabled"] = bool(cfg.get("auto_reply_enabled", False))
                cfg["reply_tone"] = str(cfg.get("reply_tone", "") or "cordial, breve y profesional").strip()
                cfg["reply_format"] = "audio" if str(cfg.get("reply_format", "audio")).lower() == "audio" else "text"
                save_config(cfg)
                # Ajustar el loop según el nuevo estado de respuesta automática.
                if cfg["auto_reply_enabled"]:
                    from actions.whatsapp_secretary import start_auto_reply_loop
                    start_auto_reply_loop()
                else:
                    from actions.whatsapp_secretary import stop_auto_reply_loop
                    stop_auto_reply_loop()
            return {"ok": True}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def get_sales_stock_data(self):
        """Devuelve el inventario formateado en HTML para el panel UI de Ventas."""
        import html as _html
        try:
            from sales_agent.stock_agent import get_all_products
            products = get_all_products()
            if not products:
                return "<p style='color:var(--text-muted);'>No hay productos en el catálogo.</p>"
            html = "<table style='width:100%;border-collapse:collapse;'><thead><tr style='border-bottom:1px solid var(--border);text-align:left;'><th>ID</th><th>Producto</th><th>Precio</th><th>Stock</th><th>Estado</th></tr></thead><tbody>"
            for p in products:
                st = p.get("stock", 0)
                badge = "<span style='color:#2ECC71;'>Normal</span>" if st > p.get("min_stock_alert", 5) else "<span style='color:#E74C3C;'>Stock Crítico</span>"
                html += f"<tr style='border-bottom:1px solid var(--border);'><td>{_html.escape(str(p.get('id', '') or ''))}</td><td><b>{_html.escape(str(p.get('name', '') or ''))}</b></td><td>${p.get('price', 0):,.2f}</td><td>{st} un.</td><td>{badge}</td></tr>"
            html += "</tbody></table>"
            return html
        except Exception as e:
            return f"<p style='color:red;'>Error al cargar inventario: {_html.escape(str(e))}</p>"

    def get_sales_invoices_data(self):
        """Devuelve los comprobantes ARCA/AFIP emitidos formateados en HTML para el panel UI."""
        import html as _html
        try:
            from sales_agent.billing_agent import load_invoices
            invoices = load_invoices()
            if not invoices:
                return "<p style='color:var(--text-muted);'>No se han emitido facturas aún.</p>"
            html = "<table style='width:100%;border-collapse:collapse;'><thead><tr style='border-bottom:1px solid var(--border);text-align:left;'><th>N° Factura</th><th>Tipo</th><th>Cliente</th><th>Total</th><th>CAE</th></tr></thead><tbody>"
            for inv in invoices[-10:]:
                client = inv.get('client') or {}
                html += f"<tr style='border-bottom:1px solid var(--border);'><td>{_html.escape(str(inv.get('invoice_number', '-') or '-'))}</td><td><b>{_html.escape(str(inv.get('voucher_type', '-') or '-'))}</b></td><td>{_html.escape(str(client.get('name', '') or ''))} ({_html.escape(str(client.get('cuit_dni', '') or ''))})</td><td>${inv.get('total_amount', 0):,.2f}</td><td><code>{_html.escape(str(inv.get('cae', '-') or '-'))}</code></td></tr>"
            html += "</tbody></table>"
            return html
        except Exception as e:
            return f"<p style='color:red;'>Error al cargar comprobantes: {_html.escape(str(e))}</p>"

    def telegram_clear_chat(self, conv_id):
        """Compatibility alias: reset one scoped context, never erase archives."""
        return self.telegram_history_reset(conv_id)

    def telegram_history_list(self):
        try:
            from actions.telegram_history import list_history
            return {"ok": True, "conversations": list_history()}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def telegram_history_load(self, conv_id):
        try:
            from actions.telegram_history import load_history
            return {"ok": True, "conversation": load_history(str(conv_id))}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def telegram_history_reset(self, conv_id):
        try:
            from actions.telegram_history import reset_history
            reset_history(str(conv_id))
            return {"ok": True}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def get_google_status(self):
        """Devuelve el estado de la configuracion de Google (credenciales y tokens)."""
        try:
            cfg_dir = _config_dir()
            creds_exist = (cfg_dir / "google_credentials.json").exists()
            gmail_token = (cfg_dir / "google_token.json").exists()
            cal_token = (cfg_dir / "google_token_calendar.json").exists()
            return {
                "ok": True,
                "credentials": creds_exist,
                "gmail_token": gmail_token,
                "calendar_token": cal_token,
            }
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def gmail_action(self, action, params=None):
        """Ejecuta una acción de Gmail (inbox, read, send, reply, search…) y
        devuelve el texto listo para mostrar en el chat."""
        try:
            from actions.gmail_control import gmail_control
            payload = {"action": str(action or "inbox").lower()}
            if isinstance(params, dict):
                payload.update(params)
            text = gmail_control(payload, player=None)
            return {"ok": True, "text": str(text)}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def save_google_credentials(self, content):
        """Guarda el contenido del archivo google_credentials.json."""
        try:
            cfg_dir = _config_dir()
            cfg_dir.mkdir(parents=True, exist_ok=True)
            path = cfg_dir / "google_credentials.json"
            # Validar que es JSON valido
            json.loads(content)
            path.write_text(content, encoding="utf-8")
            return {"ok": True}
        except json.JSONDecodeError:
            return {"ok": False, "error": "El contenido no es JSON valido."}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def open_url_in_browser(self, url):
        """Abre una URL en el navegador del sistema."""
        try:
            import webbrowser
            webbrowser.open(url)
            return {"ok": True}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def disconnect_google(self):
        """Elimina los tokens de Google para desconectar Gmail y Calendar.

        Solo quita la autorización (tokens); el archivo de credenciales
        google_credentials.json se conserva para poder volver a autorizar sin
        subirlo de nuevo. Para borrar también las credenciales usar
        delete_google_credentials().
        """
        try:
            cfg_dir = _config_dir()
            gmail_token = cfg_dir / "google_token.json"
            cal_token = cfg_dir / "google_token_calendar.json"
            if gmail_token.exists():
                gmail_token.unlink()
            if cal_token.exists():
                cal_token.unlink()
            return {"ok": True}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def delete_google_credentials(self):
        """Elimina POR COMPLETO las credenciales de Google y sus tokens.

        Borra google_credentials.json además de los tokens de autorización, de
        modo que no quede ningún rastro guardado. Después de esto el usuario
        tendría que volver a subir el archivo de credenciales para reconectar.
        """
        try:
            cfg_dir = _config_dir()
            archivos = [
                cfg_dir / "google_credentials.json",
                cfg_dir / "google_token.json",
                cfg_dir / "google_token_calendar.json",
            ]
            borrados = []
            for f in archivos:
                if f.exists():
                    f.unlink()
                    borrados.append(f.name)
            print(f"[GOOGLE] Credenciales eliminadas: {borrados or 'nada que borrar'}")
            return {"ok": True, "deleted": borrados}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def get_github_status(self):
        """Devuelve el estado de la conexion con GitHub."""
        try:
            cfg_path = _config_dir() / "api_keys.json"
            cfg = json.loads(cfg_path.read_text(encoding="utf-8")) if cfg_path.exists() else {}
            token = (cfg.get("github_token") or "").strip()
            if not token:
                return {"ok": True, "token": False, "connected": False, "username": ""}
            # Verificar token contra la API
            import urllib.request
            req = urllib.request.Request("https://api.github.com/user", headers={
                "Authorization": f"Bearer {token}",
            })
            try:
                with urllib.request.urlopen(req, timeout=10) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                    return {"ok": True, "token": True, "connected": True, "username": data.get("login", "")}
            except Exception:
                return {"ok": True, "token": True, "connected": False, "username": ""}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def save_github_token(self, token):
        """Guarda el token de GitHub y verifica la conexion."""
        try:
            cfg_path = _config_dir() / "api_keys.json"
            cfg = {}
            if cfg_path.exists():
                cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
            cfg["github_token"] = (token or "").strip()
            cfg_path.write_text(json.dumps(cfg, indent=4, ensure_ascii=False), encoding="utf-8")
            # Verificar
            if cfg["github_token"]:
                import urllib.request
                req = urllib.request.Request("https://api.github.com/user", headers={
                    "Authorization": f"Bearer {cfg['github_token']}",
                })
                try:
                    with urllib.request.urlopen(req, timeout=10) as resp:
                        data = json.loads(resp.read().decode("utf-8"))
                        return {"ok": True, "username": data.get("login", "")}
                except Exception as e:
                    return {"ok": True, "username": "", "warning": "Token guardado pero no se pudo verificar."}
            return {"ok": True, "username": ""}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def authorize_google(self):
        """Ejecuta el flujo OAuth de Google para Gmail y Calendar."""
        try:
            cfg_dir = _config_dir()
            creds_path = cfg_dir / "google_credentials.json"
            if not creds_path.exists():
                return {"ok": False, "error": "No hay google_credentials.json. Subi el archivo primero."}

            from google_auth_oauthlib.flow import InstalledAppFlow

            scopes = [
                "https://www.googleapis.com/auth/gmail.modify",
                "https://www.googleapis.com/auth/calendar.events",
            ]
            flow = InstalledAppFlow.from_client_secrets_file(str(creds_path), scopes)

            creds = flow.run_local_server(port=8090, open_browser=True, prompt="consent")

            # Guardar token para Gmail y Calendar
            gmail_token_path = cfg_dir / "google_token.json"
            gmail_token_path.write_text(creds.to_json(), encoding="utf-8")
            cal_token_path = cfg_dir / "google_token_calendar.json"
            cal_token_path.write_text(creds.to_json(), encoding="utf-8")

            return {"ok": True}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def detect_precise_location(self):
        """Detectar ubicación precisa usando geolocalización por IP avanzada + reverse geocoding."""
        import urllib.request
        # Intentar con ipinfo.io que da coordenadas
        try:
            req = urllib.request.Request(
                "https://ipapi.co/json/",
                headers={"User-Agent": "CYRA/1.0"}
            )
            resp = urllib.request.urlopen(req, timeout=8)
            data = json.loads(resp.read().decode())
            lat = data.get("latitude")
            lon = data.get("longitude")
            if lat and lon:
                # Reverse geocoding con Nominatim para dirección precisa
                rev_url = (
                    f"https://nominatim.openstreetmap.org/reverse?"
                    f"lat={lat}&lon={lon}&format=json&accept-language=es"
                    f"&addressdetails=1&zoom=18"
                )
                req2 = urllib.request.Request(rev_url, headers={"User-Agent": "CYRA/1.0"})
                resp2 = urllib.request.urlopen(req2, timeout=8)
                geo = json.loads(resp2.read().decode())
                if geo and geo.get("address"):
                    a = geo["address"]
                    road = a.get("road") or a.get("street") or a.get("pedestrian") or ""
                    house_number = a.get("house_number") or ""
                    neighbourhood = a.get("neighbourhood") or a.get("suburb") or a.get("quarter") or ""
                    city = a.get("city") or a.get("town") or a.get("village") or a.get("municipality") or ""
                    state = a.get("state") or ""
                    country = a.get("country") or ""

                    parts = []
                    if road:
                        parts.append(f"{road} #{house_number}" if house_number else road)
                    if neighbourhood:
                        parts.append(neighbourhood)
                    if city:
                        parts.append(city)
                    if state:
                        parts.append(state)
                    if country:
                        parts.append(country)

                    return {"ok": True, "location": ", ".join(parts), "lat": lat, "lon": lon}
            # Si no hay coordenadas, devolver solo ciudad
            if data.get("city"):
                loc = ", ".join(filter(None, [data.get("city"), data.get("region"), data.get("country_name")]))
                return {"ok": True, "location": loc + " (aprox. por IP)", "lat": lat, "lon": lon}
        except Exception as e:
            return {"ok": False, "error": str(e)}
        return {"ok": False, "error": "No se pudo detectar la ubicación"}

    def get_audio_devices(self):
        """Return lists of input and output audio devices (deduplicated by name)."""
        try:
            import sounddevice as sd
            devices = sd.query_devices()
            inputs = []
            outputs = []
            seen_in = set()
            seen_out = set()
            for idx, dev in enumerate(devices):
                name = dev.get('name', f'Device {idx}').strip()
                if int(dev.get('max_input_channels', 0)) > 0:
                    if name not in seen_in:
                        seen_in.add(name)
                        inputs.append({"id": idx, "name": name})
                if int(dev.get('max_output_channels', 0)) > 0:
                    if name not in seen_out:
                        seen_out.add(name)
                        outputs.append({"id": idx, "name": name})
            return {"inputs": inputs, "outputs": outputs}
        except Exception as e:
            return {"inputs": [], "outputs": [], "error": str(e)}

    # ---- Conversation Management API ----

    def open_folder(self, path):
        """Abre el explorador de archivos en la carpeta del archivo y lo selecciona."""
        try:
            import subprocess
            from pathlib import Path as _P
            p = _P(path)
            if p.is_file():
                # Abre la carpeta y selecciona el archivo
                subprocess.Popen(["explorer", "/select,", str(p)])
            else:
                subprocess.Popen(["explorer", str(p if p.is_dir() else p.parent)])
            return {"ok": True}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def open_file(self, path):
        """Abre un archivo con su aplicación por defecto (Word, Excel, PDF, etc.)."""
        try:
            from pathlib import Path as _P
            p = _P(path)
            if not p.exists():
                return {"ok": False, "error": "El archivo no existe."}
            try:
                os.startfile(str(p))  # type: ignore[attr-defined]
            except Exception:
                import subprocess
                subprocess.Popen(["cmd", "/c", "start", "", str(p)], shell=False)
            return {"ok": True}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def resolve_gmaps_link(self, url):
        """Resuelve un link corto de Google Maps a una dirección legible."""
        import urllib.request
        import re as _re
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"})
            resp = urllib.request.urlopen(req, timeout=10)
            final_url = resp.url
            # Intentar extraer coordenadas: @lat,lon o /search/lat,lon o /place/lat,lon
            m = _re.search(r"@(-?\d+\.\d+),(-?\d+\.\d+)", final_url)
            if not m:
                m = _re.search(r"/(?:search|place)/(-?\d+\.\d+),\+?(-?\d+\.\d+)", final_url)
            if m:
                lat, lon = m.group(1), m.group(2)
                geo_url = f"https://nominatim.openstreetmap.org/reverse?format=json&lat={lat}&lon={lon}&zoom=16&addressdetails=1"
                req2 = urllib.request.Request(geo_url, headers={"User-Agent": "CYRA-Assistant/2.0"})
                resp2 = urllib.request.urlopen(req2, timeout=8)
                data = json.loads(resp2.read().decode())
                return {"ok": True, "address": data.get("display_name", f"{lat}, {lon}"), "lat": lat, "lon": lon}
            m2 = _re.search(r"/place/([^/@?]+)", final_url)
            if m2:
                place = m2.group(1).replace("+", " ").replace("%20", " ")
                return {"ok": True, "address": place}
            return {"ok": False, "error": "No se pudo extraer la ubicación del link."}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def send_text_message(self, text, metadata=None):
        """Explicit desktop sends carry a local provenance receipt."""
        from core.input_intake import record,receipt_context
        receipt=record(text,metadata)
        if not receipt['accepted']:
            return {'ok':False,'error':'No se envió: falta identificar el gesto de envío. Revisá el texto y enviá con el botón o Enter.','receipt':receipt['id']}
        if text and self.ui.on_text_command:
            with receipt_context(receipt):self.ui.on_text_command(text)
            return {'ok':True,'receipt':receipt['id']}
        return {'ok':False,'error':'CYRA no está lista para recibir el mensaje.'}

    def operational_tasks_status(self):
        """Read-only summary; excludes job payloads, secrets and checkpoints."""
        from agent.task_queue import get_queue
        return {"ok": True, "tasks": get_queue().status()}

    def send_image_message(self, data_url, caption=""):
        """Recibe una imagen (data URL base64) desde el chat y la envía al
        backend para que Gemini la analice.

        data_url: string tipo 'data:image/png;base64,....'
        caption:  texto opcional que el usuario escribió junto a la imagen.
        """
        try:
            import base64, tempfile, time

            if not data_url or "," not in data_url:
                return {"ok": False, "error": "Imagen inválida."}

            # Separar cabecera (data:image/png;base64) del contenido base64.
            header, b64 = data_url.split(",", 1)
            # Detectar la extensión a partir del mime type.
            mime = "image/png"
            if ":" in header and ";" in header:
                mime = header.split(":", 1)[1].split(";", 1)[0] or "image/png"
            ext_map = {
                "image/png": ".png", "image/jpeg": ".jpg", "image/jpg": ".jpg",
                "image/webp": ".webp", "image/gif": ".gif", "image/bmp": ".bmp",
            }
            ext = ext_map.get(mime, ".png")

            raw = base64.b64decode(b64)

            # Guardar en un archivo temporal para que el backend lo procese.
            tmp_dir = Path(tempfile.gettempdir()) / "cyra_imgs"
            tmp_dir.mkdir(parents=True, exist_ok=True)
            fname = tmp_dir / f"img_{int(time.time()*1000)}{ext}"
            fname.write_bytes(raw)

            if self.ui.on_image_command:
                self.ui.on_image_command(str(fname), caption or "")
            return {"ok": True}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    # ---- PDF Documents API ----

    def pdf_upload(self, base64_data, filename, session_id="default"):
        """Sube y procesa un PDF desde el frontend (base64).

        base64_data: contenido del PDF en base64 (con o sin prefijo data:URL)
        filename:    nombre original del archivo
        session_id:  identificador de sesión (por defecto 'default')

        Retorna: {ok, doc_id, status, filename, page_count, chunk_count, message}
        """
        try:
            from actions.pdf_processor import upload_pdf
            return upload_pdf(
                base64_data=base64_data or "",
                filename=filename or "documento.pdf",
                session_id=str(session_id or "default"),
            )
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def pdf_status(self, doc_id):
        """Retorna el estado actual de procesamiento de un PDF.

        doc_id: ID del documento retornado por pdf_upload
        Retorna: {ok, doc_id, status, filename, page_count, chunk_count, error}
        """
        try:
            from actions.pdf_processor import get_pdf_status
            return get_pdf_status(doc_id=str(doc_id or ""))
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def pdf_list(self, session_id="default"):
        """Lista todos los PDFs activos de la sesión.

        Retorna: {ok, documents: [{doc_id, filename, status, page_count, ...}], count}
        """
        try:
            from actions.pdf_processor import list_pdf_documents
            return list_pdf_documents(session_id=str(session_id or "default"))
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def pdf_delete(self, doc_id):
        """Elimina un PDF de la sesión y del disco.

        doc_id: ID del documento a eliminar
        Retorna: {ok, message}
        """
        try:
            from actions.pdf_processor import delete_pdf_document
            return delete_pdf_document(doc_id=str(doc_id or ""))
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def pdf_query_context(self, query, doc_ids=None, session_id="default"):
        """Busca contexto relevante en los PDFs activos para una consulta.

        query:      pregunta o búsqueda
        doc_ids:    lista opcional de IDs específicos
        session_id: sesión del usuario

        Retorna: {ok, found, context_text, sources, chunks_retrieved}
        """
        try:
            from actions.pdf_processor import query_pdf_context
            return query_pdf_context(
                query=str(query or ""),
                doc_ids=list(doc_ids) if doc_ids else None,
                session_id=str(session_id or "default"),
            )
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def pdf_capabilities(self):
        """Retorna las capacidades reales del sistema de PDF.

        CYRA debe consultar esto antes de afirmar qué puede hacer con PDFs.
        Retorna: {enabled, status, supports, limits, ocr_info}
        """
        try:
            from actions.pdf_processor import get_pdf_capabilities
            return get_pdf_capabilities()
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def pdf_export_obsidian(self, doc_id):
        """Exporta un PDF procesado como nota Markdown al Vault de Obsidian.

        doc_id: ID del documento a exportar
        Retorna: {ok, note_path, message}
        """
        try:
            from actions.pdf_processor import export_to_obsidian
            return export_to_obsidian(doc_id=str(doc_id or ""))
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def conv_create(self, mode="chat", title=""):
        """Crea una nueva conversación. mode: 'chat' o 'voice'."""
        try:
            conv = create_conversation(mode=mode, title=title)
            return {"ok": True, "conversation": conv}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def conv_list(self, mode=None):
        """Lista todas las conversaciones. mode: 'chat', 'voice', o None para todas."""
        try:
            convs = list_conversations(mode=mode if mode else None)
            return {"ok": True, "conversations": convs}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def conv_load(self, conv_id):
        """Carga una conversación completa con mensajes."""
        try:
            conv = load_conversation(conv_id)
            if conv is None:
                return {"ok": False, "error": "No encontrada"}
            return {"ok": True, "conversation": conv}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def conv_memory_by_day(self, day=None):
        """Mensajes de un día concreto (memoria por días)."""
        try:
            from memory.conversation_manager import get_messages_by_day
            msgs = get_messages_by_day(day)
            return {"ok": True, "messages": msgs}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def conv_daily_memory(self):
        """Resumen de mensajes por día (para recordar conversaciones pasadas)."""
        try:
            from memory.conversation_manager import get_daily_memory
            return {"ok": True, "days": get_daily_memory()}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def conv_prune_old(self, days=30):
        """Purga conversaciones/mensajes más antiguos que `days` días."""
        try:
            from memory.conversation_manager import prune_conversations_older_than
            res = prune_conversations_older_than(days=int(days or 30))
            return {"ok": True, "removed_msgs": res.get("removed_msgs", 0), "removed_convs": res.get("removed_convs", 0)}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def conv_add_message(self, conv_id, role, content):
        """Agrega un mensaje a una conversación."""
        try:
            add_message(conv_id, role, content)
            return {"ok": True}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def conv_delete(self, conv_id):
        """Elimina una conversación (no permite borrar las de Telegram)."""
        try:
            if str(conv_id) == "chat_telegram":
                return {"ok": False, "error": "El chat de Telegram no se puede eliminar. Usá limpiar."}
            ok = delete_conversation(conv_id)
            return {"ok": ok}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def conv_delete_all(self):
        """Elimina todas las conversaciones excepto las de Telegram."""
        try:
            from memory.conversation_manager import CONVERSATIONS_DIR, _lock
            count = 0
            CONVERSATIONS_DIR.mkdir(parents=True, exist_ok=True)
            with _lock:
                for f in CONVERSATIONS_DIR.glob("*.json"):
                    if f.stem == "chat_telegram":
                        continue  # proteger las de Telegram
                    f.unlink()
                    count += 1
            return {"ok": True, "deleted": count}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    # ---- Tareas (Tasks) API ----

    def tareas_list(self):
        """Devuelve todas las tareas ordenadas de la fecha más próxima a la más lejana."""
        try:
            from actions.tareas import _load, _ordenar_por_fecha
            items = _ordenar_por_fecha(_load())
            return {"ok": True, "tareas": items}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def tareas_add(self, description, date="", time=""):
        """Crea una tarea manualmente desde la interfaz. La fecha es obligatoria."""
        try:
            from actions.tareas import crear_tarea
            if not (description or "").strip():
                return {"ok": False, "error": "La descripción es obligatoria."}
            if not (date or "").strip():
                return {"ok": False, "error": "La fecha es obligatoria."}
            tarea = crear_tarea(description, date or "", time or "")
            return {"ok": True, "tarea": tarea}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def tareas_update(self, task_id, description="", date="", time=""):
        """Edita una tarea existente desde la interfaz. La fecha es obligatoria."""
        try:
            from actions.tareas import editar_tarea
            if not (description or "").strip():
                return {"ok": False, "error": "La descripción es obligatoria."}
            if not (date or "").strip():
                return {"ok": False, "error": "La fecha es obligatoria."}
            tarea = editar_tarea(task_id, description=description, date=date, time=(time or ""))
            if tarea is None:
                return {"ok": False, "error": "No se encontró la tarea."}
            return {"ok": True, "tarea": tarea}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def tareas_complete(self, task_id):
        """Marca una tarea como completada por su ID."""
        try:
            from actions.tareas import tareas as _tareas_action
            msg = _tareas_action({"action": "complete", "task_id": task_id})
            return {"ok": True, "message": msg}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def tareas_delete(self, task_id):
        """Elimina una tarea por su ID."""
        try:
            from actions.tareas import tareas as _tareas_action
            msg = _tareas_action({"action": "delete", "task_id": task_id})
            return {"ok": True, "message": msg}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    # ---- Recordatorios / Alarmas API ----

    def recordatorios_list(self, kind=None):
        """Devuelve los pendientes ordenados. Si `kind` es 'reminder' o 'alarm', filtra por tipo."""
        try:
            from actions.recordatorios import listar_pendientes, listar_pendientes_por_tipo
            if kind in ("reminder", "alarm"):
                items = listar_pendientes_por_tipo(kind)
            else:
                items = listar_pendientes()
            return {"ok": True, "recordatorios": items}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def recordatorios_add(self, message, trigger_at="", kind="reminder", recurrence="none", action_prompt="", weekdays=None, alarm_sound="pulse", alarm_sound_path=""):
        """Crea un recordatorio/alarma desde la interfaz. `trigger_at` viene en ISO (fecha+hora)."""
        try:
            from actions.recordatorios import crear_recordatorio
            if not (message or "").strip():
                return {"ok": False, "error": "La descripción es obligatoria."}
            if not (trigger_at or "").strip():
                return {"ok": False, "error": "La fecha y hora son obligatorias."}
            # Crear en UN SOLO paso con el instante exacto (evita placeholders en
            # el pasado que el runner dispararía antes de fijar la hora real).
            item = crear_recordatorio(message, kind=kind, recurrence=recurrence,
                                      action_prompt=action_prompt, weekdays=weekdays,
                                      trigger_at_iso=trigger_at, alarm_sound=alarm_sound,
                                      alarm_sound_path=alarm_sound_path)
            if item is None:
                return {"ok": False, "error": "No se pudo crear el recordatorio."}
            return {"ok": True, "recordatorio": item}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def recordatorios_update(self, rem_id, message="", trigger_at="", recurrence="none", kind="reminder", action_prompt=None, weekdays=None, alarm_sound="pulse", alarm_sound_path=""):
        """Edita un recordatorio/alarma existente desde la interfaz."""
        try:
            from actions.recordatorios import editar_recordatorio_exacto
            if not (message or "").strip():
                return {"ok": False, "error": "La descripción es obligatoria."}
            if not (trigger_at or "").strip():
                return {"ok": False, "error": "La fecha y hora son obligatorias."}
            item = editar_recordatorio_exacto(
                rem_id, message=message, trigger_at_iso=trigger_at,
                recurrence=recurrence, kind=kind, action_prompt=action_prompt,
                weekdays=weekdays, alarm_sound=alarm_sound,
                alarm_sound_path=alarm_sound_path
            )
            if item is None:
                return {"ok": False, "error": "No se encontró el recordatorio."}
            return {"ok": True, "recordatorio": item}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def get_model_catalog(self, refresh=False):
        if not _feature_enabled("local_models"):
            return _license_denied("local_models")
        """Devuelve proveedores y modelos detectados por CYRA."""
        try:
            from core.model_catalog import list_models, refresh_catalog
            cfg_path = _config_dir() / "api_keys.json"
            cyra_path = _config_dir() / "cyra_config.json"
            cfg = json.loads(cfg_path.read_text(encoding="utf-8")) if cfg_path.exists() else {}
            cyra_cfg = json.loads(cyra_path.read_text(encoding="utf-8")) if cyra_path.exists() else {}
            if refresh or not list_models():
                catalog = refresh_catalog()
                models = catalog.get("models", [])
            else:
                models = list_models()
            hermes = cyra_cfg.get("hermes_agent", {})
            from core.capability_router import load_capability_config
            return {
                "ok": True,
                "models": models,
                "providers": cfg.get("custom_model_providers", []),
                "hermes": hermes if isinstance(hermes, dict) else {},
                "auto_routing": bool(cfg.get("auto_model_routing", True)),
                "capabilities": load_capability_config(),
            }
        except Exception as e:
            return {"ok": False, "error": str(e), "models": [], "providers": []}

    def save_custom_model_provider(self, provider=None):
        if not _feature_enabled("local_models"):
            return _license_denied("local_models")
        """Crea o actualiza un proveedor compatible con la API de OpenAI."""
        try:
            import re
            if not isinstance(provider, dict):
                return {"ok": False, "error": "Los datos del proveedor no son válidos."}
            name = str(provider.get("name") or "").strip()
            base_url = str(provider.get("base_url") or "").strip().rstrip("/")
            if not name:
                return {"ok": False, "error": "Ingresá un nombre para el proveedor."}
            if not re.match(r"^https?://", base_url, re.I):
                return {"ok": False, "error": "La URL base debe comenzar con http:// o https://."}
            provider_id = str(provider.get("id") or "").strip()
            if not provider_id:
                provider_id = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "custom"
            clean = {
                "id": provider_id,
                "name": name,
                "type": str(provider.get("type") or "openai_compatible"),
                "base_url": base_url,
                "api_key": str(provider.get("api_key") or "").strip(),
                "enabled": bool(provider.get("enabled", True)),
                "free_tier": bool(provider.get("free_tier", False)),
                "is_local": bool(provider.get("is_local", False)),
                "capability": max(1, min(10, int(provider.get("capability") or 7))),
                "models": [str(item).strip() for item in (provider.get("models") or []) if str(item).strip()],
            }
            cfg_path = _config_dir() / "api_keys.json"
            cyra_path = _config_dir() / "cyra_config.json"
            cfg = json.loads(cfg_path.read_text(encoding="utf-8")) if cfg_path.exists() else {}
            providers = [item for item in cfg.get("custom_model_providers", []) if isinstance(item, dict) and item.get("id") != provider_id]
            providers.append(clean)
            cfg["custom_model_providers"] = providers
            cfg.setdefault("auto_model_routing", True)
            cfg_path.write_text(json.dumps(cfg, indent=4, ensure_ascii=False), encoding="utf-8")
            _sync_config_to_internal(cfg_path)
            if cyra_path.exists():
                cyra_cfg = json.loads(cyra_path.read_text(encoding="utf-8"))
                cyra_cfg["custom_model_providers"] = providers
                cyra_cfg["auto_model_routing"] = cfg["auto_model_routing"]
                cyra_path.write_text(json.dumps(cyra_cfg, indent=4, ensure_ascii=False), encoding="utf-8")
            from core.model_catalog import refresh_catalog
            return {"ok": True, **refresh_catalog()}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def delete_custom_model_provider(self, provider_id=""):
        if not _feature_enabled("local_models"):
            return _license_denied("local_models")
        try:
            cfg_path = _config_dir() / "api_keys.json"
            cyra_path = _config_dir() / "cyra_config.json"
            cfg = json.loads(cfg_path.read_text(encoding="utf-8")) if cfg_path.exists() else {}
            providers = [item for item in cfg.get("custom_model_providers", []) if not isinstance(item, dict) or item.get("id") != provider_id]
            cfg["custom_model_providers"] = providers
            cfg_path.write_text(json.dumps(cfg, indent=4, ensure_ascii=False), encoding="utf-8")
            _sync_config_to_internal(cfg_path)
            if cyra_path.exists():
                cyra_cfg = json.loads(cyra_path.read_text(encoding="utf-8"))
                cyra_cfg["custom_model_providers"] = providers
                cyra_path.write_text(json.dumps(cyra_cfg, indent=4, ensure_ascii=False), encoding="utf-8")
            from core.model_catalog import refresh_catalog
            return {"ok": True, **refresh_catalog()}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    # ── Modelos: estado, asignaciones, eliminación de proveedores y diagnóstico ──

    _TASK_DEFAULTS = {
        "code":      "ollama-coder",
        "reasoning": "ollama-reasoner",
        "creative":  "claude-sonnet",
        "fast":      "gemini-flash-lite",
        # 'chat' se resuelve desde get_chat_model_info() — no hardcodeado aquí.
    }

    def _models_cfg(self) -> dict:
        """Lee config estructurada: preferencias en cyra_config.json + secretos en ConfigRegistry."""
        try:
            from core.model_settings import load_merged_model_config
            return load_merged_model_config(_config_dir())
        except Exception:
            result: dict = {}
            for path in (_config_dir() / "api_keys.json", _config_dir() / "cyra_config.json"):
                try:
                    if path.exists():
                        result.update(json.loads(path.read_text(encoding="utf-8")))
                except Exception:
                    pass
            return result

    def get_models_config_summary(self):
        """Devuelve la estructura agrupada de Modelos & APIs sin exponer secretos."""
        if not _feature_enabled("local_models"):
            return _license_denied("local_models")
        try:
            from core.model_settings import get_structured_models_config
            return get_structured_models_config(_config_dir())
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def _model_availability_map(self) -> dict:
        availability = {}
        try:
            from core.model_catalog import list_models
            for m in list_models():
                availability[str(m.get("id") or "")] = bool(m.get("available"))
        except Exception:
            pass
        return availability

    def _resolve_assignment(self, router_id: str, cfg: dict, availability: dict) -> dict:
        """Resuelve el modelo real detrás de un id de enrutado y su disponibilidad."""
        router_id = str(router_id or "").strip() or "openrouter-local"

        # Prefijo ollama:: (ej. "ollama::qwen3-coder:latest")
        if router_id.startswith("ollama::"):
            model_name = router_id[len("ollama::"):]
            return {
                "id": router_id, "model": model_name, "provider": "ollama",
                "available": bool(availability.get(router_id, availability.get(f"ollama::{model_name}", False))),
            }

        # Prefijo groq:: (ej. "groq::llama-3.3-70b-versatile")
        if router_id.startswith("groq::"):
            model_name = router_id[len("groq::"):]
            return {
                "id": router_id, "model": model_name, "provider": "groq",
                "available": bool(availability.get(router_id, False)),
            }

        # Prefijo custom:: (ej. "custom::omniroute::auto-free")
        if router_id.startswith("custom::"):
            parts = router_id.split("::", 2)
            model_name = parts[2] if len(parts) > 2 else parts[-1]
            return {
                "id": router_id, "model": model_name, "provider": parts[1] if len(parts) > 1 else "custom",
                "available": bool(availability.get(router_id, False)),
            }

        # OpenRouter local / 9ROUUTER (lectura ligera del catálogo sin bloquear con sondeos HTTP)
        if router_id in ("openrouter-local", "9rouuter", "omniroute", "openrouter"):
            omni_cfg = cfg.get("omniroute") if isinstance(cfg.get("omniroute"), dict) else {}
            enabled = bool(omni_cfg.get("enabled", True))
            cached_avail = any(
                bool(val) for key, val in availability.items()
                if key.startswith("custom::omniroute::")
            )
            return {
                "id": router_id,
                "model": cfg.get("chat_model_name") or "auto-free",
                "provider": "9rouuter",
                "available": bool(enabled and cached_avail),
            }

        ollama_roles = {
            "ollama-cognitive": "ollama_model_cognitive",
            "ollama-coder":     "ollama_model_coder",
            "ollama-reasoner":  "ollama_model_reasoner",
        }
        if router_id in ollama_roles:
            real = str(cfg.get(ollama_roles[router_id]) or "").strip()
            return {
                "id": router_id, "model": real or router_id, "provider": "ollama",
                "available": bool(availability.get(f"ollama::{real}", False)),
            }

        provider = router_id.split("-")[0] if "-" in router_id else router_id
        return {
            "id": router_id, "model": router_id, "provider": provider,
            "available": bool(availability.get(router_id, False)),
        }

    def models_active_status(self):
        """Modelos en uso ahora mismo (lectura ligera, sin sondeos de red).

        La fila CHAT del HUD usa ``get_chat_model_info()`` de ai_router,
        que sabe interpretar correctamente ``chat_model_provider`` y
        ``chat_model_name`` sin depender del catálogo de disponibilidad.
        """
        try:
            cfg = self._models_cfg()
            availability = self._model_availability_map()
            vision_cfg = {}
            try:
                from core.capability_router import load_capability_config
                vision_cfg = load_capability_config().get("vision", {}) or {}
            except Exception:
                pass
            task_routing = cfg.get("task_routing") if isinstance(cfg.get("task_routing"), dict) else {}
            tasks = {}
            for task, fallback in self._TASK_DEFAULTS.items():
                tasks[task] = self._resolve_assignment(str(task_routing.get(task) or fallback), cfg, availability)

            # CHAT: usar get_chat_model_info() que sabe resolver todos los proveedores
            chat_info = {}
            try:
                from core.ai_router import get_chat_model_info
                chat_info = get_chat_model_info()
            except Exception:
                pass
            chat_assignment = {
                "id":       chat_info.get("provider_id", "9rouuter"),
                "model":    chat_info.get("model_display") or chat_info.get("model_id") or "auto-free",
                "provider": chat_info.get("provider_id", "9rouuter"),
                "available": chat_info.get("available", False),
                "status":   chat_info.get("status", "NO DISPONIBLE"),
            }

            default_id = str(cfg.get("default_ai_model") or "openrouter-local")
            vision_model = str(vision_cfg.get("model") or "").strip()
            vision_provider = str(vision_cfg.get("provider") or "auto")
            has_gemini = bool(cfg.get("gemini_api_key"))
            has_openrouter = bool(cfg.get("openrouter_api_key"))
            vision_available = None
            if vision_model:
                in_map = bool(availability.get(vision_model, availability.get(f"ollama::{vision_model}", False)))
                if in_map:
                    vision_available = True
                elif "gemini" in vision_model.lower() and has_gemini:
                    vision_available = True
                elif ("openrouter" in vision_model.lower() or "claude" in vision_model.lower() or "gpt" in vision_model.lower()) and has_openrouter:
                    vision_available = True
                else:
                    vision_available = False
            else:
                if (vision_provider in ("auto", "gemini") and has_gemini) or (vision_provider in ("auto", "openrouter") and has_openrouter):
                    vision_available = True
                else:
                    vision_available = any(v for k, v in availability.items() if "vl" in k.lower() or "vision" in k.lower() or "llava" in k.lower())
            return {
                "ok": True,
                "auto_routing": bool(cfg.get("auto_model_routing", True)),
                "default": chat_assignment,   # CHAT es el modelo "por defecto" del HUD
                "tasks": tasks,
                "chat": chat_assignment,       # campo explícito para consumo directo
                "vision": {
                    "provider": vision_provider,
                    "model": vision_model,
                    "enabled": vision_cfg.get("enabled", True),
                    "available": vision_available,
                },
            }
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def get_chat_model_info(self):
        """Devuelve info del modelo de CHAT activo (proveedor, modelo, disponibilidad).
        Exponiendo esta función a pywebview, la UI puede mostrar/editar la config.
        """
        try:
            from core.ai_router import get_chat_model_info, CHAT_PROVIDERS
            info = get_chat_model_info()
            info["providers"] = CHAT_PROVIDERS
            return {"ok": True, **info}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def set_chat_model(self, provider_id="", model_name=""):
        """Guarda la selección de proveedor+modelo de CHAT del usuario.
        Llamado desde la UI cuando el usuario elige en el selector.
        """
        try:
            from core.ai_router import set_chat_model
            result = set_chat_model(str(provider_id).strip(), str(model_name).strip())
            return result
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def models_startup_status(self):
        """Testeo al iniciar: sondea proveedores, informa motivos de fallo y asignaciones."""
        if not _feature_enabled("local_models"):
            return _license_denied("local_models")
        try:
            from core.model_catalog import refresh_catalog
            catalog = refresh_catalog()
            models = catalog.get("models", [])
        except Exception as e:
            return {"ok": False, "error": str(e)}
        cfg = self._models_cfg()
        providers: dict[str, dict] = {}
        known_custom = {str(p.get("id") or "").strip(): p for p in cfg.get("custom_model_providers", []) if isinstance(p, dict)}
        deletable_api_keys = {"gemini", "openrouter", "groq", "openai", "anthropic", "deepseek"}
        for m in models:
            pid = str(m.get("provider") or "desconocido")
            bucket = providers.setdefault(pid, {"id": pid, "total": 0, "available": 0, "errors": [], "models": []})
            bucket["total"] += 1
            if m.get("available"):
                bucket["available"] += 1
            err = str(m.get("last_error") or "").strip()
            if err and err not in bucket["errors"]:
                bucket["errors"].append(err)
            bucket["models"].append({
                "id": m.get("id"), "name": m.get("display_name"),
                "available": bool(m.get("available")), "error": err,
            })
        for bucket in providers.values():
            pid = bucket["id"]
            if pid in deletable_api_keys:
                bucket["removable"] = True
                bucket["kind"] = "api_key"
                bucket["configured"] = bool(str(cfg.get(f"{pid}_api_key") or "").strip())
            elif pid in ("ollama", "omniroute", "hermes"):
                bucket["removable"] = True
                bucket["kind"] = "local"
                bucket["configured"] = True
            elif pid in known_custom:
                bucket["removable"] = True
                bucket["kind"] = "custom"
                bucket["configured"] = True
                bucket["base_url"] = str(known_custom[pid].get("base_url") or "").strip()
                bucket["name"] = str(known_custom[pid].get("name") or pid).strip()
            else:
                bucket["removable"] = False
                bucket["kind"] = "historico"
                bucket["configured"] = False
        provider_rows = sorted(providers.values(), key=lambda b: (b["available"] == 0, b["id"]))
        assignments = self.models_active_status()
        # Modelos reasignados por la conmutación automática (configurado != en uso)
        routing_changes = []
        if assignments.get("ok"):
            saved_routing = cfg.get("task_routing") if isinstance(cfg.get("task_routing"), dict) else {}
            for task in ("code", "reasoning", "creative", "fast"):
                configurado = str(saved_routing.get(task) or self._TASK_DEFAULTS.get(task) or "").strip()
                activo = (assignments.get("tasks") or {}).get(task) or {}
                activo_id = str(activo.get("id") or "").strip()
                if configurado and activo_id and configurado != activo_id:
                    routing_changes.append({"task": task, "configurado": configurado, "activo": activo_id})
        return {
            "ok": True,
            "providers": provider_rows,
            "available_count": sum(1 for m in models if m.get("available")),
            "total_count": len(models),
            "assignments": assignments,
            "auto_routing": assignments.get("auto_routing", True) if assignments.get("ok") else True,
            "routing_changes": routing_changes,
        }

    def remove_model_provider(self, provider_id=""):
        """Elimina un proveedor configurado; sus modelos salen del catálogo."""
        if not _feature_enabled("local_models"):
            return _license_denied("local_models")
        pid = str(provider_id or "").strip()
        if not pid:
            return {"ok": False, "error": "Falta el proveedor a eliminar."}
        builtin = {"gemini": "gemini", "openrouter": "openrouter", "groq": "groq",
                   "openai": "openai", "anthropic": "anthropic", "deepseek": "deepseek"}
        if pid in builtin:
            result = self.delete_api_key(builtin[pid])
            try:
                from core.model_catalog import refresh_catalog
                refresh_catalog()
            except Exception:
                pass
            return result
        if pid in ("ollama", "omniroute", "hermes"):
            cfg = self._models_cfg()
            updates: dict = {}
            if pid == "ollama":
                updates["ollama_enabled"] = False
            elif pid == "omniroute":
                omni = cfg.get("omniroute") if isinstance(cfg.get("omniroute"), dict) else {}
                omni["enabled"] = False
                updates["omniroute"] = omni
                try:
                    from core.capability_router import load_capability_config, save_capability_config
                    caps = load_capability_config()
                    router = caps.get("model_router")
                    if isinstance(router, dict) and isinstance(router.get("omniroute"), dict):
                        router["omniroute"]["enabled"] = False
                        save_capability_config(caps)
                except Exception:
                    pass
            else:
                hermes = cfg.get("hermes_agent") if isinstance(cfg.get("hermes_agent"), dict) else {}
                hermes["enabled"] = False
                updates["hermes_agent"] = hermes
            from core.model_settings import save_model_preferences
            save_model_preferences(updates, config_dir=_config_dir())
            _sync_config_to_internal(_config_dir() / "api_keys.json")
            try:
                from core.model_catalog import refresh_catalog
                refresh_catalog()
            except Exception:
                pass
            return {"ok": True, "removed": pid}
        return self.delete_custom_model_provider(pid)

    _PROVIDER_HINTS = (
        ("falta la api key", "Falta la API key: pegala en la sección de claves y guardá."),
        ("10061", "El servidor está apagado o el puerto está cerrado. Iniciá el servicio local."),
        ("10060", "El servidor no responde (timeout). Revisá firewall/red."),
        ("timed out", "El servidor no responde a tiempo. Revisá que esté iniciado."),
        ("401", "Credenciales inválidas o token vencido."),
        ("402", "Sin créditos disponibles en el proveedor."),
        ("404", "Endpoint no encontrado: revisá la URL base del proveedor."),
        ("getaddrinfo", "Sin conexión a internet o DNS fallando."),
    )

    def _friendly_motive(self, raw: str) -> str:
        low = (raw or "").lower()
        for marker, hint in self._PROVIDER_HINTS:
            if marker in low:
                return hint
        return raw or "El proveedor no respondió en la última revisión."

    def _signal_hermes_bridge(self, provider_id: str, motivo: str) -> str:
        """Deposita una señal ASSISTANCE_REQUEST en el CYRA_Bridge del Vault de Obsidian."""
        try:
            from actions.obsidian_brain import get_vault_dir
            from datetime import datetime
            signals = Path(str(get_vault_dir())) / "CYRA_Bridge" / "Signals"
            signals.mkdir(parents=True, exist_ok=True)
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            note = signals / f"{stamp}_PROVIDER_DOWN.md"
            note.write_text(
                "---\n"
                "type: ASSISTANCE_REQUEST\n"
                "priority: MEDIUM\n"
                "status: PENDING\n"
                f"subject: Proveedor de IA no disponible: {provider_id}\n"
                f"timestamp: {datetime.now().isoformat()}\n"
                "---\n\n"
                "# Contexto\n\n"
                f"CYRA detectó que el proveedor `{provider_id}` no está disponible.\n\n"
                f"Motivo detectado: {motivo}\n\n"
                "# Objetivo\n\n"
                "Diagnosticar la causa raíz y proponer la restauración del proveedor.\n\n"
                "# Recursos\n\n"
                "- core/model_catalog.py (refresh_catalog, last_error por modelo)\n"
                "- ui/ui.py (remove_model_provider, diagnose_provider_with_hermes)\n",
                encoding="utf-8",
            )
            return str(note)
        except Exception:
            return ""

    def diagnose_provider_with_hermes(self, provider_id=""):
        """Si un proveedor configurado no está disponible: informa el motivo y pide
        diagnóstico a Hermes; si Hermes no responde, deja una señal en el bridge
        y devuelve la indicación para el usuario."""
        pid = str(provider_id or "").strip()
        if not pid:
            return {"ok": False, "error": "Falta el proveedor a diagnosticar."}
        motivo = ""
        try:
            from core.model_catalog import list_models
            motivos = []
            for m in list_models():
                if str(m.get("provider") or "") != pid:
                    continue
                err = str(m.get("last_error") or "").strip()
                if err and err not in motivos:
                    motivos.append(err)
            motivo = motivos[0] if motivos else ""
        except Exception:
            pass
        motivo = self._friendly_motive(motivo)
        try:
            from actions.hermes_connector import hermes_status, hermes_query
            status = hermes_status()
            if status.get("status") == "online":
                consulta = (
                    f"Diagnóstico solicitado por CYRA: el proveedor de IA '{pid}' no está disponible. "
                    f"Motivo detectado: {motivo}. "
                    "Indicá pasos concretos y breves para restaurarlo o confirmar su baja."
                )
                respuesta = str(hermes_query(consulta) or "").strip()
                if respuesta and "no está disponible por API ni CLI" not in respuesta:
                    return {"ok": True, "provider": pid, "motivo": motivo, "via": "hermes", "solucion": respuesta}
        except Exception:
            pass
        senal = self._signal_hermes_bridge(pid, motivo)
        return {
            "ok": True, "provider": pid, "motivo": motivo, "via": "local",
            "solucion": motivo,
            "senal": senal,
            "mensaje": "Hermes no respondió; se dejó una señal en CYRA_Bridge/Signals para seguimiento.",
        }

    _WORKFLOW_LABELS = {
        "ASSISTANCE_REQUEST": "Solicitud de asistencia",
        "PROVIDER_DOWN": "Proveedor caído",
        "INSTALLED_TOOL": "Herramienta instalada",
        "DASHBOARD_IMPROVEMENT": "Mejora de interfaz",
        "INTEGRATION_SOLUTION": "Solución de integración",
        "TEST": "Prueba",
        "NOTIFICATION": "Notificación",
    }
    _WORKFLOW_REQUEST_TYPES = {"ASSISTANCE_REQUEST", "PROVIDER_DOWN", "ERROR", "URGENT", "BUG", "REQUEST"}

    def _hermes_parse_front(self, texto: str) -> dict:
        meta = {}
        try:
            front = texto.split("---", 2)[1] if texto.count("---") >= 2 else ""
        except Exception:
            front = ""
        for linea in front.splitlines():
            if ":" in linea:
                key, _, value = linea.partition(":")
                meta[key.strip()] = value.strip().strip('"')
        return meta

    def hermes_dashboard(self):
        """Panel de interacción CYRA ↔ Hermes: estado, agentes y señales del bridge (workflow + proceso)."""
        try:
            from actions.hermes_connector import hermes_status
            status = hermes_status()
        except Exception as e:
            status = {"status": "error", "error": str(e)}
        señales = []
        try:
            from actions.obsidian_brain import get_vault_dir
            vault = Path(str(get_vault_dir()))
            signals_dir = vault / "CYRA_Bridge" / "Signals"
            responses_dir = vault / "CYRA_Bridge" / "Responses"
            respuestas = []
            if responses_dir.exists():
                for note in sorted(responses_dir.glob("*.md"), reverse=True)[:40]:
                    meta = self._hermes_parse_front(note.read_text(encoding="utf-8", errors="replace"))
                    respuestas.append({
                        "archivo": note.name,
                        "timestamp": meta.get("timestamp", ""),
                        "asunto": meta.get("subject", note.stem),
                        "type": meta.get("type", ""),
                    })
            if signals_dir.exists():
                final_states = {"COMPLETED", "DONE", "RESUELTO", "REVISADO", "CORREGIDO", "FINALIZADO", "CERRADO", "VERIFICADO"}
                for note in sorted(signals_dir.glob("*.md"), reverse=True)[:12]:
                    texto = note.read_text(encoding="utf-8", errors="replace")
                    meta = self._hermes_parse_front(texto)
                    tipo = str(meta.get("type") or "DESCONOCIDO").upper()
                    estado_raw = str(meta.get("status") or "?").upper()
                    asunto = str(meta.get("subject") or note.stem)
                    reviewer = str(meta.get("reviewer") or "").strip()
                    if not reviewer:
                        reviewer = "Hermes Agent" if tipo in self._WORKFLOW_REQUEST_TYPES else "CYRA Desktop"
                    respuesta = ""
                    process = "PENDING"
                    proces_label = "PENDIENTE · esperando revisión de " + reviewer
                    if estado_raw in final_states:
                        process = "COMPLETED"
                        proces_label = "FINALIZADO · revisado y " + estado_raw.lower() + " por " + reviewer
                    else:
                        def _norm(txt: str) -> str:
                            import re
                            return re.sub(r"[^a-z0-9]+", " ", str(txt or "").lower()).strip()
                        ns = _norm(asunto)
                        for r in respuestas:
                            nr = _norm(r["asunto"])
                            tokens = [t for t in nr.split() if len(t) > 3]
                            if (ns and nr and (ns in nr or nr in ns)) or (tokens and sum(1 for t in tokens if t in ns) >= 2):
                                respuesta = r["archivo"]
                                break
                        if respuesta:
                            process = "IN_PROGRESS"
                            proces_label = "EN PROGRESO · respondida por Hermes (" + respuesta + ") · falta validar"
                        elif estado_raw == "PENDING":
                            proces_label = "PENDIENTE · esperando revisión de " + reviewer
                        else:
                            proces_label = estado_raw + " · revisa " + reviewer
                    señales.append({
                        "archivo": note.name,
                        "timestamp": meta.get("timestamp") or note.stem,
                        "tipo": tipo,
                        "estado": estado_raw,
                        "asunto": asunto,
                        "workflow": self._WORKFLOW_LABELS.get(tipo, tipo.replace("_", " ").title()),
                        "reviewer": reviewer,
                        "process": proces_label,
                        "process_state": process,
                        "respuesta": respuesta,
                    })
        except Exception:
            pass
        cfg = self._models_cfg()
        hermes_cfg = cfg.get("hermes_agent") if isinstance(cfg.get("hermes_agent"), dict) else {}
        bridge_dir = ""
        try:
            from actions.obsidian_brain import get_vault_dir
            bridge_dir = str(Path(str(get_vault_dir())) / "CYRA_Bridge" / "Signals")
        except Exception:
            pass
        return {
            "ok": True,
            "status": status,
            "config": {
                "enabled": bool(hermes_cfg.get("enabled", False)),
                "url": str(hermes_cfg.get("url") or "http://127.0.0.1:9119"),
                "free_tier": bool(hermes_cfg.get("free_tier", True)),
                "models": hermes_cfg.get("models") or [],
            },
            "signals": señales,
            "bridge_dir": bridge_dir,
        }

    # ── Herramientas del sistema (panel del sidebar) ──

    _SYSTEM_TOOLS = (
        {"id": "system_monitor", "title": "Estado del sistema", "category": "Sistema", "direct": True,
         "desc": "CPU, RAM y batería en tiempo real.",
         "prompt": "Mostrame el estado del sistema: CPU, RAM y batería."},
        {"id": "windows_settings", "title": "Limpieza de Windows", "category": "Sistema",
         "desc": "Temporales, papelera y espacio en disco.",
         "prompt": "Limpiá los archivos temporales y la papelera de Windows y decime cuánto espacio liberaste."},
        {"id": "app_control", "title": "Control de aplicaciones", "category": "Sistema",
         "desc": "Abrir, cerrar, enfocar, maximizar o minimizar apps.",
         "prompt": "¿Qué aplicaciones tengo abiertas ahora?"},
        {"id": "file_controller", "title": "Archivos y carpetas", "category": "Sistema",
         "desc": "Buscar, mover, copiar, borrar y crear archivos.",
         "prompt": "Buscá los archivos modificados hoy en Documentos."},
        {"id": "terminal_agent", "title": "Terminal", "category": "Sistema",
         "desc": "Ejecutar comandos PowerShell/CMD con supervisión.",
         "prompt": "Ejecutá 'ipconfig /flushdns' y contame el resultado."},
        {"id": "comfyui_status", "title": "Estado de ComfyUI", "category": "IA Local", "direct": True,
         "desc": "Modelos y motor de imágenes local.",
         "prompt": "¿Está ComfyUI corriendo? Mostrame su estado."},
        {"id": "models_status", "title": "Estado de modelos", "category": "IA Local", "direct": True,
         "desc": "Testeo de proveedores y modelos disponibles.",
         "prompt": "Testeá todos los proveedores de modelos y mostrame cuáles están disponibles."},
        {"id": "image_generation", "title": "Generar imagen", "category": "IA Local",
         "desc": "Crear imágenes con ComfyUI local.",
         "prompt": "Generame una imagen de prueba 1:1 con el estilo CYRA."},
        {"id": "document_creator", "title": "Crear documento", "category": "Documentos",
         "desc": "PDF, Word, Excel y presentaciones.",
         "prompt": "Creame un PDF con un resumen del estado actual del sistema."},
        {"id": "git_control", "title": "Git / GitHub", "category": "Documentos",
         "desc": "Commits, ramas, push y estado de repos.",
         "prompt": "Mostrame el estado de git de mis proyectos abiertos."},
        {"id": "gmail_control", "title": "Gmail", "category": "Comunicaciones",
         "desc": "Leer, enviar, buscar y archivar correos.",
         "prompt": "¿Tengo correos nuevos sin leer? Resumilos."},
        {"id": "telegram_bot", "title": "Telegram", "category": "Comunicaciones",
         "desc": "Bot de Telegram y mensajería.",
         "prompt": "¿Está activo el bot de Telegram? Mostrame los últimos mensajes."},
        {"id": "whatsapp", "title": "WhatsApp", "category": "Comunicaciones",
         "desc": "Control de WhatsApp Web.",
         "prompt": "Revisá si hay mensajes nuevos de WhatsApp."},
        {"id": "google_calendar", "title": "Google Calendar", "category": "Google",
         "desc": "Eventos, recordatorios y agenda.",
         "prompt": "¿Qué eventos tengo hoy en Google Calendar?"},
        {"id": "google_drive", "title": "Google Drive", "category": "Google",
         "desc": "Subir, descargar y buscar archivos.",
         "prompt": "Listá los últimos archivos modificados en mi Drive."},
        {"id": "weather_report", "title": "Clima", "category": "Información",
         "desc": "Clima actual y pronóstico extendido.",
         "prompt": "¿Cómo está el clima ahora y cómo va a estar mañana?"},
        {"id": "noticias", "title": "Noticias", "category": "Información",
         "desc": "Panel de noticias en tiempo real.",
         "prompt": "Dame las noticias más importantes de hoy."},
        {"id": "web_search", "title": "Búsqueda web", "category": "Información",
         "desc": "Buscar información en internet.",
         "prompt": "Buscá en la web las últimas novedades de IA local."},
        {"id": "tareas", "title": "Tareas", "category": "Productividad",
         "desc": "Gestión de tareas con fechas y horas.",
         "prompt": "¿Qué tareas tengo pendientes para hoy?"},
        {"id": "recordatorios", "title": "Recordatorios", "category": "Productividad",
         "desc": "Recordatorios y alarmas.",
         "prompt": "¿Qué recordatorios tengo programados?"},
        {"id": "screen_vision", "title": "Visión de pantalla", "category": "Visión",
         "desc": "Analizar lo que se ve en la pantalla.",
         "prompt": "Mirá mi pantalla y decime qué estoy haciendo."},
        {"id": "spotify_control", "title": "Spotify", "category": "Medios",
         "desc": "Reproducir, pausar y controlar música.",
         "prompt": "¿Qué está sonando en Spotify?"},
        {"id": "youtube_video", "title": "YouTube", "category": "Medios",
         "desc": "Reproducción de videos de YouTube.",
         "prompt": "Poneme un video de YouTube de música para concentrarme."},
        {"id": "screensaver_guard", "title": "Protector de pantalla", "category": "Seguridad", "direct": True,
         "desc": "Ojo ámbar biométrico a pantalla completa; identifica por cámara y concede o niega el acceso.",
         "prompt": "Activá el protector de pantalla de CYRA."},
        {"id": "screensaver_idle", "title": "Protector automático", "category": "Seguridad", "direct": True,
         "desc": "El ojo aparece solo tras el tiempo de inactividad configurado.",
         "prompt": "Activá el protector automático por inactividad."},
    )

    def system_tools_list(self):
        """Catálogo de herramientas del sistema para el panel del sidebar."""
        return {"ok": True, "tools": [dict(tool) for tool in self._SYSTEM_TOOLS]}

    def run_system_tool(self, tool_id=""):
        """Ejecución directa de herramientas de consulta seguras (sin parámetros)."""
        tid = str(tool_id or "").strip()
        try:
            if tid == "system_monitor":
                from actions.system_monitor import system_monitor
                return {"ok": True, "result": str(system_monitor())}
            if tid == "comfyui_status":
                from actions.comfyui_bridge import comfyui_status
                state = comfyui_status()
                online = bool(state.get("api_online"))
                resumen = "Conectado" if online else "Cerrado"
                return {"ok": True, "result": f"ComfyUI: {resumen} · {state.get('model_count', 0)} modelos · {state.get('device', '')}".strip()}
            if tid == "models_status":
                status = self.models_startup_status()
                if not status.get("ok"):
                    return {"ok": False, "error": status.get("error", "No se pudo testear.")}
                return {"ok": True, "result": f"Modelos: {status.get('available_count', 0)}/{status.get('total_count', 0)} disponibles · auto-routing {'ON' if status.get('auto_routing') else 'OFF'}"}
            if tid in ("screensaver_guard", "screensaver_idle"):
                from actions.screensaver_guard import screensaver_guard
                if tid == "screensaver_idle":
                    msg = screensaver_guard({"action": "watch"})
                else:
                    msg = screensaver_guard({"action": "start"})
                return {"ok": True, "result": msg}
            return {"ok": False, "error": "Esta herramienta se ejecuta pidiéndosela a CYRA desde el chat."}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def save_model_routing_settings(self, auto_routing=True, hermes=None):
        if not _feature_enabled("local_models"):
            return _license_denied("local_models")
        """Guarda la conmutación automática y la conexión con Hermes."""
        try:
            cfg_path = _config_dir() / "api_keys.json"
            cyra_path = _config_dir() / "cyra_config.json"
            cfg = json.loads(cfg_path.read_text(encoding="utf-8")) if cfg_path.exists() else {}
            cyra_cfg = json.loads(cyra_path.read_text(encoding="utf-8")) if cyra_path.exists() else {}
            cfg["auto_model_routing"] = bool(auto_routing)
            cyra_cfg["auto_model_routing"] = bool(auto_routing)
            if isinstance(hermes, dict):
                previous = cyra_cfg.get("hermes_agent", {}) if isinstance(cyra_cfg.get("hermes_agent"), dict) else {}
                previous.update({
                    "enabled": bool(hermes.get("enabled", False)),
                    "url": str(hermes.get("url") or "http://127.0.0.1:9119").strip().rstrip("/"),
                    "api_key": str(hermes.get("api_key") or "").strip(),
                    "free_tier": bool(hermes.get("free_tier", True)),
                    "models": [str(item).strip() for item in (hermes.get("models") or []) if str(item).strip()],
                })
                cyra_cfg["hermes_agent"] = previous
                cfg["hermes_agent"] = previous
            cfg_path.write_text(json.dumps(cfg, indent=4, ensure_ascii=False), encoding="utf-8")
            cyra_path.write_text(json.dumps(cyra_cfg, indent=4, ensure_ascii=False), encoding="utf-8")
            _sync_config_to_internal(cfg_path)
            from core.model_catalog import refresh_catalog
            return {"ok": True, **refresh_catalog()}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def save_capability_routing(self, settings=None):
        if _installed_plan() == "Free":
            return _license_denied("vision")
        """Guarda Visión/Investigación/Navegación sin modificar Audio y Voz."""
        try:
            from core.capability_router import save_capability_config
            result = save_capability_config(settings if isinstance(settings, dict) else {})
            # Exponer OmniRoute al catálogo OpenAI-compatible.
            omni = result.get("config", {}).get("model_router", {}).get("omniroute", {})
            for name in ("api_keys.json", "cyra_config.json"):
                path = _config_dir() / name
                cfg = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
                cfg["omniroute"] = {
                    "enabled": bool(omni.get("enabled", True)),
                    "url": str(omni.get("url") or "http://localhost:20128").rstrip("/"),
                    "api_key": str(omni.get("api_key") or ""),
                    "free_tier": True,
                }
                path.write_text(json.dumps(cfg, indent=4, ensure_ascii=False), encoding="utf-8")
            return result
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def save_site_credential(self, domain="", username="", password=""):
        if not _feature_enabled("browser"):
            return _license_denied("browser")
        """Guarda acceso autorizado en Windows; nunca en archivos JSON."""
        try:
            from core.site_access_policy import save_site_credential
            return save_site_credential(domain, username, password)
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def delete_site_credential(self, domain=""):
        if not _feature_enabled("browser"):
            return _license_denied("browser")
        """Quita un sitio de la lista de sesiones autorizadas y borra su credencial de Windows."""
        try:
            from core.site_access_policy import delete_site_credential
            from core.site_access_policy import CAPABILITY_FILE, normalize_domain
            import json as _json
            try:
                data = _json.loads(CAPABILITY_FILE.read_text(encoding="utf-8"))
            except Exception:
                data = {}
            browser = data.setdefault("browser", {})
            domains = {normalize_domain(item) for item in browser.get("allowed_domains", [])}
            target = normalize_domain(domain)
            if not target:
                return {"ok": False, "error": "Falta el dominio del sitio."}
            if target in domains:
                result = delete_site_credential(target)
                domains.discard(target)
                browser["allowed_domains"] = sorted(item for item in domains if item)
                browser["authenticated_sites"] = bool(browser["allowed_domains"])
                CAPABILITY_FILE.write_text(_json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
                return {"ok": True, "domain": target}
            return {"ok": True, "domain": target}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def get_site_access_status(self):
        if not _feature_enabled("browser"):
            return _license_denied("browser")
        try:
            from core.site_access_policy import site_access_status
            return site_access_status()
        except Exception as e:
            return {"ok": False, "error": str(e), "allowed_domains": []}

    def get_security_settings(self):
        """Preferencias persistentes y diagnóstico resumido de seguridad local."""
        try:
            cfg_path = _config_dir() / "api_keys.json"
            cfg = json.loads(cfg_path.read_text(encoding="utf-8")) if cfg_path.exists() else {}
            facial = self.face_get_status()
            return {
                "ok": True,
                "face_enabled": bool(cfg.get("face_enabled", True)),
                "face_threshold": max(60, min(int(cfg.get("face_threshold", 85)), 95)),
                "facial": facial,
                "credentials_local": True,
                "session_present": bool((_config_dir() / "session.json").exists()),
            }
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def save_security_settings(self, face_enabled=True, face_threshold=85):
        """Guarda activación facial y umbral; el control deja de ser sólo visual."""
        try:
            cfg_path = _config_dir() / "api_keys.json"
            cfg = json.loads(cfg_path.read_text(encoding="utf-8")) if cfg_path.exists() else {}
            cfg["face_enabled"] = bool(face_enabled)
            cfg["face_threshold"] = max(60, min(int(face_threshold), 95))
            cfg_path.write_text(json.dumps(cfg, indent=4, ensure_ascii=False), encoding="utf-8")
            _sync_config_to_internal(cfg_path)
            return {"ok": True, "face_enabled": cfg["face_enabled"], "face_threshold": cfg["face_threshold"]}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def open_communication_channel(self, channel):
        """Abre únicamente destinos de comunicación conocidos por CYRA."""
        destinations = {
            "whatsapp": "https://web.whatsapp.com/",
            "outlook": "https://outlook.live.com/mail/",
        }
        key = str(channel or "").strip().lower()
        if key not in destinations:
            return {"ok": False, "error": "Canal no reconocido."}
        return self.open_url_in_browser(destinations[key])

    def spotify_status(self):
        try:
            from actions.spotify_api import status
            return {"ok": True, "spotify": status()}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def spotify_connect(self, client_id="", redirect_uri="http://127.0.0.1:8888/callback"):
        try:
            from actions.spotify_api import start_authorization
            return start_authorization(client_id, redirect_uri)
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def spotify_dashboard(self):
        try:
            from actions.spotify_api import dashboard
            return {"ok": True, "dashboard": dashboard()}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def spotify_library(self, kind="liked", limit=20):
        try:
            from actions.spotify_api import library
            return {"ok": True, "items": library(kind, int(limit))}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def spotify_search(self, query, limit=20):
        try:
            from actions.spotify_api import search
            return {"ok": True, "items": search(query, int(limit))}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def spotify_action(self, action, uri="", value=None):
        try:
            from actions.spotify_api import control
            return control(action, uri, value)
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def get_config_toml(self):
        """Retorna la configuración TOML parseada (modelos locales, proveedores, agentes)."""
        try:
            from core.config_toml_manager import load_config_toml
            return {"ok": True, "config": load_config_toml()}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def save_config_toml(self, config_data):
        """Guarda la configuración en ~/.codex/config.toml y config/config.toml."""
        try:
            from core.config_toml_manager import save_config_toml
            if isinstance(config_data, str):
                config_data = json.loads(config_data)
            success = save_config_toml(config_data)
            return {"ok": success}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def generate_agent_docx(self, agent_name, title, subtitle, content, filename=None):
        """Genera un documento Word (.docx) oficial para el agente de la Oficina Virtual."""
        try:
            from core.document_generator import generate_agent_docx
            res = generate_agent_docx(agent_name, title, subtitle, content, filename)
            return res
        except Exception as e:
            return {"success": False, "error": str(e)}

    def spotify_disconnect(self):
        try:
            from actions.spotify_api import disconnect
            disconnect()
            return {"ok": True}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def mail_accounts_list(self):
        try:
            from actions.mail_accounts import public_accounts
            return {"ok": True, "accounts": public_accounts()}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def mail_account_save(self, account):
        try:
            from actions.mail_accounts import save_account
            return {"ok": True, "account": save_account(account or {})}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def mail_account_test(self, email):
        try:
            from actions.mail_accounts import test_account
            return test_account(email)
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def mail_account_recent(self, email, limit=5):
        try:
            from actions.mail_accounts import recent_unread
            messages = recent_unread(email, int(limit or 5))
            return {"ok": True, "messages": messages, "unread_sample": len(messages)}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def mail_account_delete(self, email):
        try:
            from actions.mail_accounts import delete_account
            return {"ok": bool(delete_account(email))}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def save_alarm_sound_file(self, file_name, base64_data):
        """Guarda un MP3/WAV elegido por el usuario dentro del espacio privado de CYRA."""
        try:
            import base64
            import hashlib
            safe_name = Path(str(file_name or "alarma.mp3")).name
            suffix = Path(safe_name).suffix.lower()
            if suffix not in (".mp3", ".wav"):
                return {"ok": False, "error": "Solo se permiten archivos MP3 o WAV."}
            raw = base64.b64decode(str(base64_data or ""), validate=True)
            if not raw or len(raw) > 15 * 1024 * 1024:
                return {"ok": False, "error": "El archivo debe pesar menos de 15 MB."}
            target_dir = _config_dir() / "alarm_sounds"
            target_dir.mkdir(parents=True, exist_ok=True)
            digest = hashlib.sha256(raw).hexdigest()[:12]
            target = target_dir / f"alarma_{digest}{suffix}"
            target.write_bytes(raw)
            return {"ok": True, "path": str(target.resolve()), "name": safe_name}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def preview_alarm_sound(self, alarm_sound="pulse", alarm_sound_path=""):
        """Previsualiza el tono sin bloquear la interfaz."""
        try:
            from actions.recordatorios import _reproducir_tono
            threading.Thread(
                target=_reproducir_tono,
                args=(True, str(alarm_sound or "pulse"), str(alarm_sound_path or ""), True),
                daemon=True,
            ).start()
            return {"ok": True}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def recordatorios_delete(self, rem_id):
        """Elimina un recordatorio por su ID."""
        try:
            from actions.recordatorios import eliminar_recordatorio
            elim = eliminar_recordatorio(rem_id)
            if elim is None:
                return {"ok": False, "error": "No se encontró el recordatorio."}
            return {"ok": True, "recordatorio": elim}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def clima_get(self, force_refresh=False):
        """Devuelve el clima enriquecido para el panel visual, según la ubicación actual."""
        try:
            from actions.clima_panel import obtener_clima
            if force_refresh:
                try:
                    from actions.geolocation import invalidate_cache
                    invalidate_cache()
                except Exception:
                    pass
            return obtener_clima()
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def clima_recalcular_ubicacion(self, lat="", lon=""):
        """Guarda coords GPS precisas (desde el navegador) y devuelve el clima actualizado."""
        try:
            if lat and lon:
                self.save_location_coords(str(lat), str(lon))
            from actions.geolocation import invalidate_cache
            invalidate_cache()
            from actions.clima_panel import obtener_clima
            return obtener_clima()
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def recordatorios_toggle(self, rem_id, enabled):
        """Activa/desactiva una alarma o recordatorio sin eliminarlo."""
        try:
            from actions.recordatorios import set_enabled
            item = set_enabled(rem_id, bool(enabled))
            if item is None:
                return {"ok": False, "error": "No se encontró el elemento."}
            return {"ok": True, "recordatorio": item}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    # ---- Noticias (mapa mundial) API ----

    def noticias_get(self, country_code, category="general", limit=15):
        """Devuelve noticias recientes del país y categoría dados."""
        try:
            from actions.noticias import obtener_noticias
            items = obtener_noticias(country_code, category, int(limit))
            return {"ok": True, "noticias": items}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def noticias_briefing(self, country_code="", category="personalizado", limit=18):
        """Genera el briefing priorizado de CYRA con fuentes globales y propias."""
        try:
            from actions.noticias import obtener_briefing
            return {"ok": True, "briefing": obtener_briefing(country_code, category, int(limit))}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def noticias_preferences_get(self):
        try:
            from actions.noticias import load_news_preferences
            return {"ok": True, "preferences": load_news_preferences()}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def noticias_preferences_save(self, country="AR", interests=None, muted_topics=None):
        try:
            from actions.noticias import save_news_preferences
            prefs = save_news_preferences(country, interests or [], muted_topics or [])
            return {"ok": True, "preferences": prefs}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def noticias_source_add(self, name, url):
        try:
            from actions.noticias import add_news_source
            return {"ok": True, "source": add_news_source(name, url)}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def noticias_source_toggle(self, source_id, enabled):
        try:
            from actions.noticias import update_news_source
            source = update_news_source(source_id, bool(enabled))
            return {"ok": bool(source), "source": source, "error": "Fuente no encontrada." if not source else ""}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def noticias_source_remove(self, source_id):
        try:
            from actions.noticias import remove_news_source
            return {"ok": bool(remove_news_source(source_id))}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def noticias_get_image(self, link):
        """Obtiene la imagen og:image de un artículo de forma lazy."""
        try:
            from actions.noticias import fetch_og_image
            img = fetch_og_image(link)
            return {"ok": True, "image": img}
        except Exception as e:
            return {"ok": False, "image": ""}


class MockRoot:
    """Compatibility shim — main.py calls ui.root.mainloop()."""

    def __init__(self, ui: "CYRAUI"):
        self.ui = ui

    def mainloop(self):
        # Decidir pantalla inicial:
        # Si el usuario NO ha registrado su rostro aún, o debe cambiar la clave por defecto (cyra2026),
        # SIEMPRE arranca en login.html para solicitarle ingresar su contraseña y configurar su rostro.
        assets_dir = _assets_dir()
        logged = False
        user_has_face = False
        must_change = False
        face_enabled = True

        try:
            from config.session import load_session
            sess = load_session()
            if sess and sess.get("uid"):
                logged = True
                uid = sess.get("uid")
                must_change = bool(sess.get("must_change_password", False))
                try:
                    security_cfg_path = _config_dir() / "api_keys.json"
                    security_cfg = json.loads(security_cfg_path.read_text(encoding="utf-8")) if security_cfg_path.exists() else {}
                    face_enabled = bool(security_cfg.get("face_enabled", True))
                except Exception:
                    face_enabled = True
                try:
                    from actions.face_identifier import get_face_system
                    st = get_face_system().get_status()
                    user_has_face = any(u.get("uid") == uid for u in st.get("users", []))
                except Exception:
                    user_has_face = False
        except Exception:
            logged = False

        # Si ya inició sesión, cambió la clave por defecto Y registró su rostro -> entrar directo a la app.
        # De lo contrario -> mostrar login.html (reconocimiento facial / contraseña).
        start_file = "interfaz.html" if (logged and not must_change and (user_has_face or not face_enabled)) else "login.html"
        html_path = str((assets_dir / start_file).absolute())
        self.ui._logged_in = logged
        self.ui._window = webview.create_window(
            "CYRA 2.0",
            url=html_path,
            js_api=self.ui._api,
            width=1280,
            height=800,
            min_size=(600, 500),
            frameless=False,
            maximized=True,
            background_color="#000000",
            text_select=True,
        )
        self.ui._is_maximized = True
        self.ui._window.events.closed += self.ui._on_closed
        self.ui._window.events.shown += self.ui._on_shown
        # http_server=True sirve los recursos locales de la interfaz vía localhost.
        # El acceso externo, si el dueño lo configura, se realiza en el navegador
        # del sistema mediante un servidor de retorno temporal e independiente.
        try:
            _storage = str((_config_dir() / ".webview").absolute())
        except Exception:
            _storage = None
        # Purga la caché HTTP/de código de WebView2 en cada arranque para que
        # SIEMPRE se sirvan el HTML/CSS/JS actuales (nunca versiones cacheadas).
        # NO se borran cookies/localStorage/IndexedDB -> se conserva la sesión.
        _purge_webview_cache(_storage)
        webview.start(
            debug=False,
            http_server=True,
            private_mode=False,
            storage_path=_storage,
            icon=str((assets_dir / "img" / "cyra-ico.ico").absolute()),
        )
        # If we get here, window was closed — force exit immediately
        try:
            from core.logger import log_shutdown
            log_shutdown("Ventana cerrada al terminar webview.start()")
        except Exception:
            pass
        try:
            import ctypes
            ctypes.windll.kernel32.TerminateProcess(
                ctypes.windll.kernel32.GetCurrentProcess(), 0)
        except Exception:
            os._exit(0)

    def after(self, ms: int, func):
        threading.Timer(ms / 1000.0, func).start()


class CYRAUI:
    """Public API consumed by main.py — drop-in replacement using pywebview."""

    def __init__(self, face_path=""):
        self._api = _Api(self)
        self._window: webview.Window | None = None
        self._is_maximized = False
        self._logged_in = False

        self.root = MockRoot(self)

        self.muted = False
        # Cargar estado TTS desde config (persiste entre sesiones, por defecto activo)
        self.tts_enabled = True
        self.show_caption = True
        # "Siempre responder con audio": fuerza la lectura en voz alta aunque el
        # toggle de TTS esté apagado y sin importar el proveedor (gemini nativo u otro).
        self.always_speak = True
        try:
            _cfg_path = _config_dir() / "api_keys.json"
            if _cfg_path.exists():
                _cfg = json.loads(_cfg_path.read_text(encoding="utf-8"))
                self.tts_enabled = bool(_cfg.get("tts_enabled", True))
                self.show_caption = bool(_cfg.get("show_caption", True))
                self.always_speak = bool(_cfg.get("always_speak", True))
        except Exception:
            pass
        self.ensure_startup_shortcut()
        self.current_file = ""

        self.on_text_command = None
        self.on_image_command = None
        self.on_stop_command = None
        self.on_config_saved = None

        self.CYRA_response_buffer = ""
        self._CYRA_instance = None
        self._reading_proc = None
        self._reading_tmp = None

        # Compatibility: main.py accesses ui._win for shutdown signal
        self._win = self

    # ── Compatibility shims ──
    class _ShutdownSignal:
        def __init__(self, ui):
            self.ui = ui
        def emit(self):
            try:
                from core.logger import log_shutdown
                log_shutdown("Señal de apagado _shutdown_sig emitida.")
            except Exception:
                pass
            os._exit(0)

    @property
    def _shutdown_sig(self):
        return self._ShutdownSignal(self)

    def showMinimized(self):
        if self._window:
            self._window.minimize()

    def showNormal(self):
        if self._window:
            self._window.restore()

    def activateWindow(self):
        if self._window:
            self._window.restore()

    # ── Public API ──

    def wait_for_api_key(self):
        pass

    def write_log(self, text: str):
        try:
            from core.logger import log_runtime
            log_runtime(text)
        except Exception:
            try:
                from datetime import datetime as _dt
                from pathlib import Path as _P
                _log_dir = _P(__file__).resolve().parent.parent / "config"
                _log_dir.mkdir(parents=True, exist_ok=True)
                _log_file = _log_dir / "cyra_runtime.log"
                _line = f"[{_dt.now().strftime('%Y-%m-%d %H:%M:%S')}] {text}\n"
                with open(_log_file, "a", encoding="utf-8", errors="replace") as _f:
                    _f.write(_line)
            except Exception:
                pass
        try:
            print(text)
        except Exception:
            pass

    def _on_closed(self):
        """Window closed — kill process immediately using Win32 TerminateProcess."""
        global _shutting_down
        _shutting_down = True
        try:
            from core.logger import log_shutdown
            log_shutdown("Evento _on_closed de la ventana principal.")
        except Exception:
            pass
        try:
            import ctypes
            kernel32 = ctypes.windll.kernel32
            handle = kernel32.GetCurrentProcess()
            kernel32.TerminateProcess(handle, 0)
        except Exception:
            os._exit(0)

    def _on_shown(self):
        """Window shown — set initial state."""
        self._eval_js("if(window.updateState) window.updateState('MUTED');")

    def set_state(self, state: str):
        """Update sphere state. States: MUTED, LISTENING, SPEAKING, THINKING."""
        if _shutting_down:
            return
        if state == "MUTED":
            self.muted = True
        elif state == "LISTENING":
            self.muted = False
        self._control_center_state = 'MUTED' if self.muted and state != 'LISTENING' else state
        # If muted, always show MUTED regardless of requested state
        if self.muted and state != "LISTENING":
            self._eval_js("if(window.updateState) window.updateState('MUTED');")
        else:
            self._eval_js(f"if(window.updateState) window.updateState('{state}');")

    def set_audio_level(self, level: float):
        pass

    def send_avatar_pcm(self, pcm: bytes, sample_rate: int, output_latency: float = 0.0):
        bridge = getattr(self, "_avatar_bridge", None)
        if bridge is not None:
            import time
            duration = len(pcm) / (sample_rate * 2)
            start_ms = (time.time() + max(0.0, float(output_latency) - duration)) * 1000
            bridge.submit(pcm, sample_rate, start_ms)

    def reset_avatar_audio(self):
        bridge = getattr(self, "_avatar_bridge", None)
        if bridge is not None:
            bridge.reset()

    def clear_CYRA_response(self):
        if _shutting_down:
            return
        self.CYRA_response_buffer = ""
        self._eval_js("if(window.clearCaption) window.clearCaption();")

    def stream_CYRA_chunk(self, chunk: str):
        if _shutting_down:
            return
        # Si CYRA está hablando y el usuario desactivó el texto en pantalla,
        # no enviar subtítulos ni streaming visual. En modo texto se conserva
        # la respuesta escrita aunque TTS esté apagado.
        if self.tts_enabled and not getattr(self, "show_caption", True):
            return
        text = chunk.replace("CYRA:", "").strip()
        if text:
            if self.CYRA_response_buffer:
                self.CYRA_response_buffer += " " + text
            else:
                self.CYRA_response_buffer = text
            safe = self.CYRA_response_buffer.replace("\\", "\\\\").replace("'", "\\'").replace("\n", " ")
            self._eval_js(f"if(window.setCaption) window.setCaption('{safe}');")

    def add_chat_message(self, text: str, role: str = "asistente"):
        """Inyecta un mensaje completo directamente en el chat (ej: bloques de código)."""
        if _shutting_down or not text:
            return
        import json as _json
        safe = _json.dumps(text)
        safe_role = _json.dumps(role)
        self._eval_js(
            f"if(window._agregarMensajeChat) window._agregarMensajeChat({safe_role}, {safe});"
        )

    def add_file_card(self, full_path: str, file_name: str, language: str = ""):
        """Inyecta una tarjeta de archivo guardado con botones para abrir el
        documento o su ubicación. 'language' se usa como meta/etiqueta opcional."""
        if _shutting_down or not full_path:
            return
        import json as _json
        from pathlib import Path as _P
        p = _P(full_path)
        ext = p.suffix.lower().lstrip(".")
        folder = p.parent.name or str(p.parent)
        payload = _json.dumps({
            "path": str(p),
            "name": file_name or p.name,
            "ext": ext,
            "folder": folder,
            "meta": language or "",
        })
        self._eval_js(
            f"if(window._agregarTarjetaArchivo) window._agregarTarjetaArchivo({payload});"
        )

    def notify_qa_question(self, entry: dict):
        """Notifica a la interfaz que se registro una nueva pregunta del usuario."""
        if _shutting_down or not entry:
            return
        import json as _json
        safe_payload = _json.dumps(entry)
        self._eval_js(
            f"if(window.cyraQABoard && window.cyraQABoard.onQuestion) window.cyraQABoard.onQuestion({safe_payload});"
        )

    def notify_qa_answered(self, entry: dict):
        """Notifica a la interfaz que CYRA respondio la pregunta con tilde y hora."""
        if _shutting_down or not entry:
            return
        import json as _json
        safe_payload = _json.dumps(entry)
        self._eval_js(
            f"if(window.cyraQABoard && window.cyraQABoard.onAnswered) window.cyraQABoard.onAnswered({safe_payload});"
        )

    def init_qa_board(self, entries: list[dict]):
        """Inicializa el tablon en el frontend con el historial existente."""
        if _shutting_down:
            return
        import json as _json
        safe_payload = _json.dumps(entries)
        self._eval_js(
            f"if(window.cyraQABoard && window.cyraQABoard.init) window.cyraQABoard.init({safe_payload});"
        )

    # ── Internal ──

    def _eval_js(self, code: str):
        """Safely evaluate JS — skips if shutting down to prevent deadlock."""
        if _shutting_down or not self._window:
            return
        try:
            self._window.evaluate_js(code)
        except Exception:
            pass

    def _on_closed(self):
        """Window closed — kill process immediately using Win32 TerminateProcess."""
        global _shutting_down
        _shutting_down = True
        try:
            import ctypes
            kernel32 = ctypes.windll.kernel32
            handle = kernel32.GetCurrentProcess()
            kernel32.TerminateProcess(handle, 0)
        except Exception:
            os._exit(0)

    def _on_shown(self):
        """Window shown — set initial state."""
        self._eval_js("if(window.updateState) window.updateState('MUTED');")

    def _navigate_asset_page(self, filename: str, logged_in: bool, label: str):
        try:
            assets_dir = _assets_dir()
            html_path = str((assets_dir / filename).absolute())
            self._logged_in = logged_in
            if self._window:
                target_url = html_path
                try:
                    current = str(self._window.get_current_url() or "").strip()
                    if current.startswith(("http://", "https://")):
                        base_url = current.split("?", 1)[0].split("#", 1)[0].rsplit("/", 1)[0]
                        target_url = f"{base_url}/{filename}"
                except Exception:
                    target_url = html_path
                self._window.load_url(target_url)
        except Exception as e:
            print(f"[UI] Error navegando a {label}: {e}")

    def _show_app_window(self):
        self._navigate_asset_page("interfaz.html", True, "la app")

    def _show_login_window(self):
        """Navega hacia la pantalla de login (logout)."""
        self._navigate_asset_page("login.html", False, "al login")

    def _show_settings_window(self):
        """Settings are now an in-page modal, no navigation needed."""
        pass

    def _show_main_window(self):
        """No longer needed since settings is now an in-page modal."""
        pass

    def _toggle_mute(self):
        self._api.toggle_mute()

    def ensure_startup_shortcut(self):
        """Repara silenciosamente la entrada de inicio si el usuario ya la autorizó."""
        try:
            cfg_path = _config_dir() / "api_keys.json"
            if not cfg_path.exists():
                return
            cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
            if bool(cfg.get("start_with_windows", False)):
                _set_startup_registry(True)
        except Exception:
            pass
