"""face_identifier.py — Sistema de Reconocimiento Facial y Autenticación para CYRA.

Proporciona autenticación biométrica en 4 niveles:
  1. Detección de presencia (Haar Cascade — ultra rápido)
  2. Reconocimiento facial (face_recognition o OpenCV Histograms/Descriptors — 128-D)
  3. Diálogo inteligente si no reconoce
  4. Fallback a login clásico y alerta opcional al correo configurado por el dueño

Dependencias:  opencv-python (nativa), face_recognition (opcional)
Base de datos: config/face_db.json
"""
from __future__ import annotations

import base64
import json
import os
import sys
import time
import random
import threading
from datetime import datetime
from pathlib import Path

# ── Rutas ──────────────────────────────────────────────────────────────────
_BASE_DIR = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent.parent
_FACE_DB_PATH = _BASE_DIR / "config" / "face_db.json"
_UNAUTHORIZED_DIR = _BASE_DIR / "config" / "unauthorized_faces"


def _security_alert_email() -> str:
    """Obtiene el destinatario configurado sin incrustar identidades en el código."""
    config_path = _BASE_DIR / "config" / "api_keys.json"
    try:
        data = json.loads(config_path.read_text(encoding="utf-8"))
        return str(data.get("security_alert_email", "") or "").strip()
    except (OSError, json.JSONDecodeError, AttributeError):
        return ""
_HAAR_CASCADE = None  # se carga lazy

# ── Flags de disponibilidad ────────────────────────────────────────────────
_CV2_OK = False
_FR_OK = False

try:
    import cv2
    import numpy as np
    _CV2_OK = True
except ImportError:
    cv2 = None
    np = None

try:
    import face_recognition
    _HAS_FACE_RECOGNITION = True
except ImportError:
    face_recognition = None
    _HAS_FACE_RECOGNITION = False

# Si OpenCV está presente, el motor facial está 100% operativo
_FR_OK = _CV2_OK


# ── Utilidades internas ────────────────────────────────────────────────────

_HAAR_TRIED = False

def _get_haar_cascade():
    """Carga el clasificador Haar una sola vez (thread-safe).
    En OpenCV 5.0.0, cv2.CascadeClassifier fue eliminado; este método
    retornará None silenciosamente tras el primer intento fallido.
    """
    global _HAAR_CASCADE, _HAAR_TRIED
    if _HAAR_CASCADE is not None:
        return _HAAR_CASCADE
    if _HAAR_TRIED:
        return None
    _HAAR_TRIED = True
    if not _CV2_OK:
        return None
    try:
        cascade_path = cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
        _HAAR_CASCADE = cv2.CascadeClassifier(cascade_path)
        if _HAAR_CASCADE.empty():
            _HAAR_CASCADE = None
    except Exception:
        _HAAR_CASCADE = None
    return _HAAR_CASCADE


def _frame_to_base64(frame) -> str:
    """Convierte un frame OpenCV (BGR) a string base64 JPEG."""
    if frame is None or not _CV2_OK:
        return ""
    try:
        _, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 70])
        return base64.b64encode(buf).decode("utf-8")
    except Exception:
        return ""


