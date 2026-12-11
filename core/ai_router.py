# -*- coding: utf-8 -*-
"""
ai_router.py — Router Multi-Modelo de IA para CYRA.

Permite seleccionar el mejor modelo de IA según el tipo de tarea,
o usar el modelo preferido por el usuario. Soporta:
  - OpenRouter (Gemini, Claude, GPT-4o, DeepSeek, etc.)
  - Ollama local (modelos privados, sin API key)
  - Groq (ultra-rápido, gratuito con límites)
  - Anthropic directo (si el usuario tiene API key propia)

El usuario puede configurar el modelo desde el Dashboard.
"""
import json
import urllib.request
import urllib.error
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
CONFIG_FILE = BASE_DIR / "config" / "cyra_config.json"

# ─────────────────────────────────────────────
# Catálogo de modelos disponibles
# ─────────────────────────────────────────────
AVAILABLE_MODELS = {
    # Google Gemini directo
    "gemini-flash":     {"provider": "gemini",     "model_id": "gemini-3.8-flash",               "display": "Gemini 3.8 Flash (Google)"},
    "gemini-flash-lite":{"provider": "gemini",     "model_id": "gemini-3.5-flash-lite",          "display": "Gemini 3.5 Flash Lite (Google)"},
    # Via OpenRouter
    "openrouter-gemini-flash": {"provider": "openrouter", "model_id": "google/gemini-3.8-flash", "display": "Gemini 3.8 Flash (OpenRouter)"},
    "gemini-pro":       {"provider": "openrouter", "model_id": "google/gemini-3.1-pro-preview",    "display": "Gemini 3.1 Pro"},
    "claude-sonnet":    {"provider": "openrouter", "model_id": "anthropic/claude-sonnet-4-5",      "display": "Claude Sonnet 4.5"},
    "claude-haiku":     {"provider": "openrouter", "model_id": "anthropic/claude-haiku-3-5",       "display": "Claude Haiku 3.5"},
    "gpt-4o":           {"provider": "openrouter", "model_id": "openai/gpt-4o",                    "display": "GPT-4o"},
    "gpt-4o-mini":      {"provider": "openrouter", "model_id": "openai/gpt-4o-mini",               "display": "GPT-4o Mini"},
    "deepseek-r1":      {"provider": "openrouter", "model_id": "deepseek/deepseek-r1",             "display": "DeepSeek R1"},
    "llama-maverick":   {"provider": "openrouter", "model_id": "meta-llama/llama-4-maverick",      "display": "Llama 4 Maverick"},
    # Via Groq (ultra-rápido)
    "groq-llama":       {"provider": "groq",       "model_id": "llama-3.3-70b-versatile",         "display": "Groq Llama 3.3 70B"},
    "groq-mixtral":     {"provider": "groq",       "model_id": "mixtral-8x7b-32768",               "display": "Groq Mixtral 8x7B"},
    # Locales via Ollama
    "ollama-cognitive": {"provider": "ollama",     "model_id": None,  "config_key": "ollama_model_cognitive", "display": "Ollama Cognitivo (local)"},
    "ollama-coder":     {"provider": "ollama",     "model_id": None,  "config_key": "ollama_model_coder",     "display": "Ollama Coder (local)"},
    "ollama-reasoner":  {"provider": "ollama",     "model_id": None,  "config_key": "ollama_model_reasoner",  "display": "Ollama Razonador (local)"},
}

# Routing automático por tipo de tarea.
# NOTA: los valores por defecto aquí son el ÚLTIMO recurso cuando
# cyra_config.json → task_routing no tiene entrada para el tipo.
# El modelo de CHAT se configura desde la UI (ya no está hardcodeado).
TASK_ROUTING = {
    "code":        "ollama-coder",
    "reasoning":   "ollama-reasoner",
    "creative":    "claude-sonnet",
    "fast":        "gemini-flash-lite",
    "analysis":    "gemini-pro",
    "chat":        "gemini-flash",
    "document":    "gemini-pro",
    "translation": "gemini-flash-lite",
}


API_KEYS_FILE = BASE_DIR / "config" / "api_keys.json"

def _get_config() -> dict:
    """Lee la configuración combinada de CYRA dando prioridad a cyra_config.json y ConfigRegistry."""
    cfg = {}
    if API_KEYS_FILE.exists():
        try:
            cfg.update(json.loads(API_KEYS_FILE.read_text(encoding="utf-8")))
        except Exception:
            pass
    if CONFIG_FILE.exists():
        try:
            cyra_data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
            if isinstance(cyra_data, dict):
                for k, v in cyra_data.items():
                    if k.endswith("_api_key") and not str(v or "").strip():
                        continue
                    cfg[k] = v
        except Exception:
            pass

    # Integración con ConfigRegistry (claves cifradas en api_keys.enc)
    try:
        from core.config_registry import get_registry
        reg = get_registry()
        secret_keys = (
            "gemini_api_key", "groq_api_key", "openrouter_api_key",
            "openai_api_key", "anthropic_api_key", "deepseek_api_key",
        )
        for sk in secret_keys:
            if not str(cfg.get(sk) or "").strip():
                val = reg.get_secret(sk) or reg.get(sk)
                if val:
                    cfg[sk] = str(val).strip()
    except Exception:
        pass

    try:
        from config.license_manager import installed_plan
        if installed_plan() == "Free":
            gemini_key = cfg.get("gemini_api_key", "")
            cfg = {
                "gemini_api_key": gemini_key,
                "default_ai_model": "gemini-flash",
                "auto_model_routing": False,
                "task_routing": {},
            }
    except Exception:
        pass
    return cfg


def get_available_models() -> list[dict]:
    """
    Retorna la lista de modelos disponibles con su estado.
    Útil para el panel de configuración del Dashboard.
    """
    try:
        from core.model_catalog import list_models
        catalog = list_models()
        if catalog:
            return [
                {
                    "id": item["id"],
                    "display": item["display_name"],
                    "provider": item["provider"],
                    "available": item["available"],
                    "reason": item.get("last_error", ""),
                    "status": item["status"],
                    "free_tier": item["free_tier"],
                    "is_local": item["is_local"],
                    "capability": item["capability"],
                    "latency_ms": item["latency_ms"],
                }
                for item in catalog
            ]
    except Exception:
        pass
    cfg = _get_config()
    models = []
    for key, info in AVAILABLE_MODELS.items():
        entry = {
            "id": key,
            "display": info["display"],
            "provider": info["provider"],
            "available": True
        }
        prov = info["provider"]
        if prov == "gemini" and not cfg.get("gemini_api_key"):
            entry["available"] = False
            entry["reason"] = "Requiere Gemini API Key"
        elif prov == "openrouter" and not cfg.get("openrouter_api_key"):
            entry["available"] = False
            entry["reason"] = "Requiere OpenRouter API Key"
        elif prov == "groq" and not cfg.get("groq_api_key"):
            entry["available"] = False
            entry["reason"] = "Requiere Groq API Key"
        elif prov == "openai" and not cfg.get("openai_api_key") and not cfg.get("openrouter_api_key"):
            entry["available"] = False
            entry["reason"] = "Requiere OpenAI o OpenRouter Key"
        elif prov == "anthropic" and not cfg.get("anthropic_api_key") and not cfg.get("openrouter_api_key"):
            entry["available"] = False
            entry["reason"] = "Requiere Anthropic u OpenRouter Key"
        elif prov == "deepseek" and not cfg.get("deepseek_api_key") and not cfg.get("openrouter_api_key"):
            entry["available"] = False
            entry["reason"] = "Requiere DeepSeek u OpenRouter Key"
        elif prov == "ollama":
            ollama_url = cfg.get("ollama_url", "http://localhost:11434")
            try:
                req = urllib.request.Request(f"{ollama_url}/api/tags", method="GET")
                with urllib.request.urlopen(req, timeout=2):
                    pass
            except Exception:
                entry["available"] = False
                entry["reason"] = "Ollama no está corriendo"
        models.append(entry)
    return models


