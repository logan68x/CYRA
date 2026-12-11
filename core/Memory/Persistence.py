# -*- coding: utf-8 -*-
"""
core/Memory/Persistence.py — Módulo de Persistencia de Memoria Firebase para CYRA

Maneja el guardado y carga de memoria de conversación en Firebase Firestore
con respaldo local en archivos JSON. Compatible con la arquitectura modular
de CYRALAMEJORDETODAS.

Funciones principales:
- save_conversation_history(): Guarda historial en Firebase + backup local
- load_conversation_history(): Carga historial desde Firebase + local
- _detect_user_language(): Detecta idioma desde el historial de mensajes
- get_memory_stats(): Estadísticas de uso de memoria
- export_user_data(): Exporta datos de usuario para backup
"""

from __future__ import annotations
import json
import os
from datetime import datetime
from pathlib import Path
from typing import Optional, List, Dict, Any


# ---------------------------------------------------------------------------
# CONFIGURACIÓN FIREBASE (parametrizada vía entorno / ConfigRegistry)
# ---------------------------------------------------------------------------

FIREBASE_CONFIG = {
    "apiKey": os.getenv("FIREBASE_API_KEY", ""),
    "authDomain": os.getenv("FIREBASE_AUTH_DOMAIN", ""),
    "projectId": os.getenv("FIREBASE_PROJECT_ID", ""),
    "storageBucket": os.getenv("FIREBASE_STORAGE_BUCKET", ""),
    "messagingSenderId": os.getenv("FIREBASE_MESSAGING_SENDER_ID", ""),
    "appId": os.getenv("FIREBASE_APP_ID", ""),
    "measurementId": os.getenv("FIREBASE_MEASUREMENT_ID", ""),
}

# Rutas del proyecto
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
LOCAL_MEMORY_DIR = PROJECT_ROOT / "core" / "Memory" / "Persistent"
EXPORT_DIR = PROJECT_ROOT / "core" / "Memory" / "Exports"


# ---------------------------------------------------------------------------
# CLASE PRINCIPAL: FirebaseMemoryPersistence
# ---------------------------------------------------------------------------

