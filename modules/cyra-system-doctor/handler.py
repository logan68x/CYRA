# -*- coding: utf-8 -*-
"""
Módulo: cyra-system-doctor
==========================
Diagnóstico integral del sistema CYRA + Windows.

Sprint 3 — Módulo NUEVO del roadmap §2.12.

CAPACIDADES
===========
- `system_doctor(action='diagnose')`  → reporte integral: servicios, disco,
  logs recientes, backups, integridad de config.
- `system_doctor(action='heal')`      → auto-sanación conservadora: limpia
  logs viejos, propone rotar api_keys.enc, sugiere cerrar WhatsApp si la
  sesión está vencida.

FUENTES DE DATOS
================
- `core.health.scoreboard()` → estado de los 10 servicios.
- `core.config_registry.diagnostics()` → estado de cifrado y secretos.
- `core.audit.recent(N)` → últimos eventos para detectar errores.
- `pathlib` directo → tamaño de logs/, backups/, módulo discovery.

El módulo NO modifica archivos del usuario sin pedir confirmación
(safety.dry_run=True por defecto; usar action='heal_run' para aplicar).
"""
from __future__ import annotations

from pathlib import Path


MODULE_ID = "cyra-system-doctor"
MODULE_VERSION = "1.0.0"
BASE_DIR = Path(__file__).resolve().parent.parent.parent
LOGS_DIR = BASE_DIR / "logs"
BACKUPS_DIR = BASE_DIR / "backups"


# ---------------------------------------------------------------------------
# Helpers internos.
# ---------------------------------------------------------------------------
def _dir_size_mb(path: Path) -> float:
    total = 0
    try:
        for p in path.rglob("*"):
            if p.is_file():
                total += p.stat().st_size
    except Exception:
        pass
    return round(total / (1024 * 1024), 2)


def _last_backup_age_hours() -> float | None:
    if not BACKUPS_DIR.exists():
        return None
    candidates = [p for p in BACKUPS_DIR.rglob("*") if p.is_file()]
    if not candidates:
        return None
    import time as _t
    newest = max(candidates, key=lambda p: p.stat().st_mtime)
    return round((_t.time() - newest.stat().st_mtime) / 3600, 2)


def _recent_log_errors(hours: int = 24) -> int:
    """Cuenta líneas con 'ERROR' / 'Traceback' en CYRA.log recientes."""
    log = BASE_DIR / "CYRA.log"
    if not log.exists():
        return 0
    import time as _t
    age_s = _t.time() - log.stat().st_mtime
    if age_s > hours * 3600:
        return 0
    try:
        text = log.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return 0
    keywords = ("ERROR", "Traceback", "CRITICAL")
    return sum(1 for ln in text.splitlines() if any(k in ln for k in keywords))


def _integrity_check() -> dict:
    """Verifica que los archivos de configuración sean JSON válido."""
    out = {"ok": True, "files": []}
    for name in ("cyra_config.json", "modules.json",
                 "personality_profiles.json", "plans.py"):
        p = BASE_DIR / "config" / name
        if not p.exists():
            out["files"].append({"name": name, "ok": None, "detail": "missing"})
            continue
        try:
            if p.suffix == ".json":
                import json as _j
                _j.loads(p.read_text(encoding="utf-8"))
                out["files"].append({"name": name, "ok": True, "detail": "json válido"})
            else:
                out["files"].append({"name": name, "ok": True,
                                     "detail": "presente"})
        except Exception as e:  # noqa: BLE001
            out["ok"] = False
            out["files"].append({"name": name, "ok": False,
                                 "detail": f"{type(e).__name__}: {e}"})
    return out


# ---------------------------------------------------------------------------
# Implementación subyacente.
# ---------------------------------------------------------------------------
def _diagnose_impl() -> dict:
    try:
        from core.health import scoreboard
        health = scoreboard()
    except Exception as e:  # noqa: BLE001
        health = {"error": f"{type(e).__name__}: {e}"}
    try:
        from core.config_registry import get_registry
        cfg_diag = get_registry().diagnostics()
    except Exception as e:  # noqa: BLE001
        cfg_diag = {"error": f"{type(e).__name__}: {e}"}
    try:
        from core.audit import recent
        audit_events = recent(10)
    except Exception:
        audit_events = []
    integrity = _integrity_check()
    last_backup_h = _last_backup_age_hours()
    log_errors = _recent_log_errors(24)
    logs_mb = _dir_size_mb(LOGS_DIR) if LOGS_DIR.exists() else 0.0

    # Heurísticas de sugerencias.
    suggestions: list[str] = []
    if isinstance(health, dict):
        for name, st in (health.get("statuses") or {}).items():
            if isinstance(st, dict) and not st.get("ok"):
                suggestions.append(
                    f"Servicio '{name}' no disponible: {st.get('detail')}")
    if cfg_diag.get("fernet_ok") is False:
        suggestions.append("Fernet no disponible; secretos en plano.")
    if not cfg_diag.get("encryption_key_exists"):
        suggestions.append("Falta .encryption.key; instalá cryptography.")
    if last_backup_h is not None and last_backup_h > 168:
        suggestions.append(f"Último backup hace {last_backup_h}h — generar uno nuevo.")
    elif last_backup_h is None:
        suggestions.append("No hay backups aún; crear uno inicial.")
    if log_errors > 50:
        suggestions.append(f"{log_errors} errores en CYRA.log (24h) — revisar.")
    if logs_mb > 200:
        suggestions.append(f"logs/ pesa {logs_mb} MB — purgar antiguos.")

    return {
        "ok": True,
        "module": {"id": MODULE_ID, "version": MODULE_VERSION},
        "health": health,
        "config": cfg_diag,
        "integrity": integrity,
        "audit_tail_count": len(audit_events),
        "last_backup_hours": last_backup_h,
        "log_errors_24h": log_errors,
        "logs_size_mb": logs_mb,
        "suggestions": suggestions,
        "summary": {
            "services_ok": (health.get("ok_count") if isinstance(health, dict) else None),
            "services_total": (health.get("total") if isinstance(health, dict) else None),
            "config_intact": integrity.get("ok", False),
        },
    }