def route_request(
    query: str,
    task_type: str = "chat",
    model_override: str = None,
    system_prompt: str = None,
    max_tokens: int = 1200,
    include_personality: bool = True,
) -> str:
    """
    Enruta una petición al mejor modelo disponible y baja por una cadena
    priorizada cuando uno falla. Jamás devuelve un mensaje en blanco o una
    excusa de proveedor: siempre intenta el siguiente candidato.
    """
    try:
        from core.personality_manager import get_personality_prompt
        pers = get_personality_prompt() if include_personality else ""
        if pers:
            if not system_prompt:
                system_prompt = pers
            elif pers not in system_prompt:
                system_prompt = f"{system_prompt}\n\n{pers}"
    except Exception:
        pass

    cfg = _get_config()
    custom_routing = cfg.get("task_routing", {}) or {}

    # 1. Resolver preferido (override > custom > default > legacy)
    preferred = (
        model_override
        or custom_routing.get(task_type)
        or cfg.get("default_ai_model")
        or TASK_ROUTING.get(task_type, "gemini-flash")
    )

    # 2. Resolver candidato preferido (usando helper directo que entiende proveedores de chat y compuestos)
    preferred_candidate: dict | None = _resolve_candidate(preferred, cfg, task_type)
    if preferred_candidate is None:
        try:
            from core.model_catalog import get_model
            selected = get_model(preferred)
            if selected and selected.get("available"):
                preferred_candidate = selected
        except Exception:
            pass
    if preferred_candidate is None and preferred in AVAILABLE_MODELS:
        legacy = AVAILABLE_MODELS[preferred]
        preferred_candidate = {
            "id": preferred, "provider": legacy["provider"],
            "model_name": legacy.get("model_id"), "legacy": legacy,
            "available": True, "free_tier": False, "is_local": False, "score": 50,
            "source": "builtin-legacy",
        }

    # 3. Construir la cadena priorizada
    chain = select_fallback_chain(cfg, task_type)
    if preferred_candidate and preferred_candidate.get("available"):
        cand_key = f"{preferred_candidate.get('provider')}::{preferred_candidate.get('model_name')}"
        chain = [preferred_candidate] + [c for c in chain if f"{c.get('provider')}::{c.get('model_name')}" != cand_key]

    if not chain:
        try:
            from core.harness_bridge import delegate_to_harness
            harness_result = delegate_to_harness(
                query,
                {"task_type": task_type, "system_prompt": system_prompt or {}, "errors": ["cadena de modelos vacía"]},
                mode="fallback",
                allow_mutations=False,
            )
            if harness_result.get("ok") and harness_result.get("text"):
                return str(harness_result["text"])
        except Exception:
            pass
        return (
            "No hay modelos disponibles en este momento. Configure Ollama, "
            "Gemini o un proveedor compatible OpenRouter en Ajustes."
        )

    # 4. Si el usuario forzó modelo (model_override), respetar la cadena
    #    corta: probamos sólo el preferido y bajamos si falla.
    auto_routing = cfg.get("auto_model_routing", True) and not model_override

    errors: list[str] = []
    for candidate in chain:
        try:
            response = _call_catalog_model(candidate, query, system_prompt, max_tokens, cfg)
        except Exception as exc:
            errors.append(f"{candidate.get('display_name') or candidate.get('id')}: {exc}")
            continue
        if response and not _is_model_error(response):
            return response
        if response:
            errors.append(f"{candidate.get('display_name') or candidate.get('id')}: {response[:160]}")
        if not auto_routing and not model_override:
            break
        if model_override:
            break

    # 5. Último recurso: DeepSeek Harness (una tarea aislada, sin mutaciones).
    # Se ejecuta solo después de agotar la cadena normal y respeta los bloqueos
    # de acciones sensibles definidos por el puente.
    try:
        from core.harness_bridge import delegate_to_harness
        harness_result = delegate_to_harness(
            query,
            {"task_type": task_type, "system_prompt": system_prompt or "", "errors": errors[:3]},
            mode="fallback",
            allow_mutations=False,
        )
        if harness_result.get("ok") and harness_result.get("text"):
            _try_write_log("[ai_router] Tarea completada por DeepSeek Harness como fallback")
            return str(harness_result["text"])
        if harness_result.get("error"):
            errors.append(f"DeepSeek Harness: {harness_result['error']}")
    except Exception as exc:
        errors.append(f"DeepSeek Harness: {exc}")

    # 6. Diagnóstico final
    _try_write_log(
        f"[ai_router] Sin respuesta útil. Candidatos intentados: "
        f"{[c.get('id') for c in chain]}. Errores: {errors[:3]}"
    )
    unique = sorted({e.split(':', 1)[0] for e in errors if e})
    if unique:
        return (
            "No pude completar la tarea con los modelos configurados. "
            f"Modelos sin respuesta útil: {', '.join(unique)}. "
            "Revise Acerca de → Motor de IA para ver el estado de cada uno."
        )
    return "No pude completar la tarea con los modelos configurados."


def _resolve_openrouter_endpoint(cfg: dict) -> dict | None:
    """Resuelve el endpoint real de OpenRouter para CYRA.

    El "OpenRouter" que CYRA utiliza es el router local (9ROUUTER / OmniRoute)
    hablando contra ``http://localhost:20128/v1`` o el endpoint declarado en
    ``custom_model_providers`` o en ``omniroute``. Devuelve un dict con
    ``base_url`` y ``api_key`` listo para reutilizar, o ``None`` si ningún
    proveedor openrouter-compatible está disponible.
    """
    if not cfg:
        return None

    # 1. Proveedor custom con id legible "openrouter", "9rouuter", "9router",
    #    "omniroute" (los nombres que el usuario haya puesto).
    for provider in cfg.get("custom_model_providers", []) or []:
        if not isinstance(provider, dict):
            continue
        if not provider.get("enabled", True):
            continue
        pid = str(provider.get("id") or "").strip().lower()
        name = str(provider.get("name") or "").strip().lower()
        if pid in {"openrouter", "9rouuter", "9router", "omniroute"} or \
           any(token in name for token in ("9rouuter", "9router", "omniroute", "openrouter")):
            base = str(provider.get("base_url") or "").rstrip("/")
            api_key = str(provider.get("api_key") or "").strip()
            if base:
                return {
                    "name": provider.get("name") or pid or "OpenRouter-compatible",
                    "base_url": base,
                    "api_key": api_key,
                    "free_tier": bool(provider.get("free_tier", False)),
                    "is_local": bool(provider.get("is_local", True)),
                    "capability": int(provider.get("capability") or 7),
                    "source": "custom",
                }

    # 2. Sección ``omniroute`` en cyra_config.json.
    omni_cfg = cfg.get("omniroute")
    if isinstance(omni_cfg, dict) and omni_cfg.get("enabled", True):
        base = str(omni_cfg.get("url") or "http://localhost:20128").rstrip("/")
        api_key = str(omni_cfg.get("api_key") or "").strip()
        if not api_key:
            try:
                from core.omniroute_auth import get_omniroute_token
                api_key = str(get_omniroute_token() or "").strip()
            except Exception:
                api_key = ""
        if base:
            return {
                "name": "OpenRouter-compatible (OmniRoute local)",
                "base_url": base if base.endswith("/v1") else base + "/v1",
                "api_key": api_key,
                "free_tier": bool(omni_cfg.get("free_tier", True)),
                "is_local": True,
                "capability": 7,
                "source": "omniroute",
            }

    # 3. Token de Windows Credentials como último recurso (servidor local).
    try:
        from core.omniroute_auth import get_omniroute_token
        token = str(get_omniroute_token() or "").strip()
    except Exception:
        token = ""
    if token:
        return {
            "name": "OpenRouter-compatible (Windows Credentials)",
            "base_url": "http://localhost:20128/v1",
            "api_key": token,
            "free_tier": True,
            "is_local": True,
            "capability": 7,
            "source": "credentials",
        }

    return None


