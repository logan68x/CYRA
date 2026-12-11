# -*- coding: utf-8 -*-
"""core/mcp_client.py — Cliente y adaptador estándar MCP (Model Context Protocol) para CYRA.

Provee:
- Descubrimiento declarativo de servidores MCP configurados en `config/mcp_servers.json`
  (con soporte para transportes `stdio` y `http` JSON-RPC 2.0).
- Resolución segura de secretos en `env`/`headers` vía `ConfigRegistry` y variables
  de entorno (`ENV:...` o `${VAR}`), sin exponer credenciales en logs ni archivos.
- Puente hacia `core.module_registry` y `core.tool_dispatcher` con puertas por plan
  (`config.plans`) y confirmación explícita humana para mutaciones externas.
- Operación limpia tanto con el SDK oficial (`mcp`) si está instalado como con transporte
  puro Python JSON-RPC 2.0 (zero-dependency fallback).
"""
from __future__ import annotations

import importlib.util
import json
import os
import re
import ssl
import subprocess
import sys
import urllib.request
from pathlib import Path
from typing import Any, Callable, Optional

BASE_DIR = (
    Path(sys.executable).resolve().parent
    if getattr(sys, "frozen", False)
    else Path(__file__).resolve().parent.parent
)
MCP_CONFIG_PATH = BASE_DIR / "config" / "mcp_servers.json"
MCP_PROTOCOL_VERSION = "2024-11-05"
_MCP_TOOL_PREFIX = "mcp__"
_ENV_PLACEHOLDER_RE = re.compile(r"\$\{([A-Za-z0-9_]+)\}")


def mcp_sdk_available() -> bool:
    """True si el SDK oficial `mcp` (modelcontextprotocol/python-sdk) está instalado."""
    return importlib.util.find_spec("mcp") is not None


def _mcp_disabled() -> bool:
    return str(os.environ.get("CYRA_DISABLE_MCP", "")).strip() in ("1", "true", "yes")


def _resolve_secret_value(raw: Any) -> str:
    """Resuelve referencias `ENV:KEY` o `${KEY}` usando os.environ y ConfigRegistry."""
    text = str(raw or "")
    if text.startswith("ENV:"):
        key_name = text[4:].strip()
        return _lookup_env_or_registry(key_name)
    if "${" in text:
        return _ENV_PLACEHOLDER_RE.sub(lambda m: _lookup_env_or_registry(m.group(1)), text)
    return text


def _lookup_env_or_registry(key_name: str) -> str:
    if not key_name:
        return ""
    val = os.environ.get(key_name)
    if val:
        return val
    try:
        from core.config_registry import get_secret
        for candidate in (key_name, key_name.lower()):
            sec = get_secret(candidate, "")
            if sec:
                return str(sec)
    except Exception:
        pass
    return ""


def load_mcp_servers_config(config_path: Path | None = None) -> dict[str, dict[str, Any]]:
    """Carga el mapa `mcpServers` desde JSON tolerando ausencia del archivo."""
    if _mcp_disabled():
        return {}
    path = config_path or MCP_CONFIG_PATH
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    servers = data.get("mcpServers") if isinstance(data, dict) else {}
    if not isinstance(servers, dict):
        return {}
    clean: dict[str, dict[str, Any]] = {}
    for raw_id, cfg in servers.items():
        sid = re.sub(r"[^a-zA-Z0-9_-]", "_", str(raw_id or "").strip())
        if sid and isinstance(cfg, dict):
            clean[sid] = dict(cfg)
    return clean


def _normalize_server_env(raw_env: Any) -> dict[str, str]:
    env = dict(os.environ)
    if isinstance(raw_env, dict):
        for k, v in raw_env.items():
            resolved = _resolve_secret_value(v)
            if resolved:
                env[str(k)] = resolved
    return env


def _normalize_headers(raw_headers: Any) -> dict[str, str]:
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if isinstance(raw_headers, dict):
        for k, v in raw_headers.items():
            resolved = _resolve_secret_value(v)
            if resolved:
                headers[str(k)] = resolved
    return headers