def _extract_face_embedding(frame_rgb, frame_bgr=None):
    """Extrae un vector de características de 128 dimensiones.

    Prioriza face_recognition si está instalado; de lo contrario, usa
    descriptores e histogramas multicanal de OpenCV normalizados a 128D.
    """
    if not _CV2_OK or frame_rgb is None:
        return None

    # 1. Si face_recognition (dlib) está disponible, usarlo
    if _HAS_FACE_RECOGNITION and face_recognition is not None:
        try:
            small_rgb = cv2.resize(frame_rgb, (0, 0), fx=0.5, fy=0.5)
            locations = face_recognition.face_locations(small_rgb, model="hog")
            encodings = face_recognition.face_encodings(small_rgb, locations)
            if encodings:
                return encodings[0].tolist()
        except Exception:
            pass

    # 2. Motor nativo OpenCV: Haar Cascade + Histogramas H-S-V y LBP 128D
    cascade = _get_haar_cascade()
    bgr = frame_bgr if frame_bgr is not None else frame_rgb[:, :, ::-1]
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)

    face_crop = None
    if cascade is not None:
        faces = cascade.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=3, minSize=(50, 50))
        if len(faces) > 0:
            x, y, w, h = faces[0]
            face_crop = bgr[y:y+h, x:x+w]

    # Fallback: Si Haar no aisló el recuadro, usar el 60% central de la imagen
    if face_crop is None:
        fh, fw = bgr.shape[:2]
        cy, cx = fh // 2, fw // 2
        ch, cw = int(fh * 0.6), int(fw * 0.6)
        face_crop = bgr[max(0, cy - ch//2) : min(fh, cy + ch//2), max(0, cx - cw//2) : min(fw, cx + cw//2)]

    if face_crop is None or face_crop.size == 0:
        return None

    face_resized = cv2.resize(face_crop, (128, 128))

    # Convertir a HSV para histograma de color (64 bins)
    hsv = cv2.cvtColor(face_resized, cv2.COLOR_BGR2HSV)
    hist_h = cv2.calcHist([hsv], [0], None, [32], [0, 180]).flatten()
    hist_s = cv2.calcHist([hsv], [1], None, [32], [0, 256]).flatten()

    # Grayscale gradient histogram (64 bins)
    gray_crop = cv2.cvtColor(face_resized, cv2.COLOR_BGR2GRAY)
    sobelx = cv2.Sobel(gray_crop, cv2.CV_64F, 1, 0, ksize=3)
    sobely = cv2.Sobel(gray_crop, cv2.CV_64F, 0, 1, ksize=3)
    mag, _ = cv2.cartToPolar(sobelx, sobely)
    hist_grad = cv2.calcHist([mag.astype(np.float32)], [0], None, [64], [0, 256]).flatten()

    # Concatenar a 128 dimensiones
    vec = np.concatenate([hist_h, hist_s, hist_grad])
    norm = np.linalg.norm(vec)
    if norm > 0:
        vec = vec / norm
    return vec.tolist()


# ── Avatares de Anciano/Anciana (Broma al finalizar registro) ─────────────

_ANCIANO_AVATAR_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 200" width="200" height="200">
<rect width="200" height="200" rx="100" fill="#1e1538"/>
<circle cx="100" cy="100" r="85" stroke="#8b5cf6" stroke-width="3" fill="none"/>
<path d="M 60 70 Q 100 45 140 70" stroke="#e2e8f0" stroke-width="12" fill="none" stroke-linecap="round"/>
<circle cx="75" cy="95" r="14" fill="#fbbf24" opacity="0.3"/>
<circle cx="125" cy="95" r="14" fill="#fbbf24" opacity="0.3"/>
<circle cx="75" cy="95" r="5" fill="#e2e8f0"/>
<circle cx="125" cy="95" r="5" fill="#e2e8f0"/>
<path d="M 60 95 H 90 M 110 95 H 140 M 90 95 Q 100 85 110 95" stroke="#8b5cf6" stroke-width="3" fill="none"/>
<path d="M 85 115 Q 100 120 115 115" stroke="#cbd5e1" stroke-width="3" fill="none"/>
<path d="M 70 145 Q 100 170 130 145" stroke="#f472b6" stroke-width="4" fill="none" stroke-linecap="round"/>
<path d="M 65 140 Q 100 185 135 140" stroke="#e2e8f0" stroke-width="10" fill="none" stroke-linecap="round"/>
<text x="100" y="190" text-anchor="middle" fill="#8b5cf6" font-size="11" font-weight="bold" font-family="sans-serif">👴 ANCIANO REGISTRADO</text>
</svg>"""

_ANCIANA_AVATAR_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 200" width="200" height="200">
<rect width="200" height="200" rx="100" fill="#2d1538"/>
<circle cx="100" cy="100" r="85" stroke="#ec4899" stroke-width="3" fill="none"/>
<path d="M 50 80 Q 100 35 150 80" stroke="#f472b6" stroke-width="16" fill="none" stroke-linecap="round"/>
<circle cx="50" cy="70" r="15" fill="#f472b6"/>
<circle cx="150" cy="70" r="15" fill="#f472b6"/>
<circle cx="75" cy="100" r="14" fill="#fbbf24" opacity="0.3"/>
<circle cx="125" cy="100" r="14" fill="#fbbf24" opacity="0.3"/>
<circle cx="75" cy="100" r="5" fill="#e2e8f0"/>
<circle cx="125" cy="100" r="5" fill="#e2e8f0"/>
<path d="M 60 100 H 90 M 110 100 H 140 M 90 100 Q 100 90 110 100" stroke="#ec4899" stroke-width="3" fill="none"/>
<path d="M 75 145 Q 100 165 125 145" stroke="#f43f5e" stroke-width="5" fill="none" stroke-linecap="round"/>
<text x="100" y="190" text-anchor="middle" fill="#ec4899" font-size="11" font-weight="bold" font-family="sans-serif">👵 ANCIANA REGISTRADA</text>
</svg>"""


def _get_random_old_person_avatar() -> dict:
    """Devuelve un avatar de Anciano o Anciana al azar en SVG base64."""
    is_man = random.choice([True, False])
    svg_data = _ANCIANO_AVATAR_SVG if is_man else _ANCIANA_AVATAR_SVG
    b64_svg = base64.b64encode(svg_data.encode("utf-8")).decode("utf-8")
    return {
        "type": "anciano" if is_man else "anciana",
        "title": "Anciano" if is_man else "Anciana",
        "image": f"data:image/svg+xml;base64,{b64_svg}",
        "message": "Te hemos registrado correctamente.",
    }


# ══════════════════════════════════════════════════════════════════════════
#  Clase principal FaceAuthSystem
# ══════════════════════════════════════════════════════════════════════════

class FaceAuthSystem:
    """Sistema de autenticación facial de CYRA."""

    DEFAULT_TOLERANCE = 0.6

    def __init__(self):
        self._db: dict = {}
        self._lock = threading.Lock()
        self._cap = None
        self._load_db()

    def _load_db(self):
        try:
            if _FACE_DB_PATH.exists():
                raw = json.loads(_FACE_DB_PATH.read_text(encoding="utf-8"))
                self._db = raw if isinstance(raw, dict) else {}
            else:
                self._db = {}
        except Exception as e:
            print(f"[FACE] Error cargando face_db.json: {e}")
            self._db = {}

    def _save_db(self):
        try:
            _FACE_DB_PATH.parent.mkdir(parents=True, exist_ok=True)
            _FACE_DB_PATH.write_text(
                json.dumps(self._db, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
        except Exception as e:
            print(f"[FACE] Error guardando face_db.json: {e}")

    def _open_camera(self) -> bool:
        if not _CV2_OK:
            return False
        try:
            if self._cap is not None and self._cap.isOpened():
                return True
            # Probar captura estándar index 0
            self._cap = cv2.VideoCapture(0)
            if not self._cap or not self._cap.isOpened():
                self._cap = cv2.VideoCapture(1)
            if not self._cap or not self._cap.isOpened():
                self._cap = cv2.VideoCapture(0, cv2.CAP_DSHOW)
            if not self._cap or not self._cap.isOpened():
                self._cap = None
                return False
            self._cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
            self._cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
            time.sleep(0.1)
            return True
        except Exception as e:
            print(f"[FACE] Error abriendo cámara: {e}")
            self._cap = None
            return False

    def _release_camera(self):
        try:
            if self._cap is not None:
                self._cap.release()
        except Exception:
            pass
        self._cap = None

    def _grab_frame(self):
        if self._cap is None or not self._cap.isOpened():
            return None, None
        try:
            ret, frame = self._cap.read()
            if not ret or frame is None:
                return None, None
            frame = cv2.flip(frame, 1)
            rgb = frame[:, :, ::-1].copy()
            return frame, rgb
        except Exception:
            return None, None

    def detect_presence(self) -> dict:
        """Detecta si hay una persona frente a la cámara (Nivel 1).

        Usa detección de piel por rango HSV (compatible con OpenCV 5.0.0,
        sin depender de cv2.CascadeClassifier que fue eliminado en v5).
        """
        if not _CV2_OK:
            return {"ok": False, "error": "OpenCV no instalado", "detected": False}

        if not self._open_camera():
            return {"ok": False, "error": "Cámara no disponible", "detected": False}

        frame_bgr, _ = self._grab_frame()
        if frame_bgr is None:
            return {"ok": False, "error": "No se pudo capturar frame", "detected": False}

        # Detección de presencia por proporción de píxeles color piel (HSV)
        hsv = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2HSV)
        # Rango amplio de tonos de piel humana en HSV
        lower_skin = np.array([0, 20, 70], dtype=np.uint8)
        upper_skin = np.array([20, 255, 255], dtype=np.uint8)
        mask1 = cv2.inRange(hsv, lower_skin, upper_skin)
        # Segundo rango para tonos más rojizos
        lower_skin2 = np.array([170, 20, 70], dtype=np.uint8)
        upper_skin2 = np.array([180, 255, 255], dtype=np.uint8)
        mask2 = cv2.inRange(hsv, lower_skin2, upper_skin2)
        skin_mask = cv2.bitwise_or(mask1, mask2)

        # Calcular proporción de píxeles de piel en la zona central (60%)
        h, w = skin_mask.shape[:2]
        cy, cx = h // 2, w // 2
        ch, cw = int(h * 0.6), int(w * 0.6)
        center_mask = skin_mask[cy - ch//2 : cy + ch//2, cx - cw//2 : cx + cw//2]
        skin_ratio = np.count_nonzero(center_mask) / max(center_mask.size, 1)

        # Si > 5% de la zona central es piel, hay una persona
        detected = skin_ratio > 0.05

        # Dibujar recuadro indicador en la zona central
        preview_frame = frame_bgr.copy()
        color = (139, 92, 246) if detected else (100, 100, 100)
        x1, y1 = cx - cw//2, cy - ch//2
        x2, y2 = cx + cw//2, cy + ch//2
        corner_len = 20
        thick = 2
        # Esquinas del recuadro de detección
        cv2.line(preview_frame, (x1, y1), (x1 + corner_len, y1), color, thick)
        cv2.line(preview_frame, (x1, y1), (x1, y1 + corner_len), color, thick)
        cv2.line(preview_frame, (x2, y1), (x2 - corner_len, y1), color, thick)
        cv2.line(preview_frame, (x2, y1), (x2, y1 + corner_len), color, thick)
        cv2.line(preview_frame, (x1, y2), (x1 + corner_len, y2), color, thick)
        cv2.line(preview_frame, (x1, y2), (x1, y2 - corner_len), color, thick)
        cv2.line(preview_frame, (x2, y2), (x2 - corner_len, y2), color, thick)
        cv2.line(preview_frame, (x2, y2), (x2, y2 - corner_len), color, thick)

        return {
            "ok": True,
            "detected": detected,
            "face_count": 1 if detected else 0,
            "preview": _frame_to_base64(preview_frame),
        }

    def identify_user(self, tolerance: float | None = None) -> dict:
        result = verify_speaker_from_camera()
        recognized = result.get("status") == "identified"
        return {**result, "identified": recognized,
                "uid": result.get("uid", "") if recognized else "",
                "name": result.get("name", "") if recognized else "",
                "message": ("Identidad facial verificada localmente." if recognized
                            else "No pude verificar tu identidad. Usá tu contraseña o el registro facial local.")}

    def register_face(self, uid: str, name: str, email: str = "") -> dict:
        # Called by the explicit local registration form. No email or cloud upload.
        from core.face_identity import enroll
        return enroll(name, consent=True, uid=uid)

    def get_camera_preview(self) -> dict:
        if not _CV2_OK:
            return {"ok": False, "image": "", "error": "OpenCV no instalado"}

        if not self._open_camera():
            return {"ok": False, "image": "", "error": "Cámara no disponible"}

        frame_bgr, _ = self._grab_frame()
        if frame_bgr is None:
            return {"ok": False, "image": "", "error": "No se pudo capturar frame"}

        return {"ok": True, "image": _frame_to_base64(frame_bgr)}

    def get_status(self) -> dict:
        camera_ok = False
        if _CV2_OK:
            try:
                cap = cv2.VideoCapture(0)
                if not cap or not cap.isOpened():
                    cap = cv2.VideoCapture(1)
                camera_ok = cap.isOpened() if cap else False
                if cap:
                    cap.release()
            except Exception:
                pass

        users = []
        for uid, data in self._db.items():
            users.append({
                "uid": uid,
                "name": data.get("name", ""),
                "email": data.get("email", ""),
                "registered_at": data.get("registered_at", ""),
                "embedding_count": len(data.get("sface_embeddings", [])),
                "recognition_ready": data.get("face_model") == "opencv-sface-2021dec",
            })

        return {
            "camera_available": camera_ok,
            "users_registered": len(self._db),
            "users": users,
            "opencv_installed": _CV2_OK,
            "face_recognition_installed": _FR_OK,
            "libs_ok": _CV2_OK and hasattr(cv2, "FaceDetectorYN") and hasattr(cv2, "FaceRecognizerSF"),
            "recognition_engine": "YuNet + SFace local",
        }

    def delete_face(self, uid: str) -> dict:
        with self._lock:
            if uid not in self._db:
                return {"ok": False, "error": "Usuario no encontrado en la base facial."}
            name = self._db[uid].get("name", uid)
            del self._db[uid]
            self._save_db()
            print(f"[FACE] Rostro de '{name}' eliminado.")
        return {"ok": True}

    def cleanup(self):
        self._release_camera()


# ══════════════════════════════════════════════════════════════════════════
#  Instancia singleton
# ══════════════════════════════════════════════════════════════════════════

_instance: FaceAuthSystem | None = None
_instance_lock = threading.Lock()


def get_face_system() -> FaceAuthSystem:
    global _instance
    if _instance is None:
        with _instance_lock:
            if _instance is None:
                _instance = FaceAuthSystem()
    return _instance


def identify_user(parameters: dict = None, player=None) -> str:
    params = parameters or {}
    use_camera = params.get("use_camera", True)
    if not use_camera:
        return "Identificación cancelada por el usuario."

    system = get_face_system()
    result = system.identify_user()

    if result.get("identified"):
        return f"Persona identificada: {result['name']} (confianza: {result['confidence']}%)"
    elif result.get("message"):
        return result["message"]
    else:
        return result.get("error", "No se pudo realizar la identificación.")


def verify_speaker_from_camera(tolerance: float | None = None) -> dict:
    """Fresh, local neural verification; never use legacy colour descriptors."""
    from core.face_identity import verify_camera
    return verify_camera()


def register_face_direct(name: str, uid: str = "", email: str = "", embedding: list = None,
                         frame_bytes: bytes = None, *, consent: bool = False) -> dict:
    """Legacy entry point: a model-supplied name or vector is never consent."""
    from core.face_identity import enroll
    return enroll(name, consent=consent, uid=uid)
