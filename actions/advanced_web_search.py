import webbrowser

def advanced_web_search(parameters: dict, player=None) -> str:
    query = parameters.get("query")
    if not query:
        return "Error: El parámetro 'query' es obligatorio."
    
    search_url = f"https://www.google.com/search?q={query}"
    
    try:
        webbrowser.open(search_url)
        return f"Abriendo el navegador con los resultados de búsqueda para '{query}'. Por favor, revise la ventana que se abrió."
    except Exception as e:
        return f"Error al intentar abrir el navegador: {str(e)}"