def _stdio_rpc_exchange(
    server_cfg: dict[str, Any],
    method: str,
    params: dict[str, Any] | None = None,
    *,
    timeout: float = 20.0,
) -> dict[str, Any]:
    """Ejecuta handshake `initialize` + llamada JSON-RPC sobre un servidor MCP stdio."""
    command = str(server_cfg.get("command") or "").strip()
    if not command:
        raise ValueError("Servidor MCP stdio sin 'command' configurado.")
    args = [str(a) for a in (server_cfg.get("args") or [])]
    env = _normalize_server_env(server_cfg.get("env"))
    cwd = server_cfg.get("cwd") or str(BASE_DIR)

    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    proc = subprocess.Popen(
        [command, *args],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        cwd=str(cwd),
        creationflags=creationflags,
    )
    requests_payload = [
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": MCP_PROTOCOL_VERSION,
                "capabilities": {},
                "clientInfo": {"name": "cyra-mcp-client", "version": "1.0.0"},
            },
        },
        {"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}},
        {"jsonrpc": "2.0", "id": 2, "method": method, "params": params or {}},
    ]
    wire_input = "\n".join(json.dumps(item, ensure_ascii=False) for item in requests_payload) + "\n"
    try:
        stdout_data, stderr_data = proc.communicate(input=wire_input, timeout=timeout)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.communicate()
        raise TimeoutError(f"Servidor MCP '{command}' superó timeout de {timeout}s.")
    finally:
        if proc.poll() is None:
            proc.kill()

    target_resp = None
    for line in (stdout_data or "").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except Exception:
            continue
        if isinstance(msg, dict) and msg.get("id") == 2:
            target_resp = msg
            break
    if target_resp is None:
        err_tail = (stderr_data or "").strip()[:300]
        raise RuntimeError(f"Sin respuesta JSON-RPC válida para '{method}'. {err_tail}".strip())
    if "error" in target_resp and target_resp["error"]:
        raise RuntimeError(f"Error MCP ({method}): {target_resp['error']}")
    return target_resp.get("result") if isinstance(target_resp.get("result"), dict) else {}


def _http_rpc_exchange(
    server_cfg: dict[str, Any],
    method: str,
    params: dict[str, Any] | None = None,
    *,
    timeout: float = 20.0,
) -> dict[str, Any]:
    """Ejecuta una llamada JSON-RPC 2.0 sobre transporte HTTP MCP."""
    url = str(server_cfg.get("url") or "").strip()
    if not (url.startswith("http://") or url.startswith("https://")):
        raise ValueError("Servidor MCP HTTP requiere URL http:// o https://.")
    payload = json.dumps(
        {"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}},
        ensure_ascii=False,
    ).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=payload,
        headers=_normalize_headers(server_cfg.get("headers")),
        method="POST",
    )
    ctx = ssl.create_default_context() if url.startswith("https://") else None
    with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
        body = json.loads(resp.read().decode("utf-8"))
    if isinstance(body, dict) and body.get("error"):
        raise RuntimeError(f"Error MCP HTTP ({method}): {body['error']}")
    return body.get("result") if isinstance(body, dict) and isinstance(body.get("result"), dict) else {}


def _rpc_call(
    server_cfg: dict[str, Any],
    method: str,
    params: dict[str, Any] | None = None,
    *,
    timeout: float = 20.0,
) -> dict[str, Any]:
    transport = str(server_cfg.get("transport") or ("http" if server_cfg.get("url") else "stdio")).lower()
    if transport == "http":
        return _http_rpc_exchange(server_cfg, method, params, timeout=timeout)
    if transport == "stdio":
        return _stdio_rpc_exchange(server_cfg, method, params, timeout=timeout)
    raise ValueError(f"Transporte MCP no soportado: '{transport}'")


