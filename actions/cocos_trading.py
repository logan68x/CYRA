"""cocos_trading.py — Módulo de Trading para CYRA conectado a Cocos Capital.

Permite a CYRA:
- Leer el saldo disponible y posiciones del usuario en app.cocos.capital
- Analizar la cartera y recomendar inversiones
- Ejecutar compras/ventas de compra y venta de Acciones y CEDEARs con CDP
  (usando el navegador del usuario, en modo login HTTPS sin guardar secretos)

SEGURIDAD:
- **NUNCA opera sin confirmación explícita del usuario** (excepto en modo `auto`
  configurado explícitamente).
- Cada compra/venta pide confirmación vía Telegram/UI antes de enviar.
- Las órdenes se registran en el Vault (CYRA_Agents/Trading/) para auditoría.
- Límite diario de operaciones configurable.

REQUISITOS:
- Chrome del usuario abierto con puerto de depuración 9222 (usar
  scripts/Iniciar-Chrome-CYRA.cmd).
- Sesión iniciada en app.cocos.capital.
"""

from __future__ import annotations

import json
import re
import threading
import time
from dataclasses import dataclass, field, asdict
from datetime import datetime
from pathlib import Path
from typing import Any, Optional, List

_LOG_PATH = Path(__file__).resolve().parent.parent / "logs" / "cocos_trading.log"
_VAULT_DIR_NAME = "CYRA_Agents/Trading"
_TRADES_FILE = "trades.jsonl"
_ANALYSIS_FILE = "analysis.json"