def _resolve_candidate(preferred_id: str | None, cfg: dict, task_type: str = "") -> dict | None:
    """Resuelve un id de modelo o configuración de proveedor a un candidato ejecutable.

    Soporta:
      - Para task_type == 'chat': lee chat_model_provider y chat_model_name de cfg/cyra_config.json.
      - Strings compuestos: 'groq::<model>', 'gemini::<model>', 'ollama::<model>', 'custom::<pid>::<model>'
      - Proveedores estándar: '9rouuter', 'omniroute', 'openrouter-local'
      - Identificadores directos de catálogo: 'gemini-flash', 'groq-llama', etc.
    """
    cfg = cfg or {}
    provider_id = ""
    model_name = ""

    if task_type == "chat":
        # Prioridad a la elección explícita de chat del usuario en cyra_config.json
        cyra_prov = str(cfg.get("chat_model_provider") or "").strip().lower()
        cyra_mod  = str(cfg.get("chat_model_name") or "").strip()
        if cyra_prov:
            provider_id = cyra_prov
            model_name  = cyra_mod

    if not provider_id and preferred_id:
        pref = str(preferred_id).strip()
        if pref.startswith("custom::"):
            parts = pref.split("::")
            if len(parts) >= 3:
                provider_id = parts[1].lower()
                model_name  = parts[2]
            elif len(parts) == 2:
                provider_id = parts[1].lower()
        elif "::" in pref:
            parts = pref.split("::", 1)
            provider_id = parts[0].lower()
            model_name  = parts[1]
        elif pref in ("9rouuter", "9router", "omniroute", "openrouter-local"):
            provider_id = "9rouuter"
        elif pref in ("gemini", "gemini-flash", "gemini-pro"):
            provider_id = "gemini"
            if pref == "gemini-flash" and not model_name:
                model_name = "gemini-3.8-flash"
        elif pref in ("groq", "groq-llama", "groq-mixtral"):
            provider_id = "groq"
            if pref == "groq-llama" and not model_name:
                model_name = "llama-3.3-70b-versatile"
            elif pref == "groq-mixtral" and not model_name:
                model_name = "mixtral-8x7b-32768"
        elif pref.startswith("ollama"):
            provider_id = "ollama"

    if not provider_id:
        return None

    if provider_id in ("9rouuter", "9router", "omniroute", "openrouter-local", "openrouter"):
        endpoint = _resolve_openrouter_endpoint(cfg)
        mname = model_name or "auto-free"
        if endpoint:
            return {
                "id": f"9rouuter::{mname}",
                "provider": "openrouter",
                "model_name": mname,
                "display_name": f"{endpoint.get('name', '9ROUUTER')} ({mname})",
                "available": True,
                "free_tier": endpoint.get("free_tier", True),
                "is_local": endpoint.get("is_local", True),
                "capability": endpoint.get("capability", 8),
                "score": 100,
                "source": "9rouuter",
                "base_url": endpoint["base_url"],
                "api_key": endpoint["api_key"],
                "endpoint": endpoint,
            }

    elif provider_id == "gemini":
        gemini_key = (cfg.get("gemini_api_key") or "").strip()
        mname = model_name or _resolve_gemini_model(cfg)
        return {
            "id": f"gemini::{mname}",
            "provider": "gemini",
            "model_name": mname,
            "display_name": f"Gemini ({mname})",
            "available": bool(gemini_key),
            "free_tier": True,
            "is_local": False,
            "capability": 9,
            "score": 100,
            "source": "gemini",
        }

    elif provider_id == "groq":
        groq_key = (cfg.get("groq_api_key") or "").strip()
        mname = model_name or "llama-3.3-70b-versatile"
        return {
            "id": f"groq::{mname}",
            "provider": "groq",
            "model_name": mname,
            "display_name": f"Groq ({mname})",
            "available": bool(groq_key),
            "free_tier": True,
            "is_local": False,
            "capability": 8,
            "score": 100,
            "source": "groq",
        }

    elif provider_id == "ollama":
        ollama_url = str(cfg.get("ollama_url") or "http://localhost:11434").rstrip("/")
        mname = model_name or str(cfg.get("ollama_model_cognitive") or "qwen3:8b")
        return {
            "id": f"ollama::{mname}",
            "provider": "ollama",
            "model_name": mname,
            "display_name": f"Ollama ({mname})",
            "available": True,
            "free_tier": True,
            "is_local": True,
            "capability": 7,
            "score": 80,
            "source": "ollama",
            "base_url": ollama_url,
        }

    else:
        for prov in cfg.get("custom_model_providers", []) or []:
            if isinstance(prov, dict) and str(prov.get("id") or prov.get("name") or "").strip().lower() == provider_id:
                base = str(prov.get("base_url") or "").rstrip("/")
                mname = model_name or "default"
                return {
                    "id": f"custom::{provider_id}::{mname}",
                    "provider": provider_id,
                    "model_name": mname,
                    "display_name": f"{prov.get('name') or provider_id} ({mname})",
                    "available": bool(base),
                    "free_tier": bool(prov.get("free_tier", False)),
                    "is_local": bool(prov.get("is_local", False)),
                    "capability": int(prov.get("capability") or 7),
                    "score": 100,
                    "source": "custom",
                    "base_url": base,
                    "api_key": str(prov.get("api_key") or ""),
                }

    try:
        from core.model_catalog import get_model
        cand = get_model(preferred_id)
        if cand and cand.get("available"):
            return cand
    except Exception:
        pass

    return None


