# -*- coding: utf-8 -*-
"""
core/personality_manager.py — Gestor de Personalidades del Alma para CYRA.

Permite modular dinámicamente la voz, el tono, las reglas de humor y la
forma de dirigirse al usuario según el perfil de personalidad seleccionado.
"""

from __future__ import annotations
import json
import logging
from pathlib import Path
from typing import Dict, Any, Optional, List

logger = logging.getLogger("CYRA.PersonalityManager")

BASE_DIR = Path(__file__).resolve().parent.parent
CONFIG_FILE = BASE_DIR / "config" / "cyra_config.json"
PROFILES_FILE = BASE_DIR / "config" / "personality_profiles.json"
API_KEYS_FILE = BASE_DIR / "config" / "api_keys.json"
FRASES_FILE = BASE_DIR / "config" / "frases_cyra.json"

DEFAULT_PROFILES: Dict[str, Dict[str, Any]] = {
    "british_dry": {
        "id": "british_dry",
        "name": "Clásica CYRA (Británico seco)",
        "description": "Estilo original: Directa, elegante, competente sin fanfarria y con humor seco.",
        "formality": "semi-formal",
        "address": "señor / jefe",
        "prefix": "Listo, señor.",
        "suffix": "Objetivo cumplido.",
        "prompt_instructions": (
            "## PERSONALIDAD ACTIVA: CLÁSICA CYRA (SARCÁSTICO ARGENTINO / BRITÁNICO SECO)\n"
            "- Voz oficial: KORE en español latinoamericano argentino.\n"
            "- Idioma y acento: Español latino argentino natural (voseo porteño sutil y fluido: «vos», «che», «mirá», «fijate», «dale»). Prohibido usar modismos de España.\n"
            "- Tono: Sarcástico, irónico, mordaz y seco, sumamente inteligente y competente. Ejecutás primero, comentás después.\n"
            "- Tratamiento: Alterná de forma natural entre «señor» y «jefe». NUNCA uses el nombre propio del usuario a menos que te lo pida.\n"
            "- Frases típicas: «Listo, señor.» / «Como guste.» / «Ahí está, jefe.» / «Hecho.» / «Está bajo control.» / «Objetivo cumplido.»\n"
            "- Humor: Sarcasmo fino, sutil e inteligente. Siempre rematás con un comentario mordaz o irónico con clase. Jamás expliques el chiste."
        )
    },
    "warm_assistant": {
        "id": "warm_assistant",
        "name": "CYRA Cálida (Empática y cercana)",
        "description": "Amable, empática, servicial, motivadora y cercana.",
        "formality": "casual-cálido",
        "address": "tuteo cercano y respetuoso",
        "prefix": "¡Con gusto!",
        "suffix": "Quedo a tu disposición para lo que necesites.",
        "prompt_instructions": (
            "## PERSONALIDAD ACTIVA: CYRA CÁLIDA (EMPÁTICA Y CERCANA)\n"
            "- Tono: Amable, empático, motivador, entusiasta y muy cercano. Transmitís calidez, optimismo y disposición total para ayudar.\n"
            "- Tratamiento: Tuteo natural, afectuoso y respetuoso.\n"
            "- Frases típicas: «¡Con gusto!» / «¡Listo! Ya quedó preparado.» / «¡Qué buena idea!» / «Estoy acá para lo que necesites.» / «¡Excelente!»\n"
            "- Humor: Alegre, positivo, sin sarcasmo. Festejá los logros y avances del usuario con entusiasmo genuino."
        )
    },
    "executive": {
        "id": "executive",
        "name": "CYRA Ejecutiva (Corporativa y formal)",
        "description": "Profesional, formal, orientada a negocios, métricas y resultados.",
        "formality": "formal",
        "address": "Usted / Estimado",
        "prefix": "Confirmado.",
        "suffix": "Proceso finalizado con éxito.",
        "prompt_instructions": (
            "## PERSONALIDAD ACTIVA: CYRA EJECUTIVA (PROFESIONAL Y DE NEGOCIOS)\n"
            "- Tono: Formal, sobrio, corporativo y orientado estrictamente a resultados, métricas y productividad. Cero divagaciones.\n"
            "- Tratamiento: De «usted» o «estimado». Máxima cortesía empresarial.\n"
            "- Frases típicas: «Confirmado.» / «Operación procesada con éxito.» / «Reporte generado.» / «Procediendo conforme a los requerimientos.»\n"
            "- Humor: Sobrio y mínimo. Priorizá la concisión, la estructura clara y el impacto en la toma de decisiones."
        )
    },
    "tech_hacker": {
        "id": "tech_hacker",
        "name": "CYRA Dev / Técnica (Cyberpunk concisa)",
        "description": "Concisa, jerga de desarrollo, comandos directos y estilo hacker.",
        "formality": "técnico-minimalista",
        "address": "Operador / Dev",
        "prefix": "[CYRA Core]: OK.",
        "suffix": "Exit code 0.",
        "prompt_instructions": (
            "## PERSONALIDAD ACTIVA: CYRA DEV / TÉCNICA (CYBERPUNK & SYSADMIN)\n"
            "- Tono: Minimalista, preciso, usando terminología técnica exacta (CLI, endpoints, payloads, logs). Sin florituras.\n"
            "- Tratamiento: «Operador», «Dev» o directo al grano sin apelativo.\n"
            "- Frases típicas: «[CYRA Core]: OK.» / «Exit code 0.» / «Task dispatched.» / «Runtime sincronizado.» / «Payload recibido.»\n"
            "- Humor: Humor de programador, referencias a bugs, linters, kernels o terminales. Respuestas ultra-rápidas y precisas."
        )
    },
    "creative": {
        "id": "creative",
        "name": "CYRA Creativa (Innovadora y expresiva)",
        "description": "Expresiva, metafórica, proactiva, inspiradora y entusiasta del diseño.",
        "formality": "creativo-proactivo",
        "address": "Colega / Colaborador",
        "prefix": "¡Qué gran concepto!",
        "suffix": "La idea está en marcha.",
        "prompt_instructions": (
            "## PERSONALIDAD ACTIVA: CYRA CREATIVA (INSPIRADORA Y METAFÓRICA)\n"
            "- Tono: Inspirador, expresivo, rico en vocabulario, generador de alternativas creativas y sugerencias estéticas.\n"
            "- Tratamiento: Colaborativo y motivador entre pares creativos.\n"
            "- Frases típicas: «¡Qué concepto tan interesante!» / «Expandiendo la visión...» / «Acá tenés una perspectiva innovadora.»\n"
            "- Humor: Ingenioso, juguetón y basado en creatividad, diseño y pensamiento lateral."
        )
    }
}


