"""Planes comerciales locales de CYRA y funciones que desbloquea cada uno.

Hay 3 tipos de usuario: Free, Professional y Enterprise.
"""

from __future__ import annotations

# ---------------------------------------------------------------------------
# Features disponibles en la app. Cada botón / capacidad se identifica por una
# clave estable. El frontend usa el mapa FEATURE_TO_SIDEBAR para ocultar los
# botones que el plan no incluye.
# ---------------------------------------------------------------------------
ALL_FEATURES = {
    "chat",            # chat con Cyra (base, siempre disponible)
    "open_app",        # abrir aplicaciones
    "tasks",           # SOLO tareas (pendientes / listo)
    "reminders",       # recordatorios y alarmas
    "documents",       # creación de documentos
    "spotify",         # control de Spotify
    "weather",         # Widget del clima
    "news",            # noticias en vivo
    "youtube",         # YouTube, radios y streaming del centro multimedia
    "google",          # herramientas de Google (Gmail / Drive / Calendar)
    "github",          # repositorios, ramas, commits y pull requests
    "telegram",        # bot de Telegram
    "vision",          # visión / análisis de pantalla y cámara
    "code",            # asistente de programación / dev agent
    "sales",           # sistema de ventas, pedidos, stock y ARCA
    "settings",        # configuración (siempre disponible)
    "local_voice",     # conversación con voz local/del sistema
    "local_models",    # Ollama y proveedores aportados por el usuario
    "obsidian",        # segundo cerebro
    "browser",         # navegación web autorizada
    "image_generation",# ComfyUI local
    "agents",          # agentes visibles y coordinación
    "building",        # navegación por el Edificio Cognitivo
    "building_editor", # decoración de pisos y oficinas
    "hermes",          # agentes tercerizados
    "instagram_drafts",# campañas y borradores
    "instagram_publish",# publicación oficial aprobada
    "mobile_companion",# teléfono vinculado al escritorio
    "whatsapp",        # conector empresarial
    "cybersecurity",   # departamento defensivo
    "admin_policies",  # políticas y administración organizacional
}

# Qué features incluye cada plan.
PLAN_FEATURES: dict[str, set[str]] = {
    "Free": {
        "chat", "open_app", "tasks", "reminders", "weather", "news", "youtube",
        "google", "telegram", "settings", "local_voice", "vision", "agents", "hermes",
    },
    "Professional": {
        "chat", "open_app", "tasks", "reminders", "documents", "spotify", "weather",
        "news", "youtube", "google", "telegram", "github", "code", "sales", "settings", "local_voice",
        "local_models", "obsidian", "browser", "image_generation", "agents", "building",
        "instagram_drafts", "mobile_companion", "vision", "hermes",
    },
    "Enterprise": set(ALL_FEATURES),
}

# Nombre "bonito" de cada plan para mostrar en la interfaz.
PLAN_DISPLAY = {
    "Free": "Gratuita",
    "Professional": "Profesional",
    "Enterprise": "Empresa",
}

# Mapa de feature -> ids de botones de la barra lateral (assets/interfaz.html).
# El frontend oculta los botones cuyas features no estén en el plan del usuario.
FEATURE_TO_SIDEBAR: dict[str, list[str]] = {
    "tasks":     ["btnTareasSidebar"],
    "reminders": ["btnRecordatoriosSidebar", "btnAlarmaSidebar"],
    "spotify":   ["btnSpotifySidebar"],
    "sales":     ["btnVentasSidebar"],
    "news":      ["btnNoticiasSidebar"],
    "youtube":   ["btnMediaCenter"],
    "weather":   ["btnClimaSidebar"],
    "google":    ["btnGoogle"],
    "telegram":  ["btnTelegramIconSidebar"],
    "github":    ["btnGithubSidebar"],
}