def select_fallback_chain(cfg: dict, task_type: str = "chat") -> list[dict]:
    """Devuelve la cadena priorizada de modelos disponibles para una tarea.

    El orden sigue esta política:
        0. Proveedor / modelo configurado por el usuario para esta tarea (prioridad 1)
        1. Gemini directo (si tiene gemini_api_key)
        2. Groq ultra-rápido (si tiene groq_api_key)
        3. OpenRouter-compatible local (9ROUUTER / OmniRoute)
        4. Ollama local si está activo
        5. Proveedores personalizados configurados por el usuario
        6. Hermes si está habilitado
        7. OpenRouter.ai (cloud) sólo si tiene clave explícita
    """
    cfg = cfg or {}
    chain: list[dict] = []
    seen_keys: set[str] = set()

    def _add_candidate(c: dict | None) -> None:
        if not c or not c.get("available"):
            return
        key = f"{c.get('provider')}::{c.get('model_name')}"
        if key not in seen_keys:
            seen_keys.add(key)
            chain.append(c)

    # 0. Routing personalizado del usuario para esta tarea (prioridad absoluta)
    custom = cfg.get("task_routing", {}) or {}
    pref_id = custom.get(task_type)
    pref_cand = _resolve_candidate(pref_id, cfg, task_type)
    if pref_cand:
        _add_candidate(pref_cand)

    # 1. Gemini directo (si clave configurada)
    if str(cfg.get("gemini_api_key") or "").strip():
        gem_model = _resolve_gemini_model(cfg)
        _add_candidate({
            "id": f"gemini::{gem_model}",
            "provider": "gemini",
            "model_name": gem_model,
            "display_name": f"Gemini ({gem_model})",
            "available": True, "free_tier": True, "is_local": False,
            "capability": 9, "score": 95, "source": "builtin",
        })

    # 2. Groq (si clave configurada)
    if str(cfg.get("groq_api_key") or "").strip():
        _add_candidate({
            "id": "groq::llama-3.3-70b-versatile",
            "provider": "groq",
            "model_name": "llama-3.3-70b-versatile",
            "display_name": "Groq (Llama 3.3 70B)",
            "available": True, "free_tier": True, "is_local": False,
            "capability": 8, "score": 92, "source": "groq",
        })

    # 3. OpenRouter-compatible local (9ROUUTER / OmniRoute)
    endpoint = _resolve_openrouter_endpoint(cfg)
    if endpoint:
        default_model = endpoint.get("default_model") or (cfg.get("chat_model_name") if task_type == "chat" and cfg.get("chat_model_provider") in ("9rouuter", "omniroute") else None) or "auto-free"
        _add_candidate({
            "id": f"openrouter-local::{default_model}",
            "provider": "openrouter",
            "model_name": default_model,
            "display_name": f"{endpoint.get('name')} ({default_model})",
            "available": True, "free_tier": endpoint.get("free_tier", True),
            "is_local": endpoint.get("is_local", True),
            "capability": endpoint.get("capability", 7), "score": 90,
            "source": endpoint.get("source"),
            "base_url": endpoint["base_url"],
            "api_key": endpoint["api_key"],
            "endpoint": endpoint,
        })

    # 4. Ollama local si está activo
    try:
        import urllib.request
        ollama_url = str(cfg.get("ollama_url") or "http://localhost:11434").rstrip("/")
        req = urllib.request.Request(f"{ollama_url}/api/tags", method="GET")
        with urllib.request.urlopen(req, timeout=2):
            model_role = {
                "code": "ollama_model_coder",
                "reasoning": "ollama_model_reasoner",
                "creative": "ollama_model_cognitive",
            }.get(task_type, "ollama_model_cognitive")
            model_name = str(cfg.get(model_role) or "qwen3:8b").strip()
            _add_candidate({
                "id": f"ollama::{model_name}", "provider": "ollama",
                "model_name": model_name,
                "display_name": f"{model_name} (Ollama local)",
                "available": True, "free_tier": True, "is_local": True,
                "capability": 7, "score": 70, "source": "ollama",
                "base_url": ollama_url,
            })
    except Exception:
        pass

    # 5. Proveedores personalizados
    for prov in cfg.get("custom_model_providers", []) or []:
        if isinstance(prov, dict) and prov.get("enabled", True):
            base = str(prov.get("base_url") or "").rstrip("/")
            pid = str(prov.get("id") or prov.get("name") or "custom").strip()
            models = prov.get("models") or ["default"]
            mname = models[0] if isinstance(models, list) and models else "default"
            if isinstance(mname, dict):
                mname = mname.get("id") or mname.get("name") or "default"
            if base:
                _add_candidate({
                    "id": f"custom::{pid}::{mname}",
                    "provider": pid,
                    "model_name": str(mname),
                    "display_name": f"{prov.get('name') or pid} ({mname})",
                    "available": True,
                    "free_tier": bool(prov.get("free_tier", False)),
                    "is_local": bool(prov.get("is_local", False)),
                    "capability": int(prov.get("capability") or 7),
                    "score": 65,
                    "source": "custom",
                    "base_url": base,
                    "api_key": str(prov.get("api_key") or ""),
                })

    # 6. Hermes si está habilitado
    hermes_cfg = cfg.get("hermes_agent") or {}
    if isinstance(hermes_cfg, dict) and hermes_cfg.get("enabled"):
        try:
            from actions.hermes_connector import is_hermes_available
            if is_hermes_available():
                _add_candidate({
                    "id": "hermes::auto", "provider": "hermes",
                    "model_name": "auto",
                    "display_name": "Hermes (red local)",
                    "available": True, "free_tier": bool(hermes_cfg.get("free_tier", True)),
                    "is_local": True, "capability": 6, "score": 60,
                    "source": "hermes",
                })
        except Exception:
            pass

    # 7. OpenRouter.ai cloud SÓLO si tiene clave explícita
    openrouter_key = str(cfg.get("openrouter_api_key") or "").strip()
    if openrouter_key:
        _add_candidate({
            "id": "openrouter-cloud", "provider": "openrouter",
            "model_name": "google/gemini-3.8-flash",
            "display_name": "OpenRouter.ai (cloud) — último recurso",
            "available": True, "free_tier": False, "is_local": False,
            "capability": 9, "score": 50, "source": "cloud",
            "api_key": openrouter_key,
            "base_url": "https://openrouter.ai/api/v1",
        })

    return chain



def _try_write_log(message: str) -> None:
    try:
        from datetime import datetime as _dt
        from pathlib import Path as _P
        log_dir = BASE_DIR / "config"
        log_dir.mkdir(parents=True, exist_ok=True)
        with open(log_dir / "cyra_runtime.log", "a", encoding="utf-8", errors="replace") as _f:
            _f.write(f"[{_dt.now().strftime('%Y-%m-%d %H:%M:%S')}] {message}\n")
    except Exception:
        pass


def _is_model_error(response: str) -> bool:
    text = str(response or "").strip().lower()
    if not text:
        return True
    if text in {"proveedor_no_disponible", "modelo no reconocido", "no_soportado"}:
        return True
    return text.startswith((
        "error", "falta ", "ollama no", "hermes no", "modelo no", "proveedor ",
        "⚠️", "❌", "error conectando", "no se pudo",
    )) or ("openrouter" in text and ("falta" in text or "credencial" in text or "api key" in text))