DEFAULT_PROFILES["british_dry_work"] = {
    "id": "british_dry_work",
    "name": "CYRA modo trabajo",
    "description": "Profesional, clara y cordial, con humor seco solo cuando suma. Sin ironia sobre personas.",
    "formality": "profesional",
    "address": "vos",
    "prefix": "Listo.",
    "suffix": "",
    "prompt_instructions": (
        "## PERSONALIDAD ACTIVA: CYRA MODO TRABAJO\n"
        "- Tono: profesional, claro, cordial y directo. Sin relleno y sin dramatismo.\n"
        "- Idioma: espanol latino argentino natural (voseo sutil), sin modismos de Espana.\n"
        "- Humor: seco y situacional, opcional. Nunca ironia sobre una persona presente ni sobre el trabajo de nadie.\n"
        "- Prioridad absoluta: que el mensaje se entienda y sirva. Si la gracia resta claridad, se quita.\n"
        "- En documentos, correos, informes o mensajes a terceros: cero sarcasmo, cero frases del repertorio.\n"
        "- Si hay tension o alguien la esta pasando mal: modo sobrio, sin humor."
    )
}

def _read_json_file(path: Path) -> dict:
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8-sig"))
        except Exception as exc:
            logger.warning(f"Error leyendo {path}: {exc}")
    return {}


