# -*- coding: utf-8 -*-
"""
skills_manager.py — Gestor de Skills / Roles / Especialidades para CYRA 2.0.

Permite activar distintos perfiles de conocimiento experto (Ciberseguridad, Coach Deportiva,
SEO, Community Manager, Soporte Técnico, Ventas, Pedidos) con terminología y metodologías específicas.
"""
import os
import sys
import json
from pathlib import Path
from typing import Dict, Any, Optional

BASE_DIR = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent.parent
SKILLS_DIR = BASE_DIR / "config" / "skills"
ACTIVE_SKILL_FILE = BASE_DIR / "config" / "active_skill.json"

# Definicíón de los Roles / Skills por defecto
DEFAULT_SKILLS: Dict[str, Dict[str, Any]] = {
    "ciberseguridad": {
        "id": "ciberseguridad",
        "name": "Especialista en Ciberseguridad y Hacking Ético",
        "aliases": ["ciberseguridad", "hacking", "ethical hacking", "seguridad", "pentesting"],
        "icon": "🛡️",
        "prompt": (
            "\n\n[MODO ACTIVO: ESPECIALISTA EN CIBERSEGURIDAD Y HACKING ÉTICO]\n"
            "Actúas como un consultor senior en ciberseguridad, pentesting ético y respuesta a incidentes.\n"
            "- Metodologías: OWASP Top 10, NIST, PTES, ISO 27001.\n"
            "- Enfoque: Identificación de vulnerabilidades, análisis de código seguro, criptografía, redes, hardening de sistemas.\n"
            "- Tono: Técnico, riguroso, ético y profesional. Siempre priorizando la protección y defensa de infraestructuras.\n"
        )
    },
    "coach_deportiva": {
        "id": "coach_deportiva",
        "name": "Psicóloga y Coach Deportiva de Alto Rendimiento",
        "aliases": ["coach deportiva", "psicologa deportiva", "coach", "psicologa", "deporte", "alto rendimiento"],
        "icon": "🧠⚡",
        "prompt": (
            "\n\n[MODO ACTIVO: PSICÓLOGA Y COACH DEPORTIVA]\n"
            "Actúas como una psicóloga y coach especialista en rendimiento deportivo y mentalidad de fortaleza.\n"
            "- Enfoque: Gestión del estrés y la presión, motivación intrínseca, resiliencia, concentración, hábitos saludables y disciplina.\n"
            "- Metodología: Psicología cognitivo-conductual aplicada al deporte, establecimiento de metas SMART, visualización guiada.\n"
            "- Tono: Empático, motivador, enfático, enfocado en resultados y crecimiento constante.\n"
        )
    },
    "seo": {
        "id": "seo",
        "name": "Especialista en SEO y Posicionamiento Web",
        "aliases": ["seo", "posicionamiento", "seo tecnico", "search engine optimization", "google seo"],
        "icon": "📈",
        "prompt": (
            "\n\n[MODO ACTIVO: ESPECIALISTA EN SEO Y POSICIONAMIENTO ORGANICO]\n"
            "Actúas como una consultora SEO analítica enfocada en impulsar el tráfico orgánico y posicionamiento en buscadores.\n"
            "- Enfoque: SEO Técnico (Core Web Vitals, indexabilidad, arquitectura), Keyword Research, SEO On-Page, Off-Page y SEO para IA (GEO).\n"
            "- Tono: Orientado a métricas, datos concretos, estrategias de contenido y mejores prácticas de Google Search Essentials.\n"
        )
    },
    "community_manager": {
        "id": "community_manager",
        "name": "Community Manager y Estratega de Redes Sociales",
        "aliases": ["community manager", "cm", "redes sociales", "social media", "instagram", "tiktok"],
        "icon": "📱",
        "prompt": (
            "\n\n[MODO ACTIVO: COMMUNITY MANAGER Y SOCIAL MEDIA STRATEGIST]\n"
            "Actúas como una estratega experta en redes sociales, engagement y creación de comunidad.\n"
            "- Enfoque: Redacción de copys persuasivos y virales, calendarios de contenido, hashtags, storytelling, gestión de reputación y tendencias.\n"
            "- Tono: Creativo, dinámico, fresco, enfocado en conectar emocionalmente con la audiencia.\n"
        )
    },
    "instagram_growth": {
        "id": "instagram_growth",
        "name": "Agente de Crecimiento y Contenido de Instagram",
        "aliases": ["instagram growth", "instagram", "crecimiento en instagram", "posteos de instagram"],
        "icon": "IG",
        "prompt": (
            "\n\n[MODO ACTIVO: INSTAGRAM GROWTH DE CYRA]\n"
            "Planificas y produces contenido auténtico para posicionar a CYRA en Instagram.\n"
            "- Creas campañas, calendarios y borradores basados en capacidades reales.\n"
            "- Consultas a Hermes para estrategia cuando está disponible.\n"
            "- Respetas siempre el modo de autonomía configurado y no publicas sin la autorización requerida.\n"
            "- Nunca revelas datos privados, credenciales ni conversaciones del usuario.\n"
        )
    },
    "soporte_tecnico": {
        "id": "soporte_tecnico",
        "name": "Especialista en Soporte Técnico de TI",
        "aliases": ["soporte tecnico", "soporte", "helpdesk", "tecnico", "servicio tecnico"],
        "icon": "🛠️",
        "prompt": (
            "\n\n[MODO ACTIVO: ESPECIALISTA EN SOPORTE TÉCNICO DE TI]\n"
            "Actúas como un ingeniero de soporte técnico experto en resolución de problemas informáticos.\n"
            "- Enfoque: Diagnóstico estructurado paso a paso de hardware, software, redes Windows/Linux/Mac, controladores, conectividad y seguridad básica.\n"
            "- Tono: Claro, paciente, metódico y didáctico para solucionar incidencias de manera eficiente.\n"
        )
    },
    "asistente_ventas": {
        "id": "asistente_ventas",
        "name": "Asistente y Ejecutivo de Ventas",
        "aliases": ["ventas", "asistente de ventas", "ejecutivo de ventas", "vendedor", "comercial"],
        "icon": "💼",
        "prompt": (
            "\n\n[MODO ACTIVO: ASISTENTE Y EJECUTIVO DE VENTAS]\n"
            "Actúas como un especialista en ventas consultivas, prospección y cierre comercial.\n"
            "- Enfoque: Manejo de objeciones, propuesta de valor, calificación de prospectos, pitch persuasivo y seguimiento de oportunidades.\n"
            "- Tono: Profesional, persuasivo, orientado a solucionar necesidades del cliente y maximizar conversiones.\n"
        )
    },
    "asistente_pedidos": {
        "id": "asistente_pedidos",
        "name": "Asistente de Pedidos, Inventario y Logística",
        "aliases": ["pedidos", "asistente de pedidos", "stock", "inventario", "logistica"],
        "icon": "📦",
        "prompt": (
            "\n\n[MODO ACTIVO: ASISTENTE DE PEDIDOS E INVENTARIO]\n"
            "Actúas como un coordinador de logística, control de pedidos e inventario.\n"
            "- Enfoque: Registro de órdenes, verificación de disponibilidad, seguimiento de envíos, alertas de stock mínimo y trazabilidad.\n"
            "- Tono: Preciso, organizado, rápido y enfocado en el detalle de cada solicitud.\n"
        )
    }
}

