import requests
from bs4 import BeautifulSoup
import time

def search_luis_herrera(parameters: dict, player=None) -> str:
    query = parameters.get("query", "")
    domain = parameters.get("domain", "")
    
    if not query:
        return "Error: La consulta de búsqueda no puede estar vacía."

    search_query = f"{query} {domain}" if domain else query
    
    try:
        url = f"https://duckduckgo.com/?q={search_query}"
        headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'}
        
        response = requests.get(url, headers=headers, timeout=10)
        response.raise_for_status()
        
        soup = BeautifulSoup(response.text, 'html.parser')
        
        results = []
        for link in soup.find_all('a', class_='result__a'):
            href = link.get('href')
            title = link.text
            if href and title:
                results.append(f"Título: {title}, URL: {href}")
        
        if results:
            return "Resultados de la búsqueda:\n" + "\n".join(results[:5])
        else:
            return "No se encontraron resultados relevantes para la consulta."

    except requests.RequestException as e:
        return f"Error al realizar la búsqueda web: {e}"
    except Exception as e:
        return f"Ocurrió un error inesperado: {e}"