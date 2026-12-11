import webbrowser
import os

def navigate_browser(parameters: dict, player=None):
    url = parameters.get("url")
    if not url:
        return "Error: URL no proporcionada."
    
    try:
        # Intentar con webbrowser nativo
        webbrowser.open(url)
        return f"Navegando a {url} en el navegador predeterminado."
    except Exception as e:
        return f"Error al abrir el navegador: {e}. Es posible que se requiera configuración adicional como Selenium."