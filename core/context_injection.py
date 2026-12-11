"""
core/context_injection.py — Inyección mejorada de contexto conversacional.

PROBLEMA RESUELTO: Cyra pierde el contexto de la conversación y se queda callada sin recordar lo conversado.
NUEVO: Cyra identifica siempre a su interlocutor y detecta si el usuario dialoga con otras personas.

SOLUCIÓN: Sistema de inyección de contexto mejorado con mayor ventana histórica, análisis de intención,
estado cognitivo persistente y identificación de interlocutores.
"""

import os
import json
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Any


class ContextualInjectionEngine:
    """Inyecta contexto completo en cada llamada al modelo LLM."""
    
    def __init__(self, cyra_instance=None):
        self.cyra = cyra_instance
        self._hermes_probe_lock = threading.Lock()
        self._hermes_probe_active = False
        self._hermes_probe_at = None
        self._hermes_status = "[SIN COMPROBAR] Estado pendiente de comprobación local"
        
        # Configuración mejorada para ventana de mensajes completa
        self.max_history_messages = 15  # Aumentado desde ~10 a 15 para más contexto
        self.context_enhancements_enabled = True
        
        # Estado de identificación de interlocutores (se mantiene en memoria durante la sesión)
        self._current_interlocutor = None  # {'id': str, 'name': str, 'type': 'voice'|'face'|'text'}
        self._active_participants = []  # Lista de personas con quien el usuario podría estar dialogando
        
        # MEMORIA DE CONTEXTO: Rastreo de la última pregunta del usuario para recuperación
        self._last_user_question = None  # Última pregunta del usuario
        self._last_user_question_timestamp = None
        self._last_cyra_response = None  # Última respuesta de CYRA
        self._question_history = []  # Historial de preguntas para referencia
        
        # Configuración de identificación
        self._auto_identify_enabled = True
        self._max_active_participants = 5
        
        # Configuración de detección de corrección ("no es lo que te pregunte")
        self._correction_phrases = [
            "no es lo que te pregunte",
            "no es lo que te pregunté",
            "no era eso lo que pregunté",
            "no es eso lo que pregunto",
            "no me respondiste lo que pregunté",
            "no entendiste mi pregunta",
            "esa no era mi pregunta",
            "repito mi pregunta",
            "vuelvo a preguntar",
            "no me escuchaste",
            "no me leíste",
            "leé bien",
            "lee bien",
            "presta atención",
        ]
        
    def set_current_interlocutor(self, interlocutor: dict) -> None:
        """Establece al interlocutor actual de CYRA.
        
        Args:
            interlocutor: Diccionario con {'id': str, 'name': str, 'type': 'voice'|'face'|'text'}
        """
        self._current_interlocutor = interlocutor
        
    def get_current_interlocutor(self) -> Optional[dict]:
        """Obtiene al interlocutor actual de CYRA.
        
        Returns:
            Diccionario con información del interlocutor o None si no hay uno identificado
        """
        return self._current_interlocutor
    
    def add_active_participant(self, participant: dict) -> None:
        """Añade una persona con quien el usuario podría estar dialogando.
        
        Args:
            participant: Diccionario con {'id': str, 'name': str, 'type': 'voice'|'face'|'text'}
        """
        if participant not in self._active_participants:
            self._active_participants.append(participant)
            # Mantener límite máximo
            if len(self._active_participants) > self._max_active_participants:
                self._active_participants = self._active_participants[-self._max_active_participants:]
    
    def get_active_participants(self) -> list:
        """Obtiene la lista de personas con quien el usuario podría estar dialogando.
        
        Returns:
            Lista de diccionarios con información de participantes
        """
        return self._active_participants.copy()
    
    def clear_active_participants(self) -> None:
        """Limpia la lista de participantes activos."""
        self._active_participants = []
    
    # ===== NUEVOS MÉTODOS PARA MEMORIA DE CONTEXTO Y DETECCIÓN DE CORRECCIÓN =====
    
    def _active_user_id(self) -> str:
        cur = self._current_interlocutor if isinstance(self._current_interlocutor, dict) else {}
        return str(cur.get("id") or cur.get("name") or "default").strip() or "default"

    def record_user_question(self, question: str) -> None:
        """Registra la pregunta del usuario para posible recuperación posterior.
        
        Args:
            question: La pregunta completa del usuario
        """
        self._last_user_question = question
        self._last_user_question_timestamp = datetime.now().isoformat()
        # Agregar al historial (mantener últimas 20 preguntas)
        self._question_history.append({
            "question": question,
            "timestamp": self._last_user_question_timestamp
        })
        if len(self._question_history) > 20:
            self._question_history = self._question_history[-20:]
        try:
            from memory.deep_memory import get_deep_memory
            get_deep_memory().observe_user_utterance(
                question, user_id=self._active_user_id(), source="context_injection"
            )
        except Exception:
            pass
        try:
            from core.context_modes import get_context_mode_router
            get_context_mode_router().observe_turn(
                question, user_id=self._active_user_id()
            )
        except Exception:
            pass
    
    def record_cyra_response(self, response: str) -> None:
        """Registra la respuesta de CYRA.
        
        Args:
            response: La respuesta de CYRA
        """
        self._last_cyra_response = response
    
    def get_last_user_question(self) -> Optional[str]:
        """Obtiene la última pregunta del usuario.
        
        Returns:
            La última pregunta registrada o None si no hay ninguna
        """
        return self._last_user_question
    
    def build_correction_prompt(self, correction: str) -> str:
        """Preserve the new instruction instead of replaying a stale request."""
        return (
            f"{self.get_correction_response_context()}\n\n"
            f"[CORRECCIÓN ACTUAL DEL USUARIO]: {correction}\n\n"
            "La corrección actual tiene prioridad. Si incluye una pregunta nueva o "
            "cambia de tema, responde a ella. Usa la pregunta anterior solo para "
            "resolver referencias; no repitas acciones ni lecturas anteriores "
            "(por ejemplo, la bandeja de correo) salvo que el usuario lo pida."
        )

    def get_question_history(self) -> List[Dict]:
        """Obtiene el historial de preguntas.
        
        Returns:
            Lista de diccionarios con preguntas y timestamps
        """
        return self._question_history.copy()
    
    def detect_correction_intent(self, user_text: str) -> bool:
        """Detecta si el usuario está corrigiendo a CYRA (ej: 'no es lo que te pregunte').
        
        Args:
            user_text: Texto del usuario
            
        Returns:
            True si se detecta intención de corrección
        """
        if not user_text:
            return False
        
        text_lower = user_text.lower().strip()
        
        # Verificar frases de corrección exactas o parciales
        for phrase in self._correction_phrases:
            if phrase in text_lower:
                return True
        
        # Verificar patrones adicionales con regex para mayor robustez
        import re
        correction_patterns = [
            r"no\s+(es|era|fue)\s+lo\s+que\s+te\s+(pregunte|pregunté|pregunto)",
            r"no\s+me\s+(respondiste|contestaste|leíste|escuchaste)\s+(lo\s+que\s+)?(te\s+)?(pregunte|pregunté)",
            r"(repito|vuelvo\s+a\s+preguntar|pregunto\s+de\s+nuevo)",
            r"(esa|este)\s+no\s+era\s+(mi\s+)?pregunta",
            r"(le[eé]|presta\s+atenci[oó]n)\s+(bien|a\s+lo\s+que\s+(digo|pregunto))",
        ]
        
        for pattern in correction_patterns:
            if re.search(pattern, text_lower):
                return True
                
        return False
    
    def get_correction_response_context(self) -> str:
        """Genera contexto para responder cuando el usuario corrige a CYRA.
        
        Returns:
            String con la última pregunta y contexto para re-responder
        """
        if not self._last_user_question:
            return "[CONTEXTO DE CORRECCIÓN] No hay pregunta previa registrada para recuperar."
        
        return f"""[CONTEXTO DE CORRECCIÓN - EL USUARIO INDICA QUE NO RESPONDISTE LO QUE PREGUNTÓ]

Última pregunta del usuario (registrada el {self._last_user_question_timestamp or 'tiempo desconocido'}):
"{self._last_user_question}"

Tu última respuesta fue:
"{self._last_cyra_response[:500] if self._last_cyra_response else 'Sin respuesta previa registrada'}..."

INSTRUCCIÓN: El usuario está indicando que tu respuesta anterior NO abordó su pregunta correctamente.
Usa la pregunta anterior como referencia para entender la corrección actual.
Si la corrección incluye una petición nueva, esa petición tiene prioridad.
No repitas acciones previas por el solo hecho de que aparezcan en este contexto.
"""
    
    def identify_user_from_audio_or_image(self, audio_path: str = None, image_path: str = None) -> Optional[dict]:
        """Identifica al usuario actual usando autenticación biométrica.
        
        Esta función utiliza el sistema biométrico existente para determinar quién 
        está hablando con CYRA. Puede identificar por voz o cara, y devuelve 
        información del usuario identificado.
        
        Args:
            audio_path: Ruta al archivo de audio para identificación por voz
            image_path: Ruta a la imagen para identificación facial
        
        Returns:
            Diccionario con {'id': str, 'name': str, 'type': 'voice'|'face'|'text'} 
            o None si no se puede identificar al usuario
        """
        # 1) Estado en tiempo real del InterlocutorTracker (voz/cámara pasiva)
        try:
            tracker = getattr(self.cyra, "interlocutor_tracker", None)
            if tracker is not None:
                snap = tracker.snapshot()
                current = snap.get("interlocutor")
                if current:
                    self.set_current_interlocutor({
                        "id": current.get("id"),
                        "name": current.get("name"),
                        "type": current.get("type"),
                    })
                    return self.get_current_interlocutor()
                for other in snap.get("others", []):
                    self.add_active_participant(other)
        except Exception:
            pass

        try:
            from core.biometric_auth import identify_user, list_biometric_users, get_biometric_info
            
            # Primero intentamos identificar usando el método de identificación completa
            if audio_path or image_path:
                result = identify_user(audio_path, image_path)
                if result and result.success:
                    user_id = result.user_id
                    name = result.name or f"Usuario {user_id}"
                    
                    # Determinar el tipo de identificación
                    modality = result.modality  # "voice" o "face"
                    
                    # Obtener información adicional del usuario
                    user_info = get_biometric_info(user_id) if user_id else {}
                    
                    # Construir el resultado de identificación
                    interlocutor = {
                        "id": user_id,
                        "name": name,
                        "type": modality,
                        "similarity": result.similarity,
                        "message": result.message
                    }
                    
                    # Añadir información adicional si está disponible
                    if user_info.get("voice"):
                        interlocutor["voice_name"] = user_info["voice"].get("name")
                    if user_info.get("face"):
                        interlocutor["face_name"] = user_info["face"].get("name")
                    
                    # Establecer como interlocutor actual
                    self.set_current_interlocutor(interlocutor)
                    return interlocutor
            
            # Without a biometric sample, the current person is unknown.
            return None
            
        except ImportError as e:
            _LOG = __import__("logging").getLogger(__name__)
            _LOG.warning(f"No se pudo importar el módulo biométrico: {e}")
            return None
        except Exception as e:
            _LOG = __import__("logging").getLogger(__name__)
            _LOG.error(f"Error identificando usuario actual: {e}")
            return None
    
    def detect_additional_participants(self, conversation_context: str = None) -> List[dict]:
        """Detecta si hay otras personas en la conversación basándose en el contexto.
        
        Analiza el historial de conversación para detectar menciones de otras personas,
        cambios de voz/tono, o referencias a terceros.
        
        Args:
            conversation_context: Texto del contexto conversacional reciente
            
        Returns:
            Lista de participantes detectados
        """
        detected = []
        
        if not conversation_context:
            return detected
        
        # Patrones para detectar otras personas en la conversación
        import re
        
        # Buscar menciones de nombres propios en contexto de diálogo
        # Patrón: "Juan dice", "María pregunta", "le dije a Pedro", etc.
        dialogue_patterns = [
            # "Juan dice", "María pregunta" - capturar el nombre ANTES del verbo
            r"\b([A-ZÁÉÍÓÚÑ][a-záéíóúñ]+)\s+(dice|pregunta|responde|comenta|opina|aclara|agrega|reitera|insiste|pidió|preguntó|comentó|respondió|dijo)\b",
            # "le dije a Pedro" - capturar nombre DESPUÉS de "a"
            r"\b(?:le\s+(?:dije|digo|comenté|pregunté|respondí))\s+a\s+([A-ZÁÉÍÓÚÑ][a-záéíóúñ]+)\b",
            # "Juan me dijo" - capturar nombre ANTES de "me"
            r"\b([A-ZÁÉÍÓÚÑ][a-záéíóúñ]+)\s+(me\s+(?:dijo|pidió|preguntó|comentó|respondió))\b",
            # "entre Juan y María" - capturar ambos nombres
            r"\bentre\s+([A-ZÁÉÍÓÚÑ][a-záéíóúñ]+)\s+y\s+([A-ZÁÉÍÓÚÑ][a-záéíóúñ]+)\b",
            # "con Juan, María" - capturar nombres
            r"\bcon\s+([A-ZÁÉÍÓÚÑ][a-záéíóúñ]+)(?:\s*,\s*|\s+y\s+)([A-ZÁÉÍÓÚÑ][a-záéíóúñ]+)\b",
        ]
        
        for pattern in dialogue_patterns:
            matches = re.finditer(pattern, conversation_context, re.IGNORECASE)
            for match in matches:
                groups = match.groups()
                for g in groups:
                    if g and len(g) > 2 and g[0].isupper():
                        # Verificar si ya está en la lista
                        existing = next((p for p in detected if p["name"].lower() == g.lower()), None)
                        if not existing:
                            detected.append({
                                "id": f"detected_{g.lower()}",
                                "name": g,
                                "type": "text",
                                "detection_method": "dialogue_pattern",
                                "confidence": 0.7
                            })
        
        # Agregar participantes detectados a la lista activa
        for p in detected:
            self.add_active_participant(p)
        
        return detected
    
    def get_cognitive_building_context(self) -> str:
        """Genera contexto basado en el edificio cognitivo actual de Cyra."""
        # En implementaciones futuras, esto extrae estado del sistema de plugins/módulos
        interlocutor_info = ""
        if self._current_interlocutor:
            ident_type = self._current_interlocutor.get('type', 'text')
            similarity = self._current_interlocutor.get('similarity')
            note = self._current_interlocutor.get('note', '')
            
            interlocutor_info = f"""
IDENTIDAD DEL INTERLOCUTOR ACTUAL:
- Nombre: {self._current_interlocutor.get('name', 'Desconocido')}
- Tipo de identificación: {ident_type}
- ID: {self._current_interlocutor.get('id', 'N/A')}
{f"- Similitud biométrica: {similarity:.2%}" if similarity else ""}
{f"- Nota: {note}" if note else ""}
"""
        else:
            interlocutor_info = """
IDENTIDAD DEL INTERLOCUTOR ACTUAL:
- No identificado (se intentará identificación en próxima interacción)
"""
        
        active_participants_info = ""
        if self._active_participants:
            participantes_list = "\n".join([
                f"  - {p.get('name', 'Anónimo')} (ID: {p.get('id', 'N/A')}, tipo: {p.get('type', 'text')}, método: {p.get('detection_method', 'manual')})" 
                for p in self._active_participants[:self._max_active_participants]
            ])
            active_participants_info = f"""
OTRAS PERSONAS DETECTADAS EN LA CONVERSACIÓN:
{participantes_list}
{'  ... (y más)' if len(self._active_participants) > self._max_active_participants else ''}
"""
        else:
            active_participants_info = """
OTRAS PERSONAS DETECTADAS EN LA CONVERSACIÓN:
- Ninguna detectada en esta sesión
"""
        
        # Agregar info de última pregunta si existe
        last_question_info = ""
        if self._last_user_question:
            last_question_info = f"""
ÚLTIMA PREGUNTA REGISTRADA (para recuperación ante corrección):
- Pregunta: {self._last_user_question[:200]}{'...' if len(self._last_user_question) > 200 else ''}
- Timestamp: {self._last_user_question_timestamp or 'N/A'}
"""
        
        return f"""[ESTADO DEL SISTEMA - EDIFICIO COGNITIVO]
Fecha/Hora: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}

Módulos activos principales:
- Core AI Engine: [OK] Activo (modelo local Ollama)
- Voice Service: [OK] Activo 
- Memory Manager: [OK] Activo  
- Permission System: [OK] Activo
- Hermes Integration: {self._check_hermes_status()}

Contexto actual del edificio cognitivo:
{interlocutor_info}
{active_participants_info}
{last_question_info}"""
    
    def _get_cognitive_state_summary(self) -> str:
        """Resumen del estado cognitivo actual."""
        # Extraer información relevante para Cyra sobre el último estado de conversación, acciones recientes, etc.
        return "[Estado cognitivo será determinado por Cyra en tiempo real]"
    
    def _check_hermes_status(self) -> str:
        """Return cached health; a health endpoint must never hold up speech."""
        with self._hermes_probe_lock:
            if (not self._hermes_probe_active and
                    (self._hermes_probe_at is None or time.monotonic()-self._hermes_probe_at >= 60)):
                self._hermes_probe_active = True
                threading.Thread(target=self._refresh_hermes_status, daemon=True,
                                 name='CYRA-Hermes-health').start()
            return self._hermes_status

    def _refresh_hermes_status(self):
        status = "[WARN] Desconectada (supervisión local básica)"
        try:
            import requests
            with requests.Session() as session:
                session.trust_env = False
                response = session.get("http://127.0.0.1:20128/health",
                                       timeout=(.25, .35), allow_redirects=False)
            if response.status_code == 200:
                status = "[OK] Conectado (Supervisor de Seguridad Activo)"
        except Exception:
            pass
        finally:
            with self._hermes_probe_lock:
                self._hermes_status = status
                self._hermes_probe_at = time.monotonic()
                self._hermes_probe_active = False
    
    def analyze_user_intent(self, recent_messages: List[str]) -> str:
        """Analiza la intención del usuario en las últimas conversaciones."""
        if not recent_messages:
            return "[Aún no hay mensajes suficientes para análisis de intención]"
        
        # En implementación real, esto usaría un heurístico simple o LLM light
        last_msg = recent_messages[-1]
        
        analysis = f"""[ANÁLISIS DE INTENCIÓN DEL USUARIO]
Último mensaje: "{last_msg}"

Posibles intenciones:
- Instrucción directa (accionar algo)
"""
        return analysis
    
    def get_recent_history_prompt(self, max_messages: Optional[int] = None) -> str:
        """Genera el prompt con historial completo de la conversación."""
        # El número de mensajes a incluir se controla mediante la ventana configurada
        messages_count = max(10, max_messages or self.max_history_messages)
        
        prompt_parts = []
        
        # Cabecera del sistema
        system_prompt = f"""[MODO CONTEXTUALIZADO - INYECCIÓN MEJORADA]
Historial de {messages_count} mensajes más recientes:

"""
        
        # Simular recuperación de historial real (lo integrará con el conversation_manager existente)
        history_text = self._extract_conversation_history(messages_count)
        
        # Agregar contexto del sistema + memoria profunda relevante al turno
        deep_mem_block = ""
        try:
            from memory.deep_memory import get_deep_memory
            deep_mem_block = get_deep_memory().format_for_prompt(
                query=self._last_user_question or "",
                user_id=self._active_user_id(),
                limit=6,
                include_sensitive=False,
            )
        except Exception:
            deep_mem_block = ""

        mode_block = ""
        try:
            from core.context_modes import get_context_mode_router
            mode_block = get_context_mode_router().build_mode_prompt(user_id=self._active_user_id())
        except Exception:
            mode_block = ""

        context_part = f"""
[ESTADO ACTUAL DEL SISTEMA]
Focus Cognitivo: {self.get_cognitive_building_context()}
{mode_block}
{deep_mem_block}
[AUDIO/VISIÓN - ACTIVOS EN MOMENTO ACTUAL]

[INSTRUCCIONES PARA CYRA: 
1. Mantener coherencia con lo conversado anteriormente, recordar nombres clave y detalles específicos. 
2. Respuestas deben reflejar continuidad de pensamiento y memoria de tareas pendientes o acuerdos anteriores.
3. IDENTIFICAR SIEMPRE AL INTERLOCUTOR: Saluda o dirige tu respuesta considerando quién te habla (ver 'IDENTIDAD DEL INTERLOCUTOR ACTUAL' arriba).
4. DETECTAR OTROS PARTICIPANTES: Si hay otras personas en la conversación (ver 'OTRAS PERSONAS DETECTADAS'), tenlas en cuenta en tus respuestas.
5. RECUPERACIÓN ANTE CORRECCIÓN: Si el usuario dice "no es lo que te pregunte" o similar, USA el contexto de 'ÚLTIMA PREGUNTA REGISTRADA' para re-leer la pregunta original y responderla correctamente.
]
"""
        
        prompt_parts.append(system_prompt)
        prompt_parts.append(history_text)
        prompt_parts.append(context_part)
        
        return "\n".join(prompt_parts)
    
    def _extract_conversation_history(self, count: int) -> str:
        """Extrae el historial real desde memory.conversation_manager.

        Usa la conversación activa del orquestador (cyra._active_conv_id) y
        formatea los últimos `count` mensajes con atribución de participantes
        (incluye etiquetas de grupo cuando corresponda). Nunca lanza: ante
        cualquier problema devuelve una marca de contexto vacío.
        """
        try:
            from memory.conversation_manager import get_recent_history_prompt
            conv_id = getattr(self.cyra, "_active_conv_id", None) if self.cyra else None
            if not conv_id:
                return "[Sin conversación activa todavía]"
            text = get_recent_history_prompt(conv_id, max_messages=int(count or 15))
            return text if text else "[Sin mensajes previos en la conversación activa]"
        except Exception as exc:
            return f"[Historial no disponible: {exc}]"