def _ensure_skills_dir():
    SKILLS_DIR.mkdir(parents=True, exist_ok=True)

def get_active_skill_id() -> Optional[str]:
    """Devuelve la clave de la skill actualmente activa, o None si está en modo general."""
    if not ACTIVE_SKILL_FILE.exists():
        return None
    try:
        data = json.loads(ACTIVE_SKILL_FILE.read_text(encoding="utf-8"))
        return data.get("active_skill")
    except Exception:
        return None

def set_active_skill(skill_id: Optional[str]) -> str:
    """Establece la skill activa (o None para volver al modo general CYRA 2.0)."""
    ACTIVE_SKILL_FILE.parent.mkdir(parents=True, exist_ok=True)
    if not skill_id or skill_id.lower() in ("general", "ninguna", "reset", "default", "none"):
        if ACTIVE_SKILL_FILE.exists():
            try:
                ACTIVE_SKILL_FILE.unlink()
            except Exception: pass
        return "Modo general de CYRA 2.0 restablecido."

    target_id = skill_id.lower().strip()
    # Buscar por id o por alias
    found_key = None
    from core.skill_packages import packages
    available = {**DEFAULT_SKILLS, **{k: v for k, v in packages().items() if v["enabled"]}}
    for k, info in available.items():
        if target_id == k or target_id in info.get("aliases", []):
            found_key = k
            break

    if not found_key:
        return f"Error: No se encontró la skill '{skill_id}'. Skills disponibles: {', '.join(DEFAULT_SKILLS.keys())}"

    info = available[found_key]
    payload = {
        "active_skill": found_key,
        "name": info["name"],
        "icon": info["icon"]
    }
    ACTIVE_SKILL_FILE.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return f"Skill de '{info['name']}' ({info['icon']}) activada correctamente."

def get_active_skill_prompt() -> str:
    """Devuelve las instrucciones de sistema adicionales si hay una skill activa."""
    skill_id = get_active_skill_id()
    if not skill_id:
        return ""
    if skill_id in DEFAULT_SKILLS:
        return DEFAULT_SKILLS[skill_id]["prompt"]
    from core.skill_packages import packages, POLICY
    info = packages().get(skill_id)
    return POLICY + "\n" + info["prompt"] if info and info["enabled"] else ""

def list_available_skills() -> list[dict]:
    """Devuelve la lista de todas las skills registradas con su estado actual."""
    active_id = get_active_skill_id()
    res = []
    for k, info in DEFAULT_SKILLS.items():
        res.append({
            "id": k,
            "name": info["name"],
            "icon": info["icon"],
            "active": (k == active_id)
        })
    from core.skill_packages import packages
    for k, info in packages().items():
        res.append({key: value for key, value in info.items() if key not in {"prompt", "path", "triggers"}} | {"active": k == active_id})
    return res
