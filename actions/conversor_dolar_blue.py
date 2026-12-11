import requests

def conversor_dolar_blue(parameters: dict, player=None) -> str:
    try:
        monto_usd = parameters.get("monto_usd")
        if monto_usd is None:
            return "Error: El parámetro 'monto_usd' es obligatorio."
        
        # Simulación de cotización: 1 USD = 1050 ARS (valor de referencia)
        cotizacion = 1050
        
        monto_ars = monto_usd * cotizacion
        
        return f"{monto_usd} USD equivalen a {monto_ars:.2f} pesos argentinos (ARS) (Cotización de referencia: {cotizacion})."
    except Exception as e:
        return f"Error: {str(e)}"