# ---------------------------------------------------------------------------
# Mapa de HERRAMIENTA (tool que ejecuta Cyra) -> feature requerida.
# Se usa para bloquear en el BACKEND la ejecución de acciones que el plan del
# usuario no incluye, sin importar si las pide por voz o por chat.
#
# Regla: toda herramienta debe aparecer en este mapa o en PUBLIC_TOOLS.
# Cualquier nombre desconocido se bloquea hasta declarar su permiso.
# ---------------------------------------------------------------------------
TOOL_TO_FEATURE: dict[str, str] = {
    # --- Aplicaciones, escritorio y sistema ---
    "open_app":          "open_app",
    "app_control":       "open_app",
    "desktop_control":   "open_app",
    "computer_control":  "open_app",
    "game_updater":      "open_app",
    "native_ui":         "open_app",
    "CYRA_ui_control":   "open_app",
    "computer_settings": "settings",
    "windows_settings":  "settings",
    "accessibility":     "settings",
    "screen_reader":     "settings",
    "accessibility_overlay": "settings",
    "rgb_control":        "settings",
    "tareas":            "tasks",
    "goals":             "tasks",
    "rules_engine":      "agents",
    # --- Recordatorios y alarmas ---
    "recordatorios":     "reminders",
    "reminder":          "reminders",
    "scheduler":         "reminders",
    "google_calendar":   "reminders",

    # --- Herramientas de Google (Gmail / Drive / Calendar) ---
    "gmail_control":     "google",
    "google_drive":      "google",
    "google_maps":       "google",
    "send_message":      "telegram",
    "send_telegram_message": "telegram",

    # --- GitHub ---
    "git_control":       "github",

    # --- Telegram ---
    # (el bot de Telegram se inicia aparte; aquí solo la tool si existiera)

    # --- Noticias ---
    "noticias":          "news",
    "morning_brief":     "news",

    # --- Centro multimedia ---
    "youtube_video":        "youtube",
    "media_center_control": "youtube",
    "spotify_control":      "spotify",

    # --- Clima ---
    "weather_report":    "weather",

    # --- Visión / análisis de pantalla y cámara ---
    "screen_process":    "vision",
    "screen_vision":     "vision",
    "vision_guardian":   "vision",
    "camera_vision":     "vision",
    "register_face":     "vision",
    "identify_user":     "vision",
    "screensaver_guard": "vision",

    # --- Navegación web y accesos autenticados ---
    "web_search":        "browser",
    "agent_reach":       "browser",
    "browser_control":   "browser",
    "visual_click":      "browser",
    "flight_finder":     "browser",
    "web_navigator":     "browser",
    "web_navigator_v2":  "browser",
    "navigate_browser":  "browser",
    "web_browser":       "browser",

    # --- WhatsApp ---
    "whatsapp":             "whatsapp",
    "whatsapp_send_audio":  "whatsapp",

    # --- Modelos locales, proveedores y Hermes ---
    "openrouter_agent":  "local_models",
    "ollama_cognitive":  "local_models",
    "ollama_coder":      "local_models",
    "ollama_reasoner":   "local_models",
    "cyra_prompt_mode":  "local_models",
    "hermes_coordinator_voice": "hermes",

    # --- Segundo Cerebro / conocimiento persistente ---
    "knowledge_base":      "obsidian",
    "save_memory":         "obsidian",
    "query_document_pdf":  "obsidian",
    "memory_manager":      "obsidian",

    # --- Agentes, medios sociales e imágenes ---
    "agent_task":        "agents",
    "company_agents":    "building",
    "hermes3d_map":      "agents",
    "social_media":      "instagram_drafts",
    "create_instagram_campaign": "instagram_drafts",
    "tiktok_analyzer":   "instagram_drafts",
    "image_generation":  "image_generation",

    # --- Programación / dev agent ---
    "code_helper":       "code",
    "dev_agent":         "code",
    "codebase":          "code",
    "terminal_agent":    "code",
    "auto_programmer":   "code",
    "tool_creator":      "code",
    "self_edit":         "code",
    "skills_control":    "code",

    # --- Documentos y archivos ---
    "file_controller":          "documents",
    "file_processor":           "documents",
    "document_creator":         "documents",
    "create_and_show_document": "documents",
    "extract_pdf_text":         "documents",

    # --- Empresa, ventas y seguridad ---
    "sales_manager":      "sales",
    "stock_control":      "sales",
    "arca_invoice":       "sales",
    "billingpro":         "sales",
    "smart_home":         "admin_policies",
    "system_monitor":     "cybersecurity",
    "rea_control":        "cybersecurity",
    "micro_movement_control": "vision",
    "license_manager":    "admin_policies",

    # --- Correo: operaciones masivas con permiso explicito ---
    "clear_spam":               "google",
    "bulk_clear_spam":          "google",
    "bulk_clear_promotions":    "google",
    "bulk_clear_notifications": "google",

    # --- Huérfanas resueltas (Fase 0 de migración) ---
    # Estaban declaradas pero sin feature; se registran para que funcionen.
    "proactive_automation":   "tasks",
    "unified_communications": "telegram",
    "smart_file_organizer":   "documents",
    "contextual_control":     "open_app",
    "context_mode_v2":        "chat",
    "study_srs_v2":           "chat",
    "exterior_status_v2":     "chat",
    "a2a_dispatch_v2":        "building",
}


# Lista cerrada de operaciones internas del nucleo. Una herramienta que no
# aparezca aqui ni en TOOL_TO_FEATURE se considera no autorizada.
PUBLIC_TOOLS: set[str] = {
    "shutdown_CYRA",
    "sleep_mode",
    "switch_skill",
    "user_profile",
    "conversor_moneda",
    "conversor_dolar_blue",
    "get_current_time",
    "consultar_tablon_preguntas",
}


def feature_for_tool(tool_name: str | None) -> str | None:
    """Devuelve la feature requerida por una tool, o None si es de acceso libre."""
    if not tool_name:
        return None
    return TOOL_TO_FEATURE.get(tool_name)


