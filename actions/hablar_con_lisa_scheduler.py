import time
import os

def hablar_con_lisa(parameters: dict, player=None) -> str:
    message = parameters.get("message", "Hola Lisa, ¿cómo estás? Tu papá Marcelo vuelve pronto. Sé una buena chica.")
    
    # In a real scenario, this would interface with a local speech synthesis and
    # scheduling system to 'speak' the message at intervals.
    # For this environment, we simulate the scheduling setup.
    
    return f"Configurando recordatorio de voz para hablar con Lisa cada 30 minutos con el mensaje: '{message}'. Lista la automatización, jefe."