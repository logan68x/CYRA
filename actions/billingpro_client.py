"""Cliente de la API REST de BillingPro (sistema de billing local).

Permite que CYRA consulte facturas por cobrar, facturas/pagos por pagar y
vencimientos, sin tocar la base de datos directamente: usa la API documentada
en `http://<host>/billingpro/api.php?action=...` con el header `X-API-Key`.

Configuración (config/billingpro.json):
    { "url": "http://localhost/billingpro", "api_key": "<X-API-Key>" }
"""
from __future__ import annotations

import json
from pathlib import Path

import requests


BASE_DIR = Path(__file__).resolve().parent.parent
CONFIG_PATH = BASE_DIR / "config" / "billingpro.json"
DEFAULT_URL = "http://localhost/billingpro"


def _config() -> dict:
    try:
        data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def _base_url() -> str:
    return str(_config().get("url") or DEFAULT_URL).strip().rstrip("/")


def _api_key() -> str:
    return str(_config().get("api_key") or "").strip()


def _call(action: str, params: dict | None = None) -> dict:
    """Llama a api.php?action=... y normaliza la respuesta a {ok, ...}."""
    url = f"{_base_url()}/api.php"
    headers = {"Accept": "application/json"}
    key = _api_key()
    if key:
        headers["X-API-Key"] = key
    try:
        resp = requests.get(url, params={"action": action, **(params or {})}, headers=headers, timeout=15)
        try:
            data = resp.json()
        except ValueError:
            return {"ok": False, "error": f"Respuesta no-JSON ({resp.status_code})"}
        if not isinstance(data, dict):
            return {"ok": False, "error": "Respuesta inesperada."}
        data.setdefault("ok", resp.ok)
        if resp.status_code == 401:
            data["error"] = data.get("error") or "API key inválida o faltante."
        return data
    except requests.RequestException as exc:
        return {"ok": False, "error": f"BillingPro no accesible: {exc}"}


def dashboard() -> dict:
    """KPIs y próximos vencimientos (por_cobrar, por_pagar, vencen_7d)."""
    return _call("dashboard")


def invoices_due(days: int = 7) -> dict:
    """Facturas por cobrar que vencen en los próximos `days` días."""
    return _call("invoices_due_soon", {"days": int(days or 7)})


def payables_due(days: int = 7) -> dict:
    """Pagos a proveedores que vencen en los próximos `days` días."""
    return _call("payables_due_soon", {"days": int(days or 7)})


def aging() -> dict:
    """Antigüedad de deuda: facturas/pagos por tramos (corriente, 30/60/90)."""
    return _call("reports_aging")


def _money(value, currency: str = "ARS") -> str:
    try:
        return f"{float(value):,.2f} {currency}"
    except (TypeError, ValueError):
        return f"{value} {currency}"


def resumen() -> str:
    """Resumen legible para CYRA: qué cobrar, qué pagar y qué vence pronto."""
    if not _api_key():
        return (
            "BillingPro aún no está configurado. Abrí Configuración -> BillingPro "
            "y cargá la URL y la API key (la generás dentro de BillingPro)."
        )
    d = dashboard()
    if not d.get("ok"):
        return f"No se pudo consultar BillingPro: {d.get('error') or 'error desconocido'}."

    kpis = d.get("kpis") or {}
    lineas = ["Resumen BillingPro:"]
    por_cobrar = kpis.get("por_cobrar") or {}
    por_pagar = kpis.get("por_pagar") or {}
    if isinstance(por_cobrar, dict):
        lineas.append("• Por cobrar: " + ", ".join(f"{_money(v, c)}" for c, v in por_cobrar.items() if v))
    elif por_cobrar:
        lineas.append(f"• Por cobrar: {por_cobrar}")
    if isinstance(por_pagar, dict):
        lineas.append("• Por pagar: " + ", ".join(f"{_money(v, c)}" for c, v in por_pagar.items() if v))
    elif por_pagar:
        lineas.append(f"• Por pagar: {por_pagar}")
    vencen = kpis.get("vencen_7d")
    if vencen is not None:
        lineas.append(f"• Vencen en 7 días: {vencen}")

    proximos = d.get("proximos") or []
    if proximos:
        lineas.append("• Próximos vencimientos:")
        for p in proximos[:8]:
            if isinstance(p, dict):
                lineas.append(
                    f"  - [{p.get('tipo', '?')}] {p.get('titulo', p.get('id', ''))} "
                    f"vence {p.get('fecha', '?')} por {p.get('monto', '?')} {p.get('moneda', 'ARS')}"
                )
    return "\n".join(lineas)


def billingpro(parameters: dict | None = None, player=None) -> str:
    """Punto de entrada para el dispatch de herramientas de CYRA.

    action: resumen (por defecto) | dashboard | cobrar | pagar | aging
    """
    parameters = parameters or {}
    action = str(parameters.get("action") or "resumen").strip().lower()
    if action == "dashboard":
        return json.dumps(dashboard(), ensure_ascii=False, default=str)
    if action == "cobrar":
        return json.dumps(invoices_due(int(parameters.get("days", 7) or 7)), ensure_ascii=False, default=str)
    if action == "pagar":
        return json.dumps(payables_due(int(parameters.get("days", 7) or 7)), ensure_ascii=False, default=str)
    if action == "aging":
        return json.dumps(aging(), ensure_ascii=False, default=str)
    return resumen()


if __name__ == "__main__":
    print(resumen())