def _call_catalog_model(candidate: dict, query: str, system_prompt: str, max_tokens: int, cfg: dict) -> str:
    provider = candidate.get("provider")
    model_id = candidate.get("model_name")
    legacy = candidate.get("legacy") or {}

    # "OpenRouter" en CYRA casi siempre significa el router local. Si el
    # candidato ya trae el endpoint resuelto, vamos directo.
    if provider == "openrouter" and candidate.get("endpoint"):
        return _call_openai_compatible(
            query, model_id, system_prompt, max_tokens, candidate["endpoint"]
        )

    if provider == "gemini":
        return _call_gemini_direct(query, system_prompt, cfg, model_id=model_id)
    if provider == "openrouter":
        # Sin endpoint local en el candidato: tratamos el nombre del
        # proveedor como etiqueta legacy y bajamos al endpoint real.
        endpoint = candidate.get("endpoint") or _resolve_openrouter_endpoint(cfg)
        if endpoint:
            mname = model_id or endpoint.get("default_model") or "auto-free"
            return _call_openai_compatible(
                query, mname, system_prompt, max_tokens, endpoint
            )
        return _call_openrouter(query, model_id or legacy.get("model_id"), system_prompt, max_tokens, cfg)
    if provider == "groq":
        return _call_groq(query, model_id or legacy.get("model_id") or "llama-3.3-70b-versatile", system_prompt, max_tokens, cfg)
    if provider == "openai":
        return _call_openai(query, model_id or legacy.get("model_id"), system_prompt, max_tokens, cfg)
    if provider == "anthropic":
        return _call_anthropic(query, model_id or legacy.get("model_id"), system_prompt, max_tokens, cfg)
    if provider == "deepseek":
        return _call_deepseek(query, model_id or legacy.get("model_id"), system_prompt, max_tokens, cfg)
    if provider == "ollama":
        if not model_id:
            model_id = cfg.get(legacy.get("config_key", "ollama_model_cognitive"), "qwen3:8b")
        local_cfg = dict(cfg)
        if candidate.get("base_url"):
            local_cfg["ollama_url"] = candidate["base_url"]
        return _call_ollama(query, model_id, system_prompt, local_cfg)
    if provider == "hermes":
        try:
            from actions.hermes_connector import hermes_query
            return hermes_query(query, context={"model": model_id, "system_prompt": system_prompt or ""})
        except Exception as exc:
            return f"Error con Hermes: {exc}"
    if candidate.get("source") == "custom" or candidate.get("base_url"):
        base_url = candidate.get("base_url")
        api_key = candidate.get("api_key", "")
        if not base_url:
            providers = cfg.get("custom_model_providers", []) or []
            custom = next((item for item in providers if isinstance(item, dict) and str(item.get("id") or item.get("name") or "").strip().lower() == str(provider).strip().lower()), {})
            base_url = custom.get("base_url", "")
            api_key = custom.get("api_key", "")
        if provider == "omniroute" and not base_url:
            from core.omniroute_auth import get_omniroute_token
            base_url = (cfg.get("omniroute") or {}).get("url", "http://localhost:20128")
            api_key = (cfg.get("omniroute") or {}).get("api_key", "") or get_omniroute_token()
        return _call_openai_compatible(query, model_id, system_prompt, max_tokens, {
            "base_url": base_url,
            "api_key": api_key,
        })
    return f"Proveedor '{provider}' no soportado."


def _resolve_gemini_model(cfg: dict) -> str:
    """Devuelve el model_id de Gemini configurado por el usuario.

    Orden de prioridad:
    1. ``chat_model_name`` cuando ``chat_model_provider`` == "gemini"
    2. ``gemini_chat_model``  (campo legado de compatibilidad)
    3. ``gemini-3.1-flash-lite``  (fallback por defecto ultra-rápido)
    """
    deprecated_map = {
        "gemini-2.5-flash":      "gemini-3.5-flash-lite",
        "gemini-2.0-flash":      "gemini-3.5-flash-lite",
        "gemini-2.0-flash-lite": "gemini-3.5-flash-lite",
        "gemini-1.5-flash":      "gemini-3.5-flash-lite",
        "gemini-flash":          "gemini-3.5-flash-lite",
    }
    provider = str(cfg.get("chat_model_provider") or "").lower()
    if provider == "gemini":
        name = str(cfg.get("chat_model_name") or "").strip()
        if name:
            return deprecated_map.get(name, name)
    legacy = str(cfg.get("gemini_chat_model") or "").strip()
    if legacy:
        return deprecated_map.get(legacy, legacy)
    return "gemini-3.1-flash-lite"


def _call_gemini_direct(query: str, system_prompt: str = None, cfg: dict = None, model_id: str = None) -> str:
    """Llama a la API oficial de Google Gemini con el modelo configurado por el usuario, con fallback rápido a modelos vivos."""
    if cfg is None:
        cfg = _get_config()
    gemini_key = (cfg.get("gemini_api_key") or "").strip()
    if not gemini_key:
        return ""

    target_model = model_id or _resolve_gemini_model(cfg)
    deprecated_map = {
        "gemini-2.5-flash":      "gemini-3.5-flash-lite",
        "gemini-2.0-flash":      "gemini-3.5-flash-lite",
        "gemini-2.0-flash-lite": "gemini-3.5-flash-lite",
        "gemini-1.5-flash":      "gemini-3.5-flash-lite",
        "gemini-flash":          "gemini-3.5-flash-lite",
    }
    target_model = deprecated_map.get(target_model, target_model)

    # Intentar target_model primero, y si da 404/503/timeout, reintentar con gemini-3.1-flash-lite
    models_to_try = [target_model]
    if target_model != "gemini-3.1-flash-lite":
        models_to_try.append("gemini-3.1-flash-lite")

    contents = []
    if system_prompt:
        contents.append({"role": "user", "parts": [{"text": f"[Instrucciones del sistema]: {system_prompt}"}]})
        contents.append({"role": "model", "parts": [{"text": "Entendido."}]})
    contents.append({"role": "user", "parts": [{"text": query}]})

    payload = {"contents": contents}
    headers = {"Content-Type": "application/json"}
    payload_bytes = json.dumps(payload).encode("utf-8")

    for gemini_model in models_to_try:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{gemini_model}:generateContent?key={gemini_key}"
        try:
            req = urllib.request.Request(
                url,
                data=payload_bytes,
                headers=headers,
                method="POST"
            )
            import time as _t
            _t0 = _t.perf_counter()
            with urllib.request.urlopen(req, timeout=12) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                _latency_ms = (_t.perf_counter() - _t0) * 1000.0
                candidates = data.get("candidates", [])
                if candidates:
                    parts = candidates[0].get("content", {}).get("parts", [])
                    if parts:
                        text = parts[0].get("text", "").strip()
                        # Sprint 5 / Punto 1: registrar uso para cost-tracker.
                        try:
                            from core.model_usage import record_model_call
                            record_model_call(
                                provider="gemini",
                                model=gemini_model,
                                prompt=query,
                                response_text=text,
                                latency_ms=_latency_ms,
                                raw_usage=data.get("usageMetadata"),
                                service="gemini",
                            )
                        except Exception:
                            pass
                        return text
        except Exception as exc:
            _try_write_log(f"[ai_router] Error con {gemini_model}: {exc}")
            continue

    return ""