def make_mcp_tool_name(server_id: str, remote_tool_name: str) -> str:
    """Construye un identificador estable `mcp__<server_id>__<tool>`."""
    clean_srv = re.sub(r"[^a-zA-Z0-9_-]", "_", server_id)
    clean_tool = re.sub(r"[^a-zA-Z0-9_.-]", "_", remote_tool_name)
    return f"{_MCP_TOOL_PREFIX}{clean_srv}__{clean_tool}"


def parse_mcp_tool_name(full_name: str) -> tuple[str, str] | None:
    """Extrae `(server_id, remote_tool_name)` si `full_name` usa prefijo `mcp__`."""
    if not isinstance(full_name, str) or not full_name.startswith(_MCP_TOOL_PREFIX):
        return None
    rest = full_name[len(_MCP_TOOL_PREFIX):]
    if "__" not in rest:
        return None
    server_id, remote_name = rest.split("__", 1)
    if not server_id or not remote_name:
        return None
    return server_id, remote_name


def _server_allowed_for_plan(server_cfg: dict[str, Any], plan: str | None = None) -> bool:
    if not server_cfg.get("enabled", False):
        return False
    feature = server_cfg.get("feature")
    if not feature:
        return True
    try:
        from config.plans import has_feature, normalize_plan
        from config.license_manager import installed_plan
        eff_plan = normalize_plan(plan or installed_plan())
        return has_feature(eff_plan, str(feature))
    except Exception:
        return False


def mcp_tool_policy(full_name: str, *, plan: str | None = None, config_path: Path | None = None) -> dict[str, Any]:
    """Evalúa política de permiso por plan y confirmación humana para una tool MCP."""
    parsed = parse_mcp_tool_name(full_name)
    if not parsed:
        return {"known": False, "allowed": False, "confirm_required": True, "reason": "Nombre MCP inválido"}
    server_id, _ = parsed
    servers = load_mcp_servers_config(config_path)
    cfg = servers.get(server_id)
    if not cfg:
        return {"known": False, "allowed": False, "confirm_required": True, "reason": f"Servidor MCP '{server_id}' no registrado"}
    if not cfg.get("enabled", False):
        return {"known": True, "allowed": False, "confirm_required": True, "reason": f"Servidor MCP '{server_id}' deshabilitado"}
    if not _server_allowed_for_plan(cfg, plan):
        return {
            "known": True,
            "allowed": False,
            "confirm_required": bool(cfg.get("confirm_required", True)),
            "reason": f"El plan actual no habilita la feature '{cfg.get('feature')}' para MCP '{server_id}'.",
        }
    return {
        "known": True,
        "allowed": True,
        "confirm_required": bool(cfg.get("confirm_required", True)),
        "feature": cfg.get("feature"),
        "server_id": server_id,
    }


def list_configured_servers(plan: str | None = None, config_path: Path | None = None) -> list[dict[str, Any]]:
    """Lista los servidores MCP configurados y su elegibilidad sin ejecutar binarios."""
    servers = load_mcp_servers_config(config_path)
    out: list[dict[str, Any]] = []
    for sid, cfg in servers.items():
        out.append({
            "id": sid,
            "enabled": bool(cfg.get("enabled", False)),
            "allowed": _server_allowed_for_plan(cfg, plan),
            "transport": str(cfg.get("transport") or ("http" if cfg.get("url") else "stdio")),
            "feature": cfg.get("feature"),
            "confirm_required": bool(cfg.get("confirm_required", True)),
            "description": str(cfg.get("description") or ""),
        })
    return out


