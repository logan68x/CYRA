import os
# Importar bibliotecas de Google AI
from typing import Any, Optional, Dict, List
from google.genai.types import FunctionResponse
from google.genai import types
from google import genai
import json
import sys
import logging
from pathlib import Path

# ── Logging centralizado con rotación ─────────────────────────────────────
# Debe inicializarse ANTES que cualquier otro módulo de CYRA
try:
    from core.logger import get_logger
    from core.tool_dispatcher import (
        STUB_TOOLS,
        check_tool_permission,
        filter_active_declarations,
        get_tool_executor,
        run_action_unchecked,
        safe_run_action,
        stub_tool_response,
    )
    from core.ai_engine import load_system_prompt, get_api_key
    from core.voice_service import get_cyra_voice, get_vosk_model_path

    _log = get_logger("cyra.main")
    _log.info("=" * 60)
    _log.info("CYRA iniciando...")
    _log.info("=" * 60)
except Exception as _log_err:
    import logging as _logging
    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    _log = logging.getLogger("cyra.main")
    _log.warning("Logger centralizado no disponible: %s", _log_err)
    STUB_TOOLS = frozenset({
        "smart_home", "tiktok_analyzer", "vision_guardian",
        "screen_reader", "accessibility_overlay", "rgb_control",
        "game_updater", "accessibility", "micro_movement_control",
    })
    def filter_active_declarations(declarations, extra_disabled=()):
        blocked = STUB_TOOLS | frozenset(extra_disabled or ())
        return [item for item in declarations if item.get("name") not in blocked]
    def stub_tool_response(tool_name):
        return {
            "result": f"La herramienta '{tool_name}' no está implementada en esta versión de CYRA.",
            "stub": True,
            "implemented": False,
        }
    def get_tool_executor():
        return ThreadPoolExecutor(max_workers=8, thread_name_prefix="CYRA-tool")
    run_action_unchecked = None





# Force _internal at sys.path[0] in frozen executable mode and purge frozen module cache

if getattr(sys, "frozen", False):

    _internal_dir = str(Path(sys.executable).parent / "_internal")

    if _internal_dir in sys.path:

        sys.path.remove(_internal_dir)

    sys.path.insert(0, _internal_dir)

    for _m in list(sys.modules.keys()):

        if _m.startswith("config") or _m.startswith("ui") or _m.startswith("actions"):

            del sys.modules[_m]


# Load config early

_gpu_enabled = False

try:

    if getattr(sys, "frozen", False):

        _base_dir = Path(sys.executable).parent

    else:

        _base_dir = Path(__file__).resolve().parent

    _cfg_path = _base_dir / "config" / "cyra_config.json"

    if _cfg_path.exists():

        _cfg = json.loads(_cfg_path.read_text(encoding="utf-8"))

        _gpu_enabled = _cfg.get("gpu_acceleration", False)

except Exception:

    pass



if _gpu_enabled:

    print("[CYRA] GPU Acceleration enabled.")

else:

    print("[CYRA] Standard rendering mode.")


import asyncio

from concurrent.futures import ThreadPoolExecutor

from config.beta_config import is_pro_tool, check_daily_limit, increment_calls, pro_tool_message, daily_limit_message

from memory.conversation_manager import create_conversation, add_message, get_latest_conversation_id, get_recent_history_prompt

# ── Integraciones de módulos para autonomía continua ────────────────────────
from core.context_injection import ContextualInjectionEngine
from ui.image_preview_widget import ComfyUIClient, ImagePreviewWidget


import re

import threading

import json

import sys

try:

    import pygetwindow as gw

except ImportError:

    gw = None

import traceback

from pathlib import Path


#  Dedicated thread pool for tool execution — shared with core.tool_dispatcher

_TOOL_EXECUTOR = get_tool_executor()
_AUDIO_PRIORITY_EXECUTOR = ThreadPoolExecutor(max_workers=4, thread_name_prefix="CYRA-AudioPriority")


try:

    from zoneinfo import ZoneInfo as _ZoneInfo

    # Intentar zona horaria Argentina, con múltiples fallbacks
    try:
        _BA_TZ = _ZoneInfo("America/Argentina/Buenos_Aires")
    except Exception:
        try:
            # Fallback a Bogota si no está disponible
            _BA_TZ = _ZoneInfo("America/Bogota")
        except Exception:
            # Como último recurso, establecer offset UTC-3 (Argentina) manualmente
            from datetime import timezone as _tz, timedelta as _td
            _BA_TZ = _tz(_td(hours=-3))

except Exception as e_tz_import:

    # Si zoneinfo no esta disponible, fallback directo a offset UTC-3 para Argentina
    from datetime import timezone as _tz, timedelta as _td
    _BA_TZ = _tz(_td(hours=-3))


def _load_tz():

    """Zona horaria: Lee de la configuración o del sistema operativo si no está configurada."""

    global _BA_TZ

    try:

        from zoneinfo import ZoneInfo

        from pathlib import Path

        import json



        cfg_path = Path(__file__).resolve().parent / "config" / "api_keys.json"

        if not cfg_path.exists():

            cfg_path = Path(__file__).resolve().parent / "config" / "cyra_config.json"



        tz_name = ""

        if cfg_path.exists():

            try:

                data = json.loads(cfg_path.read_text(encoding="utf-8"))

                tz_name = data.get("timezone", "").strip()

            except Exception:

                pass



        if tz_name:

            _BA_TZ = ZoneInfo(tz_name)

            print(f"[TZ] Usando zona horaria configurada: {_BA_TZ}")

        else:

            from datetime import datetime as _dt

            _BA_TZ = _dt.now().astimezone().tzinfo

            print(f"[TZ] Usando zona horaria del sistema: {_BA_TZ}")

    except Exception as e:

        try:

            from datetime import datetime as _dt

            _BA_TZ = _dt.now().astimezone().tzinfo

        except Exception:

            pass

        print(f"[TZ] Error obteniendo zona horaria: {e}")


import numpy as np

try:
    import sounddevice as sd
except ModuleNotFoundError:
    sd = None

from ui.ui import CYRAUI


def _patch_settings_ui():

    pass


_patch_settings_ui()


from memory.memory_manager import (

    load_memory, update_memory, format_memory_for_prompt,

)


try:

    from actions.open_app          import open_app

except ImportError:

    open_app = None

try:

    from actions.app_control       import app_control

except ImportError:

    app_control = None

try:

    from actions.weather_report    import weather_action

except ImportError:

    weather_action = None

try:

    from actions.reminder          import reminder

except ImportError:

    reminder = None

try:

    from actions.computer_settings import computer_settings

except ImportError:

    computer_settings = None

try:

    from actions.youtube_video     import youtube_video

except ImportError:

    youtube_video = None
try:
    from actions.face_identifier import identify_user, register_face
except ImportError:
    identify_user = None

try:

    from actions.desktop           import desktop_control

except ImportError:

    desktop_control = None

try:

    from actions.code_helper       import code_helper

except ImportError:

    code_helper = None

try:

    from actions.dev_agent         import dev_agent

except ImportError:

    dev_agent = None

try:

    from actions.computer_control  import computer_control

except ImportError:

    computer_control = None

try:

    from actions.game_updater      import game_updater

except ImportError:

    game_updater = None

try:

    from actions.rgb_control       import rgb_control

except ImportError:

    rgb_control = None

try:

    from actions.scheduler         import scheduler, start_runner

except ImportError:

    scheduler = None; start_runner = None

try:

    from actions.rules_engine      import rules_engine, start_rules_runner, check_phrase_triggers, _run_action as _rules_run_action

except ImportError:

    rules_engine = None; start_rules_runner = None; check_phrase_triggers = None; _rules_run_action = None

try:
    from actions.company_agents    import company_agents
except ImportError:
    company_agents = None
try:

    from actions.whatsapp          import whatsapp

except ImportError:

    whatsapp = None

try:

    from actions.whatsapp_send_audio import whatsapp_send_audio

except ImportError:

    whatsapp_send_audio = None

try:

    from actions.user_profile      import user_profile, record_action

except ImportError:

    user_profile = None; record_action = None

try:

    from actions.goals             import goals

except ImportError:

    goals = None

try:

    from actions.tareas            import tareas

except ImportError:

    tareas = None

try:

    from actions.recordatorios     import recordatorios, start_runner as start_recordatorios_runner

except ImportError:

    recordatorios = None; start_recordatorios_runner = None

try:

    from actions.codebase          import codebase

except ImportError:

    codebase = None

try:

    from actions.windows_settings  import windows_settings

except ImportError:

    windows_settings = None

try:

    from actions.document_manager  import document_manager

except ImportError:

    document_manager = None

try:

    from actions.web_navigation    import web_navigation

except ImportError:

    web_navigation = None

try:

    from actions.smart_home        import smart_home

except ImportError:

    smart_home = None

try:

    from actions.system_monitor    import system_monitor

except ImportError:

    system_monitor = None

try:

    from actions.arca_invoice      import arca_invoice

except ImportError:

    arca_invoice = None

try:

    from actions.terminal_agent    import terminal_agent

except ImportError:

    terminal_agent = None

try:

    from actions.native_ui         import native_ui

except ImportError:

    native_ui = None

try:

    from actions.accessibility          import accessibility, eye_tracking, micro_movement, task_simplify, routine_gamify

except ImportError:

    accessibility = None

    eye_tracking = None

    micro_movement = None

    task_simplify = None

    routine_gamify = None

try:

    from actions.screen_reader          import screen_reader

except ImportError:

    screen_reader = None

try:

    from actions.accessibility_overlay  import accessibility_overlay

except ImportError:

    accessibility_overlay = None

try:
    from actions.morning_brief     import morning_brief, already_briefed_today, mark_briefed
except ImportError:
    morning_brief = None; already_briefed_today = None; mark_briefed = None
try:
    from actions.billingpro_client import billingpro
except ImportError:
    billingpro = None
try:
    from actions.startup_brief     import build_startup_brief
except ImportError:
    build_startup_brief = None
try:

    from actions.openrouter_agent  import openrouter_agent

except ImportError:

    openrouter_agent = None

try:

    from actions.ollama_cognitive_agent import ollama_cognitive_agent

except ImportError:

    ollama_cognitive_agent = None

try:

    from actions.ollama_coder_agent import ollama_coder_agent

except ImportError:

    ollama_coder_agent = None

try:

    from actions.ollama_reasoner_agent import ollama_reasoner_agent

except ImportError:

    ollama_reasoner_agent = None

try:

    from actions.self_edit import self_edit

except ImportError:

    self_edit = None

try:

    from actions.auto_programmer import auto_programmer

except ImportError:

    auto_programmer = None

try:

    from actions.tool_creator import tool_creator

except ImportError:

    tool_creator = None

try:

    from actions.telegram_bot import start_telegram_bot

    import actions.telegram_bot as _tg_module

except ImportError:

    start_telegram_bot = None

    _tg_module = None

try:

    from actions.telegram_sales_bot import start_telegram_sales_bot

except ImportError:

    start_telegram_sales_bot = None

try:

    from actions.screensaver_guard import screensaver_guard

except ImportError:

    screensaver_guard = None



def get_base_dir():

    """Carpeta de DATOS ESCRIBIBLES (config, logs, sesión). Junto al .exe

    cuando está empaquetado, para que persistan entre ejecuciones."""

    if getattr(sys, "frozen", False):

        return Path(sys.executable).parent

    return Path(__file__).resolve().parent


def get_resource_dir() -> Path:

    """Carpeta de RECURSOS DE SOLO LECTURA empaquetados (prompt, modelos, etc.)."""

    p = Path(__file__).resolve().parent

    if p.exists():

        return p

    if getattr(sys, "frozen", False):

        exe_p = Path(sys.executable).parent / "_internal"

        if exe_p.exists():

            return exe_p

        base = getattr(sys, "_MEIPASS", None)

        if base:

            return Path(base)

    return Path(__file__).resolve().parent


def resource_path(rel: str) -> Path:

    """Resuelve un recurso de solo lectura. Busca primero en los recursos

    empaquetados (_MEIPASS) y, si no está, junto al .exe (por si se distribuyó

    aparte). Así funciona tanto empaquetado como en desarrollo."""

    p = get_resource_dir() / rel

    if p.exists():

        return p

    alt = get_base_dir() / rel

    return alt if alt.exists() else p


BASE_DIR        = get_base_dir()

RESOURCE_DIR    = get_resource_dir()


def _initialize_writable_config() -> None:
    """Crea la configuración privada del usuario al primer inicio empaquetado."""
    if not getattr(sys, "frozen", False):
        return
    import shutil
    target = BASE_DIR / "config"
    target.mkdir(parents=True, exist_ok=True)
    source = RESOURCE_DIR / "config"
    for name in (
        "capability_routing.json", "cognitive_building.json", "custom_tools.json",
        "cybersecurity_knowledge.json", "install_requirements.json", "new_features.json",
        "personality_profiles.json", "rules.json",
    ):
        src, dst = source / name, target / name
        if src.exists() and not dst.exists():
            shutil.copy2(src, dst)
    # Migrar datos creados por versiones que resolvían la carpeta interna
    # del paquete como ubicación escribible.
    for name in ("users.json", "session.json", "face_db.json"):
        src, dst = source / name, target / name
        if src.exists() and not dst.exists():
            shutil.copy2(src, dst)
    skills_src, skills_dst = source / "skills", target / "skills"
    if skills_src.exists() and not skills_dst.exists():
        shutil.copytree(skills_src, skills_dst)
    for name in ("api_keys.json", "cyra_config.json"):
        path = target / name
        if not path.exists():
            path.write_text("{}", encoding="utf-8")


_initialize_writable_config()

API_CONFIG_PATH = BASE_DIR / "config" / "cyra_config.json"

PROMPT_PATH     = resource_path("core/prompt.txt")

LOG_PATH        = BASE_DIR / "CYRA.log"


def _hermes3d_map_enabled() -> bool:
    """Indica si el mapa 3D de agentes (Hermes3D) está habilitado.

    El mapa 3D fue retirado del sistema hasta poder mejorarlo. Mientras el flag
    ``hermes3d_enabled`` esté en False, la herramienta no se ofrece al modelo ni
    se ejecuta, y la interfaz oculta su botón.
    """
    try:
        cfg = json.loads(API_CONFIG_PATH.read_text(encoding="utf-8"))
        return bool(cfg.get("hermes3d_enabled", False))
    except Exception:
        return False


# Herramientas del módulo de Ventas / facturación ARCA, retirado temporalmente.
_SALES_TOOLS = {"sales_manager", "stock_control", "arca_invoice", "billingpro"}


def _sales_module_enabled() -> bool:
    """Indica si el módulo de Ventas y facturación ARCA está habilitado.

    Fue retirado del sistema para reintegrarlo en una próxima etapa. Mientras el
    flag ``sales_enabled`` esté en False, sus herramientas no se ofrecen al modelo
    ni se ejecutan.
    """
    try:
        cfg = json.loads(API_CONFIG_PATH.read_text(encoding="utf-8"))
        return bool(cfg.get("sales_enabled", False))
    except Exception:
        return False


# Parchar el módulo telegram_bot con la ruta de config correcta (junto al .exe)

# Necesario porque el exe usa código embebido antiguo que puede resolver mal la ruta.

if _tg_module is not None:

    _tg_api_path = BASE_DIR / "config" / "api_keys.json"
    if not _tg_api_path.exists():
        _tg_api_path = BASE_DIR / "config" / "cyra_config.json"

    _tg_module.API_FILE        = _tg_api_path

    _tg_module.BASE_DIR        = BASE_DIR

    _tg_module._get_api_file   = lambda: _tg_api_path

    _tg_module._started        = False   # reset para arranque limpio


def _bootstrap_user_data():

    """Prepara los DATOS ESCRIBIBLES junto al .exe la primera vez que se ejecuta

    la app empaquetada.


    PyInstaller solo coloca los recursos empaquetados en _internal/ (solo

    lectura). Los archivos que la app necesita escribir (config, datos) deben

    vivir junto al .exe para persistir. Aquí los "sembramos" copiándolos desde

    los recursos empaquetados si aún no existen. En desarrollo no hace nada

    (los archivos ya están en su sitio).

    """

    import shutil


    if not getattr(sys, "frozen", False):

        return


    try:

        # Semillas: (ruta_destino_junto_al_exe, ruta_origen_en_el_bundle)

        seeds = [

            (BASE_DIR / "config" / "cyra_config.json", RESOURCE_DIR / "config" / "cyra_config.json"),

        ]

        for destino, origen in seeds:

            if destino.exists():

                continue

            destino.parent.mkdir(parents=True, exist_ok=True)

            if origen.exists():

                shutil.copy2(origen, destino)

                print(f"[BOOTSTRAP] Sembrado: {destino.name}")

            else:

                # Si no hay semilla empaquetada, intentar con el ejemplo.

                ejemplo = RESOURCE_DIR / "config" / "api_keys.example.json"

                if ejemplo.exists():

                    shutil.copy2(ejemplo, destino)

                    print(f"[BOOTSTRAP] Sembrado desde ejemplo: {destino.name}")


        # Asegurar carpetas de datos escribibles.

        for carpeta in ("config", "datos", "conversations", "memory"):

            (BASE_DIR / carpeta).mkdir(parents=True, exist_ok=True)

    except Exception as e:

        print(f"[BOOTSTRAP] Error preparando datos de usuario: {e}")


_bootstrap_user_data()


#  Redirect output to log file (pythonw.exe has no console)

try:

    import io as _io

    _log_fh = open(LOG_PATH, "w", encoding="utf-8", buffering=1)


    class _TeeStream:

        def __init__(self, *streams):

            self._streams = [s for s in streams if s is not None]

        def write(self, data):

            for s in self._streams:

                try: s.write(data)

                except Exception: pass

        def flush(self):

            for s in self._streams:

                try: s.flush()

                except Exception: pass

        @property

        def encoding(self): return "utf-8"

        def fileno(self): raise _io.UnsupportedOperation("fileno")


    sys.stdout = _TeeStream(sys.stdout, _log_fh)

    sys.stderr = _TeeStream(sys.stderr, _log_fh)

except Exception:

    pass


#  Suppress console windows from all child subprocesses

if sys.platform == "win32":

    try:

        import ctypes as _ctypes

        if _ctypes.windll.kernel32.GetConsoleWindow() == 0:

            import subprocess as _sp

            _CREATE_NO_WINDOW = 0x08000000

            _orig_Popen = _sp.Popen

            class _NoCmdPopen(_orig_Popen):

                def __init__(self, *args, **kwargs):

                    kwargs["creationflags"] = kwargs.get("creationflags", 0) | _CREATE_NO_WINDOW
                    super().__init__(*args, **kwargs)

            _sp.Popen = _NoCmdPopen
            print("[CYRA] subprocess.Popen patched: CREATE_NO_WINDOW active")
    except Exception as _e:
        print(f"[CYRA] Could not patch subprocess: {_e}")

_single_instance_mutex = None

LIVE_MODELS         = (
    "models/gemini-4-live",                                     # Primario: nueva generación Live API
    "models/gemini-3.8-live",                                   # Fallback 1: estable anterior
    "models/gemini-3.1-flash-live-preview",                     # Fallback 2
    "models/gemini-2.5-flash-native-audio-preview-09-2025",     # Fallback 3 (legacy)
)
LIVE_MODEL          = LIVE_MODELS[0]

CHANNELS            = 1

SEND_SAMPLE_RATE    = 16000

RECEIVE_SAMPLE_RATE = 24000

CHUNK_SIZE          = 512      # 32ms chunks  mic input (standard PCM frame size)

PLAY_CHUNK_SIZE     = 960      # 40ms chunks  playback (24kHz)

# Gemini Live can pause while selecting or executing a tool and then continue
# the same spoken answer. Four seconds was short enough to cut valid turns.
PLAYBACK_STALL_TIMEOUT = 25.0


def _is_live_session_expiry_error(message: str) -> bool:
    """Distingue la rotación normal de Gemini Live de un fallo de modelo."""
    text = str(message or "").lower()
    return any(marker in text for marker in (
        "session duration", "session durat", "goaway", "go away",
        "connection time limit", "session rotation requested",
        "client inactivity", "closed due to inactivity",
    ))


_cached_api_key: str | None = None


def _is_valid_key_candidate(k: Any) -> bool:
    if not k or not isinstance(k, str):
        return False
    s = k.strip()
    if s.startswith("ENV:") or s.startswith("sk-or-"):
        return False
    if len(s) < 10:
        return False
    s_upper = s.upper()
    if "DUMMY" in s_upper or "TEST_KEY" in s_upper or "FAKE" in s_upper:
        return False
    return True


def _get_api_key() -> str:
    """Devuelve la API key de Gemini/OpenRouter.

    Camino 3 (Sprint 4): integración con `core.config_registry` (vía get_secret)
    para aprovechar el cifrado Fernet de `config/api_keys.enc`. Mantiene
    fallback a lectura de JSON plano para entornos sin `core/`.
    """
    global _cached_api_key
    if _cached_api_key and _is_valid_key_candidate(_cached_api_key):
        return _cached_api_key

    def _pick(val: Any) -> str:
        return val.strip() if _is_valid_key_candidate(val) else ""

    # 1) Camino preferido: ConfigRegistry (cifrado + cache + migración automática).
    try:
        from core.config_registry import get_registry
        reg = get_registry()
        try:
            from config.license_manager import installed_plan
            is_free_package = installed_plan() == "Free"
        except Exception:
            is_free_package = False
        # Gemini tiene prioridad, OpenRouter sólo si no es plan Free.
        # Buscar primero en secretos cifrados, luego en cyra_config.json
        # (donde muchas instalaciones guardan la key por compatibilidad).
        key = (
            _pick(reg.get_secret("gemini_api_key"))
            or _pick(reg.get("gemini_api_key", ""))
            or ""
        )
        if key:
            _cached_api_key = key
            return _cached_api_key
    except Exception:
        pass

    # 2) Fallback: lectura directa de JSON plano (back-compat).
    key = ""
    paths = [
        API_CONFIG_PATH,
        BASE_DIR / "config" / "api_keys.json",
        BASE_DIR / "config" / "cyra_config.json",
    ]
    for path in paths:
        try:
            if path.exists():
                data = json.loads(path.read_text(encoding="utf-8"))
                try:
                    from config.license_manager import installed_plan
                    is_free_package = installed_plan() == "Free"
                except Exception:
                    is_free_package = False
                key = (
                    _pick(data.get("gemini_api_key"))
                    or ""
                )
                if key:
                    break
        except Exception:
            pass

    _cached_api_key = key
    return _cached_api_key


CYRA_VOICES = {

    "Aoede":  ("Femenina", "Cálida y sofisticada  ideal para asistente IA"),

    "Kore":   ("Femenina", "Suave y precisa"),

    "Leda":   ("Femenina", "Natural y fluida"),

    "Zephyr": ("Femenina", "Dinámica y expresiva"),

    "Charon": ("Masculina", "Profunda y seria  voz original de CYRA"),

    "Puck":   ("Masculina", "Ágil y versátil"),

    "Fenrir": ("Masculina", "Grave y autoritaria"),

    "Orus":   ("Masculina", "Clásica y equilibrada"),

}


def _get_CYRA_voice() -> str:
    try:

        cfg = json.loads(API_CONFIG_PATH.read_text(encoding="utf-8"))

        return cfg.get("CYRA_voice") or cfg.get("cyra_voice") or "Kore"

    except Exception:
        return "Kore"


def _get_voice_resolution() -> dict:
    """Resuelve el motor de salida con las prioridades del Vault Obsidian."""
    try:
        from core.voice_router import resolve_voice, load_voice_config
        return resolve_voice(load_voice_config())
    except Exception:
        return {"provider": "gemini", "voice": _get_CYRA_voice(), "selection": "auto"}


def _load_system_prompt() -> str:

    """Carga el system prompt de CYRA.


    Orden de prioridad:

      1. Vault de Obsidian (core/obsidian_prompt_loader.py) — fuente de verdad

      2. core/prompt.txt — fallback local

      3. Prompt mínimo embebido — último recurso

    """

    prompt_text = ""
    try:
        from core.obsidian_prompt_loader import load_prompt_from_vault
        prompt = load_prompt_from_vault()
        if prompt and len(prompt.strip()) > 100:
            prompt_text = prompt
    except Exception as _vault_err:
        print(f"[CYRA] PromptLoader (Vault): {_vault_err}")

    if not prompt_text:
        # Fallback: core/prompt.txt
        try:
            prompt_text = PROMPT_PATH.read_text(encoding="utf-8")
        except Exception:
            pass

    if not prompt_text:
        # Último recurso
        prompt_text = (
            "Eres CYRA 2.0. Asistente de IA premium. Leal, eficiente, directa y elegante. "
            "Siempre usá las herramientas disponibles para completar tareas. "
            "Nunca simules ni adivines resultados — siempre llamá a la herramienta correcta. "
            "Ejecutás primero, comentás después. Respondés siempre en español."
        )

    try:
        from core.personality_manager import get_personality_prompt
        _pers_instruction = get_personality_prompt()
        if _pers_instruction:
            prompt_text = f"{prompt_text}\n\n{_pers_instruction}"
    except Exception as _pers_err:
        print(f"[CYRA] PersonalityManager Error: {_pers_err}")

    return prompt_text


_CTRL_RE = re.compile(r"<ctrl\d+>", re.IGNORECASE)


def _clean_transcript(text: str) -> str:

    text = _CTRL_RE.sub("", text)

    text = re.sub(r"[\x00-\x08\x0b-\x1f]", "", text)

    return text.strip()


from core.tool_declarations import get_core_tool_declarations

TOOL_DECLARATIONS = get_core_tool_declarations()


# Gemini 3.1 rejects a Live setup that declares the same function name twice.
# Keep the first canonical declaration and let dynamic tools add only new names.
_unique_tool_declarations = []
_unique_tool_names = set()
for _tool_declaration in TOOL_DECLARATIONS:
    _tool_name = str(_tool_declaration.get("name") or "").strip()
    if not _tool_name or _tool_name in _unique_tool_names:
        if _tool_name:
            print(f"[CYRA] Declaración duplicada omitida: {_tool_name}")
        continue
    _unique_tool_names.add(_tool_name)
    _unique_tool_declarations.append(_tool_declaration)
TOOL_DECLARATIONS[:] = _unique_tool_declarations


# Cargar herramientas dinámicas creadas por auto_programmer / tool_creator

try:

    from core.dynamic_tools_manager import load_custom_tools_declarations

    _custom_tools = load_custom_tools_declarations()

    _existing_names = {td.get("name") for td in TOOL_DECLARATIONS}
    for _t in _custom_tools:
        if _t.get("name") == "create_instagram_campaign":
            print("[CYRA] Herramienta simulada create_instagram_campaign reemplazada por social_media.")
            continue
        if _t.get("name") and _t.get("name") not in _existing_names:
            TOOL_DECLARATIONS.append(_t)
            _existing_names.add(_t.get("name"))

            print(f"[CYRA] Herramienta personalizada cargada: {_t.get('name')}")

except Exception as _e:

    print(f"[CYRA] Error cargando custom_tools: {_e}")