def _heal_impl(apply: bool = False) -> dict:
    """Auto-sanación conservadora. Si apply=False (default), sólo PLANEA."""
    plan: list[dict] = []
    # 1. logs antiguos (>30 días)
    if LOGS_DIR.exists():
        import time as _t
        cutoff = _t.time() - 30 * 86400
        old = [p for p in LOGS_DIR.glob("*.log")
               if p.stat().st_mtime < cutoff]
        if old:
            plan.append({
                "action": "purge_old_logs",
                "would_delete": [str(p) for p in old[:20]],
                "count": len(old),
            })
    # 2. backups antiguos (>10)
    if BACKUPS_DIR.exists():
        bk = sorted([p for p in BACKUPS_DIR.rglob("*.tar.gz")],
                    key=lambda p: p.stat().st_mtime, reverse=True)
        if len(bk) > 10:
            plan.append({
                "action": "prune_old_backups",
                "would_delete": [str(p) for p in bk[10:]],
                "count": len(bk) - 10,
            })
    # 3. Verificar cifrado
    try:
        from core.config_registry import get_registry
        diag = get_registry().diagnostics()
        if not diag.get("encryption_key_exists"):
            plan.append({
                "action": "rotate_encryption_key",
                "detail": "Generar nueva .encryption.key (no rompe api_keys.enc existente).",
            })
    except Exception:
        pass

    applied: list[str] = []
    if apply and plan:
        # Aplicar purge_old_logs de forma segura.
        for step in plan:
            if step["action"] == "purge_old_logs":
                for fp in step.get("would_delete", []):
                    try:
                        Path(fp).unlink()
                        applied.append(fp)
                    except Exception:
                        pass
            elif step["action"] == "prune_old_backups":
                for fp in step.get("would_delete", []):
                    try:
                        Path(fp).unlink()
                        applied.append(fp)
                    except Exception:
                        pass
    return {
        "ok": True,
        "module": {"id": MODULE_ID, "version": MODULE_VERSION},
        "apply": apply,
        "plan": plan,
        "applied": applied,
    }


# ---------------------------------------------------------------------------
# Legacy + v2 tools.
# ---------------------------------------------------------------------------
def system_doctor(parameters: dict, player=None, speak=None):
    """Legacy-compatible: enruta según parameters['action']."""
    action = "diagnose"
    if isinstance(parameters, dict):
        action = str(parameters.get("action") or "diagnose").lower()
    if action in ("heal", "heal_run"):
        return system_doctor_heal_v2(apply=(action == "heal_run"))
    return system_doctor_diagnose_v2()


try:
    from core.tool_decorators import cyra_tool
    system_doctor_diagnose_v2 = cyra_tool(
        name="system_doctor_diagnose_v2",
        description=(
            "Diagnóstico integral de CYRA: servicios externos, cifrado de "
            "secretos, integridad de config, backups, errores en logs. "
            "Devuelve summary + suggestions accionables."
        ),
        permissions=[],
        latency_hint="medium",
        dry_run_safe=True,
    )(_diagnose_impl)
except Exception:  # noqa: BLE001
    system_doctor_diagnose_v2 = _diagnose_impl

try:
    system_doctor_heal_v2 = cyra_tool(
        name="system_doctor_heal_v2",
        description=(
            "Auto-sanación conservadora: purga logs >30 días, prune backups "
            "manteniendo los 10 más recientes. Si apply=False sólo PLANEA."
        ),
        permissions=["filesystem"],
        latency_hint="medium",
        dry_run_safe=True,
    )(_heal_impl)
except Exception:  # noqa: BLE001
    def system_doctor_heal_v2(apply: bool = False):  # type: ignore[no-redef]
        return _heal_impl(apply=apply)
