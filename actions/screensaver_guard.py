# -*- coding: utf-8 -*-
"""actions/screensaver_guard.py — Protector de pantalla biométrico de CYRA.

Muestra un ojo animado dentro de un círculo en el centro de la pantalla. Cuando
una persona se acerca a la cámara, la identifica con el motor local YuNet +
SFace (core.face_identity) y, si la reconoce, despliega la foto almacenada del
perfil y anuncia «Acceso concedido».

Diseño defensivo:
  * Todo el cómputo es local; no se envía ninguna imagen a la nube.
  * Sólo se abre la cámara mientras la pantalla está activa; se libera al salir.
  * El rostro NO reconocido se guarda como evidencia en config/unauthorized_faces
    (misma convención que el resto de CYRA) y nunca se etiqueta como intruso sin
    confirmación del dueño.
  * La foto de referencia se valida antes de mostrarse: se re-extrae su
    embedding y se exige coincidencia con el perfil y exactamente un rostro.

Uso como herramienta de CYRA:
    screensaver_guard({"action": "start"})
    screensaver_guard({"action": "stop"})
    screensaver_guard({"action": "status"})

Uso directo (prueba manual):
    python cyra_screensaver.py            # protector real
    python cyra_screensaver.py --demo     # simulación sin cámara
    python cyra_screensaver.py --demo --exit-after 6

Disparo por inactividad (el ojo aparece solo):
    python cyra_screensaver.py --idle 300   # tras 5 min sin teclado ni mouse
    python cyra_screensaver.py --idle 0     # usa config/screensaver_guard.json
"""
from __future__ import annotations

import argparse
import json
import math
import os
import queue
import random
import subprocess
import sys
import threading
import time
import traceback
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

APP_TITLE = "CYRA · Protector de Pantalla"
PID_FILE = _ROOT / "config" / "screensaver_guard.pid"

# ── Paleta ────────────────────────────────────────────────────────────────
# Tonos medidos sobre el rostro canónico de CYRA
# (assets/img/cyra-canonical/CYRA-referencia-maestra.png y cyra-references/
#  wan-futuristic/cyra-face-*.png): iris medio RGB(207,146,46), núcleo del iris
# RGB(250,231,108), relación ancho/alto del ojo 1.69.
C_BG_TOP = (9, 5, 2)          # negro cálido
C_BG_BOTTOM = (28, 16, 4)     # ámbar muy oscuro
C_IDLE = (255, 178, 46)       # ÁMBAR — acento base (anillos, halo, pestañas)
C_WATCH = (255, 209, 102)     # ámbar claro: rostro detectado
C_OK = (34, 197, 94)          # verde: acceso concedido
C_DENY = (244, 63, 94)        # rojo: no reconocido
C_TEXT = (244, 236, 220)      # blanco cálido
# iris de CYRA: tres paradas medidas, de núcleo incandescente a limbo oscuro
C_IRIS_CORE = (255, 240, 150)
C_IRIS_MID = (228, 162, 50)
C_IRIS_EDGE = (172, 100, 28)
C_IRIS_LIMB = (74, 34, 10)
C_SCLERA = (247, 245, 213)    # esclerótica marfil (medida sobre cyra-face-*.png)


# ══════════════════════════════════════════════════════════════════════════
#  Voz — SAPI local con degradación silenciosa
# ══════════════════════════════════════════════════════════════════════════