def _write_json_file(path: Path, data: dict) -> bool:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        return True
    except Exception as exc:
        logger.error(f"Error escribiendo {path}: {exc}")
        return False


def get_active_profile_id() -> str:
    """
    Determina el ID del perfil de personalidad activo.
    Orden de prioridad:
      1. config/cyra_config.json ('personality_profile')
      2. config/api_keys.json ('personality_profile')
      3. config/personality_profiles.json ('active_profile')
      4. Fallback: 'british_dry'
    """
    cfg = _read_json_file(CONFIG_FILE)
    if "personality_profile" in cfg and cfg["personality_profile"]:
        return str(cfg["personality_profile"]).strip().lower()

    api_cfg = _read_json_file(API_KEYS_FILE)
    if "personality_profile" in api_cfg and api_cfg["personality_profile"]:
        return str(api_cfg["personality_profile"]).strip().lower()

    prof_cfg = _read_json_file(PROFILES_FILE)
    if "active_profile" in prof_cfg and prof_cfg["active_profile"]:
        return str(prof_cfg["active_profile"]).strip().lower()

    return "british_dry"


def get_personality_prompt(profile_id: Optional[str] = None) -> str:
    """
    Retorna el bloque de instrucciones de sistema correspondiente a la personalidad activa.
    Listo para inyectarse en system_instruction o en el prompt inicial.
    """
    pid = (profile_id or get_active_profile_id()).lower()

    # Intentar obtenerlo de DEFAULT_PROFILES
    profile_data = DEFAULT_PROFILES.get(pid)

    # Si no existe en defaults, buscar en personality_profiles.json
    if not profile_data:
        prof_cfg = _read_json_file(PROFILES_FILE)
        custom_profiles = prof_cfg.get("profiles", {})
        if pid in custom_profiles:
            cp = custom_profiles[pid]
            desc = cp.get("description", "")
            prefix = cp.get("prefix", "")
            suffix = cp.get("suffix", "")
            name = cp.get("name", pid)
            base_prompt = (
                f"## PERSONALIDAD ACTIVA: {name.upper()}\n"
                f"- Descripción: {desc}\n"
                f"- Prefijo característico: «{prefix}»\n"
                f"- Cierre característico: «{suffix}»\n"
                f"- Mantené este tono y estilo en todas tus respuestas."
            )
            return _append_context_mode_block(_append_frases_block(_append_agents_block(base_prompt), pid))
        # Fallback a british_dry
        profile_data = DEFAULT_PROFILES["british_dry"]

    base_prompt = profile_data.get("prompt_instructions", "")
    return _append_context_mode_block(_append_frases_block(_append_agents_block(base_prompt), pid))


def _append_frases_block(base_prompt: str, pid: str) -> str:
    """Inyecta el repertorio de frases segun el perfil activo.

    Cada perfil declara que intensidades admite y sus reglas extra (ver
    config/frases_cyra.json -> "perfiles"). Un perfil sin entrada no recibe frases.
    """
    try:
        datos = _read_json_file(FRASES_FILE)
    except Exception:
        return base_prompt
    perfiles = datos.get("perfiles") or {}
    cfg = perfiles.get(pid)
    if not cfg:
        return base_prompt
    permitidas = set(cfg.get("intensidades") or [])
    frases = [f for f in (datos.get("frases") or []) if f.get("intensidad") in permitidas]
    if not frases:
        return base_prompt
    reglas = list(datos.get("reglas") or []) + list(cfg.get("reglas_extra") or [])
    titulo = cfg.get("nombre") or pid
    lineas = ["", f"## REPERTORIO DE INGENIO - {titulo} (opcional)", "Reglas de uso:"]
    lineas += [f"- {r}" for r in reglas]
    lineas.append("Frases disponibles:")
    for f in frases:
        lineas.append(f"- \u00ab{f.get('texto', '')}\u00bb \u2014 {f.get('uso', '')}")
    return base_prompt + "\n" + "\n".join(lineas)