def _call_openrouter(query: str, model_id: str, system_prompt: str, max_tokens: int, cfg: dict) -> str:
    """Llama al endpoint OpenRouter (cloud o local 9ROUUTER) con fallback."""
    api_key = cfg.get("openrouter_api_key", "")
    endpoint = _resolve_openrouter_endpoint(cfg)

    # 1. Si tenemos endpoint local (9ROUUTER / OmniRoute), usarlo primero.
    if endpoint:
        result = _call_openai_compatible(query, model_id or endpoint.get("default_model") or "auto-free",
                                         system_prompt, max_tokens, endpoint)
        if result and not _is_model_error(result):
            return result

    # 2. Sin endpoint local y sin cloud key: cadena local antes que rendirse.
    if not api_key:
        gemini_res = _call_gemini_direct(query, system_prompt, cfg)
        if gemini_res:
            return gemini_res
        try:
            from core.ollama_client import check_ollama_status, query_ollama
            st = check_ollama_status()
            if st.get("status") == "online":
                ollama_resp = query_ollama(query, system_prompt=system_prompt)
                if ollama_resp and not _is_model_error(ollama_resp):
                    return ollama_resp
        except Exception:
            pass
        # Marcamos error silencioso: el caller bajará al siguiente candidato.
        return "proveedor_no_disponible"

    messages = []

    messages = []
    if system_prompt:
        messages.append({"role": "system", "content": system_prompt})
    else:
        messages.append({"role": "system", "content": "Eres CYRA, un agente especializado. Responde en español de forma clara y directa."})
    messages.append({"role": "user", "content": query})

    payload = {
        "model": model_id,
        "max_tokens": max_tokens,
        "messages": messages
    }
    headers = {
        "Authorization": f"Bearer {api_key}",
        "HTTP-Referer": "https://github.com/cyra-ai",
        "X-Title": "CYRA AI Assistant",
        "Content-Type": "application/json"
    }

    try:
        req = urllib.request.Request(
            "https://openrouter.ai/api/v1/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method="POST"
        )
        import time as _t
        _t0 = _t.perf_counter()
        with urllib.request.urlopen(req, timeout=60) as resp:
            data = json.loads(resp.read().decode('utf-8'))
            _latency_ms = (_t.perf_counter() - _t0) * 1000.0
            if 'choices' in data and data['choices']:
                text = data['choices'][0]['message']['content']
                # Sprint 5 / Punto 1: registrar uso para cost-tracker.
                try:
                    from core.model_usage import record_model_call
                    record_model_call(
                        provider='openrouter',
                        model=model_id,
                        prompt=query,
                        response_text=text,
                        latency_ms=_latency_ms,
                        raw_usage=data.get('usage'),
                        service='openrouter',
                    )
                except Exception:
                    pass
                return text
            return "Error: Respuesta inesperada de OpenRouter."
    except urllib.error.HTTPError as e:
        error_body = e.read().decode("utf-8")
        if e.code == 402:
            # 1. Intentar primero Gemini gratis si la clave existe
            gemini_res = _call_gemini_direct(query, system_prompt, cfg)
            if gemini_res:
                return f"⚡ [OpenRouter Créditos Agotados (HTTP 402) -> Respuesta con Gemini Directo]:\n\n{gemini_res}"
            # 2. Intentar fallback a Ollama Local
            try:
                from core.ollama_client import check_ollama_status, query_ollama
                st = check_ollama_status()
                if st.get("status") == "online":
                    ollama_resp = query_ollama(query, system_prompt=system_prompt)
                    if ollama_resp and not ollama_resp.startswith("❌") and not ollama_resp.startswith("⚠️"):
                        return f"🖥️ [OpenRouter Créditos Agotados (HTTP 402) -> Respuesta con Ollama IA Local]:\n\n{ollama_resp}"
            except Exception:
                pass
            return f"⚠️ Error OpenRouter (HTTP 402 - Créditos insuficientes): {error_body}\n\n💡 Sugerencia: Carga créditos en OpenRouter o configura tu clave gratuita de Gemini / Ollama Local en Ajustes."
        return f"Error OpenRouter (HTTP {e.code}): {error_body}"
    except Exception as e:
        # Fallback a Ollama si no hay conexión a internet o falla la red
        try:
            from core.ollama_client import check_ollama_status, query_ollama
            st = check_ollama_status()
            if st.get("status") == "online":
                ollama_resp = query_ollama(query, system_prompt=system_prompt)
                if ollama_resp and not ollama_resp.startswith("❌"):
                    return f"🌐 [Sin conexión Cloud -> Respuesta generada con Ollama IA Local]:\n\n{ollama_resp}"
        except Exception:
            pass
        return f"Error conectando con OpenRouter: {str(e)}"


def _call_groq(query: str, model_id: str, system_prompt: str, max_tokens: int, cfg: dict) -> str:
    """Llama a la API de Groq (ultra-rápida)."""
    api_key = cfg.get("groq_api_key", "")
    if not api_key:
        return "Falta la API key de Groq. Configurala en el Dashboard → Configuración."

    messages = []
    if system_prompt:
        messages.append({"role": "system", "content": system_prompt})
    messages.append({"role": "user", "content": query})

    payload = {
        "model": model_id,
        "max_tokens": max_tokens,
        "messages": messages
    }
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json"
    }

    try:
        req = urllib.request.Request(
            "https://api.groq.com/openai/v1/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method="POST"
        )
        import time as _t_groq
        _t0 = _t_groq.perf_counter()
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            _latency_ms = (_t_groq.perf_counter() - _t0) * 1000.0
            if "choices" in data and data["choices"]:
                text = data["choices"][0]["message"]["content"]
                # Sprint 8 / Paso 3: registrar uso para cost-tracker.
                try:
                    from core.model_usage import record_model_call
                    record_model_call(
                        provider="groq", model=model_id,
                        prompt=query, response_text=text,
                        latency_ms=_latency_ms,
                        raw_usage=data.get("usage"),
                        service="groq",
                    )
                except Exception:
                    pass
                return text
            return "Error: Respuesta inesperada de Groq."
    except Exception as e:
        return f"Error conectando con Groq: {str(e)}"


def _call_openai(query: str, model_id: str, system_prompt: str, max_tokens: int, cfg: dict) -> str:
    """Llama a la API directa de OpenAI con fallback a OpenRouter."""
    api_key = cfg.get("openai_api_key", "")
    if not api_key:
        return _call_openrouter(query, f"openai/{model_id}", system_prompt, max_tokens, cfg)

    messages = []
    if system_prompt:
        messages.append({"role": "system", "content": system_prompt})
    messages.append({"role": "user", "content": query})

    payload = {"model": model_id, "messages": messages, "max_tokens": max_tokens}
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    try:
        req = urllib.request.Request("https://api.openai.com/v1/chat/completions", data=json.dumps(payload).encode("utf-8"), headers=headers, method="POST")
        import time as _t_oai
        _t0 = _t_oai.perf_counter()
        with urllib.request.urlopen(req, timeout=45) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            _latency_ms = (_t_oai.perf_counter() - _t0) * 1000.0
            if "choices" in data and data["choices"]:
                text = data["choices"][0]["message"]["content"]
                # Sprint 8 / Paso 3: registrar uso para cost-tracker.
                try:
                    from core.model_usage import record_model_call
                    record_model_call(
                        provider="openai", model=model_id,
                        prompt=query, response_text=text,
                        latency_ms=_latency_ms,
                        raw_usage=data.get("usage"),
                        service="openai",
                    )
                except Exception:
                    pass
                return text
    except Exception:
        return _call_openrouter(query, f"openai/{model_id}", system_prompt, max_tokens, cfg)
    return "Error con OpenAI API."


def _call_anthropic(query: str, model_id: str, system_prompt: str, max_tokens: int, cfg: dict) -> str:
    """Llama a la API directa de Anthropic (Claude) con fallback a OpenRouter."""
    api_key = cfg.get("anthropic_api_key", "")
    if not api_key:
        return _call_openrouter(query, "anthropic/claude-sonnet-4-5", system_prompt, max_tokens, cfg)

    messages = [{"role": "user", "content": query}]
    payload = {"model": model_id, "max_tokens": max_tokens, "messages": messages}
    if system_prompt:
        payload["system"] = system_prompt
    headers = {"x-api-key": api_key, "anthropic-version": "2023-06-01", "Content-Type": "application/json"}
    try:
        req = urllib.request.Request("https://api.anthropic.com/v1/messages", data=json.dumps(payload).encode("utf-8"), headers=headers, method="POST")
        import time as _t_ant
        _t0 = _t_ant.perf_counter()
        with urllib.request.urlopen(req, timeout=45) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            _latency_ms = (_t_ant.perf_counter() - _t0) * 1000.0
            if "content" in data and data["content"]:
                text = data["content"][0]["text"]
                # Sprint 8 / Paso 3: registrar uso para cost-tracker.
                try:
                    from core.model_usage import record_model_call
                    record_model_call(
                        provider="anthropic", model=model_id,
                        prompt=query, response_text=text,
                        latency_ms=_latency_ms,
                        raw_usage=data.get("usage"),
                        service="anthropic",
                    )
                except Exception:
                    pass
                return text
    except Exception:
        return _call_openrouter(query, "anthropic/claude-sonnet-4-5", system_prompt, max_tokens, cfg)
    return "Error con Anthropic API."