def _speak_async(text: str) -> None:
    """Dice `text` con la voz local en un hilo aparte. Nunca levanta."""
    if os.name != "nt" or not text:
        return

    def _run() -> None:
        try:
            import base64
            payload = base64.b64encode(text.encode("utf-8")).decode("ascii")
            script = (
                "Add-Type -AssemblyName System.Speech; "
                "$t=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($args[0])); "
                "$s=New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                "try{ $v=$s.GetInstalledVoices() | Where-Object { $_.VoiceInfo.Culture.Name -like 'es*' } "
                "| Select-Object -First 1; if($v){ $s.SelectVoice($v.VoiceInfo.Name) } }catch{}; "
                "$s.Rate=0; $s.Volume=100; $s.Speak($t); $s.Dispose()"
            )
            subprocess.run(
                ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command",
                 script, payload],
                capture_output=True, timeout=45,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except Exception:
            pass

    threading.Thread(target=_run, daemon=True, name="cyra-screensaver-tts").start()


# ══════════════════════════════════════════════════════════════════════════
#  Vigilante facial (hilo)
# ══════════════════════════════════════════════════════════════════════════

class _ImageLoopCapture:
    """Sustituto mínimo de cv2.VideoCapture que repite una imagen estática.

    Sólo para pruebas automatizadas: permite validar la cadena completa de
    reconocimiento sin depender de una persona frente a la webcam.
    """

    def __init__(self, image):
        self._image = image
        self._opened = image is not None

    def isOpened(self) -> bool:
        return bool(self._opened)

    def read(self):
        if not self._opened:
            return False, None
        time.sleep(0.03)
        return True, self._image.copy()

    def set(self, *_args):
        return True

    def get(self, *_args):
        return 0.0

    def release(self) -> None:
        self._opened = False


class FaceWatcher(threading.Thread):
    """Lee la cámara, detecta acercamiento e identifica contra el galería local.

    Publica eventos en `events` (queue.Queue):
        {'type': 'no_camera', 'error': str}
        {'type': 'proximity', 'ratio': float}
        {'type': 'face_lost'}
        {'type': 'identified', 'uid', 'name', 'score', 'photo'}
        {'type': 'unknown', 'score', 'photo'}       # foto de evidencia guardada
        {'type': 'ready', 'faces_in_gallery': int}
    """

    #: proporción de ancho del rostro sobre el frame para considerar "se acercó"
    PROXIMITY_RATIO = 0.16
    #: muestras consecutivas que deben coincidir en la misma identidad
    SAMPLES = 3
    #: segundos de enfriamiento tras un intento
    COOLDOWN = 5.0

    def __init__(self, events: "queue.Queue[dict]", stop_evt: threading.Event,
                 camera_index: int = 0) -> None:
        super().__init__(name="cyra-screensaver-camera", daemon=True)
        self.events = events
        self.stop_evt = stop_evt
        self.camera_index = camera_index
        self._cap = None
        self._engine = None
        self._gallery: dict = {}
        self._photos: dict[str, str] = {}
        self._last_attempt = 0.0
        self._in_proximity = False
        self._last_seen = 0.0
        self.lock = threading.RLock()

    # ── infraestructura ───────────────────────────────────────────────────
    def _open(self) -> bool:
        # Cámara sintética para pruebas: repite un archivo de imagen/video.
        fake = os.environ.get("CYRA_SCREENSAVER_FAKE_CAM", "").strip()
        if fake:
            try:
                import cv2
                source = Path(fake)
                if source.is_file() and source.suffix.lower() in (".mp4", ".avi", ".mov"):
                    cap = cv2.VideoCapture(str(source))
                else:
                    image = cv2.imread(str(source))
                    if image is None:
                        self._emit("no_camera", error="Imagen sintética ilegible")
                        return False
                    cap = _ImageLoopCapture(image)
                if cap is None or not cap.isOpened():
                    self._emit("no_camera", error="Cámara sintética no disponible")
                    return False
                self._cap = cap
                return True
            except Exception as error:
                self._emit("no_camera", error=f"Cámara sintética falló ({type(error).__name__})")
                return False
        try:
            import cv2
        except Exception as error:
            self._emit("no_camera", error=f"OpenCV no disponible ({type(error).__name__})")
            return False
        for attempt in range(3):
            try:
                cap = cv2.VideoCapture(self.camera_index)
                if not cap or not cap.isOpened():
                    if cap:
                        cap.release()
                    cap = cv2.VideoCapture(self.camera_index, cv2.CAP_DSHOW)
                if cap and cap.isOpened():
                    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
                    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
                    cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
                    time.sleep(0.25)
                    for _ in range(3):          # descartar frames de encendido
                        cap.read()
                    self._cap = cap
                    return True
                if cap:
                    cap.release()
            except Exception:
                pass
            time.sleep(0.6)
        self._emit("no_camera", error="La cámara no responde (¿en uso por otra app?)")
        return False

    def _release(self) -> None:
        try:
            if self._cap is not None:
                self._cap.release()
        except Exception:
            pass
        self._cap = None

    def _emit(self, kind: str, **data) -> None:
        try:
            self.events.put_nowait({"type": kind, **data})
        except Exception:
            pass
        if os.environ.get("CYRA_SCREENSAVER_DEBUG"):
            try:
                line = time.strftime("%H:%M:%S") + " " + kind
                for key, value in data.items():
                    if key == "photo" and value:
                        value = Path(str(value)).name
                    if isinstance(value, float):
                        value = round(value, 3)
                    line += f" {key}={value}"
                with open(PID_FILE.parent / "screensaver_guard.log", "a",
                          encoding="utf-8") as handle:
                    handle.write(line + "\n")
            except Exception:
                pass

    def _load_engine(self) -> bool:
        """Carga YuNet + SFace y la galería. Costoso: una sola vez."""
        if self._engine is not None:
            return True
        try:
            from core.face_identity import engine, gallery
            self._engine = engine()
            self._gallery = gallery()
            ready = sum(1 for p in self._gallery.values()
                        if p.get("face_model") == "opencv-sface-2021dec")
            self._emit("ready", faces_in_gallery=ready)
            return True
        except Exception as error:
            self._emit("no_camera", error=f"Motor facial no disponible ({type(error).__name__})")
            return False

    # ── foto almacenada del perfil ────────────────────────────────────────
    def _candidate_photos(self, uid: str) -> list[Path]:
        seen: list[Path] = []
        profile = self._gallery.get(uid) or {}
        directory = profile.get("photo_directory")
        if directory:
            base = Path(directory)
            if base.is_dir():
                seen.extend(sorted(base.rglob("capture-*.jpg")))
        for base in (_ROOT / "config" / "face_profiles" / uid,
                     _ROOT / "config" / "unauthorized_faces"):
            if base.is_dir():
                seen.extend(sorted(base.glob(f"face_{uid}_*.jpg")))
                seen.extend(sorted(base.rglob("capture-*.jpg")))
        uniq: list[Path] = []
        for path in seen:
            if path.is_file() and path not in uniq:
                uniq.append(path)
        return uniq

    def resolve_photo(self, uid: str, embedding: list[float]) -> str:
        """Devuelve la ruta de una foto que PRUEBA ser del titular.

        No basta con que el archivo exista: se re-extrae su embedding y se exige
        exactamente un rostro y una similitud alta con la identidad verificada.
        """
        if uid in self._photos:
            return self._photos[uid]
        best_path, best_score = "", 0.0
        try:
            import cv2
            import numpy as np
            from core.face_identity import similarity

            detector = self._engine.detector
            recognizer = self._engine.recognizer

            for path in self._candidate_photos(uid):
                try:
                    image = cv2.imread(str(path))
                    if image is None:
                        continue
                    detector.setInputSize((image.shape[1], image.shape[0]))
                    _, faces = detector.detect(image)
                    if faces is None or len(faces) != 1:
                        continue
                    aligned = recognizer.alignCrop(image, faces[0])
                    feature = recognizer.feature(aligned).reshape(-1).astype(float)
                    norm = float(np.linalg.norm(feature))
                    if not norm or not math.isfinite(norm):
                        continue
                    score = similarity(embedding, (feature / norm).tolist())
                    if score > best_score:
                        best_score, best_path = score, str(path)
                except Exception:
                    continue
        except Exception:
            pass
        if best_path and best_score >= 0.55:
            self._photos[uid] = best_path
            return best_path
        return ""

    # ── evidencia de rostro no reconocido ─────────────────────────────────
    def _save_evidence(self, frame, uid_hint: str = "") -> str:
        try:
            import cv2
            folder = _ROOT / "config" / "unauthorized_faces"
            folder.mkdir(parents=True, exist_ok=True)
            tag = uid_hint or "unknown"
            target = folder / f"face_{tag}_{int(time.time())}.jpg"
            cv2.imwrite(str(target), frame)
            return str(target)
        except Exception:
            return ""

    # ── verificación ──────────────────────────────────────────────────────
    def _verify(self, box) -> dict:
        """Toma SAMPLES frames y decide identidad por votación unánime."""
        import cv2
        import numpy as np
        from core.face_identity import match

        detector = self._engine.detector
        recognizer = self._engine.recognizer
        votes: list[tuple[str, str, float, list[float], object]] = []

        for _ in range(self.SAMPLES):
            if self.stop_evt.is_set():
                return {"status": "aborted"}
            ok, frame = self._cap.read()
            if not ok or frame is None:
                continue
            detector.setInputSize((frame.shape[1], frame.shape[0]))
            _, faces = detector.detect(frame)
            if faces is None or len(faces) == 0:
                continue
            face = max(faces, key=lambda f: float(f[2]))
            if float(face[2]) / frame.shape[1] < self.PROXIMITY_RATIO * 0.8:
                continue
            aligned = recognizer.alignCrop(frame, face)
            feature = recognizer.feature(aligned).reshape(-1).astype(float)
            norm = float(np.linalg.norm(feature))
            if not norm or not math.isfinite(norm):
                continue
            embedding = (feature / norm).tolist()
            result = match(embedding, self._gallery)
            votes.append((result.get("status", ""), result.get("uid", ""),
                          float(result.get("similarity", -1)), embedding, frame.copy()))
            time.sleep(0.12)

        if len(votes) < 2:
            return {"status": "inconclusive"}

        identified = [v for v in votes if v[0] == "identified"]
        if len(identified) == len(votes) and len({v[1] for v in identified}) == 1:
            uid = identified[0][1]
            name = (self._gallery.get(uid) or {}).get("name", "Persona registrada")
            score = max(v[2] for v in identified)
            photo = self.resolve_photo(uid, identified[0][3])
            return {"status": "identified", "uid": uid, "name": name,
                    "score": score, "photo": photo}

        evidence = self._save_evidence(votes[-1][4])
        return {"status": "unknown",
                "score": max((v[2] for v in votes), default=-1.0),
                "photo": evidence}

    # ── bucle principal ───────────────────────────────────────────────────
    def run(self) -> None:
        try:
            import cv2
        except Exception as error:
            self._emit("no_camera", error=f"OpenCV no disponible ({type(error).__name__})")
            return

        while not self.stop_evt.is_set():
            if not self._open():
                self.stop_evt.wait(6.0)
                continue
            if not self._load_engine():
                self._release()
                self.stop_evt.wait(6.0)
                continue

            detector = self._engine.detector
            frame_no = 0
            try:
                while not self.stop_evt.is_set():
                    ok, frame = self._cap.read()
                    if not ok or frame is None:
                        time.sleep(0.05)
                        continue
                    frame_no += 1
                    if frame_no % 3:
                        continue
                    try:
                        detector.setInputSize((frame.shape[1], frame.shape[0]))
                        _, faces = detector.detect(frame)
                    except Exception:
                        faces = None

                    if faces is None or len(faces) == 0:
                        if self._in_proximity and time.time() - self._last_seen > 1.2:
                            self._in_proximity = False
                            self._emit("face_lost")
                        continue

                    largest = max(faces, key=lambda f: float(f[2]))
                    ratio = float(largest[2]) / max(frame.shape[1], 1)
                    self._last_seen = time.time()

                    if ratio < self.PROXIMITY_RATIO:
                        if self._in_proximity:
                            self._in_proximity = False
                            self._emit("face_lost")
                        continue

                    if not self._in_proximity:
                        self._in_proximity = True
                        self._emit("proximity", ratio=ratio)

                    if time.time() - self._last_attempt < self.COOLDOWN:
                        continue
                    self._last_attempt = time.time()

                    outcome = self._verify(largest)
                    if outcome.get("status") == "identified":
                        self._emit("identified",
                                   uid=outcome["uid"], name=outcome["name"],
                                   score=outcome["score"], photo=outcome["photo"])
                        self.stop_evt.wait(1.0)
                    elif outcome.get("status") == "unknown":
                        self._emit("unknown", score=outcome["score"],
                                   photo=outcome["photo"])
            except Exception:
                traceback.print_exc()
            finally:
                self._release()
            self.stop_evt.wait(0.5)

    def stop(self) -> None:
        self.stop_evt.set()
        self._release()


# ══════════════════════════════════════════════════════════════════════════
#  Interfaz — ojo animado en pantalla completa
# ══════════════════════════════════════════════════════════════════════════

def _build_ui():
    """Importa PyQt5 dentro de la función para que el módulo sea importable sin él."""
    from PyQt5.QtCore import (QEasingCurve, QPointF, QRectF, Qt, QTimer,
                              QPropertyAnimation, pyqtSignal)
    from PyQt5.QtGui import (QBrush, QColor, QFont, QImage, QLinearGradient,
                             QPainter, QPainterPath, QPen, QPixmap,
                             QRadialGradient)
    from PyQt5.QtWidgets import QApplication, QWidget

    class EyeOverlay(QWidget):
        """Pantalla completa: círculo con anillos giratorios y ojo central."""

        def __init__(self, opts) -> None:
            super().__init__()
            self.opts = opts
            self.setWindowTitle(APP_TITLE)
            self.setWindowFlags(
                Qt.WindowType.FramelessWindowHint
                | Qt.WindowType.WindowStaysOnTopHint
            )
            self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
            self.setCursor(Qt.CursorShape.BlankCursor)
            self.setMouseTracking(True)

            self.state = "idle"           # idle | watch | granted | denied | nocam
            self.t = 0.0
            self.blink_at = 1.2
            self.blinking = 0.0
            self.gaze = 0.0
            self.gaze_target = 0.0
            self.drift = 0.0
            self.status_text = "BUSCANDO PRESENCIAS"
            self.sub_text = ""
            self.name = ""
            self.photo_path = ""
            self._pixmap = None
            self._photo_t = 0.0
            self._granted_since = 0.0
            self._entered_at = time.time()
            self._radius = None          # geometría animada del ojo
            self._eye_cy = None

            self.events: "queue.Queue[dict]" = queue.Queue()
            self.stop_evt = threading.Event()
            self.watcher = None

            screen = QApplication.primaryScreen()
            geo = screen.geometry() if screen else self.geometry()
            self.setGeometry(geo)

            self._timer = QTimer(self)
            self._timer.timeout.connect(self._tick)
            self._timer.start(16)          # ~60 fps

            if not opts.demo:
                self._start_watcher()
            else:
                self.state = "watch"
                self.status_text = "MODO DEMO"
                self.sub_text = "Simulación · sin cámara"

            if opts.on_top_exit_after:
                QTimer.singleShot(int(opts.on_top_exit_after * 1000), self.close)

        # ── cámara ────────────────────────────────────────────────────────
        def _start_watcher(self) -> None:
            self.watcher = FaceWatcher(self.events, self.stop_evt,
                                       camera_index=self.opts.camera_index)
            self.watcher.start()

        def _stop_watcher(self) -> None:
            self.stop_evt.set()
            if self.watcher is not None:
                self.watcher.stop()

        # ── animación ─────────────────────────────────────────────────────
        def _tick(self) -> None:
            dt = 0.016
            self.t += dt
            self.drift = math.sin(self.t * 0.32) * 0.022

            # parpadeo aleatorio
            if self.t >= self.blink_at and not self.blinking:
                self.blinking = 0.001
            if self.blinking:
                self.blinking += dt * 5.5
                if self.blinking >= 1.0:
                    self.blinking = 0.0
                    self.blink_at = self.t + random.uniform(2.4, 6.5)

            # mirada: barrido suave, más viva al detectar rostro
            if self.state in ("watch", "granted"):
                self.gaze_target = math.sin(self.t * (1.9 if self.state == "watch" else 0.7)) * 0.42
            else:
                self.gaze_target = math.sin(self.t * 0.55) * 0.62
            self.gaze += (self.gaze_target - self.gaze) * min(1.0, dt * 6.0)

            if self._pixmap is not None:
                self._photo_t = min(1.0, self._photo_t + dt * 2.2)

            if self.state == "granted" and self._granted_since:
                if time.time() - self._granted_since > self.opts.grant_hold:
                    self.close()
                    return

            # avanzar la geometría animada del ojo en cada tick
            self._eye_geometry(self.width(), self.height(), dt)

            self._drain_events()
            self.update()

        def _drain_events(self) -> None:
            while True:
                try:
                    event = self.events.get_nowait()
                except queue.Empty:
                    return
                kind = event.get("type")
                if kind == "ready":
                    if self.state == "idle":
                        self.status_text = "BUSCANDO PRESENCIAS"
                        self.sub_text = (f"{event['faces_in_gallery']} perfil(es) en la galería local"
                                         if event.get("faces_in_gallery") else
                                         "Sin perfiles faciales registrados")
                elif kind == "proximity":
                    if self.state in ("idle", "denied"):
                        self.state = "watch"
                        self.status_text = "ROSTRO DETECTADO"
                        self.sub_text = "Verificando identidad…"
                elif kind == "face_lost":
                    if self.state == "watch":
                        self.state = "idle"
                        self.status_text = "BUSCANDO PRESENCIAS"
                        self.sub_text = ""
                elif kind == "identified":
                    self.state = "granted"
                    self._granted_since = time.time()
                    self.name = event.get("name") or "Persona registrada"
                    self.status_text = "ACCESO CONCEDIDO"
                    self.sub_text = self.name
                    self._load_photo(event.get("photo") or "")
                    _speak_async(f"Acceso concedido. Bienvenido, {self.name}.")
                elif kind == "unknown":
                    self.state = "denied"
                    self.status_text = "ACCESO DENEGADO"
                    self.sub_text = "Rostro no registrado · no se concede acceso"
                    _speak_async("Acceso denegado. Rostro no registrado.")
                    QTimer.singleShot(int(self.opts.deny_hold * 1000), self._reset_after_deny)
                elif kind == "no_camera":
                    self.state = "nocam"
                    self.status_text = "CÁMARA NO DISPONIBLE"
                    self.sub_text = str(event.get("error") or "")[:70]

        def _reset_after_deny(self) -> None:
            if self.state == "denied":
                self.state = "idle"
                self.status_text = "BUSCANDO PRESENCIAS"
                self.sub_text = ""

        def _load_photo(self, path: str) -> None:
            """Carga la foto del perfil centrada en el rostro detectado.

            Las fotos de registro vienen en 640x480 con la cara descentrada; sin
            este recorte el círculo mostraría sobre todo fondo.
            """
            if not path:
                return
            try:
                pix = self._face_centered_pixmap(path)
                if pix is not None and not pix.isNull():
                    self._pixmap = pix
                    self.photo_path = str(path)
                    self._photo_t = 0.0
                    return
                # sin detección: usar la imagen completa
                fallback = QPixmap(str(path))
                if not fallback.isNull():
                    self._pixmap = fallback
                    self.photo_path = str(path)
                    self._photo_t = 0.0
            except Exception:
                pass

        @staticmethod
        def _face_centered_pixmap(path: str):
            """Devuelve un QPixmap cuadrado centrado en el rostro, o None."""
            from PyQt5.QtGui import QImage
            try:
                import cv2
                import numpy as np

                image = cv2.imread(str(path))
                if image is None:
                    return None
                height, width = image.shape[:2]

                box = None
                try:
                    from core.face_identity import engine
                    detector = engine().detector
                    detector.setInputSize((width, height))
                    _, faces = detector.detect(image)
                    if faces is not None and len(faces):
                        box = max(faces, key=lambda f: float(f[2]))
                except Exception:
                    box = None

                if box is not None:
                    fx, fy, fw, fh = [float(v) for v in box[:4]]
                    face_cx = fx + fw / 2
                    face_cy = fy + fh / 2
                    side = max(fw, fh) * 2.35        # margen cabeza+hombros
                else:
                    face_cx, face_cy = width / 2, height * 0.42
                    side = min(width, height) * 0.9

                side = max(48.0, min(side, min(width, height)))
                x0 = int(round(face_cx - side / 2))
                y0 = int(round(face_cy - side / 2))
                # encajar dentro de la imagen desplazando, no recortando de más
                x0 = max(0, min(x0, width - int(side)))
                y0 = max(0, min(y0, height - int(side)))
                crop = image[y0:y0 + int(side), x0:x0 + int(side)]
                if crop.size == 0:
                    return None
                crop = cv2.resize(crop, (512, 512), interpolation=cv2.INTER_AREA)

                rgb = cv2.cvtColor(crop, cv2.COLOR_BGR2RGB)
                rgb = np.ascontiguousarray(rgb)
                qimg = QImage(rgb.data, rgb.shape[1], rgb.shape[0],
                              rgb.strides[0], QImage.Format.Format_RGB888)
                return QPixmap.fromImage(qimg.copy())
            except Exception:
                return None

        # ── colores por estado ────────────────────────────────────────────
        def _accent(self):
            return {"idle": C_IDLE, "watch": C_WATCH, "granted": C_OK,
                    "denied": C_DENY, "nocam": C_DENY}.get(self.state, C_IDLE)

        # ── pintura ───────────────────────────────────────────────────────
        def _target_geometry(self, w, h):
            """Radio y centro del ojo según el estado.

            En reposo el ojo ocupa ~30 % del ancho (grande, como se pidió). Al
            conceder acceso se contrae y sube para dejar lugar a la foto y al
            texto sin solapamientos.
            """
            if self.state == "granted":
                return h * 0.115, h * 0.255
            return h * 0.236, h * 0.420

        def _eye_geometry(self, w, h, dt):
            """Interpola suavemente hacia la geometría objetivo.

            La interpolación ocurre en el tick (no en paintEvent): así avanza a
            ritmo constante aunque el widget no se repinte en cada frame.
            """
            if dt <= 0:
                # lectura pura (desde paintEvent): no avanzar la animación
                if self._radius is None:
                    target_r, target_cy = self._target_geometry(w, h)
                    return min(target_r, w * 0.235), target_cy
                return self._radius, self._eye_cy
            target_r, target_cy = self._target_geometry(w, h)
            target_r = min(target_r, w * 0.235)      # nunca más ancho que la pantalla
            if self._radius is None:
                self._radius, self._eye_cy = target_r, target_cy
            else:
                k = min(1.0, dt * 4.2)
                self._radius += (target_r - self._radius) * k
                self._eye_cy += (target_cy - self._eye_cy) * k
            return self._radius, self._eye_cy

        def paintEvent(self, _event) -> None:
            p = QPainter(self)
            p.setRenderHints(QPainter.RenderHint.Antialiasing
                             | QPainter.RenderHint.TextAntialiasing
                             | QPainter.RenderHint.SmoothPixmapTransform)
            w, h = self.width(), self.height()
            accent = QColor(*self._accent())

            # fondo
            bg = QLinearGradient(0, 0, 0, h)
            bg.setColorAt(0.0, QColor(*C_BG_TOP))
            bg.setColorAt(1.0, QColor(*C_BG_BOTTOM))
            p.fillRect(0, 0, w, h, bg)

            # interior de la nave: casco, ventanales, consola y estrellas
            self._draw_cockpit(p, w, h, accent)

            R, cy_base = self._eye_geometry(w, h, 0.0)
            cx = w / 2 + self.drift * w
            cy = cy_base + self.drift * h * 0.5
            glow = QRadialGradient(QPointF(cx, cy), R * 3.1)
            glow.setColorAt(0.0, QColor(accent.red(), accent.green(), accent.blue(), 58))
            glow.setColorAt(0.55, QColor(accent.red(), accent.green(), accent.blue(), 16))
            glow.setColorAt(1.0, QColor(0, 0, 0, 0))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(glow)
            p.drawEllipse(QPointF(cx, cy), R * 3.1, R * 3.1)

            self._draw_rings(p, cx, cy, R, accent)
            self._draw_eye(p, cx, cy, R, accent)
            if self._pixmap is not None and self.state == "granted":
                self._draw_photo(p, w, h, accent, cx, cy, R)
            self._draw_caption(p, w, h, accent)
            p.end()

        def _draw_cockpit(self, p, w, h, accent) -> None:
            """Interior de una nave espacial detrás del ojo.

            Se dibuja en tres capas para conservar profundidad: casco con
            costillas estructurales, ventanal con estrellas en paralaje, y
            consola inferior con instrumentos. Todo en la paleta ámbar para que
            el ojo siga siendo el foco.
            """
            t = self.t
            amber = (accent.red(), accent.green(), accent.blue())

            # ── casco: curvatura del techo con costillas ────────────────────
            hull = QPainterPath()
            hull.moveTo(0, 0)
            hull.lineTo(w, 0)
            hull.lineTo(w, h * 0.70)
            hull.quadTo(w * 0.5, h * 0.40, 0, h * 0.70)
            hull.closeSubpath()
            hull_grad = QLinearGradient(0, 0, 0, h * 0.70)
            hull_grad.setColorAt(0.0, QColor(76, 50, 20))
            hull_grad.setColorAt(0.55, QColor(94, 64, 26))
            hull_grad.setColorAt(1.0, QColor(44, 29, 11))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(hull_grad)
            p.drawPath(hull)

            # costillas: arcos que siguen la curvatura del casco
            p.setBrush(Qt.BrushStyle.NoBrush)
            for i in range(9):
                f = (i + 0.5) / 9.0
                x = w * f
                # altura de la costilla siguiendo la misma curva que el casco
                y_top = h * 0.012
                y_bot = h * 0.70 - (h * 0.30) * (1 - (2 * f - 1) ** 2)
                rib = QLinearGradient(x, 0, x, y_bot)
                rib.setColorAt(0.0, QColor(amber[0], amber[1], amber[2], 62))
                rib.setColorAt(0.7, QColor(amber[0], amber[1], amber[2], 26))
                rib.setColorAt(1.0, QColor(0, 0, 0, 0))
                p.setPen(QPen(QBrush(rib), max(3.0, w * 0.0024)))
                p.drawLine(QPointF(x, y_top), QPointF(x, y_bot))

            # dintel del ventanal: arco luminoso sobre el ojo
            arch_r = min(w * 0.46, h * 0.62)
            arch_cx, arch_cy = w / 2, h * 0.66
            for k, (alpha, width) in enumerate(((64, 2.2), (34, 5.0))):
                p.setPen(QPen(QColor(amber[0], amber[1], amber[2], alpha), width))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawArc(QRectF(arch_cx - arch_r, arch_cy - arch_r * 0.86,
                                 arch_r * 2, arch_r * 1.72),
                          int((8 + k * 2) * 16), int((164 - k * 4) * 16))

            # ── ventanal: estrellas con paralaje ────────────────────────────
            win_rect = QRectF(w * 0.045, h * 0.045, w * 0.91, h * 0.63)
            p.save()
            p.setClipRect(win_rect)
            star_grad = QRadialGradient(QPointF(w * 0.5, h * 0.30), max(w, h) * 0.62)
            star_grad.setColorAt(0.0, QColor(78, 56, 30, 215))
            star_grad.setColorAt(0.6, QColor(34, 23, 11, 240))
            star_grad.setColorAt(1.0, QColor(16, 11, 5, 255))
            p.setBrush(star_grad)
            p.setPen(Qt.PenStyle.NoPen)
            p.drawRect(win_rect)

            # campo de estrellas determinista (sin random: mismo dibujo cada frame)
            for i in range(120):
                sx = (i * 73.7 + t * (7 + (i % 5) * 2.5)) % (w * 1.06) - w * 0.03
                sy = h * 0.05 + ((i * 41.3) % (h * 0.60))
                depth = (i % 7) / 7.0            # 0 = lejos, 1 = cerca
                radius = 0.5 + depth * 1.9
                alpha = int(50 + depth * 170)
                warm = depth > 0.5
                col = (255, 236, 200) if warm else (214, 206, 196)
                p.setBrush(QColor(col[0], col[1], col[2], alpha))
                p.setPen(Qt.PenStyle.NoPen)
                p.drawEllipse(QPointF(sx, sy), radius, radius)

            # nebulosa tenue
            neb = QRadialGradient(QPointF(w * 0.22, h * 0.22), h * 0.34)
            neb.setColorAt(0.0, QColor(amber[0], amber[1], amber[2], 30))
            neb.setColorAt(0.55, QColor(150, 90, 30, 12))
            neb.setColorAt(1.0, QColor(0, 0, 0, 0))
            p.setBrush(neb)
            p.drawEllipse(QPointF(w * 0.22, h * 0.22), h * 0.34, h * 0.34)
            p.restore()

            # travesaños del ventanal (montantes verticales)
            p.setBrush(Qt.BrushStyle.NoBrush)
            for f in (0.045, 0.5, 0.955):
                x = w * f
                p.setPen(QPen(QColor(46, 30, 12, 220), max(3.0, w * 0.004)))
                p.drawLine(QPointF(x, h * 0.045), QPointF(x, h * 0.675))
            p.setPen(QPen(QColor(46, 30, 12, 220), max(3.0, h * 0.005)))
            p.drawLine(QPointF(w * 0.045, h * 0.045), QPointF(w * 0.955, h * 0.045))

            # ── consola inferior con instrumentos ───────────────────────────
            console = QPainterPath()
            console.moveTo(0, h)
            console.lineTo(0, h * 0.735)
            console.quadTo(w * 0.5, h * 0.685, w, h * 0.735)
            console.lineTo(w, h)
            console.closeSubpath()
            con_grad = QLinearGradient(0, h * 0.68, 0, h)
            con_grad.setColorAt(0.0, QColor(104, 70, 28))
            con_grad.setColorAt(0.35, QColor(66, 44, 17))
            con_grad.setColorAt(1.0, QColor(28, 18, 7))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(con_grad)
            p.drawPath(console)

            # filo luminoso de la consola
            p.setPen(QPen(QColor(amber[0], amber[1], amber[2], 110), 1.6))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawLine(QPointF(0, h * 0.735), QPointF(w, h * 0.735))

            # instrumentos: barras y agujas que responden al estado
            base_y = h * 0.962
            n_bars = 26
            for i in range(n_bars):
                bx = w * (0.055 + 0.89 * i / (n_bars - 1))
                phase = t * (1.4 + (i % 4) * 0.35) + i * 0.7
                amp = 0.30 + 0.70 * (0.5 + 0.5 * math.sin(phase))
                if self.state == "watch":
                    amp = min(1.0, amp * 1.25)
                elif self.state == "granted":
                    amp = 0.35 + 0.5 * amp
                elif self.state == "denied":
                    amp = 0.15 + 0.2 * amp
                bh = h * 0.052 * amp
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(amber[0], amber[1], amber[2], int(60 + 120 * amp)))
                p.drawRect(QRectF(bx - w * 0.0035, base_y - bh, w * 0.007, bh))

            # esferas indicadoras a los costados
            for side in (-1, 1):
                ccx = w / 2 + side * w * 0.335
                ccy = h * 0.797
                r = h * 0.030
                ring = QRadialGradient(QPointF(ccx, ccy), r * 1.6)
                ring.setColorAt(0.0, QColor(amber[0], amber[1], amber[2], 70))
                ring.setColorAt(0.6, QColor(amber[0], amber[1], amber[2], 24))
                ring.setColorAt(1.0, QColor(0, 0, 0, 0))
                p.setBrush(ring)
                p.setPen(Qt.PenStyle.NoPen)
                p.drawEllipse(QPointF(ccx, ccy), r * 1.6, r * 1.6)
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.setPen(QPen(QColor(amber[0], amber[1], amber[2], 150), 1.4))
                p.drawEllipse(QPointF(ccx, ccy), r, r)
                # aguja girando lenta
                ang = math.radians((t * 26 + (0 if side < 0 else 137)) % 360)
                p.setPen(QPen(QColor(amber[0], amber[1], amber[2], 210), 1.8))
                p.drawLine(QPointF(ccx, ccy),
                           QPointF(ccx + r * 0.82 * math.cos(ang), ccy + r * 0.82 * math.sin(ang)))

            # viñeta: oscurece los bordes para que el ojo domine
            vig = QRadialGradient(QPointF(w / 2, h * 0.46), max(w, h) * 0.78)
            vig.setColorAt(0.0, QColor(0, 0, 0, 0))
            vig.setColorAt(0.68, QColor(0, 0, 0, 34))
            vig.setColorAt(1.0, QColor(0, 0, 0, 130))
            p.setBrush(vig)
            p.setPen(Qt.PenStyle.NoPen)
            p.drawRect(0, 0, w, h)

        def _draw_rings(self, p, cx, cy, R, accent) -> None:
            speeds = (0.55, -0.85, 1.25)
            spans = (250.0, 190.0, 120.0)
            widths = (2.0, 1.4, 2.6)
            radii = (R * 1.42, R * 1.62, R * 1.86)
            alphas = (170, 110, 70)
            for i, (speed, span, width, radius, alpha) in enumerate(
                    zip(speeds, spans, widths, radii, alphas)):
                start = (self.t * speed * 57.3 + i * 73.0) % 360.0
                color = QColor(accent.red(), accent.green(), accent.blue(), alpha)
                pen = QPen(color, width)
                pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                p.setPen(pen)
                p.setBrush(Qt.BrushStyle.NoBrush)
                rect = QRectF(cx - radius, cy - radius, radius * 2, radius * 2)
                p.drawArc(rect, int(start * 16), int(span * 16))

                # satélite luminoso en la punta del arco
                angle = math.radians(start + span)
                sx = cx + radius * math.cos(angle)
                sy = cy - radius * math.sin(angle)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(accent.red(), accent.green(), accent.blue(), min(255, alpha + 70)))
                p.drawEllipse(QPointF(sx, sy), width * 1.5, width * 1.5)

            # barrido tipo radar mientras busca
            if self.state in ("idle", "watch"):
                angle = (self.t * 1.1) % (2 * math.pi)
                sweep = QPainterPath()
                sweep.moveTo(cx, cy)
                sweep.arcTo(QRectF(cx - R * 1.28, cy - R * 1.25, R * 2.56, R * 2.5),
                            math.degrees(angle), 26.0)
                sweep.closeSubpath()
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(accent.red(), accent.green(), accent.blue(), 26))
                p.drawPath(sweep)

        def _draw_eye(self, p, cx, cy, R, accent) -> None:
            # apertura (parpadeo)
            openness = 1.0
            if self.blinking:
                openness = abs(math.cos(self.blinking * math.pi))
            openness = max(0.06, openness)
            breathe = 1.0 + math.sin(self.t * 1.25) * 0.012

            # Forma: el ojo canónico de CYRA mide 1.69 de ancho por alto
            # (medido sobre cyra-face-*.png con YuNet). Con el almendrado
            # cuadrático la altura visible es 0.66*eh*2 = 1.32*eh, así que
            # eh = 0.90*R da 1.184*R de alto contra 2R de ancho → 1.69.
            ew = R * 2.0 * breathe          # ancho del ojo
            eh = R * 0.90 * openness * breathe
            ix = self.gaze * ew * 0.12
            iy = math.sin(self.t * 0.9) * eh * 0.07

            # almendra del ojo
            almond = QPainterPath()
            almond.moveTo(cx - ew / 2, cy)
            almond.quadTo(cx, cy - eh * 1.32, cx + ew / 2, cy)
            almond.quadTo(cx, cy + eh * 1.32, cx - ew / 2, cy)
            almond.closeSubpath()

            p.save()
            p.setClipPath(almond)

            # esclera (marfil cálido, no blanco puro: el ojo de CYRA es ámbar)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(*C_SCLERA, 240))
            p.drawPath(almond)

            # halo interno: el ojo de CYRA es cibernético, el iris ilumina
            halo_r = eh * 1.20
            halo = QRadialGradient(QPointF(cx + ix, cy + iy), halo_r)
            pulse = 0.5 + 0.5 * math.sin(self.t * 1.6)
            a_halo = 110 if self.state == "watch" else 74
            halo.setColorAt(0.0, QColor(C_IRIS_MID[0], C_IRIS_MID[1], C_IRIS_MID[2],
                                        int(a_halo * (0.7 + 0.3 * pulse))))
            halo.setColorAt(0.42, QColor(C_IRIS_EDGE[0], C_IRIS_EDGE[1], C_IRIS_EDGE[2], 34))
            halo.setColorAt(1.0, QColor(0, 0, 0, 0))
            p.setBrush(halo)
            p.drawEllipse(QPointF(cx + ix, cy + iy), halo_r, halo_r)

            # iris: en el ojo canónico de CYRA el iris ocupa ~2/3 de la apertura
            # horizontal y queda recortado por los párpados (medido: iris_diam /
            # apertura_w = 0.64–0.67 sobre cyra-face-*.png).
            iris_r = eh * 0.744
            grad = QRadialGradient(QPointF(cx + ix, cy + iy), iris_r)
            grad.setColorAt(0.00, QColor(*C_IRIS_CORE, 255))
            grad.setColorAt(0.38, QColor(255, 220, 108, 255))
            grad.setColorAt(0.70, QColor(255, 196, 62, 255))
            grad.setColorAt(0.92, QColor(212, 126, 32, 255))
            grad.setColorAt(1.00, QColor(*C_IRIS_LIMB, 255))
            p.setBrush(grad)
            p.drawEllipse(QPointF(cx + ix, cy + iy), iris_r, iris_r)

            # fibras del iris (ámbar claro, no blanco)
            p.setPen(QPen(QColor(255, 236, 176, 44), 1.0))
            for k in range(28):
                a = k * (2 * math.pi / 28) + self.t * 0.22
                r1, r2 = iris_r * 0.34, iris_r * 0.90
                p.drawLine(QPointF(cx + ix + r1 * math.cos(a), cy + iy + r1 * math.sin(a)),
                           QPointF(cx + ix + r2 * math.cos(a), cy + iy + r2 * math.sin(a)))

            # anillo limbal: el borde oscuro que define el ojo de CYRA
            p.setPen(QPen(QColor(*C_IRIS_LIMB, 210), max(1.0, iris_r * 0.075)))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QPointF(cx + ix, cy + iy), iris_r * 0.955, iris_r * 0.955)

            # pupila (negro cálido, no azulado)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(26, 10, 2, 255))
            pupil = iris_r * 0.44 * (1.0 + (0.08 if self.state == "watch" else 0.0))
            p.drawEllipse(QPointF(cx + ix, cy + iy), pupil, pupil)

            # brillo especular (levemente cálido, alta intensidad)
            p.setBrush(QColor(255, 249, 235, 215))
            p.drawEllipse(QPointF(cx + ix - iris_r * 0.34, cy + iy - iris_r * 0.38),
                          iris_r * 0.20, iris_r * 0.16)
            p.setBrush(QColor(255, 240, 200, 110))
            p.drawEllipse(QPointF(cx + ix + iris_r * 0.36, cy + iy + iris_r * 0.30),
                          iris_r * 0.09, iris_r * 0.08)

            # sombra del párpado superior: en el ojo de CYRA el iris queda
            # recortado por arriba, y eso es lo que da la forma de almendra.
            # Se limita a la franja superior para no apagar el iris.
            shadow = QLinearGradient(0, cy - eh * 1.34, 0, cy - eh * 0.10)
            shadow.setColorAt(0.0, QColor(40, 16, 4, 120))
            shadow.setColorAt(0.55, QColor(46, 21, 6, 52))
            shadow.setColorAt(1.0, QColor(0, 0, 0, 0))
            p.setBrush(shadow)
            p.drawPath(almond)
            p.restore()

            # contorno del ojo
            pen = QPen(QColor(accent.red(), accent.green(), accent.blue(), 235), 3.0)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(almond)

            # párpado superior (línea más gruesa)
            lid = QPainterPath()
            lid.moveTo(cx - ew / 2, cy)
            lid.quadTo(cx, cy - eh * 1.32, cx + ew / 2, cy)
            pen = QPen(QColor(255, 246, 228, 130), 1.2)
            p.setPen(pen)
            p.drawPath(lid)

            # pestañas
            p.setPen(QPen(QColor(accent.red(), accent.green(), accent.blue(), 200), 2.0))
            for k in range(9):
                f = (k + 0.5) / 9.0
                bx = cx - ew / 2 + ew * f
                by = cy - eh * 1.32 * (1 - abs(2 * f - 1) ** 1.6) * 0.98
                p.drawLine(QPointF(bx, by),
                           QPointF(bx + (f - 0.5) * 22, by - 13 - 6 * math.cos(f * math.pi)))

        def _draw_caption(self, p, w, h, accent) -> None:
            p.setPen(QColor(*C_TEXT))
            f = QFont("Segoe UI", max(13, int(h * 0.019)))
            f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 3.0)
            p.setFont(f)
            p.drawText(QRectF(0, h * 0.815, w, 40),
                       Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter,
                       self.status_text)

            if self.sub_text:
                p.setPen(QColor(accent.red(), accent.green(), accent.blue(), 210))
                f2 = QFont("Segoe UI", max(10, int(h * 0.0135)))
                p.setFont(f2)
                p.drawText(QRectF(0, h * 0.856, w, 34),
                           Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter,
                           self.sub_text)

            # pista de salida
            p.setPen(QColor(154, 136, 112, 150))
            f3 = QFont("Segoe UI", max(8, int(h * 0.0105)))
            p.setFont(f3)
            p.drawText(QRectF(0, h - 46, w, 30),
                       Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter,
                       "ESC o mover el mouse para salir")

        def _photo_geometry(self, w, h, radius, eye_cy):
            """Coloca la foto en el espacio libre entre el ojo y el texto."""
            outer = radius * 1.98                       # anillo exterior del ojo
            top_of_photo = eye_cy + outer
            bottom_limit = h * 0.790
            available = bottom_limit - top_of_photo
            size = min(available, h * 0.300)            # diámetro disponible
            size = max(size, h * 0.085)                 # mínimo legible
            cy_photo = top_of_photo + size / 2
            return w / 2, cy_photo, size / 2

        def _draw_photo(self, p, w, h, accent, eye_cx, eye_cy, eye_r) -> None:
            px, py, radius = self._photo_geometry(w, h, eye_r, eye_cy)
            pad = max(6.0, radius * 0.10)
            ease = 0.5 - 0.5 * math.cos(self._photo_t * math.pi)
            radius *= (0.86 + 0.14 * ease)

            # disco de fondo con anillo de color
            pen = QPen(QColor(accent.red(), accent.green(), accent.blue(), int(235 * ease)), 3.5)
            p.setPen(pen)
            p.setBrush(QColor(9, 7, 18, int(215 * ease)))
            p.drawEllipse(QPointF(px, py), radius + pad, radius + pad)

            # recorte circular de la foto
            clip = QPainterPath()
            clip.addEllipse(QPointF(px, py), radius, radius)
            p.save()
            p.setClipPath(clip)
            scaled = self._pixmap.scaled(int(radius * 2), int(radius * 2),
                                         Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                                         Qt.TransformationMode.SmoothTransformation)
            p.setOpacity(ease)
            p.drawPixmap(int(px - scaled.width() / 2), int(py - scaled.height() / 2), scaled)
            p.restore()

            # arco de progreso
            pen = QPen(QColor(255, 255, 255, int(95 * ease)), 1.4)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            rr = radius + pad + 8
            p.drawArc(QRectF(px - rr, py - rr, rr * 2, rr * 2),
                      int((self.t * 60) % 360) * 16, 90 * 16)

        # ── eventos de salida ─────────────────────────────────────────────
        def keyPressEvent(self, event) -> None:
            if event.key() in (Qt.Key.Key_Escape, Qt.Key.Key_Space, Qt.Key.Key_Q):
                self.close()
            else:
                super().keyPressEvent(event)

        def mouseMoveEvent(self, event) -> None:
            # ignorar el primer segundo para no cerrar por el movimiento inicial
            if time.time() - self._entered_at > 1.2:
                self.close()

        def mousePressEvent(self, event) -> None:
            if time.time() - self._entered_at > 1.2:
                self.close()

        def closeEvent(self, event) -> None:
            try:
                self._stop_watcher()
            except Exception:
                pass
            try:
                if PID_FILE.is_file() and PID_FILE.read_text(encoding="utf-8").strip() == str(os.getpid()):
                    PID_FILE.unlink()
            except Exception:
                pass
            super().closeEvent(event)
            # Salir del bucle de Qt aunque sobreviva algún objeto o hilo.
            import PyQt5.QtWidgets as _qw
            app = _qw.QApplication.instance()
            if app is not None:
                from PyQt5.QtCore import QTimer as _T
                _T.singleShot(0, app.quit)

        def showEvent(self, event) -> None:
            super().showEvent(event)
            self._entered_at = time.time()
            self.raise_()
            self.activateWindow()

    return QApplication, EyeOverlay


