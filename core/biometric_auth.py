"""
Biometric Authentication Module for CYRA.

Provides speaker verification (voice) and face recognition capabilities
using local models for privacy and security.

Features:
- Speaker enrollment & verification (ECAPA-TDNN via SpeechBrain or ONNX)
- Face enrollment & verification (ArcFace/InsightFace via ONNX)
- Secure template storage in Windows Credential Manager
- Enrollment & verification workflows
- Template management (list, delete, update)
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

import numpy as np

_LOG = logging.getLogger(__name__)

# ============================================================
# Configuración y Rutas
# ============================================================
BASE_DIR = Path(__file__).resolve().parent.parent
BIOMETRIC_DIR = BASE_DIR / "storage" / "biometric"
VOICE_EMBEDDINGS_DIR = BIOMETRIC_DIR / "voice"
FACE_EMBEDDINGS_DIR = BIOMETRIC_DIR / "face"
MODELS_DIR = BASE_DIR / "models" / "biometric"

# Asegurar directorios
for d in (VOICE_EMBEDDINGS_DIR, FACE_EMBEDDINGS_DIR, MODELS_DIR):
    d.mkdir(parents=True, exist_ok=True)

# Configuración de modelos
VOICE_MODEL_CONFIG = {
    "type": "ecapa-tdnn",  # o "speechbrain-ecapa", "onnx-ecapa"
    "model_path": str(MODELS_DIR / "ecapa_tdnn.onnx"),
    "sample_rate": 16000,
    "embedding_dim": 192,
    "threshold": 0.75,  # umbral de similitud coseno para verificación
    "min_audio_duration": 2.0,  # segundos mínimos de audio
    "max_audio_duration": 10.0,  # segundos máximos
}

FACE_MODEL_CONFIG = {
    "type": "arcface",  # o "insightface", "arcface"
    "model_path": str(MODELS_DIR / "arcface_r100.onnx"),
    "input_size": (112, 112),
    "embedding_dim": 512,
    "threshold": 0.6,  # umbral de similitud coseno para verificación
    "det_size": (640, 640),
}

# Almacenamiento seguro en Credential Manager
BIOMETRIC_PREFIX = "CYRA:biometric:"

# ============================================================
# Estructuras de Datos
# ============================================================

@dataclass
class VoiceTemplate:
    """Plantilla de voz para verificación de locutor."""
    user_id: str
    name: str
    embedding: list[float]  # embedding vector (serializable)
    created_at: float
    updated_at: float
    sample_count: int = 1
    metadata: dict = field(default_factory=dict)

@dataclass
class FaceTemplate:
    """Plantilla facial para reconocimiento facial."""
    user_id: str
    name: str
    embedding: list[float]  # embedding vector (serializable)
    created_at: float
    updated_at: float
    sample_count: int = 1
    metadata: dict = field(default_factory=dict)

@dataclass
class BiometricVerificationResult:
    """Resultado de una verificación biométrica."""
    success: bool
    user_id: Optional[str]
    name: Optional[str]
    similarity: float
    threshold: float
    modality: str  # "voice" o "face"
    message: str
    timestamp: float = field(default_factory=time.time)

# ============================================================
# Utilidades
# ============================================================

def _cosine_similarity(a: np.ndarray, b: np.ndarray) -> float:
    """Calcula similitud coseno entre dos vectores."""
    a_norm = np.linalg.norm(a)
    b_norm = np.linalg.norm(b)
    if a_norm == 0 or b_norm == 0:
        return 0.0
    return float(np.dot(a, b) / (a_norm * b_norm))

def _normalize_embedding(embedding: np.ndarray) -> np.ndarray:
    """Normaliza embedding a longitud unitaria."""
    norm = np.linalg.norm(embedding)
    if norm > 0:
        return embedding / norm
    return embedding

def _hash_template(embedding: np.ndarray) -> str:
    """Hash único de un embedding para identificación rápida."""
    return hashlib.sha256(embedding.tobytes()).hexdigest()[:16]

# ============================================================
# Gestión de Credenciales Biométricas (Credential Manager)
# ============================================================

def _save_biometric_credential(target: str, data: dict) -> bool:
    """Guarda plantilla biométrica en Credential Manager."""
    try:
        from core.credential_manager import set_credential
        json_data = json.dumps(data, ensure_ascii=False)
        return set_credential(target, json_data)
    except Exception as e:
        _LOG.error(f"Error guardando credencial biométrica {target}: {e}")
        return False

def _load_biometric_credential(target: str) -> Optional[dict]:
    """Carga plantilla biométrica desde Credential Manager."""
    try:
        from core.credential_manager import get_credential
        json_str = get_credential(target)
        if json_str:
            return json.loads(json_str)
        return None
    except Exception as e:
        _LOG.error(f"Error leyendo credencial biométrica {target}: {e}")
        return None

def _delete_biometric_credential(target: str) -> bool:
    """Elimina plantilla biométrica de Credential Manager."""
    try:
        from core.credential_manager import delete_credential
        return delete_credential(target)
    except Exception as e:
        _LOG.error(f"Error eliminando credencial biométrica {target}: {e}")
        return False

# ============================================================
# Voice Verification (Speaker Verification)
# ============================================================

class VoiceVerifier:
    """Verificador de locutor usando embeddings de voz."""

    def __init__(self, config: dict = None):
        self.config = config or VOICE_MODEL_CONFIG
        self.model = None
        self._lock = threading.Lock()
        self._initialized = False

    def _load_model(self):
        """Carga modelo de embeddings de voz (lazy loading)."""
        if self._initialized:
            return

        with self._lock:
            if self._initialized:
                return

            try:
                # Intentar SpeechBrain primero (más preciso)
                try:
                    from speechbrain.inference.speaker import EncoderClassifier
                    self.model = EncoderClassifier.from_hparams(
                        source="speechbrain/spkrec-ecapa-voxceleb",
                        savedir=str(MODELS_DIR / "speechbrain_ecapa"),
                        run_opts={"device": "cuda" if self._has_cuda() else "cpu"}
                    )
                    self.model_type = "speechbrain"
                    _LOG.info("Modelo de voz SpeechBrain ECAPA-TDNN cargado")
                except Exception as e:
                    _LOG.warning(f"SpeechBrain no disponible: {e}. Intentando ONNX...")
                    # Fallback a ONNX Runtime
                    self._load_onnx_model()

                self._initialized = True
            except Exception as e:
                _LOG.error(f"Error cargando modelo de voz: {e}")
                raise

    def _has_cuda(self) -> bool:
        try:
            import torch
            return torch.cuda.is_available()
        except Exception:
            return False

    def _load_onnx_model(self):
        """Carga modelo ONNX (ECAPA-TDNN)."""
        import onnxruntime as ort
        model_path = Path(self.config["model_path"])
        if not model_path.exists():
            # Intentar descargar modelo preentrenado
            self._download_ecapa_onnx()
        self.session = ort.InferenceSession(
            str(model_path),
            providers=["CUDAExecutionProvider", "CPUExecutionProvider"]
        )
        self.model_type = "onnx"
        _LOG.info("Modelo de voz ONNX cargado")

    def _download_ecapa_onnx(self):
        """Descarga modelo ECAPA-TDNN ONNX si no existe."""
        import urllib.request
        model_dir = Path(self.config["model_path"]).parent
        model_dir.mkdir(parents=True, exist_ok=True)
        url = "https://github.com/coqui-ai/TTS/releases/download/v0.6.1_models/ecapa_tdnn.onnx"
        # Nota: URL ejemplo - en producción usar fuente verificada
        _LOG.info("Descargando modelo ECAPA-TDNN ONNX...")
        # urllib.request.urlretrieve(url, self.config["model_path"])

    def extract_embedding(self, audio_path: str) -> Optional[np.ndarray]:
        """Extrae embedding de un archivo de audio."""
        self._load_model()

        try:
            import torchaudio
            waveform, sample_rate = torchaudio.load(audio_path)

            # Resample a 16kHz si necesario
            if sample_rate != self.config["sample_rate"]:
                import torchaudio.transforms as T
                resampler = T.Resample(sample_rate, self.config["sample_rate"])
                waveform = resampler(waveform)

            # Convertir a mono si es estéreo
            if waveform.shape[0] > 1:
                waveform = waveform.mean(dim=0, keepdim=True)

            # Verificar duración
            duration = waveform.shape[1] / self.config["sample_rate"]
            if duration < self.config["min_audio_duration"]:
                _LOG.warning(f"Audio muy corto: {duration:.1f}s (mín {self.config['min_audio_duration']}s)")
                return None
            if duration > self.config["max_audio_duration"]:
                waveform = waveform[:, :int(self.config["max_audio_duration"] * self.config["sample_rate"])]

            if self.model_type == "speechbrain":
                with torch.no_grad():
                    embedding = self.model.encode_batch(waveform)
                    emb = embedding.squeeze().cpu().numpy()
            else:  # ONNX
                # Preprocesamiento para ONNX
                waveform = waveform.numpy()
                if waveform.ndim == 2:
                    waveform = waveform.squeeze(0)
                inputs = {self.session.get_inputs()[0].name: waveform[None, :].astype(np.float32)}
                outputs = self.session.run(None, inputs)
                emb = outputs[0].squeeze()

            return _normalize_embedding(emb.astype(np.float32))

        except Exception as e:
            _LOG.error(f"Error extrayendo embedding de voz: {e}")
            return None

    def enroll(self, user_id: str, name: str, audio_paths: list[str]) -> VoiceTemplate:
        """Enrolla un usuario con múltiples muestras de voz."""
        embeddings = []
        for path in audio_paths:
            emb = self.extract_embedding(path)
            if emb is not None:
                embeddings.append(emb)

        if not embeddings:
            raise ValueError("No se pudieron extraer embeddings válidos de las muestras")

        # Promediar embeddings para plantilla robusta
        avg_embedding = _normalize_embedding(np.mean(embeddings, axis=0))

        template = VoiceTemplate(
            user_id=user_id,
            name=name,
            embedding=avg_embedding.tolist(),
            created_at=time.time(),
            updated_at=time.time(),
            sample_count=len(embeddings),
            metadata={
                "embedding_hash": _hash_template(np.array(avg_embedding)),
                "model_type": self.model_type,
            }
        )

        # Guardar en Credential Manager
        target = f"{BIOMETRIC_PREFIX}voice:{user_id}"
        _save_biometric_credential(target, {
            "type": "voice_template",
            "template": template.__dict__,
        })

        # Backup local
        self._save_local_backup(user_id, avg_embedding, "voice")

        return template

    def verify(self, user_id: str, audio_path: str) -> BiometricVerificationResult:
        """Verifica si el audio pertenece al usuario enrolado."""
        # Cargar plantilla guardada
        target = f"{BIOMETRIC_PREFIX}voice:{user_id}"
        data = _load_biometric_credential(target)
        if not data or "template" not in data:
            return BiometricVerificationResult(
                success=False, user_id=None, name=None,
                similarity=0.0, threshold=self.config["threshold"],
                modality="voice",
                message=f"No hay plantilla de voz registrada para usuario {user_id}"
            )

        template = data["template"]
        stored_emb = np.array(template["embedding"], dtype=np.float32)

        # Extraer embedding del audio de prueba
        test_emb = self.extract_embedding(audio_path)
        if test_emb is None:
            return BiometricVerificationResult(
                success=False, user_id=user_id, name=template["name"],
                similarity=0.0, threshold=self.config["threshold"],
                modality="voice",
                message="No se pudo extraer embedding del audio de prueba"
            )

        # Calcular similitud
        similarity = _cosine_similarity(test_emb, stored_emb)
        threshold = self.config["threshold"]
        success = similarity >= threshold

        return BiometricVerificationResult(
            success=success,
            user_id=user_id if success else None,
            name=template["name"] if success else None,
            similarity=similarity,
            threshold=threshold,
            modality="voice",
            message=(
                f"Verificación de voz {'exitosa' if success else 'fallida'}: "
                f"similitud={similarity:.3f}, umbral={threshold}"
            )
        )

    def _save_local_backup(self, user_id: str, embedding: np.ndarray, modality: str):
        """Backup local de embeddings (complemento a Credential Manager)."""
        dir_path = VOICE_EMBEDDINGS_DIR if modality == "voice" else FACE_EMBEDDINGS_DIR
        filepath = dir_path / f"{user_id}.npy"
        np.save(filepath, embedding)

# ============================================================
# Face Recognition
# ============================================================

class FaceRecognizer:
    """Reconocimiento facial usando ArcFace/InsightFace."""

    def __init__(self, config: dict = None):
        self.config = config or FACE_MODEL_CONFIG
        self.session = None
        self._lock = threading.Lock()
        self._initialized = False

    def _load_model(self):
        """Carga modelo de reconocimiento facial (ONNX Runtime)."""
        if self._initialized:
            return

        with self._lock:
            if self._initialized:
                return

            try:
                import onnxruntime as ort
                model_path = Path(self.config["model_path"])

                if not model_path.exists():
                    self._download_arcface_onnx()

                providers = ["CUDAExecutionProvider", "CPUExecutionProvider"]
                self.session = ort.InferenceSession(
                    str(model_path),
                    providers=providers
                )
                self.input_name = self.session.get_inputs()[0].name
                self._initialized = True
                _LOG.info("Modelo facial ArcFace cargado")
            except Exception as e:
                _LOG.error(f"Error cargando modelo facial: {e}")
                raise

    def _download_arcface_onnx(self):
        """Descarga modelo ArcFace ONNX si no existe."""
        model_dir = Path(self.config["model_path"]).parent
        model_dir.mkdir(parents=True, exist_ok=True)
        _LOG.info("Modelo ArcFace ONNX requerido - descargar manualmente a: " + str(self.config["model_path"]))

    def _preprocess_face(self, face_img: np.ndarray) -> np.ndarray:
        """Preprocesa imagen de cara para ArcFace."""
        # Redimensionar a 112x112
        import cv2
        face_img = cv2.resize(face_img, self.config["input_size"])
        # Normalizar: RGB -> [-1, 1]
        face_img = face_img.astype(np.float32)
        face_img = (face_img - 127.5) / 127.5
        # HWC -> CHW
        face_img = face_img.transpose(2, 0, 1)
        # Batch dimension
        face_img = face_img[np.newaxis, :]
        return face_img.astype(np.float32)

    def extract_embedding(self, face_img: np.ndarray) -> Optional[np.ndarray]:
        """Extrae embedding facial de una imagen de cara."""
        if not self._initialized:
            self._load_model()

        try:
            input_tensor = self._preprocess_face(face_img)
            outputs = self.session.run(None, {self.session.get_inputs()[0].name: input_tensor})
            emb = outputs[0].squeeze()
            return _normalize_embedding(emb.astype(np.float32))
        except Exception as e:
            _LOG.error(f"Error extrayendo embedding facial: {e}")
            return None

    def enroll(self, user_id: str, name: str, face_images: list[np.ndarray]) -> FaceTemplate:
        """Enrolla un usuario con múltiples imágenes de cara."""
        embeddings = []
        for img in face_images:
            emb = self.extract_embedding(img)
            if emb is not None:
                embeddings.append(emb)

        if not embeddings:
            raise ValueError("No se pudieron extraer embeddings faciales válidos")

        avg_embedding = _normalize_embedding(np.mean(embeddings, axis=0))

        template = FaceTemplate(
            user_id=user_id,
            name=name,
            embedding=avg_embedding.tolist(),
            created_at=time.time(),
            updated_at=time.time(),
            sample_count=len(embeddings),
            metadata={
                "embedding_hash": _hash_template(np.array(avg_embedding)),
                "model_type": "arcface",
            }
        )

        target = f"{BIOMETRIC_PREFIX}face:{user_id}"
        _save_biometric_credential(target, {
            "type": "face_template",
            "template": template.__dict__,
        })

        self._save_local_backup(user_id, avg_embedding, "face")
        return template

    def verify(self, user_id: str, face_img: np.ndarray) -> BiometricVerificationResult:
        """Verifica si la imagen facial pertenece al usuario enrolado."""
        target = f"{BIOMETRIC_PREFIX}face:{user_id}"
        data = _load_biometric_credential(target)
        if not data or "template" not in data:
            return BiometricVerificationResult(
                success=False, user_id=None, name=None,
                similarity=0.0, threshold=self.config["threshold"],
                modality="face",
                message=f"No hay plantilla facial registrada para usuario {user_id}"
            )

        template = data["template"]
        stored_emb = np.array(template["embedding"], dtype=np.float32)

        test_emb = self.extract_embedding(face_img)
        if test_emb is None:
            return BiometricVerificationResult(
                success=False, user_id=user_id, name=template["name"],
                similarity=0.0, threshold=self.config["threshold"],
                modality="face",
                message="No se pudo extraer embedding facial de la imagen"
            )

        similarity = _cosine_similarity(test_emb, stored_emb)
        threshold = self.config["threshold"]
        success = similarity >= threshold

        return BiometricVerificationResult(
            success=success,
            user_id=user_id if success else None,
            name=template["name"] if success else None,
            similarity=similarity,
            threshold=threshold,
            modality="face",
            message=(
                f"Verificación facial {'exitosa' if success else 'fallida'}: "
                f"similitud={similarity:.3f}, umbral={threshold}"
            )
        )

    def _save_local_backup(self, user_id: str, embedding: np.ndarray, modality: str):
        dir_path = FACE_EMBEDDINGS_DIR if modality == "face" else VOICE_EMBEDDINGS_DIR
        filepath = dir_path / f"{user_id}.npy"
        np.save(filepath, embedding)

# ============================================================
# Biometric Manager (Fachada Unificada)
# ============================================================

class BiometricManager:
    """Gestor unificado de autenticación biométrica."""

    def __init__(self):
        self.voice_verifier = VoiceVerifier()
        self.face_recognizer = FaceRecognizer()
        self._enrollment_sessions: dict[str, dict] = {}

    def enroll_voice_start(self, user_id: str, name: str) -> dict:
        """Inicia sesión de enrolamiento de voz."""
        session_id = f"voice_enroll_{user_id}_{int(time.time())}"
        self._enrollment_sessions[session_id] = {
            "user_id": user_id,
            "name": name,
            "modality": "voice",
            "samples": [],
            "created_at": time.time(),
        }
        return {
            "session_id": session_id,
            "message": f"Sesión de enrolamiento de voz iniciada para {name}. "
                       f"Envía {3} muestras de voz (2-10s cada una) diciendo tu frase de contraseña.",
            "required_samples": 3,
            "min_duration": 2.0,
            "max_duration": 10.0,
        }

    def enroll_voice_add_sample(self, session_id: str, audio_path: str) -> dict:
        """Añade muestra de voz a sesión de enrolamiento."""
        if session_id not in self._enrollment_sessions:
            return {"error": "Sesión de enrolamiento no encontrada"}

        session = self._enrollment_sessions[session_id]
        if session["modality"] != "voice":
            return {"error": "Sesión no es de enrolamiento de voz"}

        session["samples"].append(audio_path)
        remaining = max(0, 3 - len(session["samples"]))

        return {
            "samples_collected": len(session["samples"]),
            "remaining": remaining,
            "complete": remaining == 0,
        }

    def enroll_voice_complete(self, session_id: str) -> VoiceTemplate:
        """Completa enrolamiento de voz."""
        if session_id not in self._enrollment_sessions:
            raise ValueError("Sesión de enrolamiento no encontrada")

        session = self._enrollment_sessions.pop(session_id)
        return self.voice_verifier.enroll(
            session["user_id"], session["name"], session["samples"]
        )

    def verify_voice(self, user_id: str, audio_path: str) -> BiometricVerificationResult:
        """Verifica identidad por voz."""
        return self.voice_verifier.verify(user_id, audio_path)

    def enroll_face_start(self, user_id: str, name: str) -> dict:
        """Inicia sesión de enrolamiento facial."""
        session_id = f"face_enroll_{user_id}_{int(time.time())}"
        self._enrollment_sessions[session_id] = {
            "user_id": user_id,
            "name": name,
            "modality": "face",
            "samples": [],
            "created_at": time.time(),
        }
        return {
            "session_id": session_id,
            "message": f"Enrolamiento facial iniciado para {name}. "
                       f"Proporciona {3} fotos de tu cara (frontal, buena iluminación).",
            "required_samples": 3,
        }

    def enroll_face_add_sample(self, session_id: str, image_path: str) -> dict:
        """Añade muestra facial a sesión de enrolamiento."""
        if session_id not in self._enrollment_sessions:
            return {"error": "Sesión de enrolamiento no encontrada"}

        session = self._enrollment_sessions[session_id]
        if session["modality"] != "face":
            return {"error": "Sesión no es de enrolamiento facial"}

        import cv2
        img = cv2.imread(image_path)
        if img is None:
            return {"error": "No se pudo cargar la imagen"}

        session["samples"].append(img)
        remaining = max(0, 3 - len(session["samples"]))

        return {
            "samples_collected": len(session["samples"]),
            "remaining": remaining,
            "complete": remaining == 0,
        }

    def enroll_face_complete(self, session_id: str) -> FaceTemplate:
        """Completa enrolamiento facial."""
        if session_id not in self._enrollment_sessions:
            raise ValueError("Sesión de enrolamiento no encontrada")

        session = self._enrollment_sessions.pop(session_id)
        return self.face_recognizer.enroll(
            session["user_id"], session["name"], session["samples"]
        )

    def verify_face(self, user_id: str, image_path: str) -> BiometricVerificationResult:
        """Verifica identidad facial."""
        import cv2
        img = cv2.imread(image_path)
        if img is None:
            return BiometricVerificationResult(
                success=False, user_id=None, name=None,
                similarity=0.0, threshold=FACE_MODEL_CONFIG["threshold"],
                modality="face",
                message="No se pudo cargar la imagen"
            )
        return self.face_recognizer.verify(user_id, img)

    def identify_user(self, audio_path: str = None, image_path: str = None) -> Optional[BiometricVerificationResult]:
        """
        Intenta identificar usuario por voz y/o cara.
        Devuelve la primera verificación exitosa.
        """
        # Intentar voz si hay audio
        if audio_path:
            candidates = self.list_enrolled_users("voice")
            for user_id in candidates:
                result = self.verify_voice(user_id, audio_path)
                if result.success:
                    return result

        # Intentar cara si hay imagen
        if image_path:
            candidates = self.list_enrolled_users("face")
            for user_id in candidates:
                result = self.face_recognizer.verify(user_id, image_path)
                if result.success:
                    return result

        return None

    def list_enrolled_users(self, modality: str = "all") -> list[str]:
        """Lista usuarios enrolados."""
        from core.credential_manager import list_credentials
        targets = list_credentials(BIOMETRIC_PREFIX)
        users = set()
        for target in targets:
            # Formato: CYRA:biometric:voice:user_id
            parts = target.split(":")
            if len(parts) >= 4:
                mod = parts[2]
                user_id = parts[3]
                if modality == "all" or mod == modality:
                    users.add(user_id)
        return list(users)

    def get_user_info(self, user_id: str) -> dict:
        """Obtiene información de plantillas biométricas de un usuario."""
        info = {"user_id": user_id, "voice": None, "face": None}

        # Voz
        voice_data = _load_biometric_credential(f"{BIOMETRIC_PREFIX}voice:{user_id}")
        if voice_data and "template" in voice_data:
            info["voice"] = {
                "name": voice_data["template"]["name"],
                "created_at": voice_data["template"]["created_at"],
                "sample_count": voice_data["template"]["sample_count"],
            }

        # Cara
        face_data = _load_biometric_credential(f"{BIOMETRIC_PREFIX}face:{user_id}")
        if face_data and "template" in face_data:
            info["face"] = {
                "name": face_data["template"]["name"],
                "created_at": face_data["template"]["created_at"],
                "sample_count": face_data["template"]["sample_count"],
            }

        return info

    def delete_user_templates(self, user_id: str) -> dict:
        """Elimina todas las plantillas biométricas de un usuario."""
        results = {"voice": False, "face": False}

        # Eliminar voz
        try:
            from core.credential_manager import delete_cyra_credential
            results["voice"] = delete_cyra_credential(f"biometric:voice:{user_id}")
        except Exception:
            pass

        # Eliminar cara
        try:
            results["face"] = delete_credential(f"{BIOMETRIC_PREFIX}face:{user_id}")
        except Exception:
            pass

        # Limpiar backups locales
        for dir_path in (VOICE_EMBEDDINGS_DIR, FACE_EMBEDDINGS_DIR):
            f = dir_path / f"{user_id}.npy"
            if f.exists():
                f.unlink()

        return results

# Instancia global
biometric_manager = BiometricManager()


# ============================================================
# Funciones de Utilidad para Comandos
# ============================================================

def enroll_user_voice(user_id: str, name: str, audio_files: list[str]) -> VoiceTemplate:
    """Función de conveniencia: enrola voz directamente con lista de archivos."""
    return biometric_manager.voice_verifier.enroll(user_id, name, audio_files)

def verify_user_voice(user_id: str, audio_path: str) -> BiometricVerificationResult:
    return biometric_manager.verify_voice(user_id, audio_path)

def enroll_user_face(user_id: str, name: str, face_images: list[np.ndarray]) -> FaceTemplate:
    return biometric_manager.face_recognizer.enroll(user_id, name, face_images)

def verify_user_face(user_id: str, image_path: str) -> BiometricVerificationResult:
    import cv2
    img = cv2.imread(image_path)
    if img is None:
        return BiometricVerificationResult(
            success=False, user_id=None, name=None,
            similarity=0.0, threshold=FACE_MODEL_CONFIG["threshold"],
            modality="face", message="No se pudo cargar imagen"
        )
    return biometric_manager.face_recognizer.verify(user_id, img)

def identify_user(audio_path: str = None, image_path: str = None) -> Optional[BiometricVerificationResult]:
    """Identifica usuario por voz y/o cara."""
    return biometric_manager.identify_user(audio_path, image_path)

def list_biometric_users(modality: str = "all") -> list[str]:
    return biometric_manager.list_enrolled_users(modality)

def get_biometric_info(user_id: str) -> dict:
    return biometric_manager.get_user_info(user_id)

def delete_biometric_user(user_id: str) -> dict:
    return biometric_manager.delete_user_templates(user_id)