def _call_deepseek(query: str, model_id: str, system_prompt: str, max_tokens: int, cfg: dict) -> str:
    """Llama a la API directa de DeepSeek con fallback a OpenRouter."""
    api_key = cfg.get("deepseek_api_key", "")
    if not api_key:
        return _call_openrouter(query, f"deepseek/{model_id}", system_prompt, max_tokens, cfg)

    messages = []
    if system_prompt:
        messages.append({"role": "system", "content": system_prompt})
    messages.append({"role": "user", "content": query})

    payload = {"model": model_id, "messages": messages, "max_tokens": max_tokens}
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    try:
        req = urllib.request.Request("https://api.deepseek.com/v1/chat/completions", data=json.dumps(payload).encode("utf-8"), headers=headers, method="POST")
        import time as _t_ds
        _t0 = _t_ds.perf_counter()
        with urllib.request.urlopen(req, timeout=45) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            _latency_ms = (_t_ds.perf_counter() - _t0) * 1000.0
            if "choices" in data and data["choices"]:
                text = data["choices"][0]["message"]["content"]
                # Sprint 8 / Paso 3: registrar uso para cost-tracker.
                try:
                    from core.model_usage import record_model_call
                    record_model_call(
                        provider="deepseek", model=model_id,
                        prompt=query, response_text=text,
                        latency_ms=_latency_ms,
                        raw_usage=data.get("usage"),
                        service="deepseek",
                    )
                except Exception:
                    pass
                return text
    except Exception:
        return _call_openrouter(query, f"deepseek/{model_id}", system_prompt, max_tokens, cfg)
    return "Error con DeepSeek API."


def _call_openai_compatible(query: str, model_id: str, system_prompt: str, max_tokens: int, provider: dict) -> str:
    """Llama a cualquier proveedor que implemente /v1/chat/completions."""
    base_url = str(provider.get("base_url") or "").rstrip("/")
    if not base_url:
        return "Error: el proveedor personalizado no tiene URL base."
    endpoint = base_url + ("/chat/completions" if base_url.endswith("/v1") else "/v1/chat/completions")
    messages = []
    if system_prompt:
        messages.append({"role": "system", "content": system_prompt})
    messages.append({"role": "user", "content": query})
    payload = {"model": model_id, "messages": messages, "max_tokens": max_tokens}
    headers = {"Content-Type": "application/json"}
    api_key = str(provider.get("api_key") or "").strip()
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    try:
        req = urllib.request.Request(
            endpoint,
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=60) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        choices = data.get("choices") or []
        if choices:
            content = choices[0].get("message", {}).get("content")
            content_str = str(content or "").strip()
            if not content_str:
                return "Error: respuesta vacía del proveedor."
            # Sprint 8 / Paso 3: registrar uso para cost-tracker.
            try:
                from core.model_usage import record_model_call
                provider_name = provider.get("name") or "openai-compatible"
                record_model_call(
                    provider=provider_name.lower().replace(" ", "-"),
                    model=model_id,
                    prompt=query, response_text=content_str,
                    raw_usage=data.get("usage"),
                    service=provider_name,
                )
            except Exception:
                pass
            return content_str
        return "Error: respuesta inesperada del proveedor."
    except Exception as exc:
        return f"Error conectando con {provider.get('name') or 'el proveedor'}: {exc}"


def _call_ollama(query: str, model_id: str, system_prompt: str, cfg: dict) -> str:
    """Llama a Ollama local."""
    ollama_url = cfg.get("ollama_url", "http://localhost:11434").rstrip("/")

    payload = {
        "model": model_id,
        "prompt": query,
        "stream": False,
        "temperature": 0.7
    }
    if system_prompt:
        payload["system"] = system_prompt

    try:
        req = urllib.request.Request(
            f"{ollama_url}/api/generate",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST"
        )
        with urllib.request.urlopen(req, timeout=120) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            return data.get("response", "").strip() or "Respuesta vacía de Ollama."
    except Exception as e:
        if "Connection refused" in str(e):
            return "Ollama no está corriendo. Inicialo con 'ollama serve' en la terminal."
        return f"Error con Ollama: {str(e)}"


def list_models_display() -> str:
    """Retorna un string legible con los modelos disponibles para mostrar al usuario."""
    models = get_available_models()
    lines = ["Modelos de IA disponibles en CYRA:\n"]
    by_provider = {}
    for m in models:
        by_provider.setdefault(m["provider"], []).append(m)

    provider_names = {"openrouter": "☁️ Cloud (OpenRouter)", "groq": "⚡ Groq (Ultra-rápido)", "ollama": "🖥️ Local (Ollama)"}
    for provider, pmodels in by_provider.items():
        lines.append(f"\n{provider_names.get(provider, provider)}:")
        for m in pmodels:
            status = "✅" if m["available"] else f"❌ ({m.get('reason', 'no disponible')})"
            lines.append(f"  • {m['display']} [{m['id']}] {status}")

    return "\n".join(lines)


# ─────────────────────────────────────────────────────────────────────────────
# API pública para selección de modelo de CHAT por el usuario
# ─────────────────────────────────────────────────────────────────────────────

CHAT_PROVIDERS: list[dict] = [
    {
        "id": "9rouuter",
        "display": "9ROUUTER (local)",
        "provider_type": "openai_compatible",
        "is_local": True,
        "free_tier": True,
        "models": [],  # se descubren dinámicamente
        "config_key": "custom_model_providers",
    },
    {
        "id": "gemini",
        "display": "Google Gemini (directo)",
        "provider_type": "gemini",
        "is_local": False,
        "free_tier": True,
        "models": [
            {"id": "gemini-3.8-flash",      "display": "Gemini 3.8 Flash (principal)"},
            {"id": "gemini-3.5-flash-lite", "display": "Gemini 3.5 Flash Lite (rápido / alta cuota)"},
            {"id": "gemini-3.1-flash-lite", "display": "Gemini 3.1 Flash Lite (ultra-rápido, ~1s)"},
            {"id": "gemini-3.6-flash",      "display": "Gemini 3.6 Flash (alta calidad)"},
            {"id": "gemini-3.1-pro-preview","display": "Gemini 3.1 Pro"},
        ],
        "requires_key": "gemini_api_key",
    },
    {
        "id": "groq",
        "display": "Groq (ultra-rápido)",
        "provider_type": "openai_compatible",
        "is_local": False,
        "free_tier": True,
        "models": [
            {"id": "llama-3.3-70b-versatile",   "display": "Llama 3.3 70B Versatile"},
            {"id": "llama-3.1-70b-versatile",   "display": "Llama 3.1 70B Versatile"},
            {"id": "mixtral-8x7b-32768",         "display": "Mixtral 8x7B"},
            {"id": "gemma2-9b-it",               "display": "Gemma 2 9B"},
            {"id": "llama3-70b-8192",            "display": "Llama3 70B"},
        ],
        "requires_key": "groq_api_key",
    },
    {
        "id": "ollama",
        "display": "Ollama (local)",
        "provider_type": "ollama",
        "is_local": True,
        "free_tier": True,
        "models": [],  # se descubren dinámicamente
        "config_key": "ollama_url",
    },
]