def tool_allowed(plan: str | None, tool_name: str | None) -> bool:
    """Indica si el plan del usuario puede ejecutar la tool dada.

    Las tools no registradas se bloquean para evitar elevar permisos por error.
    """
    if not tool_name:
        return False
    if tool_name in PUBLIC_TOOLS:
        return True
    feature = feature_for_tool(tool_name)
    if feature is None:
        return False
    if feature in PLAN_FEATURES[normalize_plan(plan)]:
        return True
    # Los complementos comprados se sincronizan desde el portal y permiten su
    # feature aunque el plan base sea Free.
    try:
        from config.session import load_session
        session = load_session() or {}
        return feature in {str(value) for value in session.get("moduleFeatures", [])}
    except Exception:
        return False


def normalize_plan(plan: str | None) -> str:
    """Normaliza el nombre del plan a uno conocido. Por defecto 'Free'."""
    aliases = {
        "free": "Free", "gratuita": "Free", "gratuito": "Free",
        "professional": "Professional", "profesional": "Professional", "pro": "Professional",
        "enterprise": "Enterprise", "empresa": "Enterprise", "business": "Enterprise",
        "premium": "Enterprise", "lifetime": "Enterprise", "premium de por vida": "Enterprise",
    }
    return aliases.get(str(plan or "").strip().lower(), "Free")


def features_for_plan(plan: str | None) -> list[str]:
    """Devuelve la lista de features habilitadas para el plan dado."""
    return sorted(PLAN_FEATURES[normalize_plan(plan)])


def plan_display_name(plan: str | None) -> str:
    """Devuelve el nombre legible del plan."""
    return PLAN_DISPLAY[normalize_plan(plan)]


def has_feature(plan: str | None, feature: str) -> bool:
    """Indica si un plan incluye una feature concreta."""
    return feature in PLAN_FEATURES[normalize_plan(plan)]


def sidebar_hidden_ids(plan: str | None) -> list[str]:
    """Devuelve los ids de botones de la barra lateral que deben ocultarse
    para el plan dado (features que el plan NO incluye)."""
    enabled = PLAN_FEATURES[normalize_plan(plan)]
    hidden: list[str] = []
    for feature, ids in FEATURE_TO_SIDEBAR.items():
        if feature not in enabled:
            hidden.extend(ids)
    return hidden


# Nombre legible de cada feature, para los mensajes de "función no incluida".
FEATURE_DISPLAY = {
    "reminders": "recordatorios y alarmas",
    "google":    "las herramientas de Google (Gmail, Drive, Calendar)",
    "github":    "la integración con GitHub",
    "telegram":  "el bot de Telegram",
    "news":      "las noticias en vivo",
    "weather":   "el panel del clima",
    "vision":    "el análisis de pantalla y cámara",
    "code":      "el asistente de programación",
}


def upgrade_message(tool_name: str | None) -> str:
    """Mensaje que dice CYRA cuando el plan no permite ejecutar una tool."""
    feature = feature_for_tool(tool_name)
    if feature is None and tool_name not in PUBLIC_TOOLS:
        return "Esta herramienta no esta registrada ni autorizada en CYRA."
    nombre = FEATURE_DISPLAY.get(feature, "esta función") if feature else "esta función"
    return (
        f"La función «{nombre.capitalize()}» no está incluida en CYRA Free. "
        "Necesita el plan Profesional o Empresa (disponible desde https://cyra.com.ar "
        "y mediante repositorio privado e instalador comercial CYRA Pro) para utilizarla."
    )


def all_sidebar_ids() -> list[str]:
    """Devuelve TODOS los ids de botones que pueden ocultarse por plan.
    El frontend los muestra primero y luego oculta solo los del plan, de modo
    que al subir de plan (p. ej. Free -> Premium) reaparezcan los botones."""
    ids: list[str] = []
    for _feature, feature_ids in FEATURE_TO_SIDEBAR.items():
        ids.extend(feature_ids)
    return ids


PLAN_CATALOG = {
    "Free": {
        "title": "Gratuita", "tagline": "CYRA esencial, local y sin costo obligatorio",
        "highlights": ["Chat y voz Gemini con Kore", "Tareas, recordatorios y alarmas", "Noticias y YouTube", "Google y Telegram"],
    },
    "Professional": {
        "title": "Profesional", "tagline": "Productividad, creación y conocimiento personal (repositorio privado / comercial)",
        "highlights": ["Todo lo de Gratuita", "Documentos, web y segundo cerebro", "ComfyUI e Instagram en borrador", "Edificio y agentes internos", "Compañero móvil y acceso al repositorio privado Pro"],
    },
    "Enterprise": {
        "title": "Empresa", "tagline": "Organización completa gobernada por agentes",
        "highlights": ["Todo lo de Profesional", "Hermes tercerizado", "Editor de oficinas y departamentos", "Campañas y publicación aprobada", "WhatsApp, ciberseguridad y políticas"],
    },
}


def plan_catalog() -> dict:
    """Catálogo no secreto que CYRA y la interfaz pueden explicar al usuario."""
    return {
        plan: {**PLAN_CATALOG[plan], "features": sorted(features)}
        for plan, features in PLAN_FEATURES.items()
    }
