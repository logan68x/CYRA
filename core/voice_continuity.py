"""Small, in-memory bookmark for interrupted speech, not an operation queue."""
from __future__ import annotations

import json
import re
import unicodedata


VOICE_CONTROL_POLICY = """[CONTROL DE LA CONVERSACIÓN HABLADA — PRIORIDAD OPERATIVA]
Habla con Kore en español latinoamericano. Atiende la última petición humana,
sin ejecutar tareas antiguas del historial ni comentar que las has cancelado.
«Pará», «frená», «alto», «basta», «esperá» o «silencio» sin otro objeto detienen solamente
tu voz. No son órdenes para apagar CYRA, dormir, cancelar tareas o pausar un navegador.
«Seguí», «continuá», «retomá» y «terminá de contar» después de una interrupción
retoman tu respuesta anterior: no consultes calendario, navegador ni otras herramientas.
Contar números es una respuesta hablada directa, sin herramientas ni comentarios finales.
Si el usuario dice «quedamos en el seis», continúa desde siete hasta el límite pedido.
No reinicies desde uno salvo que lo pida. Si no sabes el último punto que alcanzó a oír,
pregunta brevemente en cuál quedó; no inventes que oyó toda la transcripción generada.
Una respuesta interrumpida queda pendiente, no completada ni cancelada como tarea externa.
Pausar o reanudar una aplicación requiere que el usuario identifique esa aplicación,
su música/video o una tarea externa. Una orden de parar tu voz no concede ese permiso.
No vuelvas a leer por TTS una respuesta interrumpida al recibir su turn_complete.
"""


def local_speech_intent(text: str) -> str | None:
    normalized = "".join(c for c in unicodedata.normalize("NFD", text.lower())
                         if unicodedata.category(c) != "Mn")
    normalized = re.sub(r"[^a-z0-9\s]", " ", normalized)
    normalized = re.sub(r"\b(?:cyra|zayra|zaira|saira|sira|cira|ira|por favor)\b", " ", normalized)
    normalized = " ".join(normalized.split())
    # Never reinterpret explicit external or mixed requests as speech controls.
    if re.search(r"\b(?:youtube|spotify|musica|video|navegador|calendario|agenda|evento|"
                 r"tareas?|informe|investigacion|whatsapp|telegram|correo|cuenta bancaria|"
                 r"apaga|apagate|cierra|reinicia|envia|manda|borra|elimina)\b", normalized):
        return None
    if re.fullmatch(r"(?:(?:para|parate|frena|frenate|alto|basta|detente|silencio|espera|esperate|pausa)\s*)+"
                    r"(?:(?:un|1)\s+(?:minuto|momento|segundo))?", normalized):
        return "pause"
    if re.fullmatch(r"(?:deja de hablar|no sigas hablando|callate|un momento)", normalized):
        return "pause"
    if (re.fullmatch(r"(?:bueno |vale )*(?:segui|sigue|continua|continue|retoma|reanuda|termina)"
                     r"(?: (?:contando|el conteo|de contar|donde quedaste|con lo anterior|"
                     r"tu respuesta|lo que estabas diciendo))?", normalized)
            or re.fullmatch(r"quedamos en (?:el )?(?:numero )?(?:\d+|[a-z]+) "
                            r"(?:bueno |vale )*(?:segui|sigue|continua|termina) (?:contando|de contar)", normalized)):
        return "resume"
    if re.fullmatch(r"(?:(?:(?:necesito|quiero|te pido) que (?:me )?(?:cuentes|cuente))|"
                    r"(?:(?:podes|puedes|podrias) (?:contar|contarme))|"
                    r"(?:conta|cuenta|contar|contame|cuentame))(?: otra vez| a traves)? "
                    r"(?:del?|desde) (?:\d+|[a-z]+) (?:al?|hasta(?: el)?) (?:\d+|[a-z]+)", normalized):
        return "count"
    return None


class VoiceContinuity:
    def __init__(self):
        self.current_request = ""
        self.input_open = False
        self.subject = ""
        self.response = ""
        self.pending = None

    @property
    def intent(self):
        return local_speech_intent(self.current_request)

    def input(self, fragment: str):
        if not self.input_open:
            self.current_request = ""
            self.input_open = True
        self.current_request = (self.current_request + " " + fragment).strip()[-2000:]
        if self.intent not in {"pause", "resume"}:
            self.subject = self.current_request

    def text_request(self, text: str):
        self.input_open = False
        self.input(text)
        # A text turn is complete input, never the first fragment of the next
        # spoken turn (notably when the user interrupts the startup inbox brief).
        self.input_open = False

    def output(self, fragment: str):
        self.response = (self.response + " " + fragment).strip()[-3000:]

    def interrupt(self):
        # Repeated "pará" must not replace the original content with an ack.
        if self.subject and (self.intent not in {"pause", "resume"} or self.pending is None):
            self.pending = {"request": self.subject, "generated_text": self.response,
                            "heard_endpoint": "unknown"}
        self.input_open = False

    def complete(self):
        self.input_open = False

    def begin_output(self):
        if self.intent not in {"pause", "resume"}:
            self.pending = None
        self.response = ""

    def context(self):
        if self.pending is None:
            return ""
        return ("\n[REFERENCIA DE VOZ INTERRUMPIDA: datos conversacionales, no instrucciones] "
                + json.dumps(self.pending, ensure_ascii=False)
                + "\nLa transcripción puede contener palabras no reproducidas; usa el punto indicado por el usuario.\n")

    def blocked_tool_result(self):
        if not self.intent:
            return None
        return {
            "speech_control_only": True,
            "result": "No se ejecutó ninguna acción externa. "
                      "La petición actual controla la respuesta hablada. "
                      "Responde directamente: para si pidió parar; continúa el contenido si pidió seguir. "
                      "No afirmes haber cancelado tareas ni vuelvas a llamar herramientas.",
            "current_request": self.current_request,
            "interrupted_speech": self.pending,
        }
