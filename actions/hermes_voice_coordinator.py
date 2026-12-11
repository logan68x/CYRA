import requests
import json
import io
import time

def hermes_voice_coordinator(parameters: dict, player=None, speak=None) -> str:
    """
    Agente coordinador de voz con Hermes. 
    Envía una consulta a Hermes y vocaliza la respuesta.
    """
    query = parameters.get("query", "")
    
    # Manejo robusto de query
    if not isinstance(query, str) or not query.strip():
        return "Error: La consulta proporcionada no es válida o está vacía."
    
    query = query.strip()

    if speak:
        speak(f"Coordinando con Hermes para la consulta: {query}")

    # Simulación de coordinación con Hermes (reemplazar con lógica real de API)
    try:
        # Aquí iría la llamada real a la API de Hermes
        # response = requests.post("https://api.hermes.com/voice", json={"query": query})
        # result = response.json()
        
        # Simulación de respuesta
        time.sleep(2)
        simulated_response = f"Respuesta de Hermes: Entendido. La tarea '{query}' ha sido procesada mediante coordinación con Hermes."
        
        if speak:
            speak(simulated_response)
        return simulated_response
    except Exception as e:
        error_message = f"Error en la coordinación con Hermes: {str(e)}"
        if speak:
            speak(error_message)
        return error_message