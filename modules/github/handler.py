# -*- coding: utf-8 -*-
"""Handler del módulo GitHub (carga perezosa).

Sprint 3 — Adopción de `@cyra_tool`.

Este módulo demuestra el patrón "delegación con reenvío de parameters":
la nueva `git_control_v2(...)` recibe kwargs modernos y los reenvía a la
implementación legacy `actions.git_control.git_control(parameters: dict)`
preservando su contrato histórico. Cero cambios en `actions/git_control.py`.

PATRÓN
======
    @cyra_tool(name="git_control_v2", description="...", dry_run_safe=False)
    def _impl(repo: str = "", action: str = "status", branch: str = "") -> dict:
        # Mapeo de kwargs → dict legacy
        params = {"repo": repo, "action": action, "branch": branch}
        out = _legacy(params)
        return out if isinstance(out, dict) else {"ok": True, "data": out}
"""
from __future__ import annotations


# ---------------------------------------------------------------------------
# Legacy — INTACTA.
# ---------------------------------------------------------------------------
def git_control(parameters: dict, player=None, speak=None):
    """Firma legacy — delega a actions.git_control.git_control."""
    from actions.git_control import git_control as _impl
    return _impl(parameters, player=player)


# ---------------------------------------------------------------------------
# v2 — adoptada con @cyra_tool.
# ---------------------------------------------------------------------------
def _git_control_v2_impl(repo: str = "", action: str = "status",
                        branch: str = "", commit_message: str = "",
                        path: str = "") -> dict:
    """Wrapper moderno que reenvía al git_control legacy.

    Acciones soportadas (delegadas a la implementación existente):
      - status: estado del repo
      - log: últimos commits
      - diff: diferencias
      - add/commit/push/pull: operaciones git básicas
      - clone: clonar un repo
    """
    from actions.git_control import git_control as _legacy
    params: dict = {"action": action or "status"}
    if repo:
        params["repo"] = repo
    if branch:
        params["branch"] = branch
    if commit_message:
        params["commit_message"] = commit_message
    if path:
        params["path"] = path
    out = _legacy(params)
    if isinstance(out, dict):
        return out
    return {"ok": True, "data": out}


try:
    from core.tool_decorators import cyra_tool
    git_control_v2 = cyra_tool(
        name="git_control_v2",
        description=(
            "Control de Git/GitHub: status, log, diff, add, commit, push, pull, clone. "
            "Acepta repo (path o URL), action, branch, commit_message, path."
        ),
        permissions=["filesystem"],
        latency_hint="medium",
        dry_run_safe=True,   # status/log/diff no modifican nada; el resto devuelve preview
    )(_git_control_v2_impl)
except Exception:  # noqa: BLE001
    git_control_v2 = _git_control_v2_impl
