"""
hermes_connector.py — Integración de CYRA con Hermes Agent.

Hermes Agent es un servidor independiente (local o VPS) que extiende
las capacidades de CYRA para entornos empresariales:
  - Acceso a bases de datos relacionales (MySQL, PostgreSQL, SQLite)
  - Análisis de documentos técnicos y PDFs
  - Procesamiento de informes empresariales
  - Base de conocimiento empresarial con RAG
  - Coordinación multi-agente para tareas complejas
"""

import json
import subprocess
import sys
import urllib.request
import urllib.error
from pathlib import Path
from typing import Optional

BASE_DIR = Path(__file__).resolve().parent.parent
CONFIG_FILE = BASE_DIR / "config" / "cyra_config.json"
HERMES_SAFE_LAUNCHER = BASE_DIR / "scripts" / "run_hermes_cli.py"
HERMES_ADVISORY_LAUNCHER = BASE_DIR / "scripts" / "hermes_advisory_client.py"


def _safe_python_runtime() -> str:
    cfg = _get_hermes_config()
    configured = str(cfg.get("python_runtime") or "").strip()
    candidates = [
        Path(configured) if configured else None,
        Path.home() / "AppData/Local/hermes/hermes-agent/venv-official311/Scripts/python.exe",
    ]
    return str(next((path for path in candidates if path and path.is_file()), ""))


def _hermes_advisory_result(question: str,timeout_seconds=20) -> dict:
    runtime = _safe_python_runtime()
    if not runtime or not HERMES_ADVISORY_LAUNCHER.is_file():
        return {'ok':False,'error_code':'advisory_runtime_unavailable'}
    process=None
    try:
        from core.vault_knowledge import settings
        model=str(_get_hermes_config().get('advisory_model') or settings().get('model') or 'qwen2.5vl:3b')
        endpoint=str(settings().get('ollama_url') or 'http://127.0.0.1:11434').rstrip('/')+'/v1'
        budget=max(2,min(float(timeout_seconds),20))
        payload={'question':question,'model':model,'endpoint':endpoint,'timeout_seconds':budget}
        # No prompt in argv. The helper verifies the authority's effective tool
        # set BEFORE prompt.submit; requesting toolsets=[] alone is insufficient.
        process = subprocess.Popen(
            [runtime,str(HERMES_ADVISORY_LAUNCHER)],cwd=str(BASE_DIR),stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,encoding='utf-8',errors='replace',
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        try:
            stdout,stderr=process.communicate(input=json.dumps(payload,ensure_ascii=False),timeout=budget+2)
        except subprocess.TimeoutExpired:
            # The helper attaches to an existing gateway and never starts one.
            # Kill only this owned client, never the shared gateway process tree.
            process.kill()
            try:process.communicate(timeout=2)
            except subprocess.TimeoutExpired:
                if process.stdout:process.stdout.close()
                if process.stderr:process.stderr.close()
            return {'ok':False,'error_code':'advisory_timeout'}
        if process.returncode!=0:return {'ok':False,'error_code':'advisory_client_failed'}
        result=json.loads(stdout)
        if not isinstance(result,dict):raise ValueError('invalid client response')
        if result.get('ok') and not (result.get('tool_count')==0 and result.get('question_submitted') is True and isinstance(result.get('text'),str) and result['text'].strip()):
            return {'ok':False,'error_code':'advisory_evidence_missing'}
        return result
    except Exception as exc:return {'ok':False,'error_code':'advisory_transport_failure','error_type':type(exc).__name__}


def _hermes_cli_query(question: str,timeout_seconds=180) -> str:
    result=_hermes_advisory_result(question,timeout_seconds)
    return str(result.get('text') or '') if result.get('ok') else ''


def _get_hermes_config() -> dict:
    """Lee la configuración de Hermes desde cyra_config.json."""
    try:
        cfg = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        return cfg.get("hermes_agent", {})
    except Exception:
        return {}


def hermes_query(
    question: str,
    context: Optional[dict] = None,
    knowledge_scope: str = "all", timeout_seconds: float | None = None
) -> str:
    """
    Envía una consulta a Hermes Agent con contexto empresarial.
    """
    cfg = _get_hermes_config()
    if not cfg.get("enabled"):
        return "Hermes Agent no está habilitado. Activalo en Configuración → Empresa."
    if (context or {}).get('mode')=='advisory':
        advisory=_hermes_advisory_result(question,20 if timeout_seconds is None else timeout_seconds)
        if advisory.get('ok') and advisory.get('text'):return str(advisory['text'])
        code=advisory.get('error_code','advisory_unavailable')
        detail=' No se envió la consulta al modelo.' if advisory.get('question_submitted') is False else ' La consulta no quedó completada.'
        return f'Hermes no está disponible para asesoría verificada: {code}.'+detail
    
    url = cfg.get("url", "http://127.0.0.1:9119").rstrip("/")
    api_key = cfg.get("api_key", "")
    
    payload = {
        "query": question,
        "context": context or {},
        "scope": knowledge_scope,
        "language": "es"
    }
    
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {api_key}"
    }
    
    errors = []
    attempts = [
        ("/api/query", payload),
        ("/v1/chat/completions", {
            "model": str((cfg.get("models") or ["auto"])[0]),
            "messages": [{"role": "user", "content": question}],
            "context": context or {},
        }),
    ]
    for endpoint, body in attempts:
        try:
            req = urllib.request.Request(
                f"{url}{endpoint}", data=json.dumps(body).encode("utf-8"),
                headers=headers, method="POST",
            )
            with urllib.request.urlopen(req, timeout=60 if timeout_seconds is None else max(1,timeout_seconds/3)) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            answer = data.get("response") or data.get("answer")
            if not answer:
                answer = ((data.get("choices") or [{}])[0].get("message") or {}).get("content")
            if answer:
                return str(answer)
        except Exception as exc:
            errors.append(f"{endpoint}: {exc}")
    advisory = _hermes_advisory_result(question,20 if timeout_seconds is None else max(2,timeout_seconds/3))
    if advisory.get('ok') and advisory.get('text'):
        return str(advisory['text'])
    code=advisory.get('error_code','advisory_unavailable')
    return f"Hermes no está disponible por API ni asesoría verificada. " + " | ".join(errors)+f' | Asesoría: {code}'