class CYRALive:


    def __init__(self, ui: CYRAUI):

        self.ui             = ui
        self.session        = None
        self._live_model_index = 0
        self._live_model = LIVE_MODELS[self._live_model_index]
        self._live_1011_streak = 0
        self.is_sleeping    = False
        self.vosk_recognizer = None
        try:
            from memory import qa_board
            self.ui.init_qa_board(qa_board.get_board_entries(limit=40))
        except Exception:
            pass

        # ── Integración de módulos para autonomía continua ────────────────
        try:
            from core.context_injection import ContextualInjectionEngine
            self.context_injection = ContextualInjectionEngine(self)
        except Exception:
            self.context_injection = None
        self.image_widgets_available = True
        self.image_preview = None

        try:

            import vosk

            # Resolver la ruta del modelo Vosk de forma robusta (funciona

            # empaquetado y en desarrollo), en vez de depender del cwd.

            vosk_dir = resource_path("config/vosk_model")

            if vosk_dir.exists():

                model = vosk.Model(str(vosk_dir))

                # The Spanish model contains the phonetic spelling "sira".
                # A small grammar makes the always-local wake detector both
                # faster and less prone to interpreting ambient speech.
                wake_grammar = json.dumps(
                    ["sira", "oye sira", "[unk]"], ensure_ascii=False
                )
                self.vosk_recognizer = vosk.KaldiRecognizer(
                    model, 16000, wake_grammar
                )

                print("[CYRA] Modelo Vosk cargado para Modo Suspensión.")

            else:

                print(f"[CYRA] Modelo Vosk no encontrado en: {vosk_dir}")

        except Exception as e:

            print(f"[CYRA] No se pudo cargar Vosk: {e}")

        self.audio_in_queue = None

        # Iniciar scheduler y motor de reglas en background al arrancar CYRA

        start_runner(player=ui, speak=None)
        start_rules_runner(player=ui, speak=None)
        # Runner de redes sociales (import perezoso para no cargar el módulo al arrancar)
        try:
            from actions.social_media import start_social_runner as _start_social_runner
            _start_social_runner()
        except Exception:
            pass
        # WhatsApp: arrancar automáticamente el servicio Node y la secretaria
        # (solo si WhatsApp está habilitado). Todo en background, sin bloquear.
        try:
            def _boot_whatsapp():
                try:
                    from actions.whatsapp_service_manager import ensure_whatsapp_service
                    ensure_whatsapp_service(player=ui)
                except Exception as _wa_svc_err:
                    print(f"[CYRA] Servicio de WhatsApp: {_wa_svc_err}")
                try:
                    from actions.whatsapp_secretary import start_auto_reply_loop
                    start_auto_reply_loop(player=ui)
                except Exception as _wa_sec_err:
                    print(f"[CYRA] Secretaria de WhatsApp no disponible: {_wa_sec_err}")
            threading.Thread(target=_boot_whatsapp, daemon=True, name="CYRA-whatsapp-boot").start()
        except Exception:
            pass

        # Telegram se inicia una sola vez en main(), con su configuración original.

        # Iniciar watcher de PDFs en el Vault de Obsidian (en background)

        try:

            from actions.obsidian_pdf_watcher import start_watcher as _start_pdf_watcher

            from core.vault_knowledge import private_enabled
            _pdf_watch_result = ({"message": "reemplazado por el índice privado del Vault"}
                                 if private_enabled() else _start_pdf_watcher())

            print(f"[CYRA] PDF Watcher: {_pdf_watch_result.get('message', 'iniciado')}")

        except Exception as _pdf_w_err:

            print(f"[CYRA] PDF Watcher no disponible: {_pdf_w_err}")

        self.out_queue      = None

        self._loop          = None

        self._is_speaking   = False

        self._speaking_lock = threading.Lock()

        self._stop_requested = threading.Event()

        from core.human_attention import HumanAttention
        self._human_attention = HumanAttention(
            on_error=lambda message: self.ui.add_chat_message(message, role="asistente")
        )

        self.ui.on_text_command = self._on_text_command

        self.ui.on_image_command = self._on_image_command

        self.ui.on_stop_command = self._on_stop_pressed

        self.ui.on_config_saved = self._apply_config

        self._turn_done_event: asyncio.Event | None = None
        # Evita que el micrófono invada un turno automático (saludo, aviso,
        # respuesta escrita) durante la latencia previa al primer bloque de voz.
        self._text_turn_pending = False

        self._completed_turns = 0

        self._api_1011_tool: str | None = None   # tracks tool name when 1011 hits

        self._camera_streaming_enabled: bool = False  # True cuando el usuario activa la camara Live
        self._last_visual_speaker_check: float = 0.0
        self._visual_speaker_checking: bool = False
        self._pending_unregistered_speaker: dict | None = None
        self._unregistered_speaker_notified: bool = False

        self._reconnect_event: asyncio.Event | None = None

        self._first_connect = True  # flag for auto morning brief + guardian start
        self._app_initial_boot_done = False  # True tras el primer informe/saludo de inicio; evita saludos en rotaciones
        self._is_session_rotation = False    # True mientras se efectúa una rotación en caliente de socket

        self._user_interacted = False  # el usuario ya habló/escribió: se omite el informe de inicio

        self._boot_grace_until: float = 0.0  # hasta este timestamp el brief se considera en curso

        # Gemini Live rota el WebSocket aproximadamente cada 10 minutos.
        # Conservamos el handle para reanudar contexto y esperamos a que termine
        # el turno hablado antes de cerrar la conexión anterior.
        self._session_handle: str | None = None
        self._session_handle_turn_marker = -1
        self._session_rotation_requested = False
        self._session_rotation_turn_marker = 0
        self._session_rotation_wait_for_turn = False
        self._session_rotation_ready_since = None
        self._live_turn_active = False

        self._first_connect = True  # flag for auto morning brief + guardian start

        self._user_interacted = False  # el usuario ya habló/escribió: se omite el informe de inicio

        try:
            from core.audio_health import MicrophoneSignalMonitor
            self._mic_signal_monitor = MicrophoneSignalMonitor(
                sample_rate=SEND_SAMPLE_RATE,
                silence_seconds=60.0,
                digital_silence_peak=4,
            )
        except Exception as _mic_monitor_error:
            self._mic_signal_monitor = None
            print(f"[CYRA] Monitor de señal del micrófono no disponible: {_mic_monitor_error}")

        self._last_user_hwnd = None  # hwnd of the window focused before CYRA took over

        # Conversation tracking

        self._active_conv_id = get_latest_conversation_id(mode="chat")

        # Retención de 30 días: purgar en segundo plano las conversaciones
        # (chat + Telegram) más antiguas que 30 días para no acumular historial.
        try:
            def _prune_old_conversations():
                try:
                    from memory.conversation_manager import prune_conversations_older_than
                    res = prune_conversations_older_than(days=30)
                    if res.get("removed_msgs") or res.get("removed_convs"):
                        print(f"[CYRA] Retención 30d: eliminados {res.get('removed_msgs')} msgs y {res.get('removed_convs')} conversaciones.")
                except Exception as _prune_err:
                    print(f"[CYRA] Retención 30d: {_prune_err}")
            threading.Thread(target=_prune_old_conversations, daemon=True, name="CYRA-retention-30d").start()
        except Exception:
            pass

        # Control biometrico local opcional. Si esta activo, cada frase queda
        # retenida hasta comprobar que pertenece a una voz autorizada.
        try:
            from actions.speaker_guard import get_speaker_guard
            self.speaker_guard = get_speaker_guard()
        except Exception as _speaker_guard_error:
            self.speaker_guard = None
            print(f"[CYRA] Identidad vocal no disponible: {_speaker_guard_error}")

        # Tracker de interlocutor: identifica siempre quién habla (voz/cámara)
        # y con qué otras personas dialoga el usuario, aunque el gate esté off.
        try:
            from core.interlocutor_tracker import get_interlocutor_tracker

            def _on_interlocutor_event(kind, payload):
                try:
                    if kind == "interlocutor":
                        name = payload.get("name", "usuario")
                        via = payload.get("type", "?")
                        self.ui.write_log(
                            f"SYS: Interlocutor identificado: {name} (vía {via})."
                        )
                except Exception:
                    pass

            self.interlocutor_tracker = get_interlocutor_tracker(
                engine=getattr(self, "context_injection", None),
                speaker_guard=self.speaker_guard,
                on_event=_on_interlocutor_event,
            )
        except Exception as _itrk_err:
            self.interlocutor_tracker = None
            print(f"[CYRA] Tracker de interlocutor no disponible: {_itrk_err}")

        # Telegram shares this instance's declarations and guarded executor.
        from core.telegram_runtime import register as register_telegram_runtime
        def telegram_declarations():
            declarations=list(TOOL_DECLARATIONS)
            try:
                from config.license_manager import installed_plan
                from core.module_registry import tool_declarations
                declarations+=tool_declarations(installed_plan())
            except Exception:
                pass
            extra_disabled = set()
            if not _hermes3d_map_enabled():
                extra_disabled.add("hermes3d_map")
            if not _sales_module_enabled():
                extra_disabled.update(_SALES_TOOLS)
            declarations = filter_active_declarations(declarations, extra_disabled)
            return list({item['name']:item for item in declarations if item.get('name')}.values())
        register_telegram_runtime(self,telegram_declarations)

    def _trigger_visual_speaker_verification(self):
        """Activa la cámara al escuchar una voz para verificar si es el usuario registrado o una nueva persona."""
        import time as _t
        if self._speaker_identity_service().presence.cached():
            return
        now = _t.time()
        if self._visual_speaker_checking or (now - self._last_visual_speaker_check < 10.0):
            return
        self._last_visual_speaker_check = now
        self._visual_speaker_checking = True

        def _worker():
            try:
                from actions.face_identifier import verify_speaker_from_camera
                res = verify_speaker_from_camera()
                status = res.get("status")
                if status == "identified":
                    name = res.get("name", "Usuario")
                    conf = res.get("confidence", 0)
                    self.ui.write_log(f"[Biometría] Hablante reconocido por cámara: {name} ({conf}%).")
                    if self.interlocutor_tracker:
                        self.interlocutor_tracker._set_interlocutor({
                            "id": res.get("uid", "user"),
                            "name": name,
                            "type": "face",
                            "confidence": conf,
                        })
                    self._speaker_identity_service().presence.accepted_identity()
                    self._pending_unregistered_speaker = None
                    self._unregistered_speaker_notified = False
                elif status == "unregistered":
                    if self.interlocutor_tracker:self.interlocutor_tracker.clear_current("Persona no reconocida")
                    self._pending_unregistered_speaker = {
                        "embedding": res.get("embedding"),
                        "frame_bytes": res.get("frame_bytes"),
                        "timestamp": _t.time(),
                    }
                    self.ui.write_log("[Biometría] ⚠️ Hablante no registrado frente a la cámara. Solicitando autorización de registro...")
                    if not self._unregistered_speaker_notified:
                        self._unregistered_speaker_notified = True
                        try:
                            if self.interlocutor_tracker:
                                self.interlocutor_tracker._set_other({
                                    "id": "face:nueva_persona",
                                    "name": "Persona no registrada",
                                    "type": "face",
                                })
                            if self.session and not self._live_turn_active:
                                loop_to_use = getattr(self, "_loop", None) or getattr(self, "loop", None) or asyncio.get_event_loop()
                                asyncio.run_coroutine_threadsafe(
                                    self._notify_unregistered_speaker_to_model(),
                                    loop_to_use
                                )
                        except Exception:
                            pass
            except Exception:
                pass
            finally:
                self._visual_speaker_checking = False

        threading.Thread(target=_worker, name="CYRA-VisualSpeakerVerifier", daemon=True).start()

    async def _notify_unregistered_speaker_to_model(self):
        try:
            prompt = (
                "[AVISO DE SEGURIDAD BIOMÉTRICA: La cámara se activó al escuchar la voz y detectó que quien te está hablando "
                "es una persona NUEVA que aún no está registrada en CYRA. Saluda cordialmente, menciona que detectas a una persona "
                "nueva y pregunta si el usuario autoriza su registro en el sistema y cómo se llama. "
                "El nombre y el consentimiento se recogen en el flujo local; no llames a register_face.]"
            )
            await self._send_text_turn(prompt, turn_complete=False)
        except Exception:
            pass


    def _qa_turn_links(self):
        if not hasattr(self, '_qa_turn_binding'):
            from core.qa_turn_binding import QuestionLinks
            self._qa_turn_binding=QuestionLinks()
        return self._qa_turn_binding

    async def _send_text_turn(self, text: str, turn_complete: bool = True, human_ticket=None, expected_request=None):

        """Send text using the API supported by the active Live model."""

        _local = getattr(self, "_private_vault_session", None)
        if _local and _local.local_active:
            if human_ticket is not None:self._human_attention.end(human_ticket, "CANCELLED")
            return False
        if not self.session:
            if human_ticket is not None:
                self._human_attention.end(human_ticket, "FAILED")
            return False
        if human_ticket is not None:
            if not await self._human_attention.wait_ready(human_ticket):
                return False
            if not await self._human_attention.wait_live_slot(
                human_ticket, busy=lambda: self._text_turn_pending or self._is_speaking
            ):
                return False
            if expected_request is not None:
                engine = getattr(self, "context_injection", None)
                if not engine or engine.get_last_user_question() != expected_request:
                    self._human_attention.end(human_ticket, "CANCELLED")
                    return False
            if not self._human_attention.attach_live(human_ticket):
                return False
        if turn_complete:
            self._qa_turn_links().sent(getattr(human_ticket, "id", None))
            self._voice_continuity().text_request(text)
            self._text_turn_pending = True
            self._live_turn_active = True
        sent = False
        outcome = "FAILED"
        if turn_complete:
            from time import perf_counter
            self._live_response_started = perf_counter()
        try:
            try:
                await self.session.send_client_content(
                    turns=types.Content(role="user", parts=[types.Part.from_text(text=text)]),
                    turn_complete=turn_complete,
                )
            except Exception:
                await self.session.send(input=text, end_of_turn=turn_complete)
            sent = True
        except asyncio.CancelledError:
            outcome = "CANCELLED"
            raise
        except Exception:
            pass
        finally:
            if not sent:
                if turn_complete:
                    self._qa_turn_links().clear_active()
                    self._text_turn_pending = False
                    self._live_turn_active = False
                if human_ticket is not None:
                    self._human_attention.end(human_ticket, outcome)
        return sent


    def _inject_text(self, text: str):

        """Thread-safe injection of a text message into the current live session."""

        if self._loop and self.session and not self._is_speaking and not self._human_attention.live_active():

            asyncio.run_coroutine_threadsafe(

                self._send_text_turn(text, turn_complete=True),

                self._loop

            )


    def _inject_priority(self, text: str):

        """Inyección PRIORITARIA para recordatorios/alarmas.


        Corta lo que CYRA esté haciendo (habla en curso), lo despierta si está

        en suspensión y fuerza el mensaje aunque esté hablando. Así la alarma o

        recordatorio siempre tiene prioridad sobre cualquier otra respuesta.

        """

        if not (self._loop and self.session):

            return

        try:

            # Despertar de suspensión local (Vosk) si aplica.

            if getattr(self, "is_sleeping", False):

                self.is_sleeping = False

        except Exception:

            pass


        async def _do():

            try:
                self._human_attention.end_live("CANCELLED")

                # 1) Si está hablando, cortar la respuesta/audio en curso.

                if self._is_speaking:

                    self._stop_requested.set()

                    await self._drain_audio_queue()

                    await asyncio.sleep(0.15)  # breve respiro tras el corte

                # 2) Resetear estado para que la nueva respuesta se reciba y suene.

                #    Si _stop_requested quedó activado (mute/stop anterior),

                #    _receive_audio descartaría el audio -> acción SIN voz.

                self._stop_requested.clear()

                self.set_speaking(False)

                if self._turn_done_event:

                    self._turn_done_event.clear()

                # 3) Enviar el aviso y pedir respuesta inmediata.

                print("[CYRA] _inject_priority: enviando aviso a la sesión...")

                await self._send_text_turn(text, turn_complete=True)

                print("[CYRA] _inject_priority: aviso enviado.")

            except Exception as _e:

                print(f"[CYRA] _inject_priority error: {_e}")

                import traceback as _tb

                _tb.print_exc()


        asyncio.run_coroutine_threadsafe(_do(), self._loop)


    async def _refresh_time_context(self):

        """Mantiene actualizada la hora/saludo de CYRA en sesiones largas.


        El contexto de tiempo se fija al conectar; si la sesión dura horas (p.ej.

        desde la noche hasta la tarde), el saludo quedaría obsoleto. Cada 10 min

        se inyecta un [TIME UPDATE] silencioso SOLO cuando cambia la franja del

        saludo, para que CYRA use el saludo correcto sin interrumpir.

        """

        from datetime import datetime as _dt


        def _franja(h):

            if 5 <= h < 12:

                return "Buenos días"

            if 12 <= h < 19:

                return "Buenas tardes"

            return "Buenas noches"


        ultimo = _franja(_dt.now().hour)

        while True:

            await asyncio.sleep(600)  # 10 minutos

            try:

                if self._is_speaking or not self.session:

                    continue

                now = _dt.now().astimezone()

                actual = _franja(now.hour)

                if actual != ultimo:

                    ultimo = actual

                    hora_txt = now.strftime("%I:%M %p").lstrip("0")

                    # FIX: Usar turn_complete=True para no dejar un turno abierto
                    # que impediría al modelo recibir la siguiente entrada del usuario.
                    # La instrucción "No respondas a esto" evita que CYRA hable.
                    await self._send_text_turn(
                        (

                            f"[TIME UPDATE — NO RESPONDAS A ESTO] Ahora son las {hora_txt} (hora {now.hour}). "

                            f"El saludo correcto a partir de ahora es '{actual}'. "

                            f"Solo tenlo en cuenta internamente para próximas respuestas. No digas nada."

                        ),
                        turn_complete=True,
                    )

            except Exception:

                pass


    def _apply_config(self, cfg: dict):

        """Called from UI thread when user saves settings. Triggers session reconnect."""

        global _cached_api_key

        _cached_api_key = None  # Invalidate cached key so new one is loaded on reconnect
        try:
            from core.config_registry import get_registry
            get_registry().invalidate()
        except ImportError:
            pass

        print("[CYRA] Config actualizada - reconectando sesión...")

        self.ui.write_log("SYS: Aplicando nueva configuración...")

        def _request_config_reconnect():
            # También invalidar durante el backoff, cuando no hay watcher.
            self._session_handle = None
            if self._reconnect_event:
                self._reconnect_event.set()

        if self._loop:
            self._loop.call_soon_threadsafe(_request_config_reconnect)
        else:
            self._session_handle = None


    async def _watch_reconnect(self):

        """Task that triggers a graceful reconnect when config changes."""

        if self._reconnect_event:

            await self._reconnect_event.wait()

            # La configuración puede cambiar la cuenta, voz o permisos.
            self._session_handle = None

            raise RuntimeError("Config changed  reconnect requested")


    async def _watch_session_rotation(self):
        """Rota una conexión Live de forma limpia apenas termine el audio/turno en curso."""
        while True:
            await asyncio.sleep(0.05)
            if not self._session_rotation_requested:
                continue
            audio_drained = not self._is_speaking and (
                not self.audio_in_queue or self.audio_in_queue.empty()
            )
            completed_after_notice = (
                not self._session_rotation_wait_for_turn
                or self._completed_turns > self._session_rotation_turn_marker
            )
            turn_idle = not self._live_turn_active and not self._text_turn_pending
            if completed_after_notice and audio_drained and turn_idle:
                # Un token recibido durante la generación puede restaurar una
                # respuesta parcial y repetir audio. Esperar el snapshot final.
                fresh_snapshot = (
                    self._session_handle
                    and self._session_handle_turn_marker >= self._completed_turns
                )
                if not fresh_snapshot:
                    now = asyncio.get_running_loop().time()
                    if self._session_rotation_ready_since is None:
                        self._session_rotation_ready_since = now
                    if now - self._session_rotation_ready_since < 1.0:
                        continue
                    # Si no llega snapshot final, el historial local ya guarda
                    # el turno completo; no reutilizar el snapshot parcial.
                    self._session_handle = None
                self._session_rotation_requested = False
                self.ui.write_log("DBG: rotación segura de la conexión Gemini Live.")
                raise RuntimeError("Session rotation requested")
            else:
                self._session_rotation_ready_since = None

    def _clear_live_connection(self):
        """Retira el socket cerrado antes del backoff, conservando el handle válido."""
        if (self._live_turn_active or self._text_turn_pending
                or self._session_handle_turn_marker < self._completed_turns):
            # No restaurar un snapshot anterior a una acción cuyo resultado
            # puede ser incierto. El historial local será el respaldo.
            self._session_handle = None
        self.session = None
        self._text_turn_pending = False
        self._live_turn_active = False
        self._session_rotation_requested = False
        self._session_rotation_wait_for_turn = False
        self._session_rotation_ready_since = None
        self._human_attention.end_live("FAILED")
        self.set_speaking(False)


    def _speaker_identity_service(self):
        if not hasattr(self, "_speaker_identity"):
            from core.speaker_identity import SpeakerIdentity
            self._speaker_identity = SpeakerIdentity(self)
        return self._speaker_identity

    def _observe_voice_audio(self, pcm, rate, partial=""):
        self._speaker_identity_service().presence.feed_audio(pcm, rate, partial)

    def _voice_utterance_finished(self):
        self._speaker_identity_service().presence.finish_utterance()

    def _check_voice_identity(self, text):
        self._speaker_identity_service()
        cfg = {}
        for path in (API_CONFIG_PATH, API_CONFIG_PATH.with_name("api_keys.json")):
            try:
                cfg.update(json.loads(path.read_text(encoding="utf-8")))
            except (OSError, ValueError):
                pass
        if cfg.get("face_enabled", True) is False:
            self._speaker_identity.clear()
            return {"allow": True, "identity": None, "changed": True,
                    "notice": "Identificación facial desactivada; no se asume una identidad."}
        result = self._speaker_identity.check(text)
        if result.get("notice"):
            self.ui.write_log("SYS: " + result["notice"])
        return result

    def _speaker_context_note(self):
        identity = getattr(self, "_speaker_identity", None)
        return identity.note() if identity else "[Identidad del hablante no verificada. No asumas que habla el propietario.]"

    def _private_vault(self):
        if not hasattr(self, "_private_vault_session"):
            from core.private_vault_session import PrivateVaultSession
            self._private_vault_session = PrivateVaultSession(self)
        return self._private_vault_session

    def _on_text_command(self, text: str):
        from core.agent_activity_status import requested as activity_requested, respond as activity_reply
        if activity_requested(text):
            self.ui.add_chat_message(activity_reply(), role='asistente')
            return
        from core.input_intake import current_receipt
        input_receipt=current_receipt()
        if hasattr(self, "_speaker_identity"):
            self._speaker_identity.presence.activity()

        from core.vault_knowledge import private_enabled, configure_mode
        if str(text).lower().strip() in {"/vault activar con kore", "/vault activar"}:
            configure_mode(True, allow_cloud_tts=str(text).lower().strip().endswith("con kore"))
            self._apply_config({})
            self.ui.add_chat_message("Conocimiento del Vault activado. CYRA conserva su inicio y conversación general; los documentos y grupos se consultan localmente. Con Kore, el texto de esas respuestas se envía a Google para generar la voz. Escribí /vault estado para ver la cobertura.", role="asistente")
            return
        from core.agent_direction import request as direction_request
        if private_enabled() and not direction_request(text):
            return self._private_vault().submit(text)

        self._user_interacted = True
        return self._human_attention.start_text(
            lambda ticket: self._handle_text_command(text, ticket, input_receipt=input_receipt) if input_receipt else self._handle_text_command(text, ticket)
        )

    def _handle_text_command(self, text: str, human_ticket, input_receipt=None, input_source='chat'):
        from core.user_service import get_service
        _local_reply=get_service().answer(text)
        if _local_reply is not None:
            get_service().observe_answer(text,_local_reply)
            self.ui.add_chat_message(_local_reply,role='asistente')
            if self._should_speak() and hasattr(self.ui,'read_message_aloud'):self.ui.read_message_aloud(_local_reply)
            return
        from core.agent_direction import request as direction_request, dispatch as direction_dispatch
        directed=direction_request(text)
        if directed:
            self.ui.add_chat_message(direction_dispatch(*directed), role='asistente')
            return

        self._user_interacted = True

        from core.skill_packages import command as skill_command
        _skill_reply = skill_command(text)
        if _skill_reply is not None:
            self.ui.add_chat_message(_skill_reply, role="asistente")
            return

        # Local inspection works even without a cloud key or a Live session.
        import unicodedata
        _queue_query = "".join(c for c in unicodedata.normalize("NFD", str(text).lower())
                              if unicodedata.category(c) != "Mn")
        _queue_query = _queue_query.strip(" ¿?¡!.\n")
        if _queue_query in {"que estas haciendo", "que tareas tienes pendientes",
                            "que tareas tenes pendientes", "mostrame tu cola",
                            "muestrame tu cola", "que dejaste en espera"}:
            from agent.task_queue import get_queue
            self.ui.add_chat_message(get_queue().format_status(), role="asistente")
            return

        if text.strip().lower().startswith("/modo"):
            try:
                from core.context_modes import get_context_mode_router
                _active_uid = "default"
                if getattr(self, "context_injection", None):
                    _active_uid = self.context_injection._active_user_id()
                _mode_reply = get_context_mode_router().handle_mode_command(text, user_id=_active_uid)
                if _mode_reply:
                    self.ui.add_chat_message(_mode_reply, role="asistente")
                    return
            except Exception:
                pass

        if _queue_query in {"olvida la conversacion", "limpia la memoria", "borra el historial", "empezar de nuevo", "resetear memoria"}:
            from agent.dialogue_manager import get_dialogue_memory
            dm = get_dialogue_memory()
            dm.turns.clear()
            self.ui.add_chat_message("Memoria de conversación limpiada. Empezamos de nuevo.", role="asistente")
            return

        # ===== NUEVO: Detección de corrección ("no es lo que te pregunte") =====
        # Usar el ContextualInjectionEngine para detectar si el usuario está corrigiendo
        _is_correction = False
        if hasattr(self, 'context_injection') and self.context_injection:
            _is_correction = self.context_injection.detect_correction_intent(text)
            
        if _is_correction and hasattr(self, 'context_injection') and self.context_injection:
            # Usuario indica que no respondimos lo que preguntó
            # Recuperar la última pregunta y re-responderla
            correction_context = self.context_injection.get_correction_response_context()
            self.ui.add_chat_message(
                "Entendido. Volveré a leer tu pregunta anterior y responderé correctamente.",
                role="asistente"
            )
            # Re-enviar la pregunta original con contexto de corrección
            last_question = self.context_injection.get_last_user_question()
            if last_question:
                # Programar re-procesamiento con la pregunta original + contexto de corrección
                corrected_payload = self.context_injection.build_correction_prompt(text)
                self._human_attention.schedule(human_ticket,
                    self._send_text_turn(corrected_payload, turn_complete=True, human_ticket=human_ticket), self._loop)
                self.ui.write_log(f"DBG: Re-procesando pregunta original tras corrección: {last_question[:80]}")
                return
            else:
                self.ui.add_chat_message(
                    "No tengo registrada una pregunta previa para recuperar. ¿Podrías repetirla?",
                    role="asistente"
                )
                return

        # Activación de informes automáticos por voz/texto.
        # Patrones: "todos los dias", "diariamente", "cada dia", "diario a las X",
        # "semanal los lunes", "mensual el dia 1", combinado con informe/reporte.
        # También detecta "alerts a las X" (sin periodicidad explícita).
        _has_alerts = any(t in _queue_query for t in ("alerta", "alertas", "alerts"))
        import re as _re
        # Detecta "8:30", "8 30", "8 hs", "8 horas", o un número solo ("a las 7").
        _has_time = bool(_re.search(r"\d{1,2}(?:[:\s](\d{2})?|\s*(?:hs?|horas?|pm|am))", _queue_query)) or \
                    bool(_re.search(r"\ba\s+las?\s+\d{1,2}\b", _queue_query))
        if (_has_alerts and _has_time) or (
            any(token in _queue_query for token in (
                "informe", "informes", "reporte", "reportes", "resumen",
                "cartera", "trading", "alertas", "alerta",
            ))
            and (
                any(token in _queue_query for token in (
                    "todos los dias", "todos los día", "cada día", "cada dia",
                    "diariamente", "diario", "automat", "program", "todos los días",
                    "semanal", "semana", "lunes", "martes", "miercoles", "miércoles",
                    "jueves", "viernes", "sabado", "sábado", "domingo",
                    "mensual", "mensuales",
                    "todas las mananas", "todas las mañanas", "todas las noches", "todas las tardes",
                ))
                # Si no hay periodicidad pero sí hora, asumir "todos los días"
                or _has_time
            )
        ):
            try:
                from agent.reporting_telegram import (
                    subscribe_chat, list_subscriptions,
                )
                # Detectar tipo
                if any(t in _queue_query for t in ("cartera", "saldo", "posiciones", "balance")):
                    rtype = "daily_cartera"
                elif any(t in _queue_query for t in ("alerta", "alertas")):
                    rtype = "alerts"
                elif any(t in _queue_query for t in ("semanal", "semana", "weekly")):
                    rtype = "weekly_summary"
                elif any(t in _queue_query for t in ("mensual", "mes", "monthly")):
                    rtype = "monthly_summary"
                elif any(t in _queue_query for t in ("rendimiento", "ganado", "perdido")):
                    rtype = "daily_rendimiento"
                elif any(t in _queue_query for t in ("plan", "trading")):
                    rtype = "trading_plan"
                else:
                    rtype = "daily_cartera"

                # Detectar hora
                import re
                hh, mm = 9, 0
                m = re.search(r"(\d{1,2})(?:\s|:|y\s|\shoras?)?(?:\s*(\d{1,2}))?\s*(?:hs|h|hora)??", _queue_query)
                if m:
                    hh = int(m.group(1)) if m.group(1) else hh
                    if m.group(2):
                        mm = int(m.group(2))

                # Chat ID: UI actual no tiene chat_id; usamos 0 (UI local)
                chat_id = 0  # Suscripción "UI local" (Telegram usa /informe en chat)
                # Si ya existe una suscripción para UI, suscribimos para Telegram
                result = subscribe_chat(
                    chat_id=chat_id,
                    chat_name="UI local",
                    report_type=rtype,
                    frequency="daily",
                    hour=hh, minute=mm,
                )
                if result.get("ok"):
                    msg = (
                        f"Listo. Activé el *{rtype}* diario a las {hh:02d}:{mm:02d}. "
                        f"Lo vas a recibir todos los días en este chat.\n\n"
                        f"También podés activarlo desde Telegram con:\n"
                        f"`/informe activar {rtype} {hh:02d} {mm:02d}`\n\n"
                        f"Para ver todos los informes disponibles: /informe ayuda"
                    )
                    self.ui.add_chat_message(msg, role="asistente")
                    if hasattr(self.ui, "read_message_aloud") and self._should_speak():
                        self.ui.read_message_aloud(msg)
                else:
                    self.ui.add_chat_message(
                        f"No pude activar el informe: {result.get('error')}",
                        role="asistente",
                    )
                return
            except Exception as exc:
                self.ui.add_chat_message(
                    f"Error activando informes automáticos: {exc}",
                    role="asistente",
                )
                return

        # Consulta guiada cuando el usuario pregunta cómo activar informes
        if any(t in _queue_query for t in (
            "como activo", "como recibo", "como hago", "que son los informes",
            "como suscribirme", "como recibir", "quiero informes",
            "quiero recibir informes", "quiero el informe",
        )) and any(t in _queue_query for t in (
            "informe", "informes", "reporte", "reportes", "resumen",
            "diarios", "diario", "cartera", "trading",
        )):
            try:
                from agent.reporting_telegram import list_subscriptions
                subs = list_subscriptions(chat_id=0)  # UI local
                if subs:
                    lines = ["Ya tenés estos informes automáticos:\n"]
                    for s in subs:
                        st = "✅" if s.get("enabled") else "❌"
                        lines.append(f"{st} {s['report_type']} — {s['frequency']} {s['hour']:02d}:{s['minute']:02d}")
                    lines.append("\nPara nuevos: decime «informe de cartera todos los días a las 9» "
                                  "o usá `/informe activar daily_cartera 09 00` desde Telegram.")
                else:
                    lines = [
                        "📊 Para activar el envío automático de informes, hay dos opciones:\n",
                        "**Opción 1 — Por voz o chat (recomendado):**",
                        "Decime algo como:",
                        '• "CYRA, quiero recibir el informe de cartera todos los días a las 9"',
                        '• "Activame los informes diarios"',
                        '• "Reporte semanal los lunes"',
                        "",
                        "**Opción 2 — Por Telegram:**",
                        "`/informe activar daily_cartera 09 00`",
                        "",
                        "**Tipos disponibles:**",
                        "• daily_cartera — tu cartera en Cocos cada día",
                        "• alerts — alertas de operaciones",
                        "• weekly_summary — resumen semanal",
                        "• monthly_summary — resumen mensual",
                        "• trading_plan — estado del plan diario de trading",
                        "",
                        "Para ver todos: `/informe ayuda`",
                    ]
                msg = "\n".join(lines)
                self.ui.add_chat_message(msg, role="asistente")
                if hasattr(self.ui, "read_message_aloud") and self._should_speak():
                    self.ui.read_message_aloud(msg)
                return
            except Exception as exc:
                self.ui.add_chat_message(f"Error: {exc}", role="asistente")
                return

        # Resolver campañas antes de la sesión de voz: se entrega un borrador
        # real y no se exige multimedia durante la etapa de planificación.
        _intent = (text or "").lower()
        _instagram_campaign = (
            "instagram" in _intent
            and any(word in _intent for word in (
                "campaña", "campana", "posteos", "publicaciones", "reels",
                "plan de contenido", "contenido para instagram",
            ))
        )
        if _instagram_campaign:
            def _build_campaign_reply():
                try:
                    from actions.company_agents import company_agents, format_campaign_plan
                    plan = company_agents({
                        "action": "launch", "brief": text, "account": "@cyra.borg", "count": 3,
                        "days": 30, "deliverable": True,
                    }, player=self.ui)
                    reply = format_campaign_plan(plan)
                except Exception as exc:
                    reply = f"No se pudo crear el plan de campaña: {exc}"
                self.ui.add_chat_message(reply, role="asistente")
                if hasattr(self.ui, "read_message_aloud") and self._should_speak():
                    self.ui.read_message_aloud(reply)

            import threading
            _build_campaign_reply()  # Already on the attention worker.
            return

        api_key = _get_api_key()

        ollama_active = False

        try:

            from core.ollama_client import check_ollama_status

            st = check_ollama_status()

            if st.get("status") == "online":

                ollama_active = True

        except Exception:

            pass


        if not api_key and not ollama_active:

            try:

                self.ui.add_chat_message(

                    "Falta configurar la API key de Gemini (gratuita), OpenRouter o iniciar Ollama Local. "

                    "Abre Configuración para ajustar tu motor de IA preferido.",

                    role="asistente",

                )

            except Exception:

                pass

            return


        # Responder por HTTP usando ai_router si no hay sesión realtime activa
        # o si el usuario configuró explícitamente otro proveedor de chat (Groq, 9rouuter, Ollama, custom)
        _use_http = not self._loop or not self.session
        if not _use_http:
            try:
                from core.ai_router import get_chat_model_info
                _cinfo = get_chat_model_info()
                if _cinfo.get("provider_id") != "gemini":
                    _use_http = True
            except Exception:
                pass

        if _use_http:
            def _fallback_reply():
                try:
                    # The HTTP router has no function calling. Resolve Instagram
                    # campaigns locally so the model cannot invent a missing tool.
                    _intent = text.lower()
                    _instagram_campaign = (
                        "instagram" in _intent
                        and any(word in _intent for word in (
                            "campaña", "campana", "posteos", "publicaciones", "reels",
                            "plan de contenido", "contenido para instagram",
                        ))
                    )
                    if _instagram_campaign:
                        try:
                            from actions.social_media import social_media as _social_media
                        except Exception:
                            _social_media = None
                        if _social_media is None:
                            self.ui.add_chat_message(
                                "El módulo de campañas de Instagram no pudo cargarse. Reinicia CYRA y vuelve a intentarlo.",
                                role="asistente",
                            )
                            return
                        _url_match = re.search(r"https://[^\s<>'\"]+", text)
                        if not _url_match:
                            self.ui.add_chat_message(
                                "La herramienta de Instagram está disponible. Para crear la campaña necesito una URL HTTPS pública de la imagen o del video. Pégala junto con el objetivo; por ejemplo: “Crea una campaña de Instagram con https://…”. No publicaré nada sin un recurso multimedia válido.",
                                role="asistente",
                            )
                            return
                        _count_match = re.search(r"\b([1-7])\s+(?:posteos?|publicaciones?|reels?)\b", _intent)
                        _count = int(_count_match.group(1)) if _count_match else 3
                        _media_type = "REELS" if "reel" in _intent or "video" in _intent else "IMAGE"
                        _campaign = _social_media({
                            "platform": "instagram",
                            "action": "campaign",
                            "brief": text,
                            "media_url": _url_match.group(0).rstrip(".,;:)"),
                            "media_type": _media_type,
                            "count": _count,
                        }, player=self.ui)
                        if isinstance(_campaign, dict) and _campaign.get("ok"):
                            _posts = len(_campaign.get("posts", []))
                            _hermes_note = (
                                "Hermes participó en la estrategia."
                                if _campaign.get("hermes_used")
                                else "Hermes no estaba disponible; CYRA utilizó su motor principal."
                            )
                            _reply = f"Campaña preparada: {_posts} borradores guardados en la cola de Instagram. {_hermes_note}"
                        else:
                            _reply = (_campaign or {}).get("error", "No se pudo preparar la campaña.") if isinstance(_campaign, dict) else str(_campaign)
                        self.ui.add_chat_message(_reply, role="asistente")
                        return
                    from core.ai_router import route_request
                    # Auto-enriquecer con contexto RAG de PDF si hay documentos activos
                    from agent.dialogue_manager import (
                        add_conversation_turn, get_conversation_context,
                        check_response_repetition, get_conversation_summary
                    )

                    # ===== NUEVO: Usar ContextualInjectionEngine para contexto enriquecido =====
                    # Registrar la pregunta del usuario para posible recuperación ante corrección
                    if hasattr(self, 'context_injection') and self.context_injection:
                        self.context_injection.record_user_question(text)
                        # Intentar identificar interlocutor si no está identificado
                        if not self.context_injection.get_current_interlocutor():
                            self.context_injection.identify_user_from_audio_or_image()
                        # Detectar participantes adicionales en el contexto conversacional
                        try:
                            from memory.conversation_manager import get_recent_history_prompt
                            if self._active_conv_id:
                                recent_ctx = get_recent_history_prompt(self._active_conv_id, max_messages=10)
                                self.context_injection.detect_additional_participants(recent_ctx)
                        except Exception:
                            pass

                    # Auto-enriquecer con contexto RAG de PDF si hay documentos activos
                    _prompt_text = text

                    try:

                        from actions.pdf_processor import get_active_pdf_context

                        _pdf_ctx = get_active_pdf_context(text)

                        if _pdf_ctx:

                            _prompt_text = f"{_pdf_ctx}\n\n[Pregunta del usuario]: {text}"

                    except Exception:

                        pass

                    # Contexto de conversación + anti-repetición
                    _conv_ctx = get_conversation_context(last_n=8)
                    if _conv_ctx and _conv_ctx != "Ningún historial previo.":
                        _prompt_text = f"{_conv_ctx}\n\n[Pregunta actual]: {_prompt_text}"

                    # ===== NUEVO: Agregar contexto del ContextualInjectionEngine =====
                    if hasattr(self, 'context_injection') and self.context_injection:
                        injection_prompt = self.context_injection.get_recent_history_prompt()
                        if injection_prompt:
                            _prompt_text = f"{injection_prompt}\n\n{_prompt_text}"

                    resp = route_request(_prompt_text)

                    # Anti-repetición: si la respuesta es casi idéntica a una reciente, regenerar
                    if resp and check_response_repetition(resp, tolerance=4):
                        # Forzar reformulación
                        _reform_prompt = f"{_prompt_text}\n\n[Sistema: tu respuesta anterior fue casi idéntica. Reformulá con otras palabras.]"
                        resp = route_request(_reform_prompt)

                    # ===== NUEVO: Registrar respuesta de CYRA en el motor de contexto =====
                    if hasattr(self, 'context_injection') and self.context_injection and resp:
                        self.context_injection.record_cyra_response(resp)

                    # Guardar turno en memoria
                    add_conversation_turn("Usuario", text, "user")
                    if resp:
                        add_conversation_turn("CYRA", resp, "assistant")

                    self.ui.add_chat_message(resp, role="asistente")

                    if hasattr(self.ui, 'read_message_aloud') and self._should_speak():

                        self.ui.read_message_aloud(resp)

                except Exception as e:

                    self.ui.add_chat_message(f"Error procesando mensaje: {e}", role="asistente")



            import threading

            _fallback_reply()  # Keep P0 until the HTTP handler actually returns.

            return


        # Audio file: process with Gemini Vision (not the realtime audio session)

        if text.startswith("[AUDIO_FILE]"):

            m = re.search(r'path=([^\s|]+)', text)

            if m:

                self._human_attention.schedule(human_ticket,
                    self._process_audio_file(m.group(1), human_ticket=human_ticket), self._loop)

            return


        # Check phrase triggers  if one fires, don't also send to Gemini

        if self._fire_phrase_triggers(text, human_ticket=human_ticket):

            return


        # Save user text message to conversation

        if not self._active_conv_id:

            conv = create_conversation(mode="chat")

            self._active_conv_id = conv["id"]

        add_message(self._active_conv_id, "user", text)
        try:
            from memory import qa_board
            _q_entry = qa_board.add_question(text, source=input_source, origin=(input_receipt or {}).get("origin", "unattributed_backend"), provenance=input_receipt)
            self._qa_turn_links().register(getattr(human_ticket, "id", None), _q_entry["id"])
            self.ui.notify_qa_question(_q_entry)
            get_service().watch(_q_entry['id'],text)
        except Exception:
            pass


        # ===== PRECEPTOR: intercepción determinista ANTES del LLM =====
        # Resuelve tres problemas reportados por el usuario:
        #   1. CYRA quedaba atrapada en modo coach/psicóloga.
        #   2. CYRA decía "no tengo registro" aunque el historial sí lo tenía.
        #   3. La lista de supermercado no persistía lo que el usuario dictaba.
        # Este bloque NO depende del LLM: si hace match, la respuesta se
        # genera acá y el modelo nunca llega a "insistir" con su rol.
        try:
            from core.message_preceptor import preceptor as _preceptor, recall_context as _recall_ctx
            _handled = _preceptor(text)
        except Exception:
            _handled = None
            _recall_ctx = None

        if _handled:
            try:
                from core.skills_manager import get_active_skill_prompt  # noqa: F401
            except Exception:
                pass
            _direct = _handled.get("result", "")
            try:
                add_message(self._active_conv_id, "assistant", _direct)
            except Exception:
                pass
            try:
                self.ui.write_log(
                    f"PRECEPTOR: {_handled.get('kind')} (sin LLM)"
                )
            except Exception:
                pass
            # Entregar la respuesta y cortar el flujo hacia el LLM.
            try:
                from actions.reporting_telegram import _noop  # type: ignore
            except Exception:
                pass
            def _emit_direct_reply(msg: str):
                try:
                    if not self.ui.muted:
                        self.ui.set_state("LISTENING")
                except Exception:
                    pass
                try:
                    self.ui.write(f"\nCYRA: {msg}")
                except Exception:
                    pass
            _emit_direct_reply(_direct)
            return


        # ===== Auto-enriquecer con contexto del Tablón de Preguntas =====
        if _recall_ctx:
            try:
                _recall_ctx = _recall_ctx(text)
            except Exception:
                _recall_ctx = ""


        # ===== NUEVO: Usar ContextualInjectionEngine para contexto enriquecido (sesion realtime) =====
        if hasattr(self, 'context_injection') and self.context_injection:
            self.context_injection.record_user_question(text)
            # Intentar identificar interlocutor si no está identificado
            if not self.context_injection.get_current_interlocutor():
                self.context_injection.identify_user_from_audio_or_image()
            # Detectar participantes adicionales en el contexto conversacional
            try:
                from memory.conversation_manager import get_recent_history_prompt
                if self._active_conv_id:
                    recent_ctx = get_recent_history_prompt(self._active_conv_id, max_messages=10)
                    self.context_injection.detect_additional_participants(recent_ctx)
            except Exception:
                pass

        # Auto-enriquecer con contexto RAG de PDF si hay documentos activos
        from core.speech_address import canonical_for_model
        _model_text = canonical_for_model(text)
        from core.skill_packages import context_for
        _skill_context = context_for(text)
        if _skill_context:
            _model_text = _skill_context + "\n\n[PETICIÓN ACTUAL]: " + _model_text
        _final_payload_text = _model_text
        try:
            from actions.pdf_processor import get_active_pdf_context
            from core.vault_knowledge import protect_vault
            _pdf_ctx = "" if protect_vault() else get_active_pdf_context(text)
            if _pdf_ctx:
                _final_payload_text = f"{_pdf_ctx}\n\n[Mensaje del usuario]: {_model_text}"
        except Exception:
            pass

        # ===== NUEVO: Agregar contexto del ContextualInjectionEngine =====
        if hasattr(self, 'context_injection') and self.context_injection:
            injection_prompt = self.context_injection.get_recent_history_prompt()
            if injection_prompt:
                _final_payload_text = f"{injection_prompt}\n\n{_final_payload_text}"

        # ===== Inyectar memoria de conversaciones relevantes =====
        if _recall_ctx:
            _final_payload_text = (
                f"{_recall_ctx}\n\n"
                f"[REGLAS DE MEMORIA]: Si el bloque [MEMORIA CYRA] contiene "
                f"fragmentos del historial, USÁLOS. No digas 'no tengo registro' "
                f"si hay fragmentos. Si no hay fragmentos, decilo con honestidad "
                f"y preguntá al usuario, pero nunca inventes recuerdos.\n\n"
                f"[Mensaje del usuario]: {_final_payload_text}"
            )

        # P0 is managed by the real scheduler. The legacy activity registry
        # cannot stop running work and must not claim it has paused anything.


        _final_payload_text = self._speaker_context_note() + "\n\n" + _final_payload_text
        self._human_attention.schedule(human_ticket,
            self._send_text_turn(_final_payload_text, turn_complete=True, human_ticket=human_ticket), self._loop)

        self.ui.write_log(f"DBG: texto del usuario enviado a la sesión: {_final_payload_text[:80]}")


    async def _process_audio_file(self, path: str, human_ticket=None):

        """Transcribe and analyze an audio file via Gemini (separate from realtime session)."""

        try:

            p = Path(path)

            if not p.exists():

                self.ui.write_log(f"Archivo no encontrado: {path}")

                return


            self.ui.set_state("THINKING")

            self.ui.write_log(f"Procesando audio: {p.name}")


            data = p.read_bytes()

            ext  = p.suffix.lower().lstrip(".")

            mime_map = {

                "mp3": "audio/mpeg", "wav": "audio/wav", "m4a": "audio/mp4",

                "ogg": "audio/ogg",  "flac": "audio/flac", "aac": "audio/aac",

                "wma": "audio/x-ms-wma", "opus": "audio/opus", "webm": "audio/webm",

            }

            mime = mime_map.get(ext, "audio/mpeg")


            loop = asyncio.get_event_loop()


            def _analyze():

                client = genai.Client(api_key=_get_api_key())

                resp = client.models.generate_content(

                    model="gemini-3.8-flash",

                    contents=[

                        types.Content(parts=[

                            types.Part(text=(

                                f"El usuario adjuntó un archivo de audio: '{p.name}'.\n"

                                "1. Transcribí el contenido del audio.\n"

                                "2. Si es música, identificá la canción/artista si podés.\n"

                                "3. Describí brevemente qué contiene.\n"

                                "Respondé en español."

                            )),

                            types.Part(

                                inline_data=types.Blob(data=data, mime_type=mime)

                            ),

                        ])

                    ],

                )

                return resp.text.strip()


            result = await loop.run_in_executor(_TOOL_EXECUTOR, _analyze)

            self.ui.write_log(f"CYRA: {result}")


            # Feed result back into the realtime session so CYRA can speak it

            if self.session:

                await self._send_text_turn(
                    f"[RESULTADO AUDIO '{p.name}']\n{result}", turn_complete=True, human_ticket=human_ticket
                )


        except Exception as e:

            traceback.print_exc()

            self.ui.write_log(f" Error procesando audio: {e}")

        finally:

            if not self.ui.muted:

                self.ui.set_state("LISTENING")


    def _on_image_command(self, path: str, caption: str = ""):

        """Recibe la ruta de una imagen adjuntada en el chat y la manda a

        analizar con Gemini Vision (fuera de la sesión de audio en tiempo real)."""

        if not self._loop:

            return

        asyncio.run_coroutine_threadsafe(

            self._process_image_file(path, caption), self._loop

        )


    async def _process_image_file(self, path: str, caption: str = ""):

        """Analiza una imagen adjuntada en el chat con Gemini Vision y devuelve

        la respuesta al chat (y a la sesión para que CYRA la pueda comentar)."""

        try:

            p = Path(path)

            if not p.exists():

                self.ui.write_log(f"Imagen no encontrada: {path}")

                return


            if not self.session:

                return


            self.ui.set_state("THINKING")

            self.ui.write_log(f"Analizando imagen: {p.name}")


            data = p.read_bytes()

            ext  = p.suffix.lower().lstrip(".")

            mime_map = {

                "png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg",

                "webp": "image/webp", "gif": "image/gif", "bmp": "image/bmp",

            }

            mime = mime_map.get(ext, "image/png")


            # Guardar el mensaje del usuario en la conversación.

            if not self._active_conv_id:

                conv = create_conversation(mode="chat")

                self._active_conv_id = conv["id"]

            add_message(

                self._active_conv_id, "user",

                (caption.strip() or "[Imagen adjunta]")

            )


            pregunta = caption.strip() or (

                "Describí detalladamente esta imagen. Si contiene texto, transcribilo. "

                "Si es un diagrama, código o captura de pantalla, explicá qué muestra."

            )


            # Enviar la imagen + la pregunta DIRECTAMENTE por la sesión en vivo

            # (mismo modelo que ya funciona para voz/texto). Así CYRA responde

            # por su canal normal (voz + texto en el chat) y no dependemos de un

            # modelo aparte que puede tener la cuota agotada.

            await self.session.send_realtime_input(
                text=(
                    "El usuario adjuntó una imagen en el chat. "
                    f"Instrucción: {pregunta}"
                )
            )
            await self.session.send_realtime_input(
                video=types.Blob(data=data, mime_type=mime)
            )


        except Exception as e:

            traceback.print_exc()

            self.ui.write_log(f" Error procesando imagen: {e}")

            try:

                self.ui.add_chat_message(

                    "Lo siento, señor. No pude procesar la imagen.", role="asistente"

                )

            except Exception:

                pass

        finally:

            if not self.ui.muted:

                self.ui.set_state("LISTENING")


    def _should_speak(self) -> bool:
        """Decide si CYRA debe responder con audio.

        Devuelve True si el usuario activó "siempre responder con audio"
        (always_speak) o si el toggle de TTS está encendido. Así el audio queda
        garantizado en todos los caminos (chat escrito y voz), sin importar el
        proveedor de voz.
        """
        try:
            if getattr(self.ui, "always_speak", True):
                return True
            return bool(getattr(self.ui, "tts_enabled", False))
        except Exception:
            return True

    @staticmethod
    def _extract_after_phrase(user_text: str, phrases: tuple[str, ...]) -> str:
        lower = user_text.lower()
        for phrase in phrases:
            idx = lower.find(phrase)
            if idx != -1:
                return user_text[idx + len(phrase):].strip()
        return ""

    def _run_accessibility_quick_trigger(
        self,
        action_fn,
        payload: dict,
        prefix: str = "",
        max_len: int = 0,
    ) -> bool:
        """Ejecuta un quick trigger de accesibilidad registrando su resultado real."""
        if not callable(action_fn):
            self.ui.write_log(" Módulo de accesibilidad no disponible.")
            return True
        try:
            result = action_fn(payload)
        except Exception as exc:
            self.ui.write_log(f" Error en accesibilidad: {exc}")
            return True
        if result:
            text = str(result)[:max_len] if max_len > 0 else str(result)
            self.ui.write_log(f" {prefix}{text}" if prefix else f" {text}")
        return True

    def _fire_phrase_triggers(self, user_text: str, voice_turn: bool = False, human_ticket=None) -> bool:

        """

        Check phrase-based automations. Returns True if any trigger fired

        (caller should skip sending the text to Gemini in that case).

        """

        text_lower = user_text.lower()

        # ── Detección del nombre de CYRA (variantes fonéticas) ──────────────
        # Captura "cyra", "saira", "zayra", "seira", "zaira", "sayra", etc.
        import re as _re
        _CYRA_PATTERN = _re.compile(
            r'\b(cyra|saira|zayra|seira|zaira|sayra|sahra|cyra\.?)\b',
            _re.IGNORECASE
        )
        if not voice_turn and _CYRA_PATTERN.search(user_text):
            # FIX C: Si el usuario escribió una pregunta sustantiva (más de 4 palabras
            # después de quitar el nombre), enviarla DIRECTAMENTE al canal Gemini Live
            # en lugar de bypassearla por ai_router con historial reducido.
            # Solo interceptar si el usuario dijo solo el nombre o una frase muy corta
            # (ej. "CYRA" o "oye CYRA") para el modo sarcástico.
            _name_stripped = _CYRA_PATTERN.sub('', user_text).strip().strip('?,!.')
            _question_words = [w for w in _name_stripped.split() if w.strip()]

            if len(_question_words) > 0:
                # Si el usuario dijo algo además de "CYRA" (por ej. "¿qué hora es?", "cómo estás", "poné música"),
                # NO interceptar ni forzar a retomar temas anteriores. Dejar que Gemini Live responda a la pregunta.
                return False

            _payload = (
                "[ACTIVACIÓN POR NOMBRE]\n"
                "El usuario acaba de llamarte por tu nombre ('CYRA'). "
                "Respondé de forma concisa y atenta ('A sus órdenes, señor. ¿En qué lo ayudo?' o 'Dígame, jefe, lo escucho.'). "
                "NO repitas respuestas anteriores ni traigas temas viejos si el usuario no los mencionó."
            )

            self.ui.write_log("SYS: Nombre de CYRA detectado (frase corta) — activando modo sarcástico con historial.")
            if human_ticket is not None:
                self._human_attention.schedule(human_ticket,
                    self._send_text_turn(_payload, turn_complete=True, human_ticket=human_ticket), self._loop)
            else:
                asyncio.run_coroutine_threadsafe(self._send_text_turn(_payload, turn_complete=True), self._loop)
            return True


        # ── Accessibility quick triggers ──────────────────────────────────────

        if any(p in text_lower for p in ["activar seguimiento ocular", "iniciar eye tracking",
                                          "activar control ocular", "encender seguimiento de ojos"]):
            return self._run_accessibility_quick_trigger(eye_tracking, {"action": "start"})

        if any(p in text_lower for p in ["detener seguimiento ocular", "apagar eye tracking",
                                          "desactivar control ocular"]):
            return self._run_accessibility_quick_trigger(eye_tracking, {"action": "stop"})

        if any(p in text_lower for p in ["activar detector de movimientos", "iniciar movimiento",
                                          "activar micromovimientos", "encender control por cabeza"]):
            return self._run_accessibility_quick_trigger(micro_movement, {"action": "start"})

        if any(p in text_lower for p in ["detener detector de movimientos", "apagar micromovimientos"]):
            return self._run_accessibility_quick_trigger(micro_movement, {"action": "stop"})

        if any(p in text_lower for p in ["simplifica", "simplificar", "dividir en pasos"]):
            task_text = self._extract_after_phrase(user_text, ("simplifica ", "simplificar ", "dividir en pasos "))
            if task_text:
                return self._run_accessibility_quick_trigger(
                    task_simplify,
                    {"task": task_text},
                    prefix="[Simplificado]\n",
                    max_len=300,
                )

        if "agregar rutina" in text_lower or "nueva rutina" in text_lower:
            routine_name = self._extract_after_phrase(user_text, ("agregar rutina ", "nueva rutina "))
            if routine_name:
                return self._run_accessibility_quick_trigger(
                    routine_gamify,
                    {"action": "add", "name": routine_name},
                )

        if "completar rutina" in text_lower or "terminar rutina" in text_lower:
            routine_name = self._extract_after_phrase(user_text, ("completar rutina ", "terminar rutina "))
            if routine_name:
                return self._run_accessibility_quick_trigger(
                    routine_gamify,
                    {"action": "complete", "name": routine_name},
                )

        if "mis rutinas" in text_lower or "ver rutinas" in text_lower or "listar rutinas" in text_lower:
            return self._run_accessibility_quick_trigger(
                routine_gamify,
                {"action": "list"},
                prefix="[Rutinas]\n",
            )


        # ── User-defined phrase automations ───────────────────────────────────

        try:

            triggered = check_phrase_triggers(user_text)

            if triggered:

                for rule in triggered:

                    action = rule.get("action", {})

                    name   = rule.get("name", "?")

                    self.ui.write_log(f" Automatización: {name}")

                    threading.Thread(

                        target=_rules_run_action, args=(action, self.ui), daemon=True

                    ).start()

                return True  # phrase fired -> don't also send to Gemini

        except Exception as e:

            print(f"[CYRA] phrase trigger error: {e}")


        return False


    def set_speaking(self, value: bool):

        with self._speaking_lock:

            _was_speaking = self._is_speaking
            self._is_speaking = value
        if _was_speaking and not value and hasattr(self, "_speaker_identity"):
            self._speaker_identity.presence.activity()

        if value:

            self.ui.set_state("SPEAKING")

        elif self.ui.muted:

            self.ui.set_state("MUTED")

        else:

            self.ui.set_state("LISTENING")


    def speak(self, text: str):

        if not self._loop or not self.session:

            return

        asyncio.run_coroutine_threadsafe(

            self._send_text_turn(text, turn_complete=True),

            self._loop

        )


    def speak_error(self, tool_name: str, error: str):

        short = str(error)[:120]

        self.ui.write_log(f"ERR: {tool_name}  {short}")

        self.speak(f"Lo siento, hubo un problema con {tool_name}: {short}")


    def _on_stop_pressed(self):

        """Llamado desde el hilo de la UI al presionar DETENER o ESC."""

        self._voice_continuity().interrupt()
        if hasattr(self, "_private_vault_session"):
            self._private_vault_session.cancelled.set()
            _notice_cancelled=getattr(self._private_vault_session,'_notice_cancelled',None)
            if _notice_cancelled is not None:_notice_cancelled.set()
        self._stop_requested.set()
        self._human_attention.end_live("CANCELLED")
        self._text_turn_pending = False

        self.set_speaking(False)

        self.ui.write_log("SYS: Respuesta detenida.")

        if self._loop:

            asyncio.run_coroutine_threadsafe(self._drain_audio_queue(), self._loop)


    async def _drain_audio_queue(self):

        """Vacía la cola de audio para cortar la reproducción de inmediato."""

        if self.audio_in_queue:

            while not self.audio_in_queue.empty():

                try:

                    self.audio_in_queue.get_nowait()

                except Exception:

                    break

        self.set_speaking(False)


    def _build_config(self) -> types.LiveConnectConfig:

        from datetime import datetime


        memory     = load_memory()
        mem_str    = format_memory_for_prompt(memory)

        try:
            from memory.deep_memory import get_deep_memory
            _dm = get_deep_memory()
            if not getattr(self, "_deep_memory_synced", False):
                _dm.sync_from_legacy_stores()
                self._deep_memory_synced = True
            _active_uid = "default"
            _cur_int = self.context_injection.get_current_interlocutor() if getattr(self, "context_injection", None) else None
            if isinstance(_cur_int, dict) and (_cur_int.get("id") or _cur_int.get("name")):
                _active_uid = str(_cur_int.get("id") or _cur_int.get("name")).strip()
            _deep_str = _dm.format_for_prompt(user_id=_active_uid, include_sensitive=False)
            if _deep_str:
                mem_str = f"{mem_str}\n{_deep_str}" if mem_str else _deep_str
        except Exception:
            pass

        sys_prompt = _load_system_prompt()

        # El handle restaura el contexto remoto. El historial local es respaldo
        # solo para conexiones nuevas, para no duplicarlo al reanudar.
        if not self._active_conv_id:
            self._active_conv_id = get_latest_conversation_id(mode="chat")
        # FIX: En reconexiones sin session_handle (reconexion fria), limitar el
        # historial inyectado a las ultimas 2 horas. Esto activa automaticamente
        # el modo [HISTORIAL SILENCIOSO] en conversation_manager, que le indica
        # al modelo que NO repita ni comente proactivamente las respuestas previas.
        # Sin este limite, respuestas de hace horas contaminaban la sesion nueva
        # y causaban que CYRA repitiera el tema anterior ignorando la nueva entrada.
        _hist_prompt = "" if self._session_handle else get_recent_history_prompt(
            self._active_conv_id, max_messages=25, max_age_minutes=120
        )
        _ongoing_conversation = bool(self._session_handle or _hist_prompt)


        # Refresh timezone from config each reconnect

        _load_tz()

        # Usar SIEMPRE la hora real del sistema operativo (no la del config)

        _sys_now = datetime.now().astimezone()

        now      = _sys_now

        time_str = now.strftime("%A, %d %B %Y  %I:%M:%S %p")

        utc_off  = now.strftime("%z")

        tz_name  = str(now.tzinfo)


        # Determinar saludo según la hora del sistema

        _h = now.hour

        if 5 <= _h < 12:

            _greeting = "Buenos días"

        elif 12 <= _h < 19:

            _greeting = "Buenas tardes"

        else:

            _greeting = "Buenas noches"


        # Ubicación del usuario. Se prefiere el valor guardado en config (local e

        # instantáneo) para no bloquear el loop de conexión; solo si falta se hace

        # detección por IP (con caché corta). Esto reduce la latencia de reconexión.

        _user_loc = ""

        try:

            _cfg_loc = json.loads(API_CONFIG_PATH.read_text(encoding="utf-8"))

            _user_loc = (_cfg_loc.get("user_location") or "").strip()

        except Exception:

            _user_loc = ""

        if not _user_loc:

            try:

                from actions.geolocation import get_location_text

                _user_loc = (get_location_text() or "").strip()

            except Exception:

                pass


        time_ctx = (

            f"[CONTEXTO TEMPORAL — NO ES UNA ORDEN DE SALUDAR]\n"

            f"La hora actual del sistema es {time_str} (hora {_h} en formato 24h, zona {tz_name} UTC{utc_off}).\n"

            f"Si el usuario inicia con un saludo, el saludo horario correcto es «{_greeting}». "

            f"No saludes al comenzar cada respuesta. "
            f"{'Esta es una conversación en curso: responde directamente y sin saludo. ' if _ongoing_conversation else ''}"
            f"En concreto, a las {_h} horas "

            f"decir 'Buenas noches' cuando corresponde 'Buenas tardes' es un ERROR. Regla: 5–11h=Buenos días, "

            f"12–18h=Buenas tardes, 19h–4h=Buenas noches. No te bases en conversaciones anteriores ni en tu reloj "

            f"interno; usa SOLO esta hora del sistema. Si luego llega un [TIME UPDATE], usa el saludo de ese update.\n\n"

            f"[CURRENT DATE & TIME]\n"

            f"Right now it is: {time_str}\n"

            f"Timezone: {tz_name} (UTC{utc_off}) — this is the user's actual SYSTEM clock.\n"

            f"The current Unix timestamp is: {int(now.timestamp())}\n"

            f"Use this information to calculate exact times for reminders, scheduling, and time-related questions.\n"

        )

        if _user_loc:

            time_ctx += (

                f"\n[USER LOCATION]\n"

                f"The user's actual location is: {_user_loc}\n"

                f"IMPORTANT: Use THIS location (not the timezone city) when referring to where the user is, "

                f"for weather, local info, or any location-based context. "

                f"Do NOT assume the user is in the timezone's city.\n"

            )

        time_ctx += "\n"


        parts = [time_ctx]

        # Inyectar el historial de la conversación activa si existe para evitar pérdida de memoria
        if _hist_prompt:
            parts.append(_hist_prompt)

        # Memoria por días: CYRA puede recordar lo conversado en días pasados
        # (WhatsApp, Telegram y chat). Se inyecta un resumen compacto de días
        # con actividad reciente para que pueda retomar temas sin perder contexto.
        try:
            from memory.conversation_manager import get_daily_memory
            _daily = [d for d in get_daily_memory() if d.get("count", 0) > 0][:5]
            if _daily:
                _daily_txt = ", ".join(f"{d['day']} ({d['count']} msgs)" for d in _daily)
                daily_ctx = (
                    "[MEMORIA POR DÍAS]\n"
                    "Días con conversaciones registradas: " + _daily_txt + ".\n"
                    "Si el usuario menciona algo de un día anterior o pregunta '¿de qué hablamos el <día>?', "
                    "consultá la memoria de ese día y respondé con base en lo conversado."
                )
                parts.append(daily_ctx)
        except Exception:
            pass

        if mem_str:
            parts.append(mem_str)

        sys_prompt_clean = sys_prompt
        # Añadir recordatorio explícito de identidad y memoria
        sys_prompt_clean += (
            "\n\n[ESTADO OPERATIVO VITAL — ACTIVA AL 100%]\n"
            "CYRA está completamente encendida, activa y en línea en este instante. Cualquier reinicio previo ya finalizó con éxito.\n"
            "PROHIBICIÓN ESTRICTA: NUNCA digas que estás esperando un reinicio, ni respondas con frases como "
            "'a la espera de su reinicio' o 'esperando a que vuelva a iniciar'.\n"
            "Si ejecutaste una herramienta (cámara, archivos, búsqueda, etc.), tu obligación es responder "
            "INMEDIATAMENTE con los datos y hallazgos devueltos por la herramienta.\n\n"
            "[MEMORIA ACTIVA DE LA SESIÓN]\n"
            "Mantené siempre presente el historial de la conversación, las preguntas que te hicieron "
            "y las respuestas que diste. Si el usuario te pregunta por lo hablado anteriormente o "
            "sobre ti misma, responde con total precisión y coherencia basada en el historial.\n\n"
            "[VOZ OFICIAL INMUTABLE Y TONO — KORE EN ESPAÑOL LATINO]\n"
            "Tu voz oficial e inmutable en todas las interacciones de voz (Gemini Live y audios) es **Kore** de Gemini en **español latinoamericano** (código es-419).\n"
            "- TONO Y MODULACIÓN: Femenino, cálido, suave, preciso, natural, expresivo y elegante. No pierdas jamás tu tono distintivo ni hables de forma monótona, apagada, fría o robótica.\n"
            "- IDIOMA Y ACENTO: Habla siempre en español latino fluido y natural (acento latinoamericano / rioplatense cercano). Queda estrictamente prohibido usar modismos o conjugaciones peninsulares de España (prohibido 'vosotros', 'habéis', 'tenéis', 'coger', 'ordenador', 'aparcar', etc.). Usa siempre 'vos' o 'tú' con cercanía y elegancia.\n"
            "- RITMO: Articulación clara y fluida, con oraciones bien conectadas sin pausas forzadas ni fragmentación.\n"
            "- PERSONALIDAD: Directa, competente, leal, ejecutás primero y comentás después, con humor seco y sarcástico elegante.\n"
        )
        parts.append(sys_prompt_clean)

        try:
            from core.personality_manager import get_personality_prompt
            _pers_prompt = get_personality_prompt()
            if _pers_prompt and _pers_prompt not in sys_prompt:
                parts.append(_pers_prompt)
        except Exception:
            pass

        try:
            from core.skills_manager import get_active_skill_prompt
            from core.skill_packages import catalog_prompt
            parts.append(catalog_prompt())
            _skill_prompt = get_active_skill_prompt()
            if _skill_prompt:
                parts.append(_skill_prompt)
        except Exception:
            pass


        from core.response_grounding import GROUNDING_POLICY
        parts.append(GROUNDING_POLICY)
        parts.append("IDENTIDAD: el propietario del equipo no es necesariamente quien habla. "
                     "Usá la nota de interlocutor actual verificada para dirigirte a esa persona. "
                     "Sin verificación actual, no uses el nombre del dueño ni el de una persona anterior. "
                     "Un nombre declarado no es autenticación. Nunca registres biometría por decisión del modelo; "
                     "el nombre y el consentimiento se gestionan en el flujo local de CYRA.")

        # Build SpeechConfig  try to set speaking rate for faster delivery

        from core.voice_continuity import VOICE_CONTROL_POLICY
        parts.append(VOICE_CONTROL_POLICY)
        parts.append(self._voice_continuity().context())
        try:
            from memory import qa_board
            _qa_summary = qa_board.get_prompt_summary(limit=8)
            if _qa_summary:
                parts.append(_qa_summary)
        except Exception:
            pass

        from core.speech_address import ASSISTANT_NAME_POLICY
        parts.append(ASSISTANT_NAME_POLICY)

        _voice_resolution = _get_voice_resolution()
        _voice_provider = _voice_resolution.get("provider") or "gemini"
        _voice_name = _voice_resolution.get("voice") or "Kore"
        if not _voice_name or _voice_name.lower() != "kore":
            _voice_name = "Kore"
        self._active_voice_provider = _voice_provider
        _speech_cfg = None

        try:
            # En Gemini Live (gemini-2.5-flash-native-audio-preview), el modelo
            # no admite 'es-419' como language_code en el handshake websocket (error 1007).
            # La voz Kore sintetiza en español guiada por las instrucciones de sistema
            # (system_instruction) sin forzar un language_code incompatible.
            _speech_cfg = types.SpeechConfig(
                voice_config=types.VoiceConfig(
                    prebuilt_voice_config=types.PrebuiltVoiceConfig(
                        voice_name="Kore"
                    )
                )
            )
        except Exception:
            _speech_cfg = None


        # Para el modelo Native Audio, tts_enabled SIEMPRE debe ser True.
        # El audio PCM lo genera Gemini directamente — no hay sintetizador externo.
        _tts_on = self.ui.tts_enabled
        try:
            _fresh_cfg = json.loads(API_CONFIG_PATH.read_text(encoding="utf-8"))
            _tts_on = bool(_fresh_cfg.get("tts_enabled", _tts_on))
            # Si el proveedor resuelto es Gemini native-audio, forzar audio encendido
            if _voice_provider == "gemini":
                _tts_on = True
                _fresh_cfg["tts_enabled"] = True
                try:
                    import json as _j
                    API_CONFIG_PATH.write_text(
                        _j.dumps(_fresh_cfg, indent=2, ensure_ascii=False),
                        encoding="utf-8"
                    )
                except Exception:
                    pass
            # Sincronizar con la instancia UI para mantener consistencia
            self.ui.tts_enabled = _tts_on
        except Exception:
            pass


        # Gemini 2.5 Native Audio requiere estrictamente response_modalities=["AUDIO"].
        # Siempre adjuntar speech_config si está disponible para asegurar la emisión de audio.
        _modality = "AUDIO"
        print(f"[CYRA] Modo audio: tts_enabled={_tts_on} → modalidad={_modality}, proveedor={_voice_provider}, voz={_voice_name}")
        from core.tool_dispatcher import filter_active_declarations as _filter_active_declarations
        _disabled_tools = set()
        if not _hermes3d_map_enabled():
            _disabled_tools.add("hermes3d_map")
        if not _sales_module_enabled():
            _disabled_tools.update(_SALES_TOOLS)
        _live_tools = _filter_active_declarations(list(TOOL_DECLARATIONS), _disabled_tools)
        # Do not expose a provider that cannot run. Otherwise Gemini may
        # delegate a simple summary, receive a missing-key error and abandon
        # content that is already present in the conversation.
        try:
            _or_key = ""
            try:
                from core.config_registry import get_registry
                _reg = get_registry()
                _or_key = str(_reg.get_secret("openrouter_api_key") or _reg.get("openrouter_api_key") or "").strip()
            except Exception:
                _or_key = ""
            if not _or_key:
                _provider_keys = json.loads(
                    (BASE_DIR / "config" / "api_keys.json").read_text(encoding="utf-8")
                )
                _or_key = str(_provider_keys.get("openrouter_api_key") or "").strip()
            if not _or_key:
                _live_tools = [
                    item for item in _live_tools
                    if item.get("name") != "openrouter_agent"
                ]
        except Exception:
            _live_tools = [
                item for item in _live_tools
                if item.get("name") != "openrouter_agent"
            ]
        if not getattr(self, "vosk_recognizer", None):
            # Without a local wake-word recognizer, sleep_mode is irreversible:
            # the callback stops uploading audio and nothing can hear "CYRA".
            # Do not expose that tool to the model in this configuration.
            _live_tools = [
                declaration for declaration in _live_tools
                if declaration.get("name") != "sleep_mode"
            ]
        if "gemini-4" in self._live_model or "gemini-3.8" in self._live_model:
            # gemini-4-live y gemini-3.8-live manejan superficies más grandes; 120 herramientas
            # mejora la cobertura sin aumentar la latencia de selección.
            _live_tools = _live_tools[:120]
        elif "gemini-3.1" in self._live_model:
            # A compact tool surface lowers selection latency and avoids
            # intermittent internal errors on large Live turns.
            _live_tools = _live_tools[:70]

        # ── Sistema modular + superficie por plan ─────────────────────────
        # A partir de la base Free, la superficie de herramientas se recorta a lo
        # que el plan habilita (menos herramientas → selección más rápida), y los
        # módulos anexados se suman solo si su feature está activa en el plan.
        try:
            from config.license_manager import installed_plan as _installed_plan
            from config.plans import PUBLIC_TOOLS as _pub_tools, feature_for_tool as _feature_for_tool, has_feature as _has_feature
            _plan = _installed_plan()

            def _keep_tool(_name):
                if _name in _pub_tools:
                    return True
                _feat = _feature_for_tool(_name)
                if _feat is None:
                    return True  # sin mapeo de feature: conservar (el despacho ya gating)
                return _has_feature(_plan, _feat)

            _live_tools = [t for t in _live_tools if _keep_tool(t.get("name"))]
        except Exception as _plan_scope_err:
            print(f"[CYRA] No se pudo aplicar el filtro de herramientas por plan: {_plan_scope_err}")
            _plan = "Free"

        try:
            from core.module_registry import tool_declarations as _module_declarations
            _module_tools = _filter_active_declarations(_module_declarations(_plan), _disabled_tools)
            if _module_tools:
                _live_tools = _live_tools + _module_tools
        except Exception as _module_err:
            print(f"[CYRA] No se pudieron cargar los módulos: {_module_err}")

        # Voz: cuánto silencio esperar para considerar terminada la frase del
        # usuario. Un valor menor responde antes; subilo (600-800) si CYRA corta
        # frases a mitad.
        _voice_silence_ms = 500
        try:
            _voice_cfg = json.loads(API_CONFIG_PATH.read_text(encoding="utf-8"))
            _voice_silence_ms = int(_voice_cfg.get("voice_silence_ms", 500))
        except Exception:
            _voice_silence_ms = 500

        cfg_kwargs: dict = dict(
            response_modalities=["AUDIO"],
            # enable_affective_dialog removido: eliminado de la API gemini-3.8-live (sep 2026)
            # → su presencia causaba error 1007 INVALID_ARGUMENT en cada conexión.
            # Se solicita también al arrancar sin handle; de otro modo el
            # servidor no emitirá los tokens necesarios para reanudar.
            session_resumption=types.SessionResumptionConfig(handle=self._session_handle),
            output_audio_transcription=types.AudioTranscriptionConfig(),
            input_audio_transcription=types.AudioTranscriptionConfig(),
            system_instruction="\n".join(parts),
            tools=[{"function_declarations": _live_tools}],
            realtime_input_config=types.RealtimeInputConfig(
                automatic_activity_detection=types.AutomaticActivityDetection(
                    disabled=False,
                    # The Realtek array on this machine has a low capture level.
                    # High sensitivity plus a moderate tail prevents short pauses
                    # from being mistaken for the end of the user's sentence,
                    # while still answering promptly.
                    start_of_speech_sensitivity=types.StartSensitivity.START_SENSITIVITY_HIGH,
                    end_of_speech_sensitivity=types.EndSensitivity.END_SENSITIVITY_HIGH,
                    prefix_padding_ms=200,
                    silence_duration_ms=_voice_silence_ms,
                )
            ),
        )
        if _speech_cfg:
            cfg_kwargs["speech_config"] = _speech_cfg
        try:
            cfg_kwargs["context_window_compression"] = types.ContextWindowCompressionConfig(
                trigger_tokens=24000,
                sliding_window=types.SlidingWindow(target_tokens=12000),
            )
        except Exception:
            pass


        # gemini-4-live usa thinking_level; gemini-3.8/3.1 tienen latencia optimizada de serie.
        # Solo forzar thinking_budget=0 en modelos más viejos para reducir latencia.
        try:
            if "gemini-4" in self._live_model:
                cfg_kwargs["thinking_config"] = types.ThinkingConfig(
                    thinking_level=types.ThinkingLevel.MINIMAL
                )
            elif "gemini-3.8" not in self._live_model and "gemini-3.1" not in self._live_model:
                cfg_kwargs["thinking_config"] = types.ThinkingConfig(
                    thinking_budget=0
                )
        except Exception:
            pass


        return types.LiveConnectConfig(**cfg_kwargs)

    async def _safe_run_action(self, loop, action_fn, name, *args, **kwargs):
        """Ejecuta una herramienta de forma segura delegando en core.tool_dispatcher."""
        if callable(run_action_unchecked):
            return await run_action_unchecked(loop, action_fn, name, *args, **kwargs)
        if action_fn is None or not callable(action_fn):
            return f"La herramienta '{name}' no está disponible o no se encuentra instalada en este entorno."
        try:
            return await loop.run_in_executor(_TOOL_EXECUTOR, lambda: action_fn(*args, **kwargs))
        except Exception as e:
            return f"Error al ejecutar '{name}': {e}"

    async def _execute_tool(self, fc) -> types.FunctionResponse:

        name = fc.name
        if name == "register_face":
            return FunctionResponse(id=fc.id, name=name, response={"error": "El registro facial requiere nombre y consentimiento explícito en el flujo local de CYRA. No guardes fotos desde una decisión del modelo."})

        from core.vault_knowledge import protect_vault
        if protect_vault() and name in {"file_controller", "knowledge_base", "obsidian", "upload_pdf", "extract_pdf_text"}:
            return FunctionResponse(id=fc.id, name=name, response={"error": "La consulta de documentos del Vault se resuelve por la ruta local; no reintentes leerlos en la nube ni inventes su contenido."})
        args = dict(fc.args or {})
        # Correct the observed wrong read-only call using the actual voice/text
        # request, not a request invented by the model or recalled from history.
        from core.telegram_runtime import current_request as telegram_request
        _remote_request = telegram_request()
        engine = None if _remote_request is not None else getattr(self, "context_injection", None)
        _current_request = _remote_request if _remote_request is not None else (engine.get_last_user_question() if engine else "")
        if name == "file_controller":
            from core.response_grounding import route_indexed_tool
            args = route_indexed_tool(_current_request, args)

        # Use the actual current input, never model-supplied user_command, to
        # distinguish stopping/resuming speech from operating other apps.
        _speech_only = None if _remote_request is not None else self._voice_continuity().blocked_tool_result()
        if _speech_only is not None:
            self.ui.write_log(f"SYS: {name} omitida: petición de conversación hablada.")
            return FunctionResponse(id=fc.id, name=name, response=_speech_only)


        print(f"[CYRA] {name}  {args}")

        self.ui.set_state("THINKING")


        #  Control de acceso por plan

        # Bloquea la ejecución de herramientas que el plan del usuario no

        # incluye, sin importar si se piden por voz o por chat. Así, un usuario

        # Free no puede crear recordatorios, revisar GitHub, enviar correos, etc.

        try:

            from config.plans import tool_allowed, upgrade_message
            from config.license_manager import installed_plan
            _plan = installed_plan()
            if not tool_allowed(_plan, name):
                # Las herramientas de módulos (sistema modular) tienen su propio
                # gate por feature/plan; no pasan por TOOL_TO_FEATURE.
                _mod_allowed = None
                try:
                    from core.module_registry import is_module_tool_allowed
                    _mod_allowed = is_module_tool_allowed(_plan, name)
                except Exception:
                    _mod_allowed = None
                if _mod_allowed is True:
                    pass  # módulo habilitado para el plan: permitir
                else:
                    if _mod_allowed is False:
                        _message = f"La herramienta '{name}' pertenece a un módulo no habilitado en su plan actual."
                    else:
                        _message = upgrade_message(name)
                    self.ui.write_log(f"LICENCIA: {_message}")
                    return FunctionResponse(id=fc.id, name=name, response={"result": _message, "license_required": True})
        except Exception as _plan_e:

            # Un fallo del control de acceso nunca debe elevar permisos.

            _message = "No se pudo verificar el permiso de esta herramienta. La ejecucion fue bloqueada."
            print(f"[PLAN] Control de acceso bloqueado ({name}): {_plan_e}")
            self.ui.write_log(f"LICENCIA: {_message}")
            return FunctionResponse(id=fc.id, name=name, response={"result": _message, "permission_error": True})

        # Ventas / facturación ARCA retiradas temporalmente (reintegro en otra etapa).
        if name in _SALES_TOOLS and not _sales_module_enabled():
            _sales_msg = (
                "El módulo de Ventas y facturación ARCA está desactivado temporalmente. "
                "Lo reintegraremos en una próxima etapa."
            )
            self.ui.write_log(f"SYS: {_sales_msg}")
            return FunctionResponse(id=fc.id, name=name, response={"result": _sales_msg, "disabled": True})

        # Herramientas stub sin backend real: nunca reportar éxito simulado.
        from core.tool_dispatcher import STUB_TOOLS as _STUB_TOOLS, stub_tool_response as _stub_tool_response
        if name in _STUB_TOOLS:
            _stub_payload = _stub_tool_response(name)
            self.ui.write_log(f"SYS: {_stub_payload['result']}")
            return FunctionResponse(id=fc.id, name=name, response=_stub_payload)

        # Bloqueo de acciones autónomas no solicitadas.
        # self_edit, terminal_agent, morning_brief, sleep_mode y auto_programmer
        # solo deben ejecutarse si el usuario las pidió explícitamente en el mensaje.
        from core.tool_dispatcher import AUTO_CONFIRM_REQUIRED_TOOLS as _AUTO_CONFIRM_REQUIRED_TOOLS
        if name in _AUTO_CONFIRM_REQUIRED_TOOLS:
            _user_text = ""
            try:
                _last_user_msg = self.ui.chat_history[-1] if _remote_request is None and hasattr(self.ui, "chat_history") else None
                if isinstance(_last_user_msg, dict):
                    _user_text = str(_last_user_msg.get("text", "") or _last_user_msg.get("message", "") or "")
            except Exception:
                _user_text = ""
            if _remote_request is not None:_user_text = _remote_request
            _name_in_text = name.replace("_", " ") in _user_text.lower()
            _alias_in_text = any(alias in _user_text.lower() for alias in [
                "auto programa", "auto_programmer", "automejora", "edita tu código",
                "edita el código", "modifica el código", "programa automáticamente",
            ])
            if not _name_in_text and not _alias_in_text:
                _block_msg = (
                    f"'{name}' solo se ejecuta con una orden explícita del usuario. "
                    f"No se ejecutará de forma autónoma."
                )
                print(f"[CYRA] Acción autónoma bloqueada: {name}")
                self.ui.write_log(f"SYS: {_block_msg}")
                return FunctionResponse(id=fc.id, name=name, response={"result": _block_msg, "auto_blocked": True})

        if name == "shutdown_CYRA":

            _cmd = str(args.get("user_command", "")).lower().strip()

            _explicit_keywords = (

                "apagar", "apagate", "apágate", "apaga", "cerrar", "cierra",

                "salir", "terminar", "shutdown", "exit", "quit", "close"

            )

            if _cmd and not any(kw in _cmd for kw in _explicit_keywords):

                print(f"[CYRA] ⚠️ Rechazado shutdown_CYRA espurio con comando '{_cmd}'")

                return FunctionResponse(

                    id=fc.id, name=name,

                    response={"result": "No se apagó CYRA porque no se detectó una orden explícita de apagado o cierre."}

                )

            self.ui.write_log(f"SYS: Apagando CYRA por orden del usuario: '{_cmd}'...")
            try:
                from core.logger import log_shutdown
                log_shutdown(f"Orden de usuario recibida en shutdown_CYRA: '{_cmd}'")
            except Exception:
                pass

            # Must quit from Qt main thread  signals are thread-safe

            self.ui._win._shutdown_sig.emit()

            return FunctionResponse(

                id=fc.id, name=name,

                response={"result": "Apagando CYRA. ¡Hasta luego, señor!"}

            )


        if name == "save_memory":

            category = args.get("category", "notes")

            key      = args.get("key", "")

            value    = args.get("value", "")

            if key and value:

                update_memory({category: {key: {"value": value}}})

                print(f"[Memory] [Memory] save_memory: {category}/{key} = {value}")

            if not self.ui.muted:

                self.ui.set_state("LISTENING")

            return FunctionResponse(

                id=fc.id, name=name,

                response={"result": "Memory saved."}

            )


        loop   = asyncio.get_event_loop()

        result = "Done."


        try:

            if name == "get_current_time":

                from datetime import datetime as _dt

                _now = _dt.now().astimezone()

                _time_24 = _now.strftime("%H:%M:%S")

                _time_12 = _now.strftime("%I:%M:%S %p").lstrip("0")

                _date_str = _now.strftime("%A, %d de %B de %Y")

                _tz = str(_now.tzinfo)

                result = f"Hora actual: {_time_12} ({_time_24}). Fecha: {_date_str}. Zona horaria: {_tz}."


            elif name == "switch_skill":

                from core.skills_manager import set_active_skill

                skill_target = args.get("skill", "general")

                result = set_active_skill(skill_target)


            elif name == "noticias":

                from actions.noticias import obtener_briefing, obtener_noticias
                cc = str(args.get("country_code", "US")).strip()
                cat = str(args.get("category", "personalizado")).strip()
                lim = int(args.get("limit", 10))
                if cat == "personalizado":
                    items = obtener_briefing(cc, cat, lim).get("news", [])
                else:
                    items = obtener_noticias(cc, cat, lim)
                if not items:

                    result = f"No se encontraron noticias recientes para {cc}."

                else:

                    lines = [f"Noticias recientes ({cc} - {cat}):"]

                    for idx, n in enumerate(items[:10], 1):

                        reason = f" Relevancia: {n.get('reason')}." if n.get("reason") else ""
                        lines.append(f"{idx}. {n.get('title')} ({n.get('source')}).{reason}")
                    result = "\n".join(lines)


            elif name == "open_app":

                r = await self._safe_run_action(loop, open_app, name, parameters=args, response=None, player=self.ui)

                result = r or f"Opened {args.get('app_name')}."


            elif name == "app_control":

                if app_control is None:

                    result = "El módulo de control de aplicaciones no está disponible."

                else:

                    _hint_hwnd = self._last_user_hwnd

                    r = await loop.run_in_executor(_TOOL_EXECUTOR, lambda: app_control(parameters=args, response=None, player=self.ui, hint_hwnd=_hint_hwnd))

                    result = r or "Done."


            elif name == "sleep_mode":
                if not getattr(self, "vosk_recognizer", None):
                    self.is_sleeping = False
                    self.ui.set_state("LISTENING")
                    result = (
                        "No se activó la suspensión porque el detector local "
                        "de la palabra de despertar no está disponible."
                    )
                    self.ui.write_log(
                        "SYS: Suspensión rechazada: no hay detector local de despertar."
                    )
                else:
                    self.is_sleeping = True
                    self.ui.write_log("SYS: Entrando en suspensión local.")
                    self.ui.set_state("MUTED")
                    result = "Entrando en suspensión absoluta. Cortando transmisión a la nube hasta escuchar 'CYRA'."


            elif name == "weather_report":

                r = await self._safe_run_action(loop, weather_action, name, parameters=args, player=self.ui)

                result = r or "Weather delivered."






            elif name == "reminder":

                r = await self._safe_run_action(loop, reminder, name, parameters=args, response=None, player=self.ui)

                result = r or "Reminder set."


            elif name == "youtube_video":
                r = await self._safe_run_action(loop, youtube_video, name, parameters=args, response=None, player=self.ui)
                result = r or "Done."

            elif name == "media_center_control":
                action = str(args.get("action") or "open").lower()
                if action == "list":
                    from actions.media_center import list_sources
                    library = await loop.run_in_executor(_TOOL_EXECUTOR, list_sources)
                    names = [item.get("name", "") for item in library.get("sources", [])]
                    result = "Fuentes disponibles: " + (", ".join(names) if names else "todavía no hay fuentes guardadas.")
                else:
                    source_id = str(args.get("source_id") or "")
                    source_name = str(args.get("source_name") or "").strip().casefold()
                    if not source_id and source_name:
                        from actions.media_center import list_sources
                        library = await loop.run_in_executor(_TOOL_EXECUTOR, list_sources)
                        match = next((item for item in library.get("sources", []) if source_name in str(item.get("name", "")).casefold()), None)
                        source_id = str((match or {}).get("id") or "")
                    payload = json.dumps({"action": action, "sourceId": source_id}, ensure_ascii=False)
                    self.ui._eval_js(f"window.cyraMediaControl && window.cyraMediaControl({payload});")
                    labels = {"open": "abierto", "minimize": "minimizado", "restore": "restaurado", "maximize": "maximizado", "pause": "pausado", "resume": "reanudado", "close": "cerrado"}
                    result = f"Centro multimedia {labels.get(action, 'actualizado')}."



            elif name == "computer_settings":

                action = str(args.get("action", "")).strip().lower()

                # Gemini commonly emits explicit relative action names even
                # when the tool schema describes the generic ``volume`` action.
                # Normalize them before dispatch so a valid voice command does
                # not return an unsupported-action error to the Live session.
                _volume_aliases = {
                    "volume_up": "up",
                    "volume_down": "down",
                    "increase_volume": "up",
                    "decrease_volume": "down",
                    "subir_volumen": "up",
                    "bajar_volumen": "down",
                }
                if action in _volume_aliases:
                    args = dict(args)
                    args["action"] = "volume"
                    args["value"] = _volume_aliases[action]
                    action = "volume"

                if action == "volume":

                    val = args.get("value", "")

                    try:

                        import pyautogui

                        # Si es un número absoluto (ej: '50')

                        if str(val).isdigit():

                            target = int(val)

                            try:

                                from ctypes import cast, POINTER

                                from comtypes import CoInitialize, CoUninitialize

                                from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume

                                CoInitialize()

                                devices = AudioUtilities.GetSpeakers()

                                interface = devices.Activate(IAudioEndpointVolume._iid_, 1, None)

                                volume_ctrl = cast(interface, POINTER(IAudioEndpointVolume))

                                # Rango 0.0 a 1.0

                                scalar_vol = max(0.0, min(1.0, target / 100.0))

                                volume_ctrl.SetMasterVolumeLevelScalar(scalar_vol, None)

                                CoUninitialize()

                                result = f"Volumen ajustado al {target}%."

                            except Exception as e:

                                result = f"Error ajustando volumen absoluto: {e}"

                        else:

                            # Comando relativo: up, down, mute

                            if "up" in val.lower() or "subir" in val.lower():

                                await loop.run_in_executor(_TOOL_EXECUTOR, lambda: pyautogui.press("volumeup", presses=5))

                                result = "Volumen subido."

                            elif "down" in val.lower() or "bajar" in val.lower():

                                await loop.run_in_executor(_TOOL_EXECUTOR, lambda: pyautogui.press("volumedown", presses=5))

                                result = "Volumen bajado."

                            elif "mute" in val.lower() or "silenciar" in val.lower():

                                await loop.run_in_executor(_TOOL_EXECUTOR, lambda: pyautogui.press("volumemute"))

                                result = "Volumen silenciado."

                            else:

                                result = f"Acción de volumen no reconocida: {val}"

                    except Exception as ve:

                        result = f"Error en control de volumen: {ve}"

                else:

                    if action in ["window_minimize", "minimize"]:

                        try:

                            import ctypes, time, pyautogui

                            user32 = ctypes.windll.user32

                            hwnd = self._last_user_hwnd

                            print(f"[CYRA] minimize: hwnd={hwnd}, valid={bool(hwnd and user32.IsWindow(hwnd))}")

                            if hwnd and user32.IsWindow(hwnd):

                                # Direct SW_MINIMIZE — no focus change needed

                                user32.ShowWindow(hwnd, 6)  # SW_MINIMIZE

                            else:

                                # Fallback: Win+Down on whatever is focused

                                await loop.run_in_executor(_TOOL_EXECUTOR, lambda: pyautogui.hotkey('win', 'down'))

                            result = "Ventana minimizada."

                        except Exception as e:

                            result = f"Error al minimizar: {e}"


                    elif action in ["window_maximize", "maximize"]:

                        try:

                            import ctypes, time, pyautogui

                            user32 = ctypes.windll.user32

                            hwnd = self._last_user_hwnd

                            print(f"[CYRA] maximize: hwnd={hwnd}, valid={bool(hwnd and user32.IsWindow(hwnd))}")

                            if hwnd and user32.IsWindow(hwnd):

                                if user32.IsIconic(hwnd):

                                    user32.ShowWindow(hwnd, 9)   # SW_RESTORE first

                                    await asyncio.sleep(0.05)

                                user32.ShowWindow(hwnd, 3)       # SW_MAXIMIZE

                            else:

                                await loop.run_in_executor(_TOOL_EXECUTOR, lambda: pyautogui.hotkey('win', 'up'))

                            result = "Ventana maximizada."

                        except Exception as e:

                            result = f"Error al maximizar: {e}"


                    elif action in ["restore"]:

                        try:

                            import ctypes, time

                            user32 = ctypes.windll.user32

                            hwnd = self._last_user_hwnd

                            if hwnd and user32.IsWindow(hwnd):

                                user32.ShowWindow(hwnd, 9)  # SW_RESTORE

                            else:

                                import pyautogui

                                await loop.run_in_executor(_TOOL_EXECUTOR, lambda: pyautogui.hotkey('win', 'up'))

                            result = "Ventana restaurada."

                        except Exception as e:

                            result = f"Error al restaurar: {e}"


                    else:

                        r = await loop.run_in_executor(_TOOL_EXECUTOR, lambda: computer_settings(parameters=args, response=None, player=self.ui))

                        result = r or "Listo."


            elif name == "desktop_control":

                r = await self._safe_run_action(loop, desktop_control, name, parameters=args, player=self.ui)

                result = r or "Done."


            elif name == "code_helper":

                r = await self._safe_run_action(loop, code_helper, name, parameters=args, player=self.ui, speak=self.speak)

                result = r or "Done."

                # Archivo guardado: mostrar tarjeta con botón "Abrir carpeta" (sin código)

                if r and r.startswith("__FILE_SAVED__"):

                    parts = r.split("|")

                    full_path = parts[1] if len(parts) > 1 else ""

                    fname = parts[2] if len(parts) > 2 else "archivo"

                    flang = parts[3] if len(parts) > 3 else ""

                    self.ui.add_file_card(full_path, fname, flang)

                    nice = f"Archivo '{fname}' guardado en la carpeta de descargas."

                    if not self._active_conv_id:

                        conv = create_conversation(mode="chat")

                        self._active_conv_id = conv["id"]

                    add_message(self._active_conv_id, "assistant", f"[ARCHIVO] {nice}\n{full_path}")

                    result = nice  # lo que CYRA confirma por voz

                # Solo mostrar código (action=show): inyectar al chat con resaltado

                elif r and "```" in r:

                    self.ui.add_chat_message(r, "asistente")

                    if not self._active_conv_id:

                        conv = create_conversation(mode="chat")

                        self._active_conv_id = conv["id"]

                    add_message(self._active_conv_id, "assistant", r)


            elif name == "dev_agent":

                r = await self._safe_run_action(loop, dev_agent, name, parameters=args, player=self.ui, speak=self.speak)

                result = r or "Done."


            elif name == "agent_task":

                from agent.task_queue import get_queue, TaskPriority

                priority_map = {"low": TaskPriority.LOW, "normal": TaskPriority.NORMAL, "high": TaskPriority.HIGH}

                priority = priority_map.get(args.get("priority", "normal").lower(), TaskPriority.NORMAL)

                task_id  = get_queue().submit(goal=args.get("goal", ""), priority=priority, speak=self.speak)

                result   = f"Tarea registrada en la cola persistente (ID: {task_id})."




            elif name == "computer_control":

                r = await self._safe_run_action(loop, computer_control, name, parameters=args, player=self.ui)

                result = r or "Done."


            elif name == "game_updater":

                r = await self._safe_run_action(loop, game_updater, name, parameters=args, player=self.ui, speak=self.speak)

                result = r or "Done."





            elif name == "rgb_control":

                r = await self._safe_run_action(loop, rgb_control, name, parameters=args, player=self.ui)

                result = r or "Done."


            elif name == "scheduler":

                r = await self._safe_run_action(loop, scheduler, name, parameters=args, player=self.ui, speak=self.speak)

                result = r or "Done."





            elif name == "consultar_tablon_preguntas":
                from actions.qa_board_tool import consultar_tablon_preguntas
                result = await loop.run_in_executor(_TOOL_EXECUTOR, lambda: consultar_tablon_preguntas(args, player=self.ui))

            elif name == "rules_engine":

                r = await self._safe_run_action(loop, rules_engine, name, parameters=args, player=self.ui)

                result = r or "Done."


            elif name == "user_profile":

                r = await self._safe_run_action(loop, user_profile, name, parameters=args, player=self.ui)

                result = r or "Done."


            elif name == "goals":

                r = await self._safe_run_action(loop, goals, name, parameters=args, player=self.ui)

                result = r or "Done."


            elif name == "tareas":

                if tareas is None:

                    result = "El módulo de tareas no está disponible, señor."

                else:

                    r = await loop.run_in_executor(_TOOL_EXECUTOR, lambda: tareas(parameters=args, player=self.ui))

                    result = r or "Done."

                    # Refrescar la lista en la interfaz si está abierta

                    try:

                        self.ui._eval_js("if (window.recargarTareas) window.recargarTareas();")

                    except Exception:

                        pass


            elif name == "recordatorios":

                if recordatorios is None:

                    result = "El módulo de recordatorios no está disponible, señor."

                else:

                    r = await loop.run_in_executor(_TOOL_EXECUTOR, lambda: recordatorios(parameters=args, player=self.ui))

                    result = r or "Done."

                    # Refrescar la lista en la interfaz si está abierta

                    try:

                        self.ui._eval_js("if (window.recargarRecordatorios) window.recargarRecordatorios();")

                    except Exception:

                        pass



            elif name == "codebase":

                r = await self._safe_run_action(loop, codebase, name, parameters=args, player=self.ui)

                result = r or "Done."



            elif name == "whatsapp":

                if whatsapp:

                    self.ui.write_log("💬 [WhatsApp] Procesando acción con prioridad de audio/voz...")

                    _args = dict(args)

                    r = await loop.run_in_executor(

                        _AUDIO_PRIORITY_EXECUTOR,

                        lambda: whatsapp(parameters=_args, player=self.ui)

                    )

                    result = r or "Acción de WhatsApp completada."

                else:

                    result = "Módulo whatsapp no encontrado."


            elif name == "whatsapp_send_audio":

                if whatsapp_send_audio:

                    self.ui.write_log("🎙️ [WhatsApp Audio] Generando y enviando audio con voz Kore...")

                    _args = dict(args)

                    r = await loop.run_in_executor(

                        _AUDIO_PRIORITY_EXECUTOR,

                        lambda: whatsapp_send_audio(parameters=_args, player=self.ui)

                    )

                    result = r or "Envío de audio de WhatsApp completado."

                elif whatsapp:

                    self.ui.write_log("🎙️ [WhatsApp Audio] Generando y enviando audio con voz Kore...")

                    _args = dict(args)

                    _args["action"] = "send_audio"

                    r = await loop.run_in_executor(

                        _AUDIO_PRIORITY_EXECUTOR,

                        lambda: whatsapp(parameters=_args, player=self.ui)

                    )

                    result = r or "Envío de audio de WhatsApp completado."

                else:

                    result = "Módulo whatsapp_send_audio no encontrado."


            elif name == "create_instagram_campaign":
                # Compatibilidad con conversaciones antiguas: dirigir la herramienta
                # simulada al agente oficial de Instagram (import perezoso).
                from actions.social_media import social_media as _social_media
                _social_args = dict(args)
                _social_args.update({"platform": "instagram", "action": "campaign"})
                r = await loop.run_in_executor(_TOOL_EXECUTOR, lambda: _social_media(parameters=_social_args, player=self.ui))
                result = r or "Done."

            elif name == "company_agents":
                r = await self._safe_run_action(loop, company_agents, name, parameters=args, player=self.ui)
                result = r or "Done."


            elif name == "windows_settings":

                r = await self._safe_run_action(loop, windows_settings, name, parameters=args, player=self.ui)

                result = r or "Done."




            elif name == "smart_home":

                r = await self._safe_run_action(loop, smart_home, name, parameters=args, player=self.ui)

                result = r or "Done."


            elif name == "system_monitor":

                r = await self._safe_run_action(loop, system_monitor, name, parameters=args, player=self.ui)

                result = r or "Done."



            elif name == "arca_invoice":

                r = await self._safe_run_action(loop, arca_invoice, name, parameters=args, player=self.ui)

                result = r or "Done."


            elif name == "sales_manager":

                def _run_sales_manager():

                    try:

                        from sales_agent.sales_orchestrator import process_sales_message

                        client_id = args.get("client_id", "CYRA_console")

                        message   = args.get("message", "")

                        client_name = args.get("client_name", "Cliente")

                        return process_sales_message(client_id, message, client_name)

                    except Exception as e:

                        return f"Error en Sales Manager: {e}"

                r = await loop.run_in_executor(_TOOL_EXECUTOR, _run_sales_manager)

                result = r or "Acción de ventas completada."


            elif name == "stock_control":

                def _run_stock_control():

                    try:

                        from sales_agent.stock_agent import (

                            get_all_products, find_product_by_name_or_id,

                            update_product_stock, check_stock_availability

                        )

                        action = args.get("action", "list").lower()

                        if action == "list":

                            products = get_all_products()

                            if not products:

                                return "No hay productos en el catálogo."

                            res = "📦 Inventario actual:\n"

                            for p in products:

                                st = p.get("stock", 0)

                                alert = " ⚠️ Stock Crítico" if st <= p.get("min_stock_alert", 5) else ""

                                res += f"• [{p['id']}] {p['name']} — ${p['price']:,.2f} — Stock: {st} un.{alert}\n"

                            return res

                        elif action == "search":

                            q = args.get("product_query", "")

                            prod = find_product_by_name_or_id(q)

                            if prod:

                                return f"Producto encontrado: {prod['name']} — Precio: ${prod['price']:,.2f} — Stock: {prod['stock']} un."

                            return f"No se encontró el producto '{q}'."

                        elif action == "update":

                            q = args.get("product_query", "")

                            delta = args.get("delta_quantity", 0)

                            prod = find_product_by_name_or_id(q)

                            if prod:

                                ok, msg = update_product_stock(prod["id"], delta)

                                return msg

                            return f"No se encontró el producto '{q}' para actualizar."

                        return "Acción de stock no reconocida."

                    except Exception as e:

                        return f"Error en Stock Control: {e}"

                r = await loop.run_in_executor(_TOOL_EXECUTOR, _run_stock_control)

                result = r or "Operación de stock completada."


            elif name == "accessibility":

                r = await self._safe_run_action(loop, accessibility, name, parameters=args, player=self.ui)

                result = r or "Done."


            elif name == "morning_brief":

                r = await self._safe_run_action(loop, morning_brief, name, parameters=args, player=self.ui)

                result = r or "Aquí está tu informe del día."


            elif name == "billingpro":

                r = await self._safe_run_action(loop, billingpro, name, parameters=args, player=self.ui)

                result = r or "No se pudo consultar BillingPro."




            elif name == "hermes3d_map":

                if not _hermes3d_map_enabled():

                    self.ui.write_log("SYS: El mapa 3D de agentes está desactivado temporalmente.")

                    result = (
                        "El mapa 3D de agentes está desactivado temporalmente mientras lo mejoramos. "
                        "Puedo mostrarte los agentes y su estado en texto: pedime «mostrame los agentes»."
                    )

                else:

                    self.ui.write_log("🏢 Abriendo oficina y mapa 3D de agentes (Hermes3D)...")

                    try:

                        from actions.hermes3d_service import open_hermes3d_in_browser, start_hermes3d_server, is_hermes3d_running

                        _h_act = str(args.get("action") or "open").lower()

                        _h_path = str(args.get("path") or "/office")

                        if _h_act == "status":

                            _running = is_hermes3d_running()

                            result = f"Hermes3D está {'en línea' if _running else 'detenido'}."

                        else:

                            start_hermes3d_server()

                            open_hermes3d_in_browser(path=_h_path)

                            try:

                                if hasattr(self.ui, "evaluate_js"):

                                    self.ui.evaluate_js("document.getElementById('btnHermes3DSidebar')?.click()")

                            except Exception:

                                pass

                            result = "Mapa y oficina 3D de agentes abierta con éxito."

                    except Exception as e:

                        result = f"Error al abrir mapa 3D: {e}"



            elif name == "screen_reader":

                r = await self._safe_run_action(loop, screen_reader, name, parameters=args, player=self.ui)

                result = r or "Done."


            elif name == "accessibility_overlay":

                r = await self._safe_run_action(loop, accessibility_overlay, name, parameters=args, player=self.ui)

                result = r or "Done."


            elif name == "openrouter_agent":

                if openrouter_agent:

                    # Se delega la tarea a OpenRouter

                    self.ui.write_log(" Delegando tarea a OpenRouter...")

                    r = await loop.run_in_executor(

                        _TOOL_EXECUTOR,

                        lambda: openrouter_agent(

                            query=args.get("query", ""),

                            model=args.get("model", "google/gemini-3.8-flash")

                        )

                    )

                    result = r or "Error al procesar con OpenRouter."

                else:

                    result = "Módulo openrouter_agent no encontrado."


            elif name == "ollama_cognitive":

                if ollama_cognitive_agent:

                    self.ui.write_log("[Ollama] Agente Cognitivo (local) procesando...")

                    _args = dict(args)

                    r = await loop.run_in_executor(

                        _TOOL_EXECUTOR,

                        lambda: ollama_cognitive_agent(parameters=_args, player=self.ui)

                    )

                    result = r or "Error al procesar con Ollama Cognitivo."

                else:

                    result = "Modulo ollama_cognitive_agent no encontrado."


            elif name == "ollama_coder":

                if ollama_coder_agent:

                    self.ui.write_log("[Ollama] Agente Coder (local) procesando...")

                    _args = dict(args)

                    r = await loop.run_in_executor(

                        _TOOL_EXECUTOR,

                        lambda: ollama_coder_agent(parameters=_args, player=self.ui)

                    )

                    result = r or "Error al procesar con Ollama Coder."

                else:

                    result = "Modulo ollama_coder_agent no encontrado."


            elif name == "ollama_reasoner":

                if ollama_reasoner_agent:

                    self.ui.write_log("[Ollama] Agente Reasoner (local) razonando...")

                    _args = dict(args)

                    r = await loop.run_in_executor(

                        _TOOL_EXECUTOR,

                        lambda: ollama_reasoner_agent(parameters=_args, player=self.ui)

                    )

                    result = r or "Error al procesar con Ollama Reasoner."

                else:

                    result = "Modulo ollama_reasoner_agent no encontrado."


            elif name == "self_edit":

                if self_edit:

                    self.ui.write_log("[SelfEdit] Modificando código del sistema...")

                    _args = dict(args)

                    r = await loop.run_in_executor(

                        _TOOL_EXECUTOR,

                        lambda: self_edit(parameters=_args, player=self.ui)

                    )

                    result = r or "Auto-edición completada."

                else:

                    result = "Módulo self_edit no encontrado."


            elif name == "cyra_prompt_mode":

                def _run_prompt_mode():

                    try:

                        from core.obsidian_prompt_loader import set_prompt_mode, get_prompt_status

                        action = args.get("action", "status").lower()

                        if action == "set_mode":

                            new_mode = args.get("mode", "A").upper()

                            ok = set_prompt_mode(new_mode)

                            if ok:

                                labels = {"A": "Liviano (~4KB)", "B": "Medio con resúmenes (~8KB)", "C": "Completo (~16KB)"}

                                label = labels.get(new_mode, new_mode)

                                return (

                                    f"Modo de prompt cambiado a {new_mode} ({label}), señor. "

                                    f"Se aplicará al reconectar la sesión."

                                )

                            return f"Error: modo '{new_mode}' no válido. Opciones: A, B o C."

                        else:  # status

                            status = get_prompt_status()

                            mode = status.get("mode", "?")

                            vault_ok = status.get("vault_exists", False)

                            enabled = status.get("enabled", False)

                            secs = status.get("sections", [])

                            secs_ok = [s["id"] for s in secs if s.get("exists")]

                            secs_miss = [s["id"] for s in secs if not s.get("exists")]

                            lines = [

                                f"Estado del Prompt Loader:",

                                f"• Habilitado: {'Sí' if enabled else 'No'}",

                                f"• Vault disponible: {'Sí' if vault_ok else 'No'}",

                                f"• Modo actual: {mode} ({'Liviano' if mode=='A' else 'Medio' if mode=='B' else 'Completo'})",

                                f"• Secciones cargadas: {', '.join(secs_ok) or 'ninguna'}",

                            ]

                            if secs_miss:

                                lines.append(f"• Secciones faltantes: {', '.join(secs_miss)}")

                            return "\n".join(lines)

                    except Exception as e:

                        return f"Error en cyra_prompt_mode: {e}"

                r = await loop.run_in_executor(_TOOL_EXECUTOR, _run_prompt_mode)

                result = r or "Operación de prompt completada."


            elif name == "auto_programmer":

                if auto_programmer:

                    self.ui.write_log("[AutoProgrammer] Desarrollando herramienta autónoma...")

                    _args = dict(args)

                    r = await loop.run_in_executor(

                        _TOOL_EXECUTOR,

                        lambda: auto_programmer(parameters=_args, player=self.ui)

                    )

                    result = r or "Auto-programación completada."

                else:

                    result = "Módulo auto_programmer no encontrado."


            elif name == "tool_creator":

                if tool_creator:

                    self.ui.write_log("[ToolCreator] Creando nueva herramienta...")

                    _args = dict(args)

                    r = await loop.run_in_executor(

                        _TOOL_EXECUTOR,

                        lambda: tool_creator(parameters=_args, player=self.ui, speak=self.speak)

                    )

                    result = r or "Herramienta creada."

                else:

                    result = "Módulo tool_creator no encontrado."


            elif name == "terminal_agent":

                if terminal_agent:

                    self.ui.write_log(" Ejecutando en Terminal...")

                    r = await loop.run_in_executor(_TOOL_EXECUTOR, lambda: terminal_agent(parameters=args, player=self.ui))

                    result = r or "Comando ejecutado."

                else:

                    result = "Módulo terminal_agent no encontrado."


            elif name == "native_ui":

                if native_ui:

                    self.ui.write_log(" UI Nativa en acción...")

                    r = await loop.run_in_executor(_TOOL_EXECUTOR, lambda: native_ui(parameters=args, player=self.ui))

                    result = r or "Acción de UI completada."

                else:

                    result = "Módulo native_ui no encontrado."


            elif name == "CYRA_ui_control":

                action_ui = args.get("action", "").lower()

                widget_name = args.get("widget", "").lower()

                if action_ui == "minimize":

                    try:

                        self.ui.showMinimized()

                        result = "Interfaz de usuario minimizada."

                    except Exception as ui_e:

                        result = f"Error al minimizar: {ui_e}"

                elif action_ui == "restore":

                    try:

                        self.ui.showNormal()

                        result = "Interfaz de usuario restaurada."

                    except Exception as ui_e:

                        result = f"Error al restaurar: {ui_e}"

                elif action_ui == "hide_all":

                    self.ui.write_log("__hide__")

                    result = "Todos los widgets ocultados."

                elif action_ui in ("show", "hide", "toggle"):

                    if widget_name == "main_window" or not widget_name:

                        if action_ui == "show":

                            try:

                                self.ui.showNormal()

                                result = "Interfaz de usuario restaurada."

                            except Exception as ui_e:

                                result = f"Error al restaurar: {ui_e}"

                        else:

                            self.ui.write_log(f"__widget_close__:{widget_name}")

                            result = f"Widget '{widget_name}' ocultado."

                else:

                    result = f"Acción de UI desconocida: {action_ui}"




            elif name == "camera_vision":

                cam_action = str(args.get("action", "describe")).lower()

                if cam_action == "stream_start":

                    self._camera_streaming_enabled = False

                    result = "La cámara está configurada para comprobaciones breves y se apaga entre ellas. Puedo mirar una vez si me pedís describir el entorno."

                    self.ui.write_log("[CamaraVision] Se conserva el uso breve de cámara.")

                elif cam_action == "stream_stop":

                    self._camera_streaming_enabled = False

                    result = "Camara desactivada. Ya no estoy viendo a traves de la webcam."

                    self.ui.write_log("[CamaraVision] Streaming de camara DESACTIVADO.")

                else:

                    try:

                        # A requested description is a single observation, not continuous streaming.
                        self._camera_streaming_enabled = False

                        from actions.camera_vision import camera_vision as _camera_vision_fn

                        r = await loop.run_in_executor(

                            _TOOL_EXECUTOR,

                            lambda: _camera_vision_fn(parameters=args, player=self.ui)

                        )

                        result = r or "No pude analizar la imagen de la camara."
                        self.ui.write_log(f"[CamaraVision] Análisis visual: {str(result)[:120]}...")

                    except Exception as cam_err:

                        result = f"Error al acceder a la camara: {cam_err}"

                        self.ui.write_log(f"[CamaraVision] Error: {cam_err}")

            elif name == "register_face":

                person_name = str(args.get("name") or "").strip()

                if not person_name:

                    result = "Se requiere el nombre de la persona para registrarla en el sistema."

                else:

                    import uuid

                    uid = str(args.get("uid") or f"usr_{uuid.uuid4().hex[:12]}")

                    email = str(args.get("email") or "")

                    try:

                        from actions.face_identifier import register_face_direct

                        pending = getattr(self, "_pending_unregistered_speaker", None)

                        emb = pending.get("embedding") if pending else None

                        fb = pending.get("frame_bytes") if pending else None

                        reg_res = await loop.run_in_executor(

                            _TOOL_EXECUTOR,

                            lambda: register_face_direct(name=person_name, uid=uid, email=email, embedding=emb, frame_bytes=fb)

                        )

                        if reg_res.get("ok"):

                            result = f"Rostro registrado con éxito. {person_name} ahora es un usuario autorizado de CYRA."

                            self.ui.write_log(f"[Biometría] Persona registrada con éxito: {person_name} ({uid}).")

                            self._pending_unregistered_speaker = None

                            self._unregistered_speaker_notified = False

                            if self.interlocutor_tracker:

                                self.interlocutor_tracker._set_interlocutor({"id": uid, "name": person_name, "type": "face"})

                        else:

                            result = f"No se pudo registrar el rostro: {reg_res.get('error', 'Error en captura')}"

                            self.ui.write_log(f"[Biometría] Error al registrar {person_name}: {reg_res.get('error')}")

                    except Exception as reg_err:

                        result = f"Error al registrar rostro: {reg_err}"

                        self.ui.write_log(f"[Biometría] Excepción en register_face: {reg_err}")

            elif name == "identify_user":

                try:

                    from actions.face_identifier import verify_speaker_from_camera

                    id_res = await loop.run_in_executor(

                        _TOOL_EXECUTOR,

                        lambda: verify_speaker_from_camera()

                    )

                    status = id_res.get("status")

                    if status == "identified":

                        u_name = id_res.get("name", "Usuario")

                        conf = id_res.get("confidence", 0)

                        result = f"Persona identificada frente a la cámara: {u_name} ({conf}% de confianza)."

                        self.ui.write_log(f"[Biometría] Usuario identificado: {u_name} ({conf}%).")

                    elif status == "unregistered":

                        result = "Persona frente a la cámara no registrada en el sistema. Puedes autorizar su registro indicando su nombre."

                        self.ui.write_log("[Biometría] Persona no registrada frente a la cámara.")

                    else:

                        result = id_res.get("message", "No se detectó ningún rostro frente a la cámara.")

                except Exception as id_err:

                    result = f"Error al identificar usuario: {id_err}"

                    self.ui.write_log(f"[Biometría] Error en identify_user: {id_err}")

            elif name == "screensaver_guard":



                try:



                    from actions.screensaver_guard import screensaver_guard as _screensaver_guard



                    result = await loop.run_in_executor(



                        _TOOL_EXECUTOR,



                        lambda: _screensaver_guard(parameters=args, player=self.ui)



                    )



                    result = result or "Listo."



                    self.ui.write_log(f"[Protector] {result}")



                except Exception as _sse:



                    result = f"Error en el protector de pantalla: {_sse}"



                    self.ui.write_log(f"[Protector] Error: {_sse}")



            else:

                # 1) Módulos del sistema modular (carga perezosa).
                _module_handler = None
                try:
                    from core.module_registry import resolve_module_tool
                    _module_handler = resolve_module_tool(name)
                except Exception:
                    _module_handler = None

                if _module_handler is not None:

                    try:

                        self.ui.write_log(f"[Módulo] Ejecutando '{name}'...")

                        _args = dict(args)

                        # Camino 3 (Sprint 4): usar dispatch_module_tool cuando
                        # esté disponible. Aporta: auditoría centralizada en
                        # logs/audit.jsonl (tool_call + args_keys + duration_ms +
                        # ok/error), captura de excepciones → {ok:False, error},
                        # y medición de duración. Fallback al lambda original
                        # si el core no está disponible.
                        _use_dispatch = True
                        try:
                            from core.module_registry import dispatch_module_tool
                            _dispatch_fn = dispatch_module_tool
                            # Compat: dispatch_module_tool acepta player/speak
                            # solo via wrapper; verificar firma.
                            import inspect as _inspect
                            _sig = _inspect.signature(_dispatch_fn)
                            _accepts_player_speak = (
                                "player" in _sig.parameters
                                or any(
                                    p.kind == _inspect.Parameter.VAR_KEYWORD
                                    for p in _sig.parameters.values()
                                )
                            )
                        except Exception:
                            _use_dispatch = False
                            _dispatch_fn = None
                            _accepts_player_speak = True

                        if _use_dispatch:
                            try:
                                if _accepts_player_speak:
                                    result = await loop.run_in_executor(
                                        _TOOL_EXECUTOR,
                                        lambda: _dispatch_fn(name, _args,
                                                              player=self.ui,
                                                              speak=self.speak),
                                    )
                                else:
                                    result = await loop.run_in_executor(
                                        _TOOL_EXECUTOR,
                                        lambda: _dispatch_fn(name, _args),
                                    )
                            except Exception as _dispatch_e:
                                # Fallback al lambda original en caso de error
                                # inesperado en el dispatch.
                                _log.debug(
                                    "dispatch_module_tool falló (%s); usando llamada directa",
                                    _dispatch_e,
                                )
                                result = await loop.run_in_executor(
                                    _TOOL_EXECUTOR,
                                    lambda: _module_handler(
                                        parameters=_args,
                                        player=self.ui,
                                        speak=self.speak,
                                    ),
                                )
                        else:
                            result = await loop.run_in_executor(
                                _TOOL_EXECUTOR,
                                lambda: _module_handler(parameters=_args,
                                                        player=self.ui,
                                                        speak=self.speak),
                            )

                        # dispatch_module_tool devuelve dict; legacy devuelve str.
                        if isinstance(result, dict) and "data" in result \
                                and "ok" in result:
                            # Modo {ok, data, tool}: usar data como texto.
                            if result.get("ok"):
                                result = result.get("data") or f"Módulo '{name}' ejecutado."
                            else:
                                result = f"Error del módulo: {result.get('error', '?')}"
                        elif isinstance(result, dict) and "error" in result \
                                and not result.get("ok", True):
                            result = f"Error del módulo: {result.get('error', '?')}"
                        result = result or f"Módulo '{name}' ejecutado."

                    except Exception as _module_e:

                        result = f"Error al ejecutar el módulo '{name}': {_module_e}"

                else:

                    # 2) Ejecutar herramienta dinámica (creada por auto_programmer o tool_creator)

                    try:

                        from core.dynamic_tools_manager import execute_dynamic_tool

                        self.ui.write_log(f"[Herramienta Dinámica] Ejecutando '{name}'...")

                        _args = dict(args)

                        r = await loop.run_in_executor(

                            _TOOL_EXECUTOR,

                            lambda: execute_dynamic_tool(name, _args, player=self.ui)

                        )

                        result = r or f"Herramienta dinámica '{name}' ejecutada con éxito."

                    except Exception as dyn_e:

                        result = f"Error al ejecutar herramienta dinámica '{name}': {dyn_e}"


        except Exception as e:

            result = f"Tool '{name}' failed: {e}"

            traceback.print_exc()

            self.speak_error(name, e)


        # Preserve knowledge-bearing tool output for cold reconnects and
        # follow-ups such as "amplía esa noticia". The session handle keeps it
        # during normal rotation; disk is the recovery path if that handle is
        # lost or the model changes.
        if _remote_request is None and name in {"agent_reach", "noticias", "web_search", "knowledge_base", "query_document_pdf"}:
            try:
                _should_remember = not (
                    name == "agent_reach"
                    and str(args.get("operation") or "") == "status"
                )
                if _should_remember and result:
                    _serialized_result = (
                        json.dumps(result, ensure_ascii=False)
                        if isinstance(result, (dict, list))
                        else str(result)
                    )
                    if not self._active_conv_id:
                        conv = create_conversation(mode="chat")
                        self._active_conv_id = conv["id"]
                    add_message(
                        self._active_conv_id,
                        "tool",
                        f"[{name} {json.dumps(args, ensure_ascii=False)}]\n"
                        f"{_serialized_result[:16000]}",
                    )
            except Exception as _context_error:
                print(
                    f"[CYRA] No se pudo conservar el resultado de {name}: "
                    f"{_context_error}"
                )


        # Record action for habit learning (fire-and-forget, non-blocking)

        if _remote_request is None and record_action:

            threading.Thread(target=lambda: record_action(name, args), daemon=True).start()


        if self.ui.muted:

            self.ui.set_state("MUTED")

        else:

            self.ui.set_state("LISTENING")


        print(f"[CYRA] {name} -> {str(result)[:80]}")


        # Cuando TTS está OFF, mostrar el resultado completo del tool en el chat

        # (porque Gemini solo resumirá brevemente por audio/texto)

        if _remote_request is None and not self.ui.tts_enabled and result and len(str(result)) > 100:

            self.ui.add_chat_message(str(result), "asistente")


        from core.response_grounding import tool_response_payload
        _latest_request = engine.get_last_user_question() if engine else _current_request
        return FunctionResponse(
            id=fc.id, name=name,
            response=tool_response_payload(_current_request, result, _latest_request),
        )



    async def _send_realtime(self):

        while True:

            try:
                msg = await asyncio.wait_for(self.out_queue.get(), timeout=15.0)
            except asyncio.TimeoutError:
                from core.vault_knowledge import private_enabled
                if private_enabled():
                    from core.live_connection import send_idle_silence
                    await send_idle_silence(self.session)
                continue

            # Batch: drain any additional queued chunks to send together in a single payload
            batch = [msg]

            while not self.out_queue.empty() and len(batch) < 16:

                try:

                    batch.append(self.out_queue.get_nowait())

                except Exception:

                    break

            combined_audio = b"".join(m["data"] for m in batch if isinstance(m, dict) and "data" in m and m["data"])
            if combined_audio:
                await self.session.send_realtime_input(
                    audio=types.Blob(
                        data=combined_audio,
                        mime_type="audio/pcm;rate=16000",
                    )
                )


    async def _track_user_window(self):

        """Continuously track the foreground window.

        Always stores the last non-CYRA window for minimize/maximize/switch."""

        import ctypes as _ct

        _SKIP_TITLES = {

            "program manager", "windows input experience", "msctfime ui",

            "default ime", "windows shell experience host",

            "microsoft text input application", "start", "search", ""

        }

        user32 = _ct.windll.user32

        while True:

            try:

                hw = user32.GetForegroundWindow()

                if hw:

                    _len = user32.GetWindowTextLengthW(hw)

                    if _len > 0:

                        buf = _ct.create_unicode_buffer(_len + 1)

                        user32.GetWindowTextW(hw, buf, _len + 1)

                        title = buf.value

                        tl = title.lower()

                        # Only update if it's a real user window (not CYRA, not system noise)

                        if tl not in _SKIP_TITLES and "CYRA" not in tl:

                            self._last_user_hwnd = hw

            except Exception:

                pass

            await asyncio.sleep(0.3)


    async def _listen_audio(self):

        print("[CYRA] Mic iniciado")

        loop = asyncio.get_event_loop()

        # Barge-in (interrupción por voz): enviar el mic al modelo mientras CYRA
        # habla. EN DESHABILITADO POR DEFECTO porque en equipos con altavoces (sin
        # cancelación de eco) el modelo escucha su propio eco y se auto-interrumpe.
        # Activalo con "voice_barge_in": true SOLO si usás auriculares o buena AEC.
        _barge_in = False
        try:
            _barge_cfg = json.loads(API_CONFIG_PATH.read_text(encoding="utf-8"))
            _barge_in = bool(_barge_cfg.get("voice_barge_in", False))
        except Exception:
            _barge_in = False


        def callback(indata, frames, time_info, status):

            if getattr(self, "is_sleeping", False):

                if getattr(self, "vosk_recognizer", None):

                    audio_data = indata.tobytes()

                    if self.vosk_recognizer.AcceptWaveform(audio_data):

                        res = json.loads(self.vosk_recognizer.Result())

                        text = res.get("text", "")

                        from core.wake_word import is_cyra_wake_phrase

                        if is_cyra_wake_phrase(text):

                            self.is_sleeping = False

                            self.ui.set_state("LISTENING")

                            self.ui.write_log("SYS: Despierto!")

                            try:

                                import winsound

                                winsound.PlaySound("SystemAsterisk", winsound.SND_ALIAS | winsound.SND_ASYNC)

                            except: pass

                return


            with self._speaking_lock:

                CYRA_speaking = self._is_speaking or self._text_turn_pending

            # El reproductor consume la señal de corte después de descartar
            # también el PCM local. El micrófono no debe borrarla antes.

            if not CYRA_speaking and not self.ui.muted:

                # A stream can open successfully even when Windows has muted the
                # capture endpoint. Detect sustained digital silence so CYRA does
                # not appear to be listening while transmitting only zeroes.
                _mic_health = None
                try:
                    _monitor = getattr(self, "_mic_signal_monitor", None)
                    if _monitor:
                        _mic_health = _monitor.observe(indata)
                except Exception:
                    _mic_health = None

                if _mic_health:
                    # FIX-6: Suprimir el monitor durante los primeros 8s post-
                    # conexion mientras el stream de sounddevice se estabiliza.
                    import time as _th
                    _stream_age = _th.monotonic() - getattr(self, "_stream_start_ts", 0.0)
                    if _stream_age >= 8.0:
                        def _report_mic_health(state=_mic_health):
                            if state == "silent":
                                message = (
                                    "El micrófono está abierto, pero Windows no entrega señal. "
                                    "Intentando recuperar el endpoint de entrada."
                                )
                                self.ui.write_log(f"SYS: ⚠ {message}")
                                self.ui.add_chat_message(message, "sistema")

                                async def _recover_silent_microphone():
                                    try:
                                        from core.microphone_recovery import (
                                            recover_default_microphone,
                                        )

                                        result = await asyncio.to_thread(
                                            recover_default_microphone
                                        )
                                        if result.get("ok"):
                                            self.ui.write_log(
                                                "SYS: Endpoint de micrófono reiniciado "
                                                f"({result.get('volume', '?')}%)."
                                            )
                                        elif result.get("safe_fallback"):
                                            # FIX-4: En modo frozen la recuperación COM está
                                            # desactivada por diseño. No spamear el log;
                                            # el monitor de señal seguirá vigilando el stream.
                                            pass
                                        else:
                                            self.ui.write_log(
                                                "SYS: No se pudo reactivar el endpoint "
                                                "de micrófono automáticamente."
                                            )
                                    except Exception as recovery_error:
                                        self.ui.write_log(
                                            "SYS: Recuperación automática del micrófono "
                                            f"falló: {recovery_error}"
                                        )

                                asyncio.create_task(_recover_silent_microphone())
                            else:
                                self.ui.write_log("SYS: Señal del micrófono restablecida.")
                        loop.call_soon_threadsafe(_report_mic_health)

                data = indata.tobytes()

                # ── Calcular nivel RMS para la visualización de la esfera ──────────
                try:
                    rms = float(np.sqrt(np.mean(indata.astype(np.float32) ** 2))) / 32768.0
                    self.ui.set_audio_level(min(1.0, rms * 18))
                except Exception:
                    pass

                # ── Encolar audio hacia Gemini Live ──────────────────────────────
                def _enqueue(d=data):
                    try:
                        self.out_queue.put_nowait({"data": d, "mime_type": "audio/pcm"})
                    except Exception:
                        pass

                guard = getattr(self, "speaker_guard", None)
                tracker = getattr(self, "interlocutor_tracker", None)
                if guard and guard.requires_gate():
                    def _authorized(utterance, identity):
                        if tracker is not None:
                            try:
                                tracker.note_voice_identity(identity)
                            except Exception:
                                pass
                        def _deliver():
                            try:
                                self.ui.add_chat_message(
                                    f"Voz reconocida: {identity.get('name', 'usuario')} "
                                    f"({identity.get('confidence', 0)}%).", "sistema"
                                )
                                self.out_queue.put_nowait({"data": utterance, "mime_type": "audio/pcm"})
                            except Exception:
                                pass
                        loop.call_soon_threadsafe(_deliver)

                    def _denied(result):
                        def _notify():
                            detail = result.get("error") or (
                                f"Coincidencia {result.get('confidence', 0)}%; se exige "
                                f"{result.get('threshold', 0)}%."
                            )
                            self.ui.add_chat_message(
                                "Voz no reconocida. No ejecutare esa orden. "
                                "La persona autorizada puede volver a hablar o ingresar la clave root. " + detail,
                                "sistema",
                            )
                            try:
                                self.ui._eval_js(
                                    "if(window.cyraRequestRootUnlock) window.cyraRequestRootUnlock();"
                                )
                            except Exception:
                                pass
                        loop.call_soon_threadsafe(_notify)

                    guard.feed_realtime_pcm(data, _authorized, _denied)
                else:
                    # Identificación pasiva del hablante (sin bloquear la orden).
                    if tracker is not None:
                        try:
                            tracker.feed_audio_pcm(data)
                        except Exception:
                            pass
                    if rms >= 0.025:
                        try:
                            self._trigger_visual_speaker_verification()
                        except Exception:
                            pass
                    loop.call_soon_threadsafe(_enqueue)

            elif CYRA_speaking:

                # When CYRA is speaking, also update level (from playback perspective)

                try:

                    rms = float(np.sqrt(np.mean(indata.astype(np.float32) ** 2))) / 32768.0
                    self.ui.set_audio_level(min(1.0, rms * 15))

                except Exception:

                    pass

                # Barge-in: seguir enviando el mic al modelo mientras CYRA habla
                # para que la voz del usuario pueda interrumpirla (diálogo fluido).
                if _barge_in and not self.ui.muted:
                    data = indata.tobytes()
                    def _enqueue_barge(d=data):
                        try:
                            self.out_queue.put_nowait({"data": d, "mime_type": "audio/pcm"})
                        except Exception:
                            pass
                    loop.call_soon_threadsafe(_enqueue_barge)

                    # Un pico de volumen no confirma habla: podía vaciar la
                    # respuesta cada 32 ms. Live confirma la interrupción con
                    # server_content.interrupted; allí se descarta el audio.


        try:
            if sd is None:
                print("[CYRA] sounddevice no disponible; se salta la inicialización del micrófono.")
                return
            _mic_device = None

            try:

                _cfg = json.loads(API_CONFIG_PATH.read_text(encoding="utf-8"))

                _mic_idx = _cfg.get("mic_device", None)

                if _mic_idx is not None and int(_mic_idx) >= 0:

                    _mic_device = int(_mic_idx)

            except Exception:

                pass


            # Consultar un dispositivo no garantiza que PortAudio pueda abrirlo
            # (es frecuente con endpoints Bluetooth/WDM-KS desconectados). Probar
            # la apertura real y continuar con el predeterminado u otro input.
            def _input_candidates(preferred):
                candidates = []

                def _add(device):
                    try:
                        device = int(device)
                    except (TypeError, ValueError):
                        return
                    if device >= 0 and device not in candidates:
                        candidates.append(device)

                _add(preferred)
                try:
                    _add(sd.default.device[0])
                except Exception:
                    pass
                try:
                    for idx, dev in enumerate(sd.query_devices()):
                        if int(dev.get("max_input_channels", 0)) > 0:
                            _add(idx)
                except Exception as exc:
                    print(f"[CYRA] No se pudieron enumerar micrófonos: {exc}")
                return candidates

            _stream = None
            _open_errors = []
            for _candidate in _input_candidates(_mic_device):
                try:
                    _info = sd.query_devices(_candidate)
                    _max_ch = int(_info.get("max_input_channels", 0))
                    if _max_ch < 1:
                        continue
                    _capture_rate = int(
                        _info.get("default_samplerate") or SEND_SAMPLE_RATE
                    )
                    _dev_channels = min(_max_ch, 2)

                    # Capturar a la tasa nativa: algunos Realtek entregan casi
                    # sólo ceros si el endpoint se abre directamente a 16 kHz.
                    from core.audio_health import normalize_capture_audio

                    def _actual_callback(
                        indata, frames, time_info, status,
                        capture_rate=_capture_rate,
                        _norm=normalize_capture_audio,
                    ):
                        mono = _norm(
                            indata, capture_rate, SEND_SAMPLE_RATE
                        )
                        callback(mono, len(mono), time_info, status)

                    _native_blocksize = max(
                        128,
                        int(round(CHUNK_SIZE * _capture_rate / SEND_SAMPLE_RATE)),
                    )
                    _stream = sd.InputStream(
                        samplerate=_capture_rate,
                        channels=_dev_channels,
                        dtype="int16",
                        blocksize=_native_blocksize,
                        device=_candidate,
                        callback=_actual_callback,
                    )
                    # start() fuerza la validación que query_devices() no hace.
                    _stream.start()
                    _mic_device = _candidate
                    print(
                        f"[CYRA] Usando mic device: {_mic_device} "
                        f"('{_info.get('name', '')}', channels: {_dev_channels}, "
                        f"captura: {_capture_rate} Hz -> Gemini: "
                        f"{SEND_SAMPLE_RATE} Hz)"
                    )
                    break
                except Exception as exc:
                    _open_errors.append(f"{_candidate}: {exc}")
                    print(
                        f"[CYRA] Mic device {_candidate} no se pudo abrir: "
                        f"{exc}; probando alternativa..."
                    )
                    if _stream is not None:
                        try:
                            _stream.close()
                        except Exception:
                            pass
                    _stream = None
            if _stream is None:
                raise RuntimeError(
                    "No se pudo abrir ningún micrófono ("
                    + "; ".join(_open_errors)
                    + ")"
                )

            try:
                print("[CYRA] Mic stream open")
                # FIX-6: Registrar timestamp de apertura para suprimir
                # falsas alarmas de silencio durante el warmup inicial.
                import time as _ts_mod
                self._stream_start_ts = _ts_mod.monotonic()

                while True:
                    await asyncio.sleep(0.01)  # 10ms  máxima responsividad del mic
            finally:
                try:
                    _stream.stop()
                finally:
                    _stream.close()

        except Exception as e:

            print(f"[CYRA] Mic: {e}")

            raise


    def _voice_continuity(self):
        if not hasattr(self, "_voice_continuity_state"):
            from core.voice_continuity import VoiceContinuity
            self._voice_continuity_state = VoiceContinuity()
        return self._voice_continuity_state

    async def _observe_human_live_response(self, server_content):
        """Only recognized human input enters P0; startup output never does."""
        if server_content is None:
            return True
        if getattr(server_content, "interrupted", False):
            self._voice_continuity().interrupt()
            self._human_attention.end_live("CANCELLED")
        transcription = getattr(server_content, "input_transcription", None)
        text = _clean_transcript(getattr(transcription, "text", "") or "")
        import time
        if text:
            # La voz reconocida tiene prioridad sobre el informe de inicio.
            self._user_interacted = True
            continuity = self._voice_continuity()
            if not continuity.input_open:
                self._grounding_retry_count = 0
            continuity.input(text)
            engine = getattr(self, "context_injection", None)
            if engine:
                engine.record_user_question(continuity.current_request)
            ticket = self._human_attention.voice_started()
            if not await self._human_attention.wait_ready(ticket):
                return False
        if (text or getattr(server_content, "model_turn", None)
                or getattr(server_content, "output_transcription", None)
                or getattr(server_content, "turn_complete", False)):
            self._human_attention.touch_live()
        return True

    async def _watch_human_attention(self):
        while True:
            await asyncio.sleep(1)
            try:
                from core.user_service import get_service
                _local=getattr(self,'_private_vault_session',None)
                if not (_local and _local.running.is_set()):get_service().tick(self)
            except Exception as exc:
                self.ui.write_log('SYS: Avisos al usuario pendientes: '+type(exc).__name__)
            if self._human_attention.expire_live():
                self._text_turn_pending = False
                raise TimeoutError("La atención humana no recibió actividad de Live durante 120 segundos.")

    async def _execute_human_tools(self, function_calls):
        self._human_attention.tools_started()
        try:
            results = await asyncio.gather(*(self._execute_tool(fc) for fc in function_calls), return_exceptions=True)
            for result in results:
                if isinstance(result, BaseException):
                    raise result
            return list(results)
        finally:
            self._human_attention.tools_finished()


    async def _stream_camera(self):
        """Streaming continuo de frames de webcam a la sesion Live de Gemini.
        Solo envía frames mientras self._camera_streaming_enabled sea True.
        Se auto-pausa cuando la sesión no está activa."""
        import asyncio
        _CAM_FPS = 1  # 1 frame por segundo es suficiente para contexto visual
        _CAM_INTERVAL = 1.0 / _CAM_FPS
        print("[CYRA] Camera stream task iniciado")
        try:
            while True:
                await asyncio.sleep(_CAM_INTERVAL)
                # Automatic recognition uses short local windows, never this continuous stream.
                if getattr(self, "_camera_duty_cycle", True):
                    continue
                if not self._camera_streaming_enabled:
                    continue
                if not self.session:
                    continue
                # No enviar frames durante el turno del modelo (CYRA habla)
                if self._live_turn_active:
                    continue
                try:
                    from actions.camera_vision import capture_camera_frame
                    from google.genai import types as _gtypes
                    loop = asyncio.get_event_loop()
                    _img_bytes, _mime = await loop.run_in_executor(
                        None,
                        lambda: capture_camera_frame(camera_index=0, max_width=640, quality=70)
                    )
                    # Identificación facial pasiva: saber quién está frente a CYRA
                    tracker = getattr(self, "interlocutor_tracker", None)
                    if tracker is not None:
                        try:
                            tracker.feed_camera_frame(_img_bytes)
                        except Exception:
                            pass
                    await self.session.send_realtime_input(
                        video=_gtypes.Blob(data=_img_bytes, mime_type=_mime)
                    )
                except Exception as _cam_err:
                    # Silencioso: errores de camara no deben romper el loop
                    pass
        except asyncio.CancelledError:
            print("[CYRA] Camera stream task detenido")
            try:
                from actions.camera_vision import release_camera
                release_camera()
            except Exception:
                pass
    async def _receive_audio(self):

        print("[CYRA] Recv iniciado")

        out_buf, in_buf = [], []

        _first_chunk   = True

        _last_tool     = None   # track which tool was executing when error hit
        # Algunos turnos de Gemini Live pueden traer transcripción pero ningún
        # bloque PCM. En ese caso usamos el TTS configurado al cerrar el turno.
        _turn_had_audio = False
        _turn_interrupted = False


        try:

            while True:

                _received_response = False
                async for response in self.session.receive():
                    _received_response = True

                    # Gemini entrega periódicamente un handle que permite
                    # continuar la misma conversación tras rotar el WebSocket.
                    _resume_update = getattr(response, "session_resumption_update", None)
                    if _resume_update:
                        _new_handle = getattr(_resume_update, "new_handle", None)
                        _resumable = getattr(_resume_update, "resumable", None)
                        if _resumable is False:
                            # Un token anterior puede repetir herramientas o
                            # perder el turno actual: no restaurar ese estado.
                            self._session_handle = None
                        elif _new_handle and _resumable is True:
                            self._session_handle = str(_new_handle)
                            self._session_handle_turn_marker = self._completed_turns + int(
                                bool(getattr(getattr(response, "server_content", None), "turn_complete", False))
                            )

                    _sc = getattr(response, "server_content", None)
                    _local = getattr(self, "_private_vault_session", None)
                    if ((_local and _local.local_active) or getattr(self, "_discard_live_until_turn_done", False)):
                        out_buf.clear();in_buf.clear();_turn_had_audio=False
                        _stale_tools = getattr(response, "tool_call", None)
                        if _stale_tools:
                            await self.session.send_tool_response(function_responses=[
                                types.FunctionResponse(id=call.id, name=call.name, response={
                                    "cancelled": True,
                                    "error": "El usuario cambió de tema. No continúes el turno anterior."})
                                for call in _stale_tools.function_calls
                            ])
                        if getattr(_sc, "turn_complete", False):
                            self._discard_live_until_turn_done=False
                            self._live_turn_active=False;self._text_turn_pending=False
                            self._human_attention.discard_live_response()
                        continue

                    if (getattr(response, "data", None)
                            or getattr(response, "tool_call", None)
                            or (_sc and any(getattr(_sc, name, None) for name in
                                ("input_transcription", "output_transcription", "model_turn")))):
                        self._live_turn_active = True

                    # El aviso GoAway llega antes del límite de ~10 minutos.
                    # No cerramos aquí: esperamos turn_complete y que el último
                    # bloque de audio se reproduzca para no cortar la frase.
                    _go_away = getattr(response, "go_away", None)
                    if _go_away is not None and not self._session_rotation_requested:
                        self._session_rotation_requested = True
                        self._session_rotation_ready_since = None
                        self._session_rotation_turn_marker = self._completed_turns
                        self._session_rotation_wait_for_turn = (
                            self._live_turn_active or self._text_turn_pending
                        )
                        _time_left = getattr(_go_away, "time_left", "")
                        self.ui.write_log(
                            f"DBG: Gemini solicitó rotar la conexión (restante: {_time_left})."
                        )

                    if not await self._observe_human_live_response(_sc):
                        continue

                    # 1. Extraer audio PCM generado por Gemini (compatible con todas las versiones del SDK)
                    _raw_audio = getattr(response, "data", None)
                    if not _raw_audio and getattr(response, "server_content", None) and getattr(response.server_content, "model_turn", None):
                        mt = response.server_content.model_turn
                        if hasattr(mt, "parts") and mt.parts:
                            for part in mt.parts:
                                if hasattr(part, "inline_data") and part.inline_data and hasattr(part.inline_data, "data") and part.inline_data.data:
                                    if not self._stop_requested.is_set():
                                        self.audio_in_queue.put_nowait(part.inline_data.data)
                                        _turn_had_audio = True

                    if _raw_audio:
                        if not self._stop_requested.is_set():
                            self.audio_in_queue.put_nowait(_raw_audio)
                            _turn_had_audio = True
                    elif not self.ui.tts_enabled:
                        pass  # modo TEXT: sin audio esperado

                    if _turn_had_audio and getattr(self, '_live_response_started', None) is not None:
                        from time import perf_counter
                        self.ui.write_log(f"DBG: Latencia Live hasta primer audio={perf_counter()-self._live_response_started:.3f}s (incluye herramientas)")
                        self._live_response_started = None


                    if response.server_content:

                        sc = response.server_content

                        # Barge-in: el modelo avisó que fue interrumpido por el usuario.
                        if getattr(sc, "interrupted", False):
                            self.ui.write_log("SYS: CYRA fue interrumpida (el usuario habló por encima).")
                            self._qa_turn_links().clear_active()
                            self._text_turn_pending = False
                            self._stop_requested.set()
                            self.set_speaking(False)
                            await self._drain_audio_queue()
                            _turn_interrupted = True
                            _turn_had_audio = False
                            in_buf.clear()
                            out_buf.clear()
                            if self._turn_done_event:
                                self._turn_done_event.clear()


                        # Manejar respuestas TEXT (cuando TTS está OFF)

                        if hasattr(sc, 'model_turn') and sc.model_turn and hasattr(sc.model_turn, 'parts'):

                            for part in sc.model_turn.parts:

                                if hasattr(part, 'text') and part.text:

                                    txt = _clean_transcript(part.text)

                                    if txt:

                                        try:
                                            from actions.screen_vision import _looks_like_model_error
                                            if _looks_like_model_error(txt):
                                                self.ui.write_log(
                                                    "SYS: El proveedor devolvió un error de modelo en vez de contenido."
                                                )
                                                continue
                                        except Exception:
                                            pass

                                        out_buf.append(txt)

                                        if _first_chunk:

                                            self._voice_continuity().begin_output()
                                            self.ui.clear_CYRA_response()

                                            _first_chunk = False

                                        self.ui.stream_CYRA_chunk(txt)
                                        self._voice_continuity().output(txt)


                        if sc.output_transcription and sc.output_transcription.text:

                            txt = _clean_transcript(sc.output_transcription.text)

                            if txt:

                                try:
                                    from actions.screen_vision import _looks_like_model_error
                                    if _looks_like_model_error(txt):
                                        self.ui.write_log(
                                            "SYS: El proveedor devolvió un error de modelo en vez de contenido."
                                        )
                                        continue
                                except Exception:
                                    pass

                                out_buf.append(txt)

                                if _first_chunk:

                                    self._voice_continuity().begin_output()
                                    self.ui.clear_CYRA_response()

                                    _first_chunk = False

                                self.ui.stream_CYRA_chunk(txt)
                                self._voice_continuity().output(txt)


                        if sc.input_transcription and sc.input_transcription.text:

                            txt = _clean_transcript(sc.input_transcription.text)

                            if txt:

                                in_buf.append(txt)
                                try:
                                    self._trigger_visual_speaker_verification()
                                except Exception:
                                    pass

                                self._user_interacted = True
                                # Conservar también las preguntas habladas, incluso
                                # antes de turn_complete o de una desconexión.
                                engine = getattr(self, "context_injection", None)
                                if engine:
                                    engine.record_user_question(" ".join(in_buf).strip())


                        if sc.turn_complete:

                            self.ui.write_log("DBG: turn_complete del modelo recibido.")
                            self._text_turn_pending = False
                            self._completed_turns += 1
                            self._live_turn_active = False
                            self._live_1011_streak = 0

                            # Snapshot the user's window RIGHT before CYRA starts processing

                            try:

                                import ctypes as _ct2

                                _u2 = _ct2.windll.user32

                                _hw2 = _u2.GetForegroundWindow()

                                if _hw2:

                                    _l2 = _u2.GetWindowTextLengthW(_hw2)

                                    if _l2 > 0:

                                        _b2 = _ct2.create_unicode_buffer(_l2 + 1)

                                        _u2.GetWindowTextW(_hw2, _b2, _l2 + 1)

                                        if "CYRA" not in _b2.value.lower() and _b2.value.strip():

                                            self._last_user_hwnd = _hw2

                            except Exception:

                                pass

                            # El reproductor debe consumir el corte pendiente,
                            # aunque turn_complete llegue inmediatamente después.
                            if self._turn_done_event:

                                self._turn_done_event.set()

                            full_in = " ".join(in_buf).strip()

                            full_out = " ".join(out_buf).strip()
                            from core.response_grounding import is_empty_answer
                            _engine = getattr(self, "context_injection", None)
                            _request = full_in or (_engine.get_last_user_question() if _engine else "") or ""
                            if full_out and _request:
                                try:
                                    from core.user_service import get_service
                                    get_service().observe_answer(_request,full_out)
                                except Exception:pass
                            _off_topic = bool(full_out and is_empty_answer(_request, full_out))
                            _retry_question = ""
                            if _off_topic:
                                self.ui.write_log("SYS: La respuesta no contestó la pregunta actual; queda pendiente.")
                                if getattr(self, "_grounding_retry_count", 0) < 1 and _request:
                                    self._grounding_retry_count = 1
                                    _retry_question = _request
                                full_out = ""

                            # Save conversation messages

                            _qa_voice_id = None
                            if full_in or full_out:

                                if not self._active_conv_id:

                                    conv = create_conversation(mode="chat")

                                    self._active_conv_id = conv["id"]

                                if full_in:
                                    add_message(self._active_conv_id, "user", full_in)
                                    try:
                                        from memory import qa_board
                                        _q_entry = qa_board.add_question(full_in, source="voice", origin="live_input_transcription")
                                        _qa_voice_id = _q_entry["id"]
                                        self.ui.notify_qa_question(_q_entry)
                                    except Exception:
                                        pass

                                if full_out:
                                    add_message(self._active_conv_id, "assistant", full_out)
                                    engine = getattr(self, "context_injection", None)
                                    if engine:
                                        engine.record_cyra_response(full_out)
                                    self.ui.add_chat_message(full_out, role="asistente")
                                    try:
                                        from memory import qa_board
                                        _a_entry = qa_board.mark_answered(full_out, self._qa_turn_links().complete(_qa_voice_id))
                                        if _a_entry:
                                            self.ui.notify_qa_answered(_a_entry)
                                    except Exception:
                                        pass

                                    # Publicar la respuesta al compañero móvil (si está vinculado)
                                    try:
                                        from actions import mobile_companion
                                        mobile_companion.notify_reply(full_out)
                                    except Exception:
                                        pass

                            if full_in:
                                self.ui.write_log(f"Tú: {full_in}")
                                self._fire_phrase_triggers(full_in, voice_turn=True)
                            if (
                                full_out
                                and not _turn_interrupted
                                and (
                                    getattr(self, "_active_voice_provider", "gemini") != "gemini"
                                    or not _turn_had_audio
                                )
                                and self._should_speak()
                                and hasattr(self.ui, "read_message_aloud")
                            ):
                                if not _turn_had_audio:
                                    self.ui.write_log("DBG: turno sin PCM; usando respaldo TTS con la voz configurada.")
                                self.ui.read_message_aloud(full_out)
                            self._human_attention.model_complete(has_audio=_turn_had_audio)
                            self._voice_continuity().complete()
                            if _retry_question:
                                async def _repair_current_answer(question=_retry_question):
                                    engine = getattr(self, "context_injection", None)
                                    if not engine or engine.get_last_user_question() != question:
                                        return
                                    ticket = None
                                    try:
                                        # A retry owns a separate pending ticket. It must never
                                        # borrow the lease of a newly speaking human.
                                        ticket = self._human_attention.begin("desktop_voice")
                                        ticket.deferred = True
                                        prompt = ("[REVISIÓN DE RESPUESTA — LA ANTERIOR QUEDÓ FUERA DE TEMA]\n"
                                                  "Respondé esta pregunta actual: " + question + "\n"
                                                  "No repitas la lista de archivos salvo que esta pregunta la pida. "
                                                  "Consultá el contexto pertinente; si no podés verificarlo, decilo.")
                                        await self._send_text_turn(prompt, turn_complete=True, human_ticket=ticket, expected_request=question)
                                    except asyncio.CancelledError:
                                        self._human_attention.end(ticket, "CANCELLED")
                                        raise
                                    except Exception:
                                        self._human_attention.end(ticket, "FAILED")
                                        self.ui.write_log("SYS: No pude reconsultar la respuesta; la pregunta sigue pendiente.")
                                asyncio.create_task(_repair_current_answer())
                            in_buf = []
                            out_buf = []
                            _turn_had_audio = False
                            _turn_interrupted = False

                            _first_chunk = True

                            # Clear the caption text after CYRA finishes speaking (3s delay)
                            asyncio.get_event_loop().call_later(3.0, self.ui.clear_CYRA_response)

                            # The persistent queue resumes at its checkpoint.
                            # Do not replay legacy resume_fn callbacks here:
                            # their original operations may still be running.


                    if response.tool_call:

                        self.ui.clear_CYRA_response()

                        _first_chunk = True

                        fcs = response.tool_call.function_calls

                        for fc in fcs:

                            print(f"[CYRA] {fc.name}")

                            _last_tool = fc.name

                        # Execute all tool calls in parallel when there are multiple

                        fn_responses = await self._execute_human_tools(fcs)

                        try:

                            await self.session.send_tool_response(

                                function_responses=fn_responses

                            )

                            _last_tool = None  # only clear AFTER successful send

                            await asyncio.sleep(0.05)  # brief settle after tool response

                        except Exception as tool_err:

                            print(f"[CYRA] send_tool_response failed: {tool_err}")

                            raise

                if not _received_response:
                    raise ConnectionError("Live connection closed without a response")

        except Exception as e:

            msg  = str(e)

            code = getattr(e, "status_code", 0) or getattr(e, "code", 0) or 0

            if "client inactivity" in msg.lower() or "closed due to inactivity" in msg.lower():
                print("[CYRA] Live inactiva; reanudando la conexión.")
                raise

            # Detect 1011 (internal server error) regardless of exception type

            if code == 1011 or "1011" in msg or "Internal error" in msg:

                tool_info = f" durante '{_last_tool}'" if _last_tool else ""

                print(f"[CYRA] API 1011{tool_info} - reconectando...")

                self._api_1011_tool = _last_tool

            elif "model output must contain" in msg or "output text or tool calls" in msg:

                # Gemini Live returned an empty turn (no text, no tool calls).

                # This is a transient server-side issue — treat as 1011 to

                # trigger a clean reconnect instead of a hard crash.

                print(f"[CYRA] Turno vacío del modelo (model output error) - reconectando...")

                self.ui.write_log(

                    "SYS: Gemini devolvió un turno vacío (error de salida). Reconectando..."

                )

                self._api_1011_tool = _last_tool

                # Raise a synthetic 1011-like exception so the reconnect

                # machinery in the outer run loop handles it correctly.

                from google.genai import errors as _genai_errors

                raise type(e)("Internal error: model output was empty") from e

            else:

                print(f"[CYRA] Recv: {e}")

                traceback.print_exc()

            raise

        finally:
            self._human_attention.end_live("FAILED")
            self._qa_turn_links().clear_active()
            self._text_turn_pending = False

    async def _play_audio(self):

        print("[CYRA] Play iniciado")


        # Read output_device from config, validando que sea un dispositivo de SALIDA.

        _output_device = None

        try:

            _cfg = json.loads(API_CONFIG_PATH.read_text(encoding="utf-8"))

            _out_idx = _cfg.get("output_device", None)

            if _out_idx is not None and int(_out_idx) >= 0:

                _cand = int(_out_idx)

                _out_info = sd.query_devices(_cand)

                # Solo es válido si tiene canales de salida (no es un micrófono).

                if int(_out_info.get("max_output_channels", 0)) >= 1:

                    _output_device = _cand

                    print(f"[CYRA] Usando output device: {_output_device} ('{_out_info.get('name','')}')")

                else:

                    print(f"[CYRA] Output device {_cand} ('{_out_info.get('name','')}') "

                          f"no tiene canales de salida; usando el predeterminado del sistema.")

        except Exception as _e:

            print(f"[CYRA] No se pudo leer output device del config ({_e}); usando predeterminado.")


        def _abrir_stream(device):

            """Abre el stream de salida ajustando los canales al dispositivo."""

            ch = CHANNELS

            try:

                info = sd.query_devices(device if device is not None else sd.default.device[1])

                max_out = int(info.get("max_output_channels", 0))

                if max_out >= 1:

                    ch = min(CHANNELS, max_out)

            except Exception:

                pass

            return sd.RawOutputStream(

                samplerate=RECEIVE_SAMPLE_RATE,

                channels=ch,

                dtype="int16",

                blocksize=1024,

                latency="high",

                device=device,

            )


        # Intentar con el dispositivo configurado; si falla, caer al predeterminado.

        try:

            stream = _abrir_stream(_output_device)

        except Exception as _e:

            print(f"[CYRA] Fallo al abrir output device {_output_device} ({_e}); "

                  f"reintentando con el predeterminado del sistema.")

            try:

                self.ui.write_log(

                    "SYS: El dispositivo de salida configurado no es válido. "

                    "Usando el predeterminado. Revisa Configuración > Salida de audio."

                )

            except Exception:

                pass

            _output_device = None

            stream = _abrir_stream(None)

        # Precarga sólo al comenzar el turno, medida en duración de PCM, no en
        # paquetes. Repetir la espera entre escrituras dejaba al equipo sin audio.
        _pcm = bytearray()
        _bytes_per_second = RECEIVE_SAMPLE_RATE * CHANNELS * 2
        _preroll_seconds = 0.18
        _preroll_bytes = int(_bytes_per_second * _preroll_seconds)
        _write_bytes = int(_bytes_per_second * 0.10)
        _primed = False
        _stream_started = False
        _buffer_since = None
        _last_audio_time = 0.0
        _writes = _underflows = _played_bytes = 0
        loop = asyncio.get_running_loop()

        async def _flush_buffer():
            nonlocal _primed, _stream_started, _writes, _underflows, _played_bytes
            if not _pcm or self._stop_requested.is_set():
                return
            if not _stream_started:
                await asyncio.to_thread(stream.start)
                _stream_started = True
            _primed = True
            while _pcm and not self._stop_requested.is_set():
                block = bytes(_pcm[:_write_bytes])
                del _pcm[:len(block)]
                underflow = await asyncio.to_thread(stream.write, block)
                # Visualization is optional and must not interrupt sound playback.
                try:
                    avatar_send = getattr(self.ui, "send_avatar_pcm", None)
                    if avatar_send:
                        avatar_send(block, RECEIVE_SAMPLE_RATE, getattr(stream, "latency", 0.0))
                except Exception:
                    pass
                # El primer write puede informar el silencio inicial; sólo los
                # siguientes indican falta de audio durante la reproducción.
                if underflow and _writes:
                    _underflows += 1
                _writes += 1
                _played_bytes += len(block)
                self._human_attention.touch_live()

        async def _finish_playback(*, interrupted=False):
            nonlocal _primed, _stream_started, _buffer_since, _last_audio_time
            nonlocal _writes, _underflows, _played_bytes
            _pcm.clear()
            if _stream_started:
                # stop espera el audio final; abort descarta el que fue cortado.
                await asyncio.to_thread(stream.abort if interrupted else stream.stop)
                _stream_started = False
            try:
                avatar_reset = getattr(self.ui, "reset_avatar_audio", None)
                if avatar_reset:
                    avatar_reset()
            except Exception:
                pass
            if _writes:
                self.ui.write_log(
                    f"DBG: audio playback pcm_bytes={_played_bytes} "
                    f"underflows={_underflows} interrupted={interrupted}"
                )
            _primed = False
            _buffer_since = None
            _last_audio_time = 0.0
            _writes = _underflows = _played_bytes = 0

        try:
            while True:
                if self._stop_requested.is_set():
                    await _finish_playback(interrupted=True)
                    self._stop_requested.clear()
                    self.set_speaking(False)
                    continue

                try:
                    chunk = await asyncio.wait_for(self.audio_in_queue.get(), timeout=0.04)
                    _last_audio_time = loop.time()
                except asyncio.TimeoutError:
                    if self._stop_requested.is_set():
                        continue
                    if self._turn_done_event and self._turn_done_event.is_set() and self.audio_in_queue.empty():
                        await _flush_buffer()
                        if self._stop_requested.is_set():
                            continue
                        await _finish_playback()
                        self.ui.write_log("DBG: turno del modelo terminado (turn_done).")
                        self.set_speaking(False)
                        self._turn_done_event.clear()
                        self._human_attention.playback_finished()
                    elif (_pcm and _buffer_since is not None
                          and loop.time() - _buffer_since >= _preroll_seconds):
                        # Una respuesta corta no debe esperar turn_complete.
                        await _flush_buffer()
                    elif (self._is_speaking and _last_audio_time > 0
                          and loop.time() - _last_audio_time > 1.2
                          and self.audio_in_queue.empty() and not _pcm):
                        # El altavoz ya terminó de emitir audio; liberar micrófono de inmediato
                        # sin esperar al timeout de 25s para que CYRA no quede sorda ante el usuario.
                        self.set_speaking(False)
                    elif (self._is_speaking and _last_audio_time > 0
                          and loop.time() - _last_audio_time > PLAYBACK_STALL_TIMEOUT
                          and self.audio_in_queue.empty()):
                        print(f"[CYRA] Watchdog: no audio for {PLAYBACK_STALL_TIMEOUT:.0f}s, forcing reset.")
                        await _finish_playback(interrupted=True)
                        if self._turn_done_event:
                            self._turn_done_event.clear()
                        self.set_speaking(False)
                        self._human_attention.end_live("FAILED")
                    continue

                if self._stop_requested.is_set():
                    continue
                self.set_speaking(True)
                _native_audio = getattr(self, "_active_voice_provider", "gemini") == "gemini"
                if not _native_audio and not self._should_speak():
                    _pcm.clear()
                    continue

                if _buffer_since is None:
                    _buffer_since = loop.time()
                _pcm.extend(chunk)
                # El resto queda en la cola que el receptor vacía al interrumpir.
                while not self.audio_in_queue.empty() and len(_pcm) < _preroll_bytes:
                    _pcm.extend(self.audio_in_queue.get_nowait())
                if (_primed or len(_pcm) >= _preroll_bytes
                        or loop.time() - _buffer_since >= _preroll_seconds):
                    await _flush_buffer()
        except Exception as e:
            print(f"[CYRA] Play: {e}")
            raise
        finally:
            self.set_speaking(False)
            self._human_attention.end_live("FAILED")
            stream.abort()
            stream.close()


    async def run(self):

        # Restore only registered, checkpoint-safe report tasks off the voice loop.
        def _restore_operational_queue():
            try:
                from agent.task_queue import get_queue
                get_queue().scheduler.start()
            except Exception:
                _log.exception("No se pudo restaurar la cola operacional")
        threading.Thread(target=_restore_operational_queue,
                         name="cyra-queue-restore", daemon=True).start()

        reconnect_delay   = 1.0

        consecutive_fails = 0


        # Inicializar loop + evento de reconexión ANTES de conectar, para que

        # guardar la config en caliente pueda despertar el bucle aunque todavía

        # no haya habido ninguna conexión exitosa (arranque sin API key).

        self._loop = asyncio.get_event_loop()

        # El mapa 3D de agentes está retirado del sistema: detener en background
        # cualquier servidor Hermes3D que haya quedado activo de una sesión previa.
        try:
            def _stop_leftover_hermes3d():
                try:
                    from actions.hermes3d_service import hermes3d_enabled, stop_hermes3d_server
                    if not hermes3d_enabled():
                        stop_hermes3d_server()
                except Exception:
                    pass
            threading.Thread(target=_stop_leftover_hermes3d, daemon=True, name="CYRA-hermes3d-cleanup").start()
        except Exception:
            pass

        if self._reconnect_event is None:

            self._reconnect_event = asyncio.Event()


        while True:

            from core.vault_knowledge import exclusive_session
            if exclusive_session():
                await self._private_vault().run()
                continue
            _attempt_resume_handle = None
            _connection_established = False
            try:

                # FIX-2: Vaciar la cola de audio del mic antes de cada intento de
                # conexión para que chunks acumulados durante la caída (muchos de
                # ellos ceros/silencio) no saturen la nueva sesión de Gemini.
                if hasattr(self, 'out_queue') and self.out_queue:
                    _drained = 0
                    while not self.out_queue.empty():
                        try:
                            self.out_queue.get_nowait()
                            _drained += 1
                        except Exception:
                            break
                    if _drained:
                        self.ui.write_log(f"DBG: Cola de audio limpiada antes de reconectar ({_drained} chunks descartados).")

                # Recrear el cliente en CADA intento con la key vigente.

                # Así, si el usuario guarda/cambia la API key en caliente, la

                # reconexión toma la clave nueva sin reiniciar la app.

                api_key = _get_api_key()

                if not api_key:

                    # Sin key todavía: no conectamos ni mostramos error. El aviso

                    # se muestra recién cuando el usuario envía un mensaje (ver

                    # _on_text_command). Esperamos a que guarde la key y dispare

                    # la reconexión desde ajustes.

                    self.ui.set_state("THINKING")

                    if self._reconnect_event and self._loop:

                        self._reconnect_event.clear()

                        await self._reconnect_event.wait()

                    else:

                        await asyncio.sleep(2.0)

                    continue


                client = genai.Client(

                    api_key=api_key,

                    http_options={"api_version": "v1beta"}

                )


                print("[CYRA] Conectando...")

                self.ui.set_state("THINKING")

                config = self._build_config()
                _attempt_resume_handle = self._session_handle


                async with (

                    client.aio.live.connect(model=self._live_model, config=config) as session,

                    asyncio.TaskGroup() as tg,

                ):

                    self.session          = session
                    _connection_established = True
                    self._text_turn_pending = False
                    self._live_turn_active = False
                    self._session_rotation_requested = False
                    self._session_rotation_wait_for_turn = False

                    self._loop            = asyncio.get_event_loop()

                    self.audio_in_queue   = asyncio.Queue()

                    self.out_queue        = asyncio.Queue(maxsize=200)  # buffer amplio  evita drops de audio del mic

                    self._turn_done_event = asyncio.Event()

                    self._reconnect_event = asyncio.Event()

                    self._stop_requested.clear()

                    self.set_speaking(False)


                    print(f"[CYRA] Conectado: {self._live_model}")

                    if self.ui.muted:

                        self.ui.set_state("MUTED")

                        self.ui.write_log("SYS: CYRA en línea. Presiona Ctrl+Espacio para activar el micrófono.")

                    else:

                        self.ui.set_state("LISTENING")

                        self.ui.write_log("SYS: CYRA en línea.")

                    reconnect_delay   = 1.0   # reset backoff on successful connection

                    _recovered_tool = self._api_1011_tool

                    consecutive_fails = 0

                    self._api_1011_tool = None   # clear 1011 tool tracker


                    # ── First-connect extras ──────────────────────────────────

                    if self._first_connect:

                        self._first_connect = False

                        # Start Vision Guardian if enabled (import perezoso)

                        try:

                            from actions.vision_guardian import start as _start_vision_guardian

                            _start_vision_guardian(

                                inject_fn=self._inject_text,

                                speaking_fn=lambda: self._is_speaking,

                            )

                        except Exception as _vge:

                            print(f"[CYRA] VisionGuardian init error: {_vge}")

                        # Start reminders/alarms runner (fires proactively by voice + sound)

                        try:

                            if start_recordatorios_runner:

                                start_recordatorios_runner(

                                    inject_fn=self._inject_priority,

                                    speaking_fn=lambda: self._is_speaking,

                                    player=self.ui,

                                    CYRA=self,

                                )

                        except Exception as _rre:

                            print(f"[CYRA] Recordatorios runner init error: {_rre}")

                        # Informe de arranque: saludo y Gmail. El clima solo se
                        # consulta o lee cuando el usuario lo solicita.
                        # Los datos se resuelven fuera del loop de audio y sin abrir OAuth.
                        # El saludo se envía de inmediato; el brief completo se resuelve
                        # en paralelo y solo se envía si el usuario no ha interactuado.
                        # El informe corre aunque el mic esté muteado: el mute afecta la
                        # ENTRADA de voz, no el informe hablado que el usuario configuró.
                        # Informe de arranque: respeta el flag startup_brief_enabled.
                        # Si el usuario lo desactiva en config/cyra_config.json,
                        # no se ejecuta ninguna rutina autónoma de inicio.
                        if build_startup_brief is not None:
                            try:
                                _cfg_path = BASE_DIR / "config" / "cyra_config.json"
                                _cfg_brief = json.loads(_cfg_path.read_text(encoding="utf-8")) if _cfg_path.exists() else {}
                            except Exception:
                                _cfg_brief = {}
                            # FIX-1: No reenviar el brief de arranque si es una
                            # reconexión con session handle (la sesión ya tiene contexto).
                            # Solo se ejecuta en arranque frío o cambio de modelo.
                            if _cfg_brief.get("startup_brief_enabled", True) and not self._session_handle:
                                async def _auto_startup_brief():
                                    try:
                                        import time as _t
                                        self._boot_grace_until = _t.monotonic() + 25.0
                                        if self._user_interacted:
                                            return
                                        self.ui.write_log("DBG: resolviendo rutina de inicio configurada...")
                                        loop = asyncio.get_running_loop()
                                        _brief_future = loop.run_in_executor(
                                            _TOOL_EXECUTOR, build_startup_brief
                                        )
                                        try:
                                            brief_prompt = await asyncio.wait_for(_brief_future, timeout=12.0)
                                        except (asyncio.TimeoutError, Exception) as _bfexc:
                                            self.ui.write_log(
                                                f"SYS: El informe de inicio no respondió a tiempo ({_bfexc})."
                                            )
                                            return
                                        if not brief_prompt:
                                            self.ui.write_log("SYS: El informe de inicio quedó vacío.")
                                            return
                                        # Esperar login local si está activado
                                        for _ in range(600):
                                            if self.ui._logged_in:
                                                break
                                            await asyncio.sleep(0.5)
                                        else:
                                            return
                                        if self._user_interacted:
                                            self.ui.write_log("SYS: Informe de inicio omitido (usuario interactuó).")
                                            return
                                        await asyncio.sleep(0.5)
                                        if self._user_interacted:
                                            self.ui.write_log("SYS: Informe de inicio omitido (usuario interactuó).")
                                            return
                                        await self._send_text_turn(
                                            brief_prompt, turn_complete=True
                                        )
                                        self.ui.write_log("DBG: informe de inicio enviado a la sesión.")
                                    except Exception as _sbe:
                                        print(f"[CYRA] Informe de inicio no disponible: {_sbe}")
                                    finally:
                                        self._boot_grace_until = 0.0
                                tg.create_task(_auto_startup_brief())
                                self.ui.write_log("DBG: tarea de informe de inicio creada.")
                            else:
                                try:
                                    from actions.obsidian_indexer import check_and_start_startup_indexing
                                    _obs_msg, _ = check_and_start_startup_indexing(ui=self.ui)
                                    if _obs_msg:
                                        self.ui.add_chat_message(f"📚 {_obs_msg}", role="asistente")
                                        if self._should_speak() and hasattr(self.ui, "read_message_aloud"):
                                            self.ui.read_message_aloud(_obs_msg)
                                except Exception as _obs_err:
                                    print(f"[CYRA] Error en indexación de Obsidian: {_obs_err}")


                        # ── Anuncio de nuevas capacidades ─────────────────────

                        # Lee config/new_features.json al primer arranque.

                        # Si hay features "pending", CYRA las anuncia en voz alta

                        # y las marca como "announced" para no repetirlas.

                        async def _announce_new_features():

                            try:

                                # Automatic text turns during 3.1 Live startup can
                                # leave the session in SPEAKING without a matching
                                # turn_complete, temporarily suppressing mic input.
                                # Preserve pending announcements for a later model
                                # or an explicit user request.
                                if "gemini-3.1" in self._live_model:
                                    return

                                from core.feature_announcer import (

                                    check_and_get_announcement,

                                    mark_features_announced,

                                    get_pending_ids,

                                )

                                announcement = check_and_get_announcement()

                                if not announcement:

                                    return

                                # Esperar al saludo y resumen de correo.
                                await asyncio.sleep(12.0)
                                pending_ids = get_pending_ids()

                                await self._send_text_turn(
                                    announcement, turn_complete=True
                                )

                                # Marcar como anunciadas DESPUÉS de enviar

                                mark_features_announced(pending_ids)

                                print(f"[CYRA] Features anunciadas: {pending_ids}")

                            except Exception as _fa_err:

                                print(f"[CYRA] Feature announcer error: {_fa_err}")

                        tg.create_task(_announce_new_features())


                    # Inyectar la HORA ACTUAL como contexto de conversación en CADA conexión.

                    # Los modelos realtime dan mucho más peso al contexto de la conversación

                    # que a la system_instruction, así el saludo siempre será el correcto.

                    async def _seed_time_context():

                        try:

                            # Current date/time is already part of the system
                            # instruction.  Leaving a client-content turn open
                            # (turn_complete=False) blocks VAD-driven audio on
                            # older Live fallbacks, making CYRA look deaf.
                            return

                            # Esperar a que el modelo termine el saludo antes de
                            # inyectar contexto (no interrumpir el turno en curso).
                            for _ in range(80):

                                if (
                                    self._turn_done_event
                                    and self._turn_done_event.is_set()
                                    and self.audio_in_queue.empty()
                                ):
                                    break

                                await asyncio.sleep(0.1)

                            self.ui.write_log("DBG: seed de tiempo enviado.")

                            _n = __import__("datetime").datetime.now().astimezone()

                            _hh = _n.hour

                            if 5 <= _hh < 12:

                                _g = "Buenos días"

                            elif 12 <= _hh < 19:

                                _g = "Buenas tardes"

                            else:

                                _g = "Buenas noches"

                            _hora_txt = _n.strftime("%I:%M %p").lstrip("0")

                            await self._send_text_turn(
                                (

                                    f"[CONTEXTO DEL SISTEMA — no respondas a esto] "

                                    f"Son las {_hora_txt} (hora {_hh} en 24h). "

                                    f"El saludo correcto ahora es «{_g}». "

                                    f"Cuando me saludes usa EXACTAMENTE «{_g}, señor», nunca otro. "

                                    f"Recuérdalo durante toda la conversación y actualízalo si te llega un [TIME UPDATE]."

                                ),
                                turn_complete=False,
                            )

                        except Exception:

                            pass

                    tg.create_task(_seed_time_context())


                    # If we recovered from a 1011 during a tool, tell CYRA to acknowledge

                    if _recovered_tool and not _attempt_resume_handle and not self.ui.muted:

                        async def _notify_recovery():

                            await asyncio.sleep(0.5)

                            await self._send_text_turn(
                                f"[SYSTEM] La sesión se reconectó tras un error durante '{_recovered_tool}'. "
                                "No se confirmó el resultado. Informa brevemente la interrupción; "
                                "no afirmes éxito ni repitas la acción automáticamente.",
                                turn_complete=True,
                            )

                        tg.create_task(_notify_recovery())


                    tg.create_task(self._send_realtime())

                    from core.vault_knowledge import private_enabled
                    if private_enabled():
                        tg.create_task(self._private_vault().listen_integrated())
                    else:
                        tg.create_task(self._listen_audio())

                    tg.create_task(self._receive_audio())

                    tg.create_task(self._stream_camera())

                    tg.create_task(self._track_user_window())

                    tg.create_task(self._play_audio())

                    tg.create_task(self._watch_reconnect())

                    tg.create_task(self._watch_session_rotation())
                    tg.create_task(self._watch_human_attention())

                    tg.create_task(self._refresh_time_context())


            except asyncio.CancelledError:
                self._clear_live_connection()
                raise

            except Exception as e:

                self._clear_live_connection()

                exceptions = e.exceptions if isinstance(e, ExceptionGroup) else [e]


                is_auth_error = False
                is_handshake_timeout = False

                is_config_reconnect  = False

                is_session_rotation = False

                for exc in exceptions:

                    msg = str(exc)

                    if any(marker in msg.lower() for marker in (
                        "api key not valid", "api_key_invalid", "invalid api key",
                        "api key expired", "api key was reported as leaked")):
                        is_auth_error = True
                        print("[CYRA] Google rechazó la API key. Actualizala en Ajustes para reconectar.")
                        self.ui.write_log("SYS: Google rechazó la clave de Gemini. Actualizala en Ajustes; la conexión queda en espera.")
                    elif "Config changed" in msg:

                        # Intentional reconnect triggered by config change  fast, no backoff

                        is_config_reconnect = True
                        self._session_handle = None

                        consecutive_fails = 0

                    elif _is_live_session_expiry_error(msg):

                        # Límite normal del WebSocket Live o rotación de sesión.
                        # Conservar el handle; solo usar historial si no hay uno.
                        is_session_rotation = True
                        self._session_rotation_requested = False
                        consecutive_fails = 0
                        self._live_1011_streak = 0
                        from core.live_connection import idle_close
                        if idle_close(msg):
                            print("[CYRA] Sesión Live cerrada por inactividad; reanudando sin cambiar de modelo.")
                            self.ui.write_log("SYS: Reanudando la conexión de voz tras inactividad.")
                        else:
                            print("[CYRA] Rotación normal de Gemini Live; reanudando sesión...")

                    elif "timed out during opening handshake" in msg or (

                        isinstance(exc, TimeoutError) and "handshake" in msg

                    ):

                        # Timeout de WebSocket al conectar  error de red transitorio.

                        # NO incrementar consecutive_fails: sólo reintento rápido.

                        is_handshake_timeout = True

                        print(f"[CYRA] Timeout al conectar - reintentando en 1s...")

                    elif "1011" in msg or "Internal error" in msg:

                        tool_hint = self._api_1011_tool or ""

                        print(
                            f"[CYRA] API 1011 en {self._live_model}"
                            f"{tool_hint and ' durante '+tool_hint} - reconectando..."
                        )

                        consecutive_fails += 1
                        self._live_1011_streak += 1
                        if self._live_1011_streak >= 2:
                            self._live_model_index = (
                                self._live_model_index + 1
                            ) % len(LIVE_MODELS)
                            self._live_model = LIVE_MODELS[self._live_model_index]
                            # Un handle pertenece al modelo que lo emitió.
                            self._session_handle = None
                            self._live_1011_streak = 0
                            self.ui.write_log(
                                f"SYS: Cambiando temporalmente el motor Live a "
                                f"{self._live_model.split('/')[-1]}."
                            )

                        if consecutive_fails >= 4:

                            self.ui.write_log(

                                "SYS: âš  Error 1011 repetido. Esperando para no saturar la API...\n"

                                "SYS: Si persiste más de 2 min, reiniciá CYRA."

                            )

                        elif tool_hint:

                            self.ui.write_log(f"SYS: Error de servidor al ejecutar '{tool_hint}'. Reconectando...")

                        else:

                            self.ui.write_log("SYS: Error de servidor 1011. Reconectando...")

                    elif (_attempt_resume_handle
                          and (not _connection_established or "requested entity already exists" in msg.lower())
                          and any(marker in msg.lower() for marker in
                                  ("1008", "400", "invalid_argument", "invalid argument", "not found"))):

                        # El rechazo del handle también puede llegar después de
                        # setup_complete. Descartarlo evita repetir la misma
                        # sesión rechazada y conserva el historial local.
                        self._session_handle = None
                        self.ui.write_log("SYS: No se pudo restaurar la sesión; recuperando contexto local.")
                        consecutive_fails += 1

                    elif _connection_established and "requested entity was not found" in msg.lower():
                        # A working connection does not establish model unavailability.
                        # Discard the handle and rebuild the session from local history.
                        self._session_handle = None
                        self.ui.write_log("SYS: La sesión de voz se interrumpió. Recuperando el contexto local y reconectando.")
                        consecutive_fails += 1

                    elif "1008" in msg or "policy violation" in msg.lower() or "not found for API version" in msg:

                        # Model not available / wrong API version  log clearly, retry with same model

                        print(f"[CYRA] Modelo no disponible en esta versión de API: {msg[:120]}")

                        self.ui.write_log("SYS: Modelo no disponible. Reintentando...")

                        consecutive_fails += 1

                    elif "1000" in msg or "going away" in msg.lower():

                        # Cierre normal de la sesión (expiró ~15 min)  silencioso

                        print(f"[CYRA] Sesión expirada - reconectando...")

                        consecutive_fails = 0   # reset: no es un fallo

                    else:

                        print(f"[CYRA] {exc}")

                        traceback.print_exc()

                        consecutive_fails += 1


                if is_auth_error:
                    self.set_speaking(False)
                    self._session_handle = None
                    self.ui.set_state("THINKING")
                    # A config save invalidates credentials and wakes this loop.
                    if self._reconnect_event:
                        self._reconnect_event.clear()
                        if _get_api_key() == api_key:
                            await self._reconnect_event.wait()
                    continue

                if is_config_reconnect:

                    self.set_speaking(False)

                    self.ui.set_state("THINKING")

                    await asyncio.sleep(0.5)

                    continue


                if is_session_rotation:

                    self.set_speaking(False)
                    self.ui.set_state("THINKING")
                    await asyncio.sleep(0.15)
                    continue


                if is_handshake_timeout:

                    # Timeout en handshake -> reintento fijo de 1s, sin backoff

                    self.set_speaking(False)

                    self.ui.set_state("THINKING")

                    await asyncio.sleep(1.0)

                    continue


            self.set_speaking(False)

            self.ui.set_state("THINKING")


            # Exponential backoff con jitter para evitar thundering herd

            # After 5+ fails: wait up to 90s to let API rate limits recover

            if consecutive_fails > 1:

                max_delay = 90.0 if consecutive_fails >= 5 else 12.0

                reconnect_delay = min(reconnect_delay * 2, max_delay)

            elif consecutive_fails == 0:

                reconnect_delay = 1.0


            import random as _rnd

            jitter = _rnd.uniform(0, reconnect_delay * 0.25)

            total  = reconnect_delay + jitter

            print(f"[CYRA] Reconectando en {total:.1f}s...")

            await asyncio.sleep(total)