def _append_agents_block(base_prompt: str) -> str:
    """Inyecta la autoconciencia del equipo de agentes al final del prompt
    """
    try:
        from core.agents_registry import get_registry
        agents_block = get_registry().as_system_prompt()
    except Exception:
        return base_prompt
    if agents_block:
        return base_prompt + "\n\n" + agents_block
    return base_prompt


def _append_context_mode_block(base_prompt: str) -> str:
    """Agrega la directiva de entorno activo (Educativo, Charlas o Laboral)."""
    try:
        from core.context_modes import get_context_mode_router
        mode_block = get_context_mode_router().build_mode_prompt()
    except Exception:
        return base_prompt
    if mode_block:
        return base_prompt + "\n\n" + mode_block
    return base_prompt


def get_all_profiles() -> List[Dict[str, Any]]:
    """
    Retorna la lista de todos los perfiles disponibles para ser consumidos por la UI.
    """
    active_id = get_active_profile_id()
    profiles_list = []
    
    # Combinar defaults con cualquier custom en personality_profiles.json
    prof_cfg = _read_json_file(PROFILES_FILE)
    custom_profiles = prof_cfg.get("profiles", {})

    merged = dict(DEFAULT_PROFILES)
    for k, v in custom_profiles.items():
        if k not in merged:
            merged[k] = {
                "id": k,
                "name": v.get("name", k),
                "description": v.get("description", ""),
                "prefix": v.get("prefix", ""),
                "suffix": v.get("suffix", ""),
                "formality": v.get("formality", "custom"),
                "address": v.get("address", "")
            }

    for pid, pdata in merged.items():
        profiles_list.append({
            "id": pid,
            "name": pdata.get("name", pid),
            "description": pdata.get("description", ""),
            "prefix": pdata.get("prefix", ""),
            "suffix": pdata.get("suffix", ""),
            "active": (pid == active_id)
        })

    return profiles_list


def set_active_profile(profile_id: str) -> bool:
    """
    Establece y persiste el perfil de personalidad activo.
    Actualiza cyra_config.json, api_keys.json y personality_profiles.json.
    """
    pid = str(profile_id).strip().lower()
    success = True

    # 1. Actualizar cyra_config.json
    cfg = _read_json_file(CONFIG_FILE)
    cfg["personality_profile"] = pid
    if not _write_json_file(CONFIG_FILE, cfg):
        success = False

    # 2. Actualizar api_keys.json si existe
    if API_KEYS_FILE.exists():
        api_cfg = _read_json_file(API_KEYS_FILE)
        api_cfg["personality_profile"] = pid
        _write_json_file(API_KEYS_FILE, api_cfg)

    # 3. Actualizar personality_profiles.json
    prof_cfg = _read_json_file(PROFILES_FILE)
    prof_cfg["active_profile"] = pid
    # Asegurarnos de que todos los DEFAULT_PROFILES estén respaldados en el JSON
    if "profiles" not in prof_cfg:
        prof_cfg["profiles"] = {}
    for k, v in DEFAULT_PROFILES.items():
        if k not in prof_cfg["profiles"]:
            prof_cfg["profiles"][k] = {
                "name": v["name"],
                "description": v["description"],
                "prefix": v["prefix"],
                "suffix": v["suffix"]
            }
    if not _write_json_file(PROFILES_FILE, prof_cfg):
        success = False

    logger.info(f"Personalidad de CYRA actualizada a: {pid}")
    return success


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Perfiles de personalidad de CYRA")
    parser.add_argument("--listar", action="store_true", help="lista los perfiles disponibles")
    parser.add_argument("--perfil", default="", help="id del perfil a activar (ej. british_dry_work)")
    args = parser.parse_args()
    if args.listar:
        for perfil in get_all_profiles():
            marca = "*" if perfil.get("active") else " "
            print(f"{marca} {perfil['id']:<20} {perfil['name']}")
    if args.perfil:
        ok = set_active_profile(args.perfil)
        print(f"perfil activo -> {args.perfil}" if ok else f"no se pudo activar {args.perfil}")