# Funciones auxiliares y wrappers


def identify_current_user(audio_path: str = None, image_path: str = None, engine: 'ContextualInjectionEngine' = None) -> Optional[dict]:
    """Identifica al usuario actual usando autenticación biométrica.
    
    Esta función utiliza el sistema biométrico existente para determinar quién 
    está hablando con CYRA. Puede identificar por voz o cara, y devuelve 
    información del usuario identificado.
    
    Args:
        audio_path: Ruta al archivo de audio para identificación por voz
        image_path: Ruta a la imagen para identificación facial
        engine: Instancia opcional de ContextualInjectionEngine para registrar el interlocutor
    
    Returns:
        Diccionario con {'id': str, 'name': str, 'type': 'voice'|'face'|'text'} 
        o None si no se puede identificar al usuario
    """
    # Si se proporciona engine, usar su método que registra automáticamente
    if engine is not None:
        return engine.identify_user_from_audio_or_image(audio_path, image_path)
    
    # Fallback a implementación standalone
    try:
        from core.biometric_auth import identify_user, list_biometric_users, get_biometric_info
        
        # Primero intentamos identificar usando el método de identificación completa
        if audio_path or image_path:
            result = identify_user(audio_path, image_path)
            if result and result.success:
                user_id = result.user_id
                name = result.name or f"Usuario {user_id}"
                
                # Determinar el tipo de identificación
                modality = result.modality  # "voice" o "face"
                
                # Obtener información adicional del usuario
                user_info = get_biometric_info(user_id) if user_id else {}
                
                # Construir el resultado de identificación
                interlocutor = {
                    "id": user_id,
                    "name": name,
                    "type": modality,
                    "similarity": result.similarity,
                    "message": result.message
                }
                
                # Añadir información adicional si está disponible
                if user_info.get("voice"):
                    interlocutor["voice_name"] = user_info["voice"].get("name")
                if user_info.get("face"):
                    interlocutor["face_name"] = user_info["face"].get("name")
                
                return interlocutor
        
        # Never infer a speaker from the list of registered people.
        return None
        
    except ImportError as e:
        _LOG = __import__("logging").getLogger(__name__)
        _LOG.warning(f"No se pudo importar el módulo biométrico: {e}")
        return None
    except Exception as e:
        _LOG = __import__("logging").getLogger(__name__)
        _LOG.error(f"Error identificando usuario actual: {e}")
        return None