def get_chat_model_info() -> dict:
    """Retorna info del modelo de CHAT actualmente configurado.

    Returns un dict con:
      - ``provider_id``: id del proveedor ("9rouuter", "gemini", "groq", "ollama", ...)
      - ``provider_display``: nombre legible del proveedor
      - ``model_id``: model string exacto a usar en llamadas API
      - ``model_display``: nombre legible del modelo
      - ``is_local``: bool
      - ``free_tier``: bool
      - ``available``: bool (True si puede conectarse al provider)
      - ``status``: "DISPONIBLE" | "NO DISPONIBLE" | "SIN API KEY"
    """
    # IMPORTANTE: leemos chat_model_provider y chat_model_name DIRECTAMENTE de
    # cyra_config.json para evitar que api_keys.json (que es una copia y puede
    # tener valores viejos) los sobreescriba a traves de _get_config().
    cyra_raw: dict = {}
    try:
        if CONFIG_FILE.exists():
            cyra_raw = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
    except Exception:
        pass

    # Para las claves API (Gemini key, Groq key, etc.) seguimos usando _get_config()
    # que funde ambos archivos — esas claves pueden estar en cualquiera de los dos.
    cfg = _get_config()

    provider_id = str(cyra_raw.get("chat_model_provider") or "9rouuter").lower()
    model_id    = str(cyra_raw.get("chat_model_name") or "").strip()

    # Resolver display del proveedor
    known = {p["id"]: p for p in CHAT_PROVIDERS}
    provider_meta = known.get(provider_id, {"display": provider_id, "free_tier": False, "is_local": False})
    provider_display = provider_meta.get("display", provider_id)

    available = False
    status = "NO DISPONIBLE"

    if provider_id in ("9rouuter", "omniroute", "openrouter-local"):
        endpoint = _resolve_openrouter_endpoint(cfg)
        if endpoint:
            try:
                req = urllib.request.Request(
                    endpoint["base_url"].rstrip("/").replace("/v1", "") + "/v1/models",
                    headers={"Authorization": f"Bearer {endpoint.get('api_key','')}"},
                    method="GET",
                )
                with urllib.request.urlopen(req, timeout=2):
                    available = True
                    status = "DISPONIBLE"
            except Exception:
                status = "NO DISPONIBLE"
        if not model_id:
            model_id = "auto-free"
        model_display = model_id

    elif provider_id == "gemini":
        key = (cfg.get("gemini_api_key") or "").strip()
        if not key:
            status = "SIN API KEY"
        else:
            if not model_id:
                model_id = "gemini-3.8-flash"
            available = True
            status = "DISPONIBLE"
        model_display = model_id or "gemini-3.8-flash"

    elif provider_id == "groq":
        key = (cfg.get("groq_api_key") or "").strip()
        if not key:
            status = "SIN API KEY"
        else:
            if not model_id:
                model_id = "llama-3.3-70b-versatile"
            available = True
            status = "DISPONIBLE"
        model_display = model_id or "llama-3.3-70b-versatile"

    elif provider_id == "ollama":
        ollama_url = str(cfg.get("ollama_url") or "http://localhost:11434").rstrip("/")
        try:
            req = urllib.request.Request(f"{ollama_url}/api/tags", method="GET")
            with urllib.request.urlopen(req, timeout=2):
                available = True
                status = "DISPONIBLE"
        except Exception:
            status = "NO DISPONIBLE"
        if not model_id:
            model_id = str(cfg.get("ollama_model_cognitive") or "qwen3:8b")
        model_display = model_id

    else:
        # Proveedor custom (ej. agregado por el usuario en Proveedores Personalizados)
        custom_prov = next((p for p in cfg.get("custom_model_providers", []) or []
                            if isinstance(p, dict) and str(p.get("id") or p.get("name") or "").strip().lower() == provider_id), None)
        if custom_prov:
            provider_display = custom_prov.get("name") or provider_id
            model_display = model_id or "auto"
            base_url = str(custom_prov.get("base_url") or "").rstrip("/")
            if base_url:
                available = True
                status = "DISPONIBLE"
            else:
                available = False
                status = "SIN BASE URL"
        else:
            model_display = model_id or "auto"
            available = False
            status = "NO DISPONIBLE"

    # Construir lista dinámica de proveedores disponibles (incluyendo custom)
    providers_list = list(CHAT_PROVIDERS)
    known_ids = {p["id"] for p in providers_list}
    for cp in cfg.get("custom_model_providers", []) or []:
        if isinstance(cp, dict) and cp.get("enabled", True):
            cpid = str(cp.get("id") or cp.get("name") or "").strip().lower()
            if cpid and cpid not in known_ids:
                known_ids.add(cpid)
                raw_models = cp.get("models") or ["default"]
                formatted_models = []
                for rm in raw_models:
                    if isinstance(rm, dict):
                        formatted_models.append({"id": str(rm.get("id") or rm.get("name")), "display": str(rm.get("display") or rm.get("name") or rm.get("id"))})
                    else:
                        formatted_models.append({"id": str(rm), "display": str(rm)})
                providers_list.append({
                    "id": cpid,
                    "display": cp.get("name") or cpid,
                    "provider_type": cp.get("type", "openai_compatible"),
                    "is_local": bool(cp.get("is_local", False)),
                    "free_tier": bool(cp.get("free_tier", False)),
                    "models": formatted_models,
                })

    return {
        "provider_id":      provider_id,
        "provider_display": provider_display,
        "model_id":         model_id,
        "model_display":    model_display,
        "is_local":         bool(provider_meta.get("is_local", False)),
        "free_tier":        bool(provider_meta.get("free_tier", False)),
        "available":        available,
        "status":           status,
        "providers":        providers_list,
    }


def set_chat_model(provider_id: str, model_name: str) -> dict:
    """Persiste la selección de modelo de CHAT del usuario.

    Escribe en AMBOS archivos (cyra_config.json y api_keys.json) para evitar
    que el merge en _get_config() revierta la selección. Ambos archivos son
    fuente de config en CYRA y api_keys.json suele ser una copia completa.

    Args:
        provider_id:  uno de "9rouuter", "gemini", "groq", "ollama", o un id custom.
        model_name:   el model string exacto (ej. "gemini-2.5-flash", "llama-3.3-70b-versatile").

    Returns:
        {"ok": True, "provider": ..., "model": ...} o {"ok": False, "error": ...}
    """
    pid   = provider_id.strip().lower()
    mname = model_name.strip()

    # Calcular el valor de task_routing["chat"] correspondiente
    if pid in ("9rouuter", "omniroute", "openrouter-local"):
        routing_val = f"openrouter-local::{mname}" if mname else "openrouter-local"
    elif pid == "gemini":
        routing_val = f"gemini::{mname}" if mname else "gemini-flash"
    elif pid == "groq":
        routing_val = f"groq::{mname}"
    elif pid == "ollama":
        routing_val = f"ollama::{mname}"
    else:
        routing_val = f"custom::{pid}::{mname}"

    def _patch_file(path: Path) -> None:
        """Lee, parchea y escribe un archivo de config JSON."""
        raw: dict = {}
        if path.exists():
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                raw = {}
        raw["chat_model_provider"] = pid
        raw["chat_model_name"]     = mname
        if "task_routing" not in raw or not isinstance(raw["task_routing"], dict):
            raw["task_routing"] = {}
        raw["task_routing"]["chat"] = routing_val
        path.write_text(json.dumps(raw, ensure_ascii=False, indent=4), encoding="utf-8")

    try:
        _patch_file(CONFIG_FILE)     # cyra_config.json — fuente principal
        _patch_file(API_KEYS_FILE)   # api_keys.json — copia sincronizada
        return {"ok": True, "provider": pid, "model": mname}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}