def run(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Protector de pantalla biométrico de CYRA")
    parser.add_argument("--demo", action="store_true", help="simular sin cámara")
    parser.add_argument("--camera", dest="camera_index", type=int, default=0,
                        help="índice de cámara")
    parser.add_argument("--exit-after", type=float, default=0.0,
                        help="cerrar solo tras N segundos (pruebas)")
    parser.add_argument("--grant-hold", type=float, default=7.0,
                        help="segundos que permanece abierto tras conceder acceso")
    parser.add_argument("--deny-hold", type=float, default=4.0,
                        help="segundos que muestra el rechazo")
    parser.add_argument("--idle", type=float, default=None,
                        help="modo vigilante: lanzar el ojo tras N segundos sin "
                             "teclado ni mouse (0 = usar config/screensaver_guard.json)")
    opts = parser.parse_args(argv)
    opts.on_top_exit_after = opts.exit_after

    if opts.idle is not None:
        return _watch_idle(opts.idle)

    os.environ.setdefault("QT_ENABLE_HIGHDPI_SCALING", "1")
    QApplication, EyeOverlay = _build_ui()

    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setApplicationName("CYRA Screensaver")

    try:
        PID_FILE.parent.mkdir(parents=True, exist_ok=True)
        PID_FILE.write_text(str(os.getpid()), encoding="utf-8")
    except Exception:
        pass

    window = EyeOverlay(opts)
    window.showFullScreen()
    # Garantía de terminación: al cerrarse la ventana se sale del bucle de Qt
    # aunque quede algún objeto vivo (hilos, cámara, temporizadores).
    window.destroyed.connect(app.quit)

    if opts.demo:
        # demo: simula acercamiento y concesión a los 2.5 s
        def _grant() -> None:
            window._drain_events()
            name = "Marcelo Abdala"
            photo = ""
            try:
                candidates = sorted((_ROOT / "config" / "unauthorized_faces").glob("*.jpg"))
                if candidates:
                    photo = str(candidates[-1])
            except Exception:
                pass
            window.events.put({"type": "proximity", "ratio": 0.3})
            window.events.put({"type": "identified", "uid": "demo", "name": name,
                               "score": 0.93, "photo": photo})
        from PyQt5.QtCore import QTimer as _QTimer
        _QTimer.singleShot(2500, _grant)

    return app.exec_()


def _watch_idle(idle_arg: float) -> int:
    """Vigilante de inactividad: espera y lanza el ojo como proceso aparte.

    Corre sin ventana y sin cámara: sólo consulta GetLastInputInfo cada segundo.
    Cuando el usuario supera el umbral, arranca el protector y espera a que se
    cierre para no relanzarlo mientras está en pantalla.
    """
    threshold = _load_idle_config() if idle_arg <= 0 else max(5.0, float(idle_arg))
    python = _best_python()
    launcher = _ROOT / "cyra_screensaver.py"
    if not launcher.is_file():
        print("Falta el lanzador cyra_screensaver.py", file=sys.stderr)
        return 2

    print(f"Vigilante de inactividad activo: dispara a los {threshold:.0f} s "
          f"({threshold/60:.1f} min). Ctrl+C para salir.", flush=True)

    while True:
        try:
            idle = _idle_seconds()
            if idle >= threshold:
                print(f"Inactividad {idle:.0f} s >= {threshold:.0f} s: activando el ojo.",
                      flush=True)
                flags = 0x00000008 | 0x00000200     # DETACHED_PROCESS | NEW_GROUP
                child = subprocess.Popen(
                    [python, str(launcher)],
                    cwd=str(_ROOT), creationflags=flags,
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    stdin=subprocess.DEVNULL,
                )
                # esperar a que el protector termine antes de volver a vigilar
                child.wait()
                print("Protector cerrado; reanudando vigilancia.", flush=True)
                continue
            time.sleep(1.0)
        except KeyboardInterrupt:
            print("Vigilante detenido.", flush=True)
            return 0
        except Exception as error:
            print(f"Error en el vigilante: {type(error).__name__}: {error}",
                  file=sys.stderr, flush=True)
            time.sleep(5.0)


def main() -> int:
    try:
        return run()
    except Exception:
        traceback.print_exc()
        return 1


# ══════════════════════════════════════════════════════════════════════════
#  Interfaz para CYRA (misma firma que vision_guardian)
# ══════════════════════════════════════════════════════════════════════════

def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"],
                             capture_output=True, timeout=8,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        text = (out.stdout or b"").decode("cp850", errors="replace")
        return str(pid) in text
    except Exception:
        return False


#: Intérpretes candidatos, en orden de preferencia. El primero que abre la cámara
#: y tiene PyQt5 gana: `.build-free` trae opencv-headless y en este equipo NO ve
#: la webcam, así que no puede ser el primero.
_PY_CANDIDATES = (
    Path(os.environ.get("LOCALAPPDATA", "")) / "Python" / "pythoncore-3.14-64" / "python.exe",
    _ROOT / ".build-free" / "Scripts" / "python.exe",
    Path(sys.executable),
)

_probe_cache: dict[str, bool] = {}


def _idle_seconds() -> float:
    """Segundos desde la última entrada real de teclado o mouse en Windows.

    Usa GetLastInputInfo: es la misma fuente que consulta el sistema para su
    protector de pantalla, así que no depende de que CYRA tenga el foco.
    Devuelve 0.0 si no se puede leer, para que nunca dispare por error.
    """
    if os.name != "nt":
        return 0.0
    try:
        import ctypes
        from ctypes import wintypes

        class LASTINPUTINFO(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]

        info = LASTINPUTINFO()
        info.cbSize = ctypes.sizeof(LASTINPUTINFO)
        if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
            return 0.0
        kernel32 = ctypes.windll.kernel32
        kernel32.GetTickCount64.restype = ctypes.c_ulonglong
        now = int(kernel32.GetTickCount64())
        last = int(info.dwTime)
        # comparar en la ventana de 32 bits por el desborde de GetTickCount
        delta = (now & 0xFFFFFFFF) - last
        if delta < 0:
            delta += 0xFFFFFFFF
        return delta / 1000.0
    except Exception:
        return 0.0



def _config_path() -> Path:
    return _ROOT / "config" / "screensaver_guard.json"


DEFAULT_IDLE_SECONDS = 300.0       # 5 minutos


def _load_idle_config() -> float:
    """Lee el tiempo de disparo desde config/screensaver_guard.json."""
    try:
        data = json.loads(_config_path().read_text(encoding="utf-8"))
        value = float(data.get("idle_seconds", DEFAULT_IDLE_SECONDS))
        return max(5.0, value)
    except Exception:
        return DEFAULT_IDLE_SECONDS


def _save_idle_config(seconds: float) -> None:
    path = _config_path()
    data = {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        data = {}
    data["idle_seconds"] = float(seconds)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def _python_can_see_camera(python: str) -> bool:
    """Comprueba en un subproceso que cv2 abra la cámara y exista PyQt5."""
    if python in _probe_cache:
        return _probe_cache[python]
    ok = False
    if Path(python).is_file():
        probe = (
            "import sys\n"
            "try:\n"
            "    import cv2, PyQt5.QtWidgets\n"
            "except Exception:\n"
            "    sys.exit(3)\n"
            "cap = cv2.VideoCapture(0)\n"
            "opened = bool(cap and cap.isOpened())\n"
            "cap.release()\n"
            "sys.exit(0 if opened else 4)\n"
        )
        try:
            result = subprocess.run([python, "-c", probe], capture_output=True,
                                    timeout=25,
                                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            ok = result.returncode == 0
        except Exception:
            ok = False
    _probe_cache[python] = ok
    return ok


def _best_python() -> str:
    for candidate in _PY_CANDIDATES:
        python = str(candidate)
        if _python_can_see_camera(python):
            return python
    # último recurso: el actual, para al menos pintar el ojo y avisar del problema
    return str(_ROOT / ".build-free" / "Scripts" / "python.exe") \
        if (_ROOT / ".build-free" / "Scripts" / "python.exe").is_file() else sys.executable


def _running_pid() -> int:
    try:
        if PID_FILE.is_file():
            pid = int(PID_FILE.read_text(encoding="utf-8").strip() or 0)
            if _pid_alive(pid):
                return pid
    except Exception:
        pass
    return 0


def screensaver_guard(parameters: dict | None = None, player=None) -> str:
    """Arranca/detiene el protector de pantalla biométrico (proceso aparte)."""
    params = parameters or {}
    action = str(params.get("action") or "start").lower()

    if action in ("status", "estado"):
        pid = _running_pid()
        threshold = _load_idle_config()
        idle = _idle_seconds()
        estado = ("Protector de pantalla CYRA activo (PID %d)." % pid) if pid else \
                 "El protector de pantalla CYRA no está activo."
        return (f"{estado} Disparo configurado: {threshold:.0f} s "
                f"({threshold/60:.1f} min). Inactividad actual: {idle:.0f} s.")

    if action in ("set_idle", "configurar", "set-idle", "tiempo"):
        raw = params.get("seconds", params.get("idle_seconds"))
        if raw is None:
            return (f"El disparo está en {_load_idle_config():.0f} s. "
                    f"Indicá 'seconds' para cambiarlo.")
        try:
            seconds = max(5.0, float(raw))
        except (TypeError, ValueError):
            return "El valor de 'seconds' debe ser un número."
        _save_idle_config(seconds)
        return (f"Listo: el ojo aparecerá tras {seconds:.0f} s sin actividad "
                f"({seconds/60:.1f} min).")

    if action in ("stop", "disable", "desactivar", "detener"):
        pid = _running_pid()
        if not pid:
            # limpiar un PID file que quedó obsoleto (taskkill /F no ejecuta closeEvent)
            try:
                PID_FILE.unlink(missing_ok=True)
            except Exception:
                pass
            return "El protector de pantalla no estaba activo."
        try:
            subprocess.run(["taskkill", "/PID", str(pid), "/F"],
                           capture_output=True, timeout=10,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            # taskkill /F mata el proceso sin pasar por closeEvent: hay que borrar
            # el PID file a mano o queda apuntando a un PID muerto.
            try:
                PID_FILE.unlink(missing_ok=True)
            except Exception:
                pass
            return "Protector de pantalla detenido."
        except Exception as error:
            return f"No pude detener el protector: {type(error).__name__}"

    pid = _running_pid()
    if pid:
        return f"El protector de pantalla ya estaba activo (PID {pid})."

    python = _best_python()
    launcher = _ROOT / "cyra_screensaver.py"
    if not launcher.is_file():
        return "Falta el lanzador cyra_screensaver.py."

    args = [python, str(launcher)]
    if params.get("demo"):
        args.append("--demo")
    if params.get("camera_index") is not None:
        args += ["--camera", str(int(params["camera_index"]))]
    # modo vigilante: no abre el ojo ahora, espera la inactividad
    if action in ("watch", "vigilar", "idle") or params.get("idle"):
        seconds = params.get("seconds", params.get("idle_seconds"))
        if seconds is not None:
            _save_idle_config(max(5.0, float(seconds)))
            args += ["--idle", "0"]
        else:
            args += ["--idle", "0"]
        threshold = _load_idle_config()
        try:
            flags = 0x00000008 | 0x00000200 | 0x08000000   # + CREATE_NO_WINDOW
            subprocess.Popen(args, cwd=str(_ROOT), creationflags=flags,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             stdin=subprocess.DEVNULL)
            return (f"Vigilante activo: el ojo aparecerá tras {threshold:.0f} s "
                    f"({threshold/60:.1f} min) sin teclado ni mouse.")
        except Exception as error:
            return f"No pude iniciar el vigilante: {type(error).__name__}: {error}"

    try:
        flags = 0x00000008 | 0x00000200      # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
        subprocess.Popen(args, cwd=str(_ROOT), creationflags=flags,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         stdin=subprocess.DEVNULL)
        return "Protector de pantalla activo. El ojo está vigilando la cámara."
    except Exception as error:
        return f"No pude iniciar el protector: {type(error).__name__}: {error}"


def start(**kwargs) -> None:
    """Hook de arranque automático (compatible con vision_guardian.start)."""
    try:
        screensaver_guard({"action": "start"})
    except Exception:
        pass


if __name__ == "__main__":
    raise SystemExit(main())