def initialize_context_engine(cyra_core):
    """Inicializa el motor de inyección contextual."""
    engine = ContextualInjectionEngine(cyra_core)
    return engine


if __name__ == "__main__":
    # Ejemplo de uso para testeo
    def main():
        engine = ContextualInjectionEngine()
        
        print("=== TEST DE INYECCIÓN CONTEXTUAL ===\n")
        
        # Test: establecer interlocutor
        engine.set_current_interlocutor({"id": "user_001", "name": "Juan Pérez", "type": "voice"})
        print("Interlocutor actual:", engine.get_current_interlocutor())
        
        # Añadir participantes activos
        engine.add_active_participant({"id": "user_002", "name": "María García", "type": "face"})
        engine.add_active_participant({"id": "user_003", "name": "Carlos López", "type": "text"})
        print("Participantes activos:", engine.get_active_participants())
        
        # Test: registrar pregunta
        engine.record_user_question("¿Cuál es el clima en Buenos Aires hoy?")
        print("\nÚltima pregunta:", engine.get_last_user_question())
        
        # Test: detectar corrección
        print("\nDetección de corrección 'no es lo que te pregunte':", engine.detect_correction_intent("no es lo que te pregunte"))
        print("Detección de corrección 'no entendiste':", engine.detect_correction_intent("no entendiste mi pregunta"))
        print("Detección de corrección normal:", engine.detect_correction_intent("hola, ¿cómo estás?"))
        
        # Test: contexto de corrección
        engine.record_cyra_response("El clima está soleado.")
        print("\nContexto de corrección:")
        print(engine.get_correction_response_context())
        
        # Test: detectar participantes en conversación
        contexto = "Juan dice que vendrá mañana. María pregunta si puede traer algo. Le dije a Pedro que confirmara."
        detectados = engine.detect_additional_participants(contexto)
        print(f"\nParticipantes detectados en: '{contexto}'")
        for p in detectados:
            print(f"  - {p['name']} (método: {p['detection_method']})")
        
        history_prompt = engine.get_recent_history_prompt()
        print("\n=== PROMPT GENERADO ===")
        print(history_prompt)
        
    main()