def hermes_sync_knowledge(paths: list[str] = None) -> dict:
    """
    Sincroniza la base de conocimiento de la empresa con Hermes.
    """
    cfg = _get_hermes_config()
    if not cfg.get("enabled"):
        return {"ok": False, "error": "Hermes no habilitado"}
    
    sync_paths = paths or cfg.get("knowledge_base_paths", [])
    if not sync_paths:
        return {"ok": False, "error": "No hay rutas de conocimiento configuradas"}
    
    url = cfg.get("url", "http://127.0.0.1:9119").rstrip("/")
    api_key = cfg.get("api_key", "")
    
    payload = {"paths": sync_paths, "force_reindex": False}
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {api_key}"
    }
    
    try:
        req = urllib.request.Request(
            f"{url}/api/sync",
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method="POST"
        )
        with urllib.request.urlopen(req, timeout=60) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception as e:
        return {"ok": False, "error": str(e)}


def hermes_status() -> dict:
    """Verifica el estado de Hermes Agent."""
    cfg = _get_hermes_config()
    if not cfg.get("enabled"):
        return {"status": "disabled", "message": "Hermes no habilitado"}
    
    url = cfg.get("url", "http://127.0.0.1:9119").rstrip("/")
    
    try:
        # Hermes Desktop 0.17+ publica /api/status. Las versiones anteriores
        # utilizaban /api/health, por eso conservamos el fallback.
        req = urllib.request.Request(f"{url}/api/status", method="GET")
        with urllib.request.urlopen(req, timeout=5) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            try:
                with urllib.request.urlopen(f"{url}/openapi.json", timeout=3) as spec_resp:
                    spec = json.loads(spec_resp.read().decode("utf-8"))
                data["query_ready"] = "/api/query" in spec.get("paths", {})
            except Exception:
                data["query_ready"] = False
            return {"status": "online", "url": url, **data}
    except urllib.error.HTTPError as exc:
        if exc.code != 404:
            return {"status": "offline", "url": url, "error": str(exc)}
        try:
            req = urllib.request.Request(f"{url}/api/health", method="GET")
            with urllib.request.urlopen(req, timeout=5) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                return {"status": "online", "url": url, **data}
        except Exception as fallback_exc:
            return {"status": "offline", "url": url, "error": str(fallback_exc)}
    except Exception as e:
        for endpoint in ("/health", "/v1/models", "/openapi.json"):
            try:
                with urllib.request.urlopen(url + endpoint, timeout=4) as resp:
                    return {"status": "online", "url": url, "query_ready": endpoint in {"/v1/models", "/openapi.json"}, "endpoint": endpoint}
            except Exception:
                pass
        return {"status": "offline", "url": url, "error": str(e)}