class FirebaseMemoryPersistence:
    """
    Gestor de persistencia de memoria usando Firebase Firestore para el core
    de escritorio CYRALAMEJORDETODAS.

    Gestiona el guardado y carga automática de:
    - Historial de conversaciones (máx 50 mensajes)
    - Preferencias de idioma (es/pt-BR/pt-PT)
    - Contexto de tono y saludo
    - Metadatos de uso y configuración

    Características:
    - Prioridad: Archivo local (offline-first)
    - Sincronización: Firebase Firestore (cuando disponible)
    - Respaldo automático: Archivos JSON locales
    - Detección automática de idioma desde el contenido
    """

    def __init__(self, project_id: str | None = None,
                 user_email: str | None = None) -> None:
        """
        Inicializa el gestor de persistencia de memoria.

        Args:
            project_id: ID del proyecto Firebase (o FIREBASE_PROJECT_ID)
            user_email: Correo electrónico asociado (o CYRA_FIREBASE_USER_EMAIL)
        """
        self.project_id = project_id or os.environ.get("FIREBASE_PROJECT_ID", "cyra-agent")
        self.user_email = user_email or os.environ.get("CYRA_FIREBASE_USER_EMAIL", "user@example.com")

        # Asegurar que el directorio local existe
        LOCAL_MEMORY_DIR.mkdir(parents=True, exist_ok=True)
        EXPORT_DIR.mkdir(parents=True, exist_ok=True)

        print(f"🔧 FirebaseMemoryPersistence inicializado")
        print(f"   📁 Proyecto: {project_id}")
        print(f"   👤 Usuario: {user_email}")
        print(f"   📂 Directorio local: {LOCAL_MEMORY_DIR}")

    # ------------------------------------------------------------------
    # GUARDADO DE HISTORIAL
    # ------------------------------------------------------------------

    def save_conversation_history(self, user_id: str,
                                history_items: List[Dict[str, Any]]) -> bool:
        """
        Guarda el historial de conversación en Firebase Firestore y respaldo local.

        La operación es "offline-first": siempre guarda en el archivo local
        primero, y entonces intenta sincronizar con Firebase cuando el SDK
        está disponible.

        Args:
            user_id: ID único del usuario Firebase Auth
            history_items: Lista de diccionarios [{'who': 'user'|'cyra',
                                                     'text': str}, ...]

        Returns:
            bool: True si el guardado local exitoso (Firebase opcional)
        """
        try:
            timestamp = datetime.now().isoformat()

            # Limitar a últimos 50 mensajes para optimizar almacenamiento
            limited_history = history_items[-50:]

            # Detectar idioma preferido del usuario desde el contenido
            detected_language = self._detect_user_language(limited_history)

            # Estructura de datos a persistir
            data = {
                "user_id": user_id,
                "email": self.user_email,
                "project_id": self.project_id,
                "ultima_actualizacion": timestamp,
                "historial": limited_history,
                "idioma_preferido": detected_language,
                "contexto_tono": "neutral",
                "primer_uso": False,
                "preferencias": {
                    "tema": "sistema",        # light | dark | system
                    "ultima_ubicacion": "desconocida",
                    "modo_uso": "desktop",
                    "ultima_interaccion": timestamp
                }
            }

            # PASO 1: Guardar sempre en archivo local (offline-first)
            local_file = LOCAL_MEMORY_DIR / f"user_{user_id}_memory.json"
            with open(local_file, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)

            print(f"💾 Memoria guardada localmente")
            print(f"   👤 Usuario: {user_id}")
            print(f"   💬 Mensajes: {len(limited_history)}")
            print(f"   🌐 Idioma: {detected_language}")
            print(f"   📄 Archivo: {local_file.name}")

            # PASO 2: Intentar sincronizar con Firebase Firestore
            try:
                # Intentar importar firebase-admin
                import firebase_admin
                from firebase_admin import credentials, firestore

                # Verificar si Firebase ya fue inicializado en este proceso
                try:
                    firebase_admin.get_app()
                except ValueError:
                    # Inicializar con credenciales de servicio
                    # En un entorno production usarías un archivo .json de clave
                    # Aquí usamos las credenciales incrustadas configuradas arriba
                    cred = credentials.certificate(self._get_firebase_credentials())
                    firebase_admin.initialize_app(cred, {
                        'projectId': self.project_id
                    })

                # Obtener cliente Firestore
                db = firestore.client()
                users_ref = db.collection('users')

                # Guardar/documentar el documento del usuario (merge=True para actualizar fields sin borrar los existentes)
                doc_ref = users_ref.document(user_id)
                doc_ref.set(data, merge=True)

                print(f"☁️  Memoria sincronizada con Firebase Firestore")
                print(f"   📍 Colección: users/{user_id}")

            except ImportError:
                # firebase-admin no instalado - esto está bien, el local backup es suficiente
                print(f"⚠️  Módulo firebase-admin no instalado; usando respaldo local solamente")
                print(f"   📁 Datos guardados en: {local_file}")

            except Exception as firebase_error:
                # Error en Firebase pero el local backup ya está guardado
                print(f"⚠️  Error durante sincronización Firebase: {firebase_error}")
                print(f"   📁 El respaldo local ya está guardado en: {local_file}")

            return True

        except Exception as e:
            print(f"❌ Error crítico al guardar historial: {e}")
            import traceback
            traceback.print_exc()
            return False

    # ------------------------------------------------------------------
    # CARGA DE HISTORIAL
    # ------------------------------------------------------------------

    def load_conversation_history(self, user_id: str) -> Optional[Dict[str, Any]]:
        """
        Carga el historial de conversación desde Firebase Firestore o archivo local.

        Estrategia de carga (priority):
        1. Archivo local (siempre disponible, offline-first)
        2. Firebase Firestore (si existe documento y hay conexión)

        Args:
            user_id: ID único del usuario Firebase Auth

        Returns:
            dict or None: Estructura de datos de memoria o None si no hay previa
        """
        try:
            # PASO 1: Intentar cargar desde archivo local (siempre disponible)
            local_file = LOCAL_MEMORY_DIR / f"user_{user_id}_memory.json"

            if local_file.exists():
                with open(local_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)

                print(f"📂 Memoria cargada desde almacenamiento local")
                print(f"   👤 Usuario: {user_id}")
                print(f"   📄 Archivo: {local_file.name}")
                print(f"   💬 Historial: { len(data.get('historial', [])) } mensajes")
                print(f"   🌐 Idioma: {data.get('idioma_preferido', 'no definido')}")

                # Sincronización opcional: también guardar en Firebase si es nuevo
                try:
                    import firebase_admin
                    from firebase_admin import firestore

                    # Verificar si ya existe documento en Firebase
                    # (solo si no queremos duplicar effort)
                    pass  # Ya tenemos los datos localmente; Firebase sync es optional
                except ImportError:
                    pass  # Sin firebase-admin, está bien

                return data

            # PASO 2: Intentar cargar desde Firebase Firestore
            print(f"🌐 Intentando cargar desde Firebase Firestore...")

            try:
                import firebase_admin
                from firebase_admin import credentials, firestore

                # Inicializar Firebase si no está ya inicializado
                try:
                    firebase_admin.get_app()
                except ValueError:
                    cred = credentials.certificate(self._get_firebase_credentials())
                    firebase_admin.initialize_app(cred, {
                        'projectId': self.project_id
                    })

                db = firestore.client()
                doc_ref = db.collection('users').document(user_id)
                doc = doc_ref.get()

                if doc.exists:
                    data = doc.to_dict()

                    # También guardar localmente para futura carga offline
                    with open(local_file, 'w', encoding='utf-8') as f:
                        json.dump(data, f, ensure_ascii=False, indent=2)

                    print(f"☁️  Memoria cargada desde Firebase Firestore")
                    print(f"   👤 Usuario: {user_id}")
                    print(f"   💬 Historial: { len(data.get('historial', [])) } mensajes")
                    print(f"   🌐 Idioma: {data.get('idioma_preferido', 'no definido')}")

                    return data
                else:
                    print(f"🆕 No existe documento de memoria para usuario {user_id}")
                    print(f"   💡 Se creará un nuevo documento la próxima vez que guardes")
                    return None

            except ImportError:
                print(f"⚠️  Módulo firebase-admin no disponible; sin historial previo")
                return None

            except Exception as firebase_error:
                print(f"⚠️  Error al cargar desde Firebase: {firebase_error}")
                print(f"   📂 Retornando None (sin memoria previa en esta sesión)")
                return None

        except Exception as e:
            print(f"❌ Error crítico al cargar historial: {e}")
            import traceback
            traceback.print_exc()
            return None

    # ------------------------------------------------------------------
    # DETECCIÓN DE IDIOMA
    # ------------------------------------------------------------------

    def _detect_user_language(self, history_items: List[Dict[str, str]]) -> str:
        """
        Detecta el idioma preferido del usuario basado en el historial de mensajes.

        Usa coincidencia de palabras clave en español, portugués brasileño
        y portugués europeo (Portugal).

        Args:
            history_items: Lista de diccionarios {'who': 'user'|'cyra',
                                                       'text': str}

        Returns:
            str: Código de idioma normalizado ("es", "pt-BR", "pt-PT")
        """
        if not history_items:
            return "es"  # Español por defecto si no hay historial previo

        # Concatenar todo el texto de los mensajes recientes
        all_text = " ".join([
            msg.get("text", "") for msg in history_items if msg.get("text")
        ]).lower()

        # Palabras clave por variante lingüística
        pt_br_keywords = [
            "oi", "tudo bem", "e aí", "brasil", "obrigado", "whatsapp",
            "muito", "por favor", "desculpa"
        ]
        pt_pt_keywords = [
            "oi", "e aí", "bom dia", "lisboa", "obrigado", "whatsapp",
            "muito", "por favor", "desculpa"
        ]
        es_keywords = [
            "hola", "buenas", "gracias", "por favor", "ayuda", "whatsapp",
            " gracias", " si ", " no "
        ]

        # Calcular scores de coincidencia
        score_br = sum(1 for w in pt_br_keywords if w in all_text)
        score_pt = sum(1 for w in pt_pt_keywords if w in all_text)
        score_es = sum(1 for w in es_keywords if w in all_text)

        # Lógica de decisión: priorizar pt-BR sobre pt-PT sobre es
        if score_br > score_pt and score_br > score_es:
            return "pt-BR"  # Portugués Brasileiro
        elif score_pt > score_es:
            return "pt-PT"  # Portugués Europeu (Portugal)
        else:
            return "es"  # Español (por defecto)

    # ------------------------------------------------------------------
    # ESTADÍSTICAS Y UTILIDADES
    # ------------------------------------------------------------------

    def get_memory_stats(self) -> Dict[str, Any]:
        """
        Obtiene estadísticas agregadas del uso de memoria en todos los usuarios.

        Returns:
            dict: Estadísticas incluyendo.count usuarios, total de mensajes,
                  distribución de idiomas y información del directorio.
        """
        # Colectar archivos de memoria local
        files = list(LOCAL_MEMORY_DIR.glob("user_*_memory.json"))

        total_users = len(files)
        total_messages = 0
        languages = {"es": 0, "pt-BR": 0, "pt-PT": 0, "desconocido": 0}

        for f in files:
            try:
                with open(f, 'r', encoding='utf-8') as fh:
                    data = json.load(fh)

                total_messages += len(data.get("historial", []))

                # Contar idioma
                lang = data.get("idioma_preferido", "desconocido")
                if lang in languages:
                    languages[lang] += 1
                else:
                    languages["desconocido"] += 1

            except Exception:
                # Continuar con siguiente archivo si hay error en uno
                continue

        # Encontrar la última sincronización (timestamp de modificación más reciente)
        last_sync = 0
        if files:
            last_sync = max(f.stat().st_mtime for f in files)

        return {
            "usuarios_activos": total_users,
            "total_mensajes_guardados": total_messages,
            "idiomas_distribucion": languages,
            "directorio": str(LOCAL_MEMORY_DIR),
            "ultima_sincronizacion_iso": datetime.fromtimestamp(
                last_sync
            ).isoformat() if last_sync else "nunca",
            "proyecto": self.project_id,
            "usuario_principal": self.user_email,
            "ultima_actualizacion_sistema": datetime.now().isoformat()
        }

    # ------------------------------------------------------------------
    # EXPORTAR DATOS DE USUARIO
    # ------------------------------------------------------------------

    def export_user_data(self, user_id: str,
                        export_format: str = "json") -> Optional[str]:
        """
        Exporta los datos del usuario para backup, migración o análisis.

        Soporta formatos: json (recomendado), txt (legible humano), csv (importación).

        Args:
            user_id: ID único del usuario Firebase Auth
            export_format: Formato de salida ("json", "txt", "csv")

        Returns:
            str or None: Ruta del archivo exportado, o None si hay error / sin datos
        """
        try:
            # Cargar los datos del usuario
            data = self.load_conversation_history(user_id)
            if not data:
                print(f"❌ No hay datos de memoria para exportar del usuario {user_id}")
                return None

            # Crear directorio de exports si no existe
            EXPORT_DIR.mkdir(parents=True, exist_ok=True)

            # Generar nombre de archivo con timestamp
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"user_{user_id}_export_{timestamp}.{export_format}"
            export_path = EXPORT_DIR / filename

            # Exportar según el formato solicitado
            if export_format == "json":
                # Exportación completa, preserva toda la estructura
                with open(export_path, 'w', encoding='utf-8') as f:
                    json.dump(data, f, ensure_ascii=False, indent=2)

            elif export_format == "txt":
                # Formato legible humano para revisión rápida
                with open(export_path, 'w', encoding='utf-8') as f:
                    f.write(f"=== EXPORT MEMORY CYRA USER: {user_id} ===\n\n")
                    f.write(f"Fecha de exportación: {datetime.now().isoformat()}\n")
                    f.write(f"Email asociado: {data.get('email', 'N/A')}\n")
                    f.write(f"Idioma preferido: {data.get('idioma_preferido', 'N/A')}\n")
                    f.write(f"Proyecto: {data.get('project_id', 'N/A')}\n")
                    f.write(f"\n=== HISTORIAL DE CONVERSACION (últimos mensajes) ===\n\n")

                    # Escribir historial (máx 20 mensajes más recientes para el export)
                    history = data.get("historial", [])
                    for i, msg in enumerate(history[-20:], 1):
                        who = msg.get("who", "unknown")
                        text = msg.get("text", "")
                        f.write(f"[{i:03d}] {who.upper()}: {text}\n")

            elif export_format == "csv":
                # Formato CSV para importación a hojas de cálculo / bases de datos
                import csv
                with open(export_path, 'w', encoding='utf-8', newline='') as f:
                    writer = csv.writer(f)
                    # Escribir encabezados
                    writer.writerow([
                        "timestamp", "usuario_id", "quién", "mensaje", "idioma"
                    ])
                    # Filas de datos
                    history = data.get("historial", [])
                    for msg in history:
                        timestamp = msg.get("timestamp", data.get("ultima_actualizacion", ""))
                        who = msg.get("who", "")
                        text = msg.get("text", "").replace("\n", " ").strip()
                        lang = data.get("idioma_preferido", "")
                        writer.writerow([timestamp, user_id, who, text, lang])

            else:
                print(f"⚠️  Formato de exportación no soportado: '{export_format}'")
                print(f"   Formatos disponibles: json, txt, csv")
                return None

            print(f"📤 Datos exportados exitosamente")
            print(f"   👤 Usuario: {user_id}")
            print(f"   📄 Formato: {export_format}")
            print(f"   📁 Archivo: {export_path.name}")
            print(f"   📊 Mensajes exportados: {len(data.get('historial', []))}")

            return str(export_path)

        except Exception as e:
            print(f"❌ Error al exportar datos de usuario: {e}")
            import traceback
            traceback.print_exc()
            return None

    # ------------------------------------------------------------------
    # MÉTODOS AUXILIARES PRIVADOS
    # ------------------------------------------------------------------

    def _get_firebase_credentials(self) -> Dict[str, Any]:
        """
        Retorna las credenciales de servicio de Firebase formateadas para
        credentials.certificate().

        Nota: En producción deberías usar un archivo .json de clave de servicio
        en lugar de incrustar las credenciales aquí. Esto es para demostración
        y uso local/dev.

        Returns:
            dict: Diccionario de credenciales formateado
        """
        # En un entorno real, estas credenciales vendrían de:
        # 1. Archivo JSON descargado desde consola Firebase -> Configuración de proyecto -> Cuentas de servicio
        # 2. O variables de entorno en el sistema operativo
        # 3. O Google Application Default Credentials (ADC)

        # Para este proyecto usar credenciales configuradas por entorno o cuenta de servicio.

        credentials_dict = {
            "type": "service_account",
            "project_id": self.project_id,
            "private_key_id": "...",  # Se omitiría por seguridad en producción
            "private_key": "...".replace("\\n", "\n"),  # Clave privada PEM con \n newline
            "client_email": "firebase-adminsdk-...@cyra-agent.iam.gserviceaccount.com",
            "client_id": "...",
            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
            "token_uri": "https://oauth2.googleapis.com/token",
            "auth_provider_x509_cert_url": "https://www.googleapis.com/oauth2/v1/certs",
            "client_x509_cert_url": "https://www.googleapis.com/robot/v1/metadata/x509/...",
            "universe_domain": "googleapis.com"
        }

        return credentials_dict