import logging
logging.basicConfig(
    filename=str(_LOG_PATH),
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
_LOG = logging.getLogger("cocos_trading")

_CDP_DEFAULT = "http://localhost:9222"
_COCOS_URL = "https://app.cocos.capital"
_MAX_DAILY_TRADES = 5  # safety cap

# ============================================================
# Modelos de Datos
# ============================================================

@dataclass
class Position:
    symbol: str
    market: str  # "ACCION" | "CEDEAR" | "BONO" | "DOLAR" | "CRYPTO" | "PLAZO_FIJO"
    quantity: float
    avg_price: float
    current_price: float = 0.0
    currency: str = "ARS"
    pnl_pct: float = 0.0
    pnl_abs: float = 0.0

    @property
    def market_value(self) -> float:
        return self.quantity * self.current_price

@dataclass
class PortfolioSnapshot:
    timestamp: float
    available_cash_ars: float = 0.0
    available_cash_usd: float = 0.0
    total_value_ars: float = 0.0
    positions: List[Position] = field(default_factory=list)
    raw: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        d = asdict(self)
        d["positions"] = [asdict(p) for p in self.positions]
        return d

@dataclass
class TradeOrder:
    timestamp: float
    symbol: str
    market: str
    side: str  # "buy" | "sell"
    quantity: float
    price: float
    total_amount: float
    status: str = "PENDING"  # PENDING | CONFIRMED | EXECUTED | FAILED | CANCELLED
    notes: str = ""
    order_id: str = ""

@dataclass
class Recommendation:
    action: str              # "buy" | "sell" | "hold"
    symbol: str
    market: str
    rationale: str
    suggested_quantity: float = 0.0
    suggested_price: float = 0.0
    expected_amount: float = 0.0
    confidence: float = 0.0  # 0-1

# ============================================================
# Persistencia en Vault
# ============================================================

def _vault_dir() -> Path:
    try:
        from actions.obsidian_brain import get_vault_dir
        base = Path(str(get_vault_dir()))
    except Exception:
        base = Path.home() / "ObsidianVault"
    p = base / _VAULT_DIR_NAME
    p.mkdir(parents=True, exist_ok=True)
    return p

def _append_trade(order: TradeOrder) -> None:
    p = _vault_dir() / _TRADES_FILE
    try:
        with open(p, "a", encoding="utf-8") as f:
            f.write(json.dumps(asdict(order), ensure_ascii=False) + "\n")
    except Exception as e:
        _LOG.error(f"No pude escribir trade: {e}")

def _save_analysis(snapshot: PortfolioSnapshot, recommendations: List[Recommendation]) -> None:
    p = _vault_dir() / _ANALYSIS_FILE
    try:
        data = {
            "timestamp": snapshot.timestamp,
            "snapshot": snapshot.to_dict(),
            "recommendations": [asdict(r) for r in recommendations],
        }
        with open(p, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception as e:
        _LOG.error(f"No pude guardar análisis: {e}")

def _daily_trade_count() -> int:
    p = _vault_dir() / _TRADES_FILE
    if not p.exists():
        return 0
    today = datetime.now().strftime("%Y-%m-%d")
    count = 0
    try:
        with open(p, "r", encoding="utf-8") as f:
            for line in f:
                try:
                    d = json.loads(line)
                    ts = datetime.fromtimestamp(d.get("timestamp", 0))
                    if ts.strftime("%Y-%m-%d") == today:
                        count += 1
                except Exception:
                    continue
    except Exception:
        pass
    return count

# ============================================================
# Conexión CDP a Chrome del usuario
# ============================================================

def _connect(endpoint: str = _CDP_DEFAULT):
    """Conecta al Chrome de Cocos (CDP). Retorna (pw, browser, context, page)."""
    from playwright.sync_api import sync_playwright
    pw = sync_playwright().start()
    try:
        browser = pw.chromium.connect_over_cdp(endpoint, timeout=8000)
    except Exception as e:
        pw.stop()
        raise RuntimeError(
            f"No se pudo conectar a Chrome en {_CDP_DEFAULT}. "
            "Ejecutá scripts/Iniciar-Chrome-CYRA.cmd y verificá que estés "
            "logueado en app.cocos.capital."
        ) from e
    contexts = browser.contexts
    ctx = contexts[0] if contexts else browser.new_context()
    # Buscar pestaña con Cocos abierta o crear una nueva
    page = None
    for p in ctx.pages:
        if "cocos.capital" in p.url:
            page = p
            break
    if page is None:
        page = ctx.new_page()
        page.goto(_COCOS_URL, wait_until="domcontentloaded", timeout=45000)
    page.wait_for_timeout(1500)
    return pw, browser, ctx, page

# ============================================================
# Lectura de datos de Cocos
# ============================================================

_JS_SCRAPER_PORTFOLIO = r"""
() => {
  const out = {
    available_cash_ars: 0,
    available_cash_usd: 0,
    total_value_ars: 0,
    positions: [],
    raw_text: document.body.innerText.slice(0, 12000),
    title: document.title,
    url: location.href,
  };
  // Heurística: Cocos usa textos tipo "$ 1.234,56" para montos, "ARS" / "USD"
  // y porcentajes con "%" o "+/-". Buscamos líneas que parezcan tickers.
  const txt = out.raw_text;
  const lines = txt.split(/\n+/).map(s => s.trim()).filter(Boolean);
  // Capturar líneas que tengan " $ " y número, símbolos con mayúsculas (3-6 chars)
  // o porcentajes +/-.
  out.sample_lines = lines.slice(0, 200);
  return out;
}
"""

def read_portfolio(endpoint: str = _CDP_DEFAULT) -> PortfolioSnapshot:
    """Lee el portfolio del usuario desde Cocos."""
    pw, browser, _ctx, page = _connect(endpoint=endpoint)
    try:
        # Detectar si estamos en pantalla de login / sign-in
        if any(w in page.url.lower() for w in ("sign-in", "login", "ingresar", "auth")):
            snap = PortfolioSnapshot(
                timestamp=time.time(),
                raw={"url": page.url, "is_logged_in": False, "raw_text": "Pendiente de inicio de sesion"},
            )
            return snap
        # Asegurar que estamos en la sección correcta
        if "cocos.capital" not in page.url:
            page.goto(_COCOS_URL + "/portfolio", wait_until="domcontentloaded", timeout=45000)
            page.wait_for_timeout(2000)
        # Tomar snapshot del DOM
        data = page.evaluate(_JS_SCRAPER_PORTFOLIO)
        snap = PortfolioSnapshot(
            timestamp=time.time(),
            raw=data,
        )
        # Parseo heurístico del texto
        snap.available_cash_ars, snap.available_cash_usd, snap.total_value_ars = _parse_money(data.get("raw_text", ""))
        snap.positions = _parse_positions(data.get("sample_lines", []))
        return snap
    finally:
        try:
            pw.stop()
        except Exception:
            pass

_MONEY_RE = re.compile(r"\$?\s?([0-9]{1,3}(?:\.[0-9]{3})*(?:,[0-9]+)?|[0-9]+(?:[\.,][0-9]+)?)")
_PCT_RE = re.compile(r"([+-]\s?[0-9]+(?:[\.,][0-9]+)?)\s*%")

def _parse_money(text: str) -> tuple[float, float, float]:
    """Heurística: extrae primer monto ARS, primer monto USD y total."""
    ars = 0.0
    usd = 0.0
    total = 0.0
    # Buscar líneas que digan "ARS" o "USD"
    for line in text.splitlines():
        l = line.strip()
        m = _MONEY_RE.search(l)
        if not m:
            continue
        val = _to_float(m.group(1))
        if val is None:
            continue
        if "USD" in l and usd == 0:
            usd = val
        elif "ARS" in l and ars == 0:
            ars = val
        elif "total" in l.lower() and total == 0:
            total = val
    # Si no se encontró total, usar el mayor ARS
    if total == 0 and (ars or usd):
        total = ars + (usd * 1850)  # default MEP ~$1850 USD/ARS
    return ars, usd, total

def _to_float(s: str) -> Optional[float]:
    s = s.strip().replace(" ", "")
    # Formato argentino: 1.234,56
    if "," in s and (s.rfind(",") > s.rfind(".")):
        s = s.replace(".", "").replace(",", ".")
    elif "," in s:
        # podría ser 1,234.56 (US format)
        s = s.replace(",", "")
    return float(s) if re.match(r"^[+-]?[0-9]+(\.[0-9]+)?$", s) else None

def _parse_positions(lines: list[str]) -> List[Position]:
    """Heurística: extrae símbolos con cantidad y precio."""
    positions = []
    symbol_re = re.compile(r"\b([A-Z]{2,6}(?:\.[A-Z])?)\b")
    for line in lines:
        # Filtrar líneas que parezcan tener un símbolo con número
        sym = symbol_re.search(line)
        if not sym:
            continue
        symbol = sym.group(1)
        if symbol in {"ARS", "USD", "MEP", "CCI", "BCBA", "BYMA"}:
            continue
        nums = _MONEY_RE.findall(line)
        if not nums:
            continue
        # Primera cantidad, tercero o cuarto es precio
        try:
            qty = _to_float(nums[0]) or 0.0
            price = _to_float(nums[-1]) or 0.0
        except Exception:
            continue
        if qty <= 0 or price <= 0:
            continue
        # Detectar CEDEAR vs ACCION: CEDEAR suele tener ratio al final tipo "1:1"
        is_cedear = "CEDEAR" in line or ":" in line
        positions.append(Position(
            symbol=symbol,
            market="CEDEAR" if is_cedear else "ACCION",
            quantity=qty,
            avg_price=price,
            current_price=price,
        ))
    return positions

# ============================================================
# Análisis y Recomendaciones
# ============================================================

def analyze_portfolio(snap: PortfolioSnapshot, user_profile: dict = None) -> List[Recommendation]:
    """Genera recomendaciones basadas en el portfolio actual."""
    recs: List[Recommendation] = []

    # 1. Si hay saldo disponible ARS sin invertir -> recomendar destino conservador
    if snap.available_cash_ars > 10000:
        recs.append(Recommendation(
            action="buy",
            symbol="PLAZO_FIJO",
            market="PLAZO_FIJO",
            rationale=f"Tienes ${snap.available_cash_ars:,.0f} ARS ociosos. Invertilo en "
                      f"plazo fijo (renta fija) para empezar a generar rendimiento diario.",
            suggested_quantity=1,
            suggested_price=snap.available_cash_ars,
            expected_amount=snap.available_cash_ars,
            confidence=0.9,
        ))

    # 2. Si hay saldo disponible USD sin invertir -> oportunidad CEDEAR
    if snap.available_cash_usd > 50:
        usd_to_invest = snap.available_cash_usd * 0.8  # 80% del saldo
        recs.append(Recommendation(
            action="buy",
            symbol="CEDEAR_TOP",
            market="CEDEAR",
            rationale=f"Tienes USD {snap.available_cash_usd:.2f} disponibles. Recomendación: "
                      f"invertir USD {usd_to_invest:.2f} en CEDEARs de empresas sólidas "
                      f"(AAPL, MSFT, GOOGL) para diversificar y exponerte al mercado global.",
            suggested_quantity=usd_to_invest,
            suggested_price=1.0,
            expected_amount=usd_to_invest,
            confidence=0.75,
        ))

    # 3. Analizar posiciones existentes: si están en pérdida grande, sugerir evaluación
    for p in snap.positions:
        if p.pnl_pct < -15:
            recs.append(Recommendation(
                action="sell",
                symbol=p.symbol,
                market=p.market,
                rationale=f"{p.symbol} está en pérdida del {p.pnl_pct:.1f}%. "
                          f"Revisá los fundamentales y considerá vender si la tesis de inversión cambió.",
                suggested_quantity=p.quantity,
                suggested_price=p.current_price,
                expected_amount=p.market_value,
                confidence=0.6,
            ))

    # 4. Si no hay recomendaciones, animar a mantener
    if not recs:
        recs.append(Recommendation(
            action="hold",
            symbol="-",
            market="-",
            rationale="Tu cartera está balanceada. No hay oportunidades evidentes hoy.",
            confidence=0.5,
        ))

    return recs

# ============================================================
# Ejecución de Órdenes
# ============================================================

_LOCK = threading.Lock()

def execute_order(
    symbol: str,
    market: str,
    side: str,           # "buy" | "sell"
    quantity: float,
    price: Optional[float] = None,
    confirm_callback: Optional[Any] = None,
    dry_run: bool = True,
    endpoint: str = _CDP_DEFAULT,
) -> TradeOrder:
    """Ejecuta (o simula) una orden en Cocos.

    confirm_callback(summary: str) -> bool: función que pide confirmación
        al usuario. Si devuelve False, la orden se cancela.
    dry_run=True (default): simula la operación sin enviar dinero real.
    """
    side = side.lower()
    if side not in {"buy", "sell"}:
        return TradeOrder(
            timestamp=time.time(), symbol=symbol, market=market, side=side,
            quantity=quantity, price=price or 0.0, total_amount=0.0,
            status="FAILED", notes="Lado inválido (use 'buy' o 'sell')",
        )

    # Verificar límite diario
    daily = _daily_trade_count()
    if daily >= _MAX_DAILY_TRADES:
        return TradeOrder(
            timestamp=time.time(), symbol=symbol, market=market, side=side,
            quantity=quantity, price=price or 0.0, total_amount=0.0,
            status="FAILED",
            notes=f"Límite diario alcanzado ({_MAX_DAILY_TRADES} trades)",
        )

    total_amount = (price or 0.0) * quantity
    order = TradeOrder(
        timestamp=time.time(),
        symbol=symbol,
        market=market,
        side=side,
        quantity=quantity,
        price=price or 0.0,
        total_amount=total_amount,
        status="PENDING",
    )

    # Confirmación obligatoria
    summary = (
        f"{'COMPRAR' if side == 'buy' else 'VENDER'} "
        f"{quantity:g} {symbol} ({market}) "
        f"a ${price:.2f} ARS — Total ${total_amount:,.2f}"
    )
    if confirm_callback and not confirm_callback(summary):
        order.status = "CANCELLED"
        order.notes = "Cancelado por el usuario"
        _append_trade(order)
        return order
    if not confirm_callback:
        # Sin callback => dry-run obligatorio
        order.status = "FAILED"
        order.notes = "Sin confirmación explícita; abortado"
        _append_trade(order)
        return order

    order.status = "CONFIRMED"
    _append_trade(order)

    if dry_run:
        order.status = "DRY_RUN"
        order.notes = "Modo simulación activado; no se envió orden real."
        return order

    # ---- EJECUCIÓN REAL vía CDP ----
    with _LOCK:
        try:
            pw, browser, _ctx, page = _connect()
            try:
                # Navegar a la página de compra/venta del símbolo
                # Cocos usa rutas tipo: /trade/AAPL o /stocks/AAPL
                _goto_trade_page(page, symbol, market, side)
                # Llenar cantidad y enviar
                _submit_on_cocos(page, quantity, side)
                page.wait_for_timeout(3000)
                order.status = "EXECUTED"
                order.notes = "Orden enviada a Cocos (verificar en app)."
                _LOG.info(f"Orden ejecutada: {summary}")
            finally:
                pw.stop()
        except Exception as e:
            order.status = "FAILED"
            order.notes = f"Error de ejecución: {e}"
            _LOG.exception(f"Fallo al ejecutar orden: {e}")

    _append_trade(order)
    return order

def _goto_trade_page(page, symbol: str, market: str, side: str) -> None:
    """Navega a la página de trade del símbolo."""
    base = _COCOS_URL
    # Cocos admite rutas tipo /trade/<ticker>
    url = f"{base}/trade/{symbol}"
    page.goto(url, wait_until="domcontentloaded", timeout=30000)
    page.wait_for_timeout(1500)
    # Click en tab buy/sell si no está seleccionado
    side_label = "Comprar" if side == "buy" else "Vender"
    try:
        page.evaluate(
            """(label) => {
                for (const el of document.querySelectorAll('button, [role="tab"], a, span, div')) {
                    if (el.innerText && el.innerText.trim().toLowerCase() === label.toLowerCase()) {
                        el.click();
                        return true;
                    }
                }
                return false;
            }""", side_label)
        page.wait_for_timeout(500)
    except Exception:
        pass

def _submit_on_cocos(page, quantity: float, side: str) -> None:
    """Llena el input de cantidad y envía la orden."""
    qty_str = str(quantity)
    # Buscar input numérico y rellenarlo
    page.evaluate(
        """(qty) => {
            for (const inp of document.querySelectorAll('input[type="number"], input[type="text"]')) {
                const ph = (inp.placeholder || '').toLowerCase();
                if (ph.includes('cantidad') || ph.includes('qty') || ph.includes('amount') || ph.includes('monto')) {
                    inp.focus();
                    inp.value = qty;
                    inp.dispatchEvent(new Event('input', { bubbles: true }));
                    inp.dispatchEvent(new Event('change', { bubbles: true }));
                    return true;
                }
            }
            return false;
        }""", qty_str)
    page.wait_for_timeout(500)
    # Click en el botón de enviar orden (texto "Confirmar" / "Enviar orden")
    page.evaluate(
        """() => {
            for (const el of document.querySelectorAll('button')) {
                const t = (el.innerText || '').toLowerCase();
                if (t.includes('confirmar') || t.includes('enviar') || t.includes('ejecutar')) {
                    el.click();
                    return true;
                }
            }
            return false;
        }""")
    page.wait_for_timeout(2000)

# ============================================================
# Fachada
# ============================================================

def analyze_and_recommend(
    confirm_callback: Optional[Any] = None,
    execute_dry_run: bool = True,
    endpoint: str = _CDP_DEFAULT,
) -> dict:
    """Lee el portfolio, analiza y devuelve recomendaciones.
    Si confirm_callback está definido y una rec. es accionable, puede ejecutar.
    """
    snap = read_portfolio(endpoint=endpoint)
    recs = analyze_portfolio(snap)
    _save_analysis(snap, recs)
    result = {
        "ok": True,
        "timestamp": snap.timestamp,
        "snapshot": snap.to_dict(),
        "recommendations": [asdict(r) for r in recs],
        "executed": [],
    }
    # Si el usuario aprobó y hay recomendación de comprar/vender, ejecutar en dry-run
    if confirm_callback and execute_dry_run:
        for r in recs:
            if r.action in {"buy", "sell"} and r.confidence >= 0.7:
                order = execute_order(
                    symbol=r.symbol,
                    market=r.market,
                    side=r.action,
                    quantity=r.suggested_quantity,
                    price=r.suggested_price,
                    confirm_callback=confirm_callback,
                    dry_run=execute_dry_run,
                    endpoint=endpoint,
                )
                result["executed"].append(asdict(order))
    return result

def portfolio_status(endpoint: str = _CDP_DEFAULT) -> dict:
    """Devuelve solo el snapshot (más rápido)."""
    snap = read_portfolio(endpoint=endpoint)
    return snap.to_dict()

def trading_history(days: int = 30) -> list[dict]:
    """Devuelve las últimas N operaciones."""
    p = _vault_dir() / _TRADES_FILE
    if not p.exists():
        return []
    cutoff = time.time() - days * 86400
    out = []
    try:
        with open(p, "r", encoding="utf-8") as f:
            for line in f:
                try:
                    d = json.loads(line)
                    if d.get("timestamp", 0) >= cutoff:
                        out.append(d)
                except Exception:
                    continue
    except Exception:
        pass
    return out[-50:]