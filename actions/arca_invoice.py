# -*- coding: utf-8 -*-
"""
arca_invoice.py — Herramienta de Facturación Electrónica ARCA/AFIP para CYRA.
"""

from pathlib import Path
import sys

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from sales_agent.billing_agent import process_invoice_for_order, format_invoice_text, load_invoices


def arca_invoice(parameters: dict, player=None) -> str:
    """
    Herramienta para consultar o generar facturas ARCA/AFIP.
    """
    action = parameters.get("action", "generate").lower()
    
    if action == "list" or action == "history":
        invoices = load_invoices()
        if not invoices:
            return "No se registran facturas emitidas en la base de datos."
        res = "📋 **Historial de Facturas Emitidas (ARCA/AFIP):**\n"
        for inv in invoices[-10:]:  # Mostrar últimas 10
            res += f"• [{inv['invoice_id']}] {inv['date']} - Cliente: {inv['client']['name']} - Total: ${inv['total_amount']:,.2f} (CAE: {inv['cae']})\n"
        return res

    # Generación manual
    client_name = parameters.get("client_name", "Cliente General")
    cuit_dni = parameters.get("cuit_dni", "20304050607")
    tax_condition = parameters.get("tax_condition", "Consumidor Final")
    total_amount = float(parameters.get("total_amount", 1000.0))

    simulated_order = {
        "order_id": "MANUAL-001",
        "client_name": client_name,
        "cuit_dni": cuit_dni,
        "total": total_amount,
        "items": [{"name": parameters.get("item_name", "Producto General"), "qty": 1, "price": total_amount}]
    }

    inv = process_invoice_for_order(simulated_order, client_tax_condition=tax_condition)
    return format_invoice_text(inv)