# ---------------------------------------------------------------------------
# INSTANCIA GLOBAL Y FUNCIONES DE CONVENIENCIA
# ---------------------------------------------------------------------------

# Crear instancia global al importar el módulo
firebase_memory = FirebaseMemoryPersistence()


# Funciones de conveniencia para uso directo en todo el core de CYRA

def save_memory(user_id: str, history: List[Dict[str, Any]]) -> bool:
    """
    Acomodador para guardar historial de conversación.

    Args:
        user_id: ID del usuario Firebase Auth
        history: Lista de mensajes [{'who': 'user'|'cyra', 'text': '...'}]

    Returns:
        bool: True si el guardado fue exitoso
    """
    return firebase_memory.save_conversation_history(user_id, history)


def load_memory(user_id: str) -> Optional[Dict[str, Any]]:
    """
    Acomodador para cargar historial de conversación.

    Args:
        user_id: ID del usuario Firebase Auth

    Returns:
        dict or None: Estructura de datos de memoria o None si no hay previa
    """
    return firebase_memory.load_conversation_history(user_id)


def get_memory_stats() -> Dict[str, Any]:
    """
    Obtener estadísticas agregadas de memoria.

    Returns:
        dict: Estadísticas de uso de memoria
    """
    return firebase_memory.get_memory_stats()


def export_user_memory(user_id: str, format: str = "json") -> Optional[str]:
    """
    Exportar datos de memoria de un usuario específico.

    Args:
        user_id: ID del usuario Firebase Auth
        format: Formato de exportación ("json", "txt", "csv")

    Returns:
        str or None: Ruta del archivo exportado o None si error
    """
    return firebase_memory.export_user_data(user_id, format)