def main():

    # ── Single Instance Lock ──────────────────────────────────────────────────

    import ctypes

    global _single_instance_mutex

    if os.environ.get("CYRA_PACKAGING_SMOKE_TEST") != "1":
        _single_instance_mutex = ctypes.windll.kernel32.CreateMutexW(None, False, "CYRA_AI_SINGLE_INSTANCE_MUTEX")

        if ctypes.windll.kernel32.GetLastError() == 183: # ERROR_ALREADY_EXISTS

            print("[CYRA] Ya hay una instancia en ejecución. Cerrando.")

            sys.exit(0)


    # ── Camino 3 (Sprint 4): Healthcheck al arranque ────────────────────────────
    # Reporta el estado de los servicios externos al inicio. No bloquea si el
    # core no está disponible (degradación silenciosa).
    if os.environ.get("CYRA_SKIP_STARTUP_HEALTH") != "1":
        try:
            from core.health import scoreboard
            _board = scoreboard()
            _ok = _board["ok_count"]
            _total = _board["total"]
            _all_ok = _board["all_ok"]
            if _all_ok:
                print(f"[CYRA] Health: {_ok}/{_total} servicios OK")
            else:
                print(f"[CYRA] Health: {_ok}/{_total} servicios OK (algunos con fallas)")
                for _name, _st in _board["statuses"].items():
                    if not _st.get("ok") and not _st.get("skipped"):
                        print(f"   ! {_name}: {_st.get('detail')}")
            for _name, _st in _board["statuses"].items():
                if _st.get("skipped"):
                    print(f"   - {_name}: {_st.get('detail')}")
            # Log al audit para tener traza de health al arranque.
            try:
                from core import audit as _audit
                _audit.log_event(
                    "service_health",
                    kind="startup",
                    ok_count=_ok,
                    total=_total,
                    all_ok=_all_ok,
                )
            except Exception:
                pass

            # Sprint 6: wizard de selección de provider. Si nunca se
            # ejecutó y hay providers disponibles, auto-elige el primero
            # (la UI puede sobreescribir vía choose_provider()).
            try:
                from core import provider_wizard as _pw
                if not _pw.is_wizard_done():
                    chosen = _pw.auto_pick_if_needed()
                    if chosen:
                        print(f"[CYRA-Wizard] Provider auto-elegido: {chosen}")
                        print("                  (cambialo con core.provider_wizard.choose_provider)")
                        # Mostrar lista para que el usuario sepa qué hay.
                        print("[CYRA-Wizard] Providers disponibles:")
                        for _p in _pw.detect_providers():
                            _flag = "OK" if _p["available"] else "NO"
                            print(f"                  [{_flag}] {_p['id']:<14} {_p['reason']}")
                    else:
                        print("[CYRA-Wizard] SIN providers disponibles — configurá uno en")
                        print("                   config/cyra_config.json antes de usar CYRA.")
                else:
                    _chosen = _pw.get_chosen()
                    if _chosen:
                        print(f"[CYRA] Provider activo: {_chosen['provider']} → {_chosen['model']}")
            except Exception as _pw_err:
                print(f"[CYRA-Wizard] Error: {_pw_err}")

            # Sprint 7: arrancar servidor HTTP local para que la UI
            # pueda consumir el wizard via fetch. Solo escucha en
            # 127.0.0.1 (loopback) — sin exposición a la red.
            try:
                from core.provider_http import start_provider_server
                import os as _os_pw
                if _os_pw.environ.get("CYRA_SKIP_PROVIDER_HTTP") != "1":
                    start_provider_server(port=8765)
            except Exception as _http_err:
                print(f"[CYRA-ProviderHTTP] No se pudo iniciar: {_http_err}")

            # Sprint 5 / Punto 2: notificar servicios caídos y exponer API
            # para que la UI muestre prompts de API key.
            try:
                from core import startup_health as _sh
                msgs = []
                for entry in _sh.missing_apis():
                    msgs.append((entry["service"],
                                 f"{entry['detail']} — {entry['hint']}"))
                    print(f"[CYRA] ⚠ {entry['service']}: {entry['detail']}")
                _sh.set_startup_messages(msgs)
            except Exception as _sh_err:
                print(f"[CYRA] startup_health: {_sh_err}")

            # Persistir en audit para tener historial de servicios no configurados.
            try:
                from core import audit as _audit2
                for _name, _st in _board.get("statuses", {}).items():
                    if not _st.get("ok") and not _st.get("skipped"):
                        _audit2.log_event(
                            "service_health",
                            kind="missing_api",
                            service=_name,
                            detail=_st.get("detail"),
                            ok=False,
                        )
            except Exception:
                pass
        except Exception as _health_err:
            print(f"[CYRA] Health check no disponible: {_health_err}")


    # License check

    # ──────────────────────────────────────────────────────────────────────────


    # Load timezone from config

    _load_tz()

    # Puente local para que Hermes pueda consultar a CYRA. Sólo escucha en
    # localhost y no ejecuta herramientas externas desde solicitudes entrantes.
    try:
        from actions.cyra_hermes_bridge import start_cyra_hermes_bridge
        _bridge_status = start_cyra_hermes_bridge()
        print(f"[CYRA-Hermes] {_bridge_status}")
    except Exception as _bridge_error:
        print(f"[CYRA-Hermes] No se pudo iniciar el puente local: {_bridge_error}")


    # Iniciar el bot de Telegram en segundo plano (si hay token configurado)

    _tg_started = False

    if _tg_module is not None:

        try:

            import json as _json_tg2

            _tg_cfg  = _json_tg2.loads(API_CONFIG_PATH.read_text(encoding="utf-8"))

            _tg_tok  = str(_tg_cfg.get("telegram_bot_token") or "").strip()

            if _tg_tok:

                # Inyectar el token y config directamente en el módulo antes de arrancar

                _tg_module.API_FILE     = API_CONFIG_PATH

                _tg_module.BASE_DIR     = BASE_DIR

                _tg_module._get_api_file = lambda: API_CONFIG_PATH

                def _tg_lc(_p=API_CONFIG_PATH, _j=_json_tg2):

                    try: return _j.loads(_p.read_text(encoding="utf-8"))

                    except Exception: return {}

                _tg_module._load_config = _tg_lc


                if start_telegram_bot is not None:

                    _tg_started = start_telegram_bot()

                if _tg_started:

                    print(f"[Telegram] Bot activo. Token configurado.")

                else:

                    print(f"[Telegram] Bot NO iniciado (verifica el token).")

            else:

                print("[Telegram] Sin token configurado — bot desactivado.")

        except Exception as _e:

            print(f"[Telegram] Error al iniciar: {_e}")

    elif start_telegram_bot is not None:

        try:

            start_telegram_bot()

        except Exception as _e:

            print(f"[Telegram] No se pudo iniciar el bot: {_e}")


    # Iniciar el bot de Telegram de Ventas/Comercial en segundo plano (si hay token configurado)

    if start_telegram_sales_bot is not None:

        try:

            start_telegram_sales_bot()

        except Exception as _e:

            print(f"[Telegram Sales Bot] No se pudo iniciar el bot comercial: {_e}")


    # La configuración de las API keys se hace desde el panel de ajustes dentro

    # de la app, así que ya no se muestra la ventana de "Configuración Inicial".


    ui = CYRAUI("face.png")


    # --- Global Hotkeys (Win32 Low-Level Keyboard Hook) ---

    def _play_feedback(activate: bool):

        try:

            import winsound

            if activate:

                winsound.Beep(800, 80)

                winsound.Beep(1200, 80)

            else:

                winsound.Beep(1200, 80)

                winsound.Beep(600, 80)

        except Exception:

            pass


    def on_toggle_mic():

        was_muted = ui.muted

        ui._toggle_mute()

        if was_muted:

            if hasattr(ui, "_CYRA_instance") and ui._CYRA_instance:

                ui._CYRA_instance._stop_requested.clear()

            ui.write_log("SYS: Micrófono ACTIVADO vía Ctrl+Space.")

            threading.Thread(target=_play_feedback, args=(True,), daemon=True).start()

        else:

            ui.write_log("SYS: Micrófono DESACTIVADO vía Ctrl+Space.")

            threading.Thread(target=_play_feedback, args=(False,), daemon=True).start()


    def on_interrupt_speech():

        if ui.on_stop_command:

            ui.on_stop_command()

            ui.write_log("SYS: CYRA interrumpido via Shift+Space.")

            try:

                import winsound

                threading.Thread(target=lambda: winsound.Beep(400, 100), daemon=True).start()

            except Exception:

                pass


    def setup_global_hotkeys():

        """Use RegisterHotKey - more reliable than low-level hooks."""

        import ctypes

        import ctypes.wintypes


        user32 = ctypes.windll.user32

        MOD_CONTROL = 0x0002

        MOD_SHIFT = 0x0004

        VK_SPACE = 0x20

        WM_HOTKEY = 0x0312

        HOTKEY_TOGGLE_MIC = 1

        HOTKEY_INTERRUPT = 2


        def hotkey_thread():

            if not user32.RegisterHotKey(None, HOTKEY_TOGGLE_MIC, MOD_CONTROL, VK_SPACE):

                print("[HOTKEY] No se pudo registrar Ctrl+Space")

            if not user32.RegisterHotKey(None, HOTKEY_INTERRUPT, MOD_SHIFT, VK_SPACE):

                print("[HOTKEY] No se pudo registrar Shift+Space")

            print("[HOTKEY] Global hotkeys activos: Ctrl+Space (mic) | Shift+Space (interrupt)")

            msg = ctypes.wintypes.MSG()

            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) != 0:

                if msg.message == WM_HOTKEY:

                    if msg.wParam == HOTKEY_TOGGLE_MIC:

                        threading.Thread(target=on_toggle_mic, daemon=True).start()

                    elif msg.wParam == HOTKEY_INTERRUPT:

                        threading.Thread(target=on_interrupt_speech, daemon=True).start()


        threading.Thread(target=hotkey_thread, daemon=True).start()


    try:

        setup_global_hotkeys()

    except Exception as e:

        print(f"[HOTKEY] Setup failed: {e}")


    def runner():

        ui.wait_for_api_key()

        CYRA = CYRALive(ui)

        ui._CYRA_instance = CYRA

        try:

            asyncio.run(CYRA.run())

        except KeyboardInterrupt:

            print("\nApagando...")


    threading.Thread(target=runner, daemon=True).start()


    # Watchdog: monitor window handle — if it disappears, force-kill immediately.

    # This bypasses pywebview's slow shutdown that causes deadlocks.

    def _window_watchdog():

        import time

        import ctypes

        time.sleep(4)  # Wait for window to be created

        user32 = ctypes.windll.user32

        while True:

            time.sleep(0.5)

            if ui._window is None:

                try:
                    from core.logger import log_shutdown
                    log_shutdown("Watchdog: ui._window is None")
                except Exception:
                    pass

                os._exit(0)

            # Check if the native window handle is still valid

            try:

                hwnd = ui._window._hwnd if hasattr(ui._window, '_hwnd') else None

                if hwnd is None:

                    hwnd = getattr(ui._window, 'hwnd', None)

                if hwnd and not user32.IsWindow(hwnd):

                    try:
                        from core.logger import log_shutdown
                        log_shutdown(f"Watchdog: HWND {hwnd} no es una ventana válida (IsWindow=False)")
                    except Exception:
                        pass

                    os._exit(0)

            except Exception:

                pass

            # Also check the _shutting_down flag from ui.py

            try:

                from ui.ui import _shutting_down

                if _shutting_down:

                    time.sleep(0.2)

                    try:
                        from core.logger import log_shutdown
                        log_shutdown("Watchdog: _shutting_down es True")
                    except Exception:
                        pass

                    os._exit(0)

            except Exception:

                pass


    threading.Thread(target=_window_watchdog, daemon=True).start()

    ui.root.mainloop()


if __name__ == "__main__":

    try:
        main()
    except Exception as _fatal_exc:
        try:
            from core.logger import log_error
            log_error("Fatal Crash en main()", _fatal_exc)
        except Exception:
            pass
        raise