def discover_mcp_tools(
    server_id: str | None = None,
    *,
    plan: str | None = None,
    config_path: Path | None = None,
    timeout: float = 15.0,
) -> list[dict[str, Any]]:
    """Consulta `tools/list` en servidores MCP activos y devuelve specs normalizados."""
    servers = load_mcp_servers_config(config_path)
    tools: list[dict[str, Any]] = []
    for sid, cfg in servers.items():
        if server_id and sid != server_id:
            continue
        if not _server_allowed_for_plan(cfg, plan):
            continue
        result = _rpc_call(cfg, "tools/list", {}, timeout=timeout)
        for item in result.get("tools") or []:
            if not isinstance(item, dict) or not item.get("name"):
                continue
            remote_name = str(item["name"])
            tools.append({
                "name": make_mcp_tool_name(sid, remote_name),
                "server_id": sid,
                "remote_name": remote_name,
                "description": str(item.get("description") or ""),
                "inputSchema": item.get("inputSchema") or {"type": "object", "properties": {}},
                "feature": cfg.get("feature"),
                "confirm_required": bool(cfg.get("confirm_required", True)),
            })
    return tools


def call_mcp_tool(
    full_tool_name: str,
    arguments: dict[str, Any] | None = None,
    *,
    confirmed: bool = False,
    plan: str | None = None,
    config_path: Path | None = None,
    timeout: float = 30.0,
) -> dict[str, Any]:
    """Invoca una herramienta MCP verificando políticas de plan y confirmación."""
    parsed = parse_mcp_tool_name(full_tool_name)
    if not parsed:
        return {"ok": False, "error": f"Nombre de herramienta MCP inválido: '{full_tool_name}'"}
    server_id, remote_name = parsed
    policy = mcp_tool_policy(full_tool_name, plan=plan, config_path=config_path)
    if not policy["allowed"]:
        return {"ok": False, "error": policy["reason"], "server": server_id, "tool": remote_name}
    if policy["confirm_required"] and not confirmed:
        return {
            "ok": False,
            "confirmation_required": True,
            "error": f"'{full_tool_name}' requiere confirmación explícita del usuario.",
            "server": server_id,
            "tool": remote_name,
        }
    servers = load_mcp_servers_config(config_path)
    cfg = servers[server_id]
    try:
        res = _rpc_call(
            cfg,
            "tools/call",
            {"name": remote_name, "arguments": dict(arguments or {})},
            timeout=timeout,
        )
        content_items = res.get("content") if isinstance(res, dict) else []
        texts = [
            str(c.get("text"))
            for c in (content_items or [])
            if isinstance(c, dict) and c.get("type") == "text" and c.get("text") is not None
        ]
        is_error = bool(res.get("isError", False)) if isinstance(res, dict) else False
        return {
            "ok": not is_error,
            "server": server_id,
            "tool": remote_name,
            "text": "\n".join(texts),
            "raw": res,
        }
    except Exception as exc:
        return {"ok": False, "server": server_id, "tool": remote_name, "error": f"{type(exc).__name__}: {exc}"}


def make_mcp_tool_callable(full_tool_name: str, *, config_path: Path | None = None) -> Optional[Callable]:
    """Envuelve una herramienta MCP registrada como callable estándar de CYRA."""
    policy = mcp_tool_policy(full_tool_name, config_path=config_path)
    if not policy.get("known") or not policy.get("allowed"):
        return None

    def _mcp_handler(parameters: dict | None = None, player=None, speak=None, _confirmed: bool = False, **extra):
        args = dict(parameters or {})
        confirmed = bool(_confirmed or args.pop("_confirmed", False))
        if not args and extra:
            args = dict(extra)
        return call_mcp_tool(full_tool_name, args, confirmed=confirmed, config_path=config_path)

    _mcp_handler.__name__ = full_tool_name
    return _mcp_handler


def mcp_health(config_path: Path | None = None) -> dict[str, Any]:
    """Resumen ligero del subsistema MCP para diagnóstico."""
    servers = list_configured_servers(config_path=config_path)
    return {
        "sdk_installed": mcp_sdk_available(),
        "disabled": _mcp_disabled(),
        "config_exists": (config_path or MCP_CONFIG_PATH).exists(),
        "total_servers": len(servers),
        "enabled_servers": sum(1 for s in servers if s["enabled"]),
        "servers": servers,
    }
