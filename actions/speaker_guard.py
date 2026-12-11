"""Identificacion local de hablantes y desbloqueo root para CYRA.

La voz es una barrera de conveniencia, no un factor infalible: una grabacion o
una voz sintetica pueden intentar suplantarla. No se guarda audio crudo; solo
un vector biometrico local generado con autorizacion del usuario.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import math
import os
import sys
import threading
import time
from collections import deque
from pathlib import Path
from typing import Callable

import numpy as np


def _data_dir() -> Path:
    return Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent.parent


CONFIG_FILE = _data_dir() / "config" / "speaker_guard.json"
PBKDF2_ITERATIONS = 310_000


def _install_webrtcvad_shim() -> None:
    """webrtcvad no publica wheels para Python 3.13/3.14.

    Si el paquete nativo no esta disponible se registra un reemplazo puro en
    Python con la misma API (Vad(mode).is_speech(frame, sample_rate)), basado
    en energia RMS y cruces por cero. Es suficiente para el recorte de
    silencios que hace resemblyzer antes de calcular la huella vocal.
    """
    if "webrtcvad" in sys.modules:
        return
    try:
        import webrtcvad  # noqa: F401
        return
    except Exception:
        pass

    import types

    class _Vad:
        _VALID_SAMPLE_RATES = (8000, 16000, 32000, 48000)
        # Piso de ruido aproximado por modo (modo mas alto = mas estricto).
        _NOISE_FLOOR = {0: 120.0, 1: 180.0, 2: 260.0, 3: 340.0}

        def __init__(self, mode=3):
            self.mode = int(mode)

        def is_speech(self, frame: bytes, sample_rate: int) -> bool:
            if sample_rate not in self._VALID_SAMPLE_RATES:
                raise ValueError("sample_rate must be 8000, 16000, 32000 or 48000")
            n_samples = len(frame) // 2
            duration_ms = (n_samples * 1000) / sample_rate if sample_rate else 0
            if n_samples <= 0 or round(duration_ms) not in (10, 20, 30):
                raise ValueError("frame duration must be 10, 20 or 30 ms")
            samples = np.frombuffer(frame, dtype=np.int16).astype(np.float32)
            if samples.size == 0:
                return False
            rms = float(np.sqrt(np.mean(np.square(samples))))
            noise_floor = self._NOISE_FLOOR.get(self.mode, 340.0)
            if rms < noise_floor:
                return False
            if samples.size > 1:
                signs = np.signbit(samples[1:]) != np.signbit(samples[:-1])
                zcr = float(signs.mean())
                # Ruido blanco/silbidos: muchos cruces por cero sin energia fuerte.
                if zcr > 0.45 and rms < noise_floor * 3.0:
                    return False
            return True

    mod = types.ModuleType("webrtcvad")
    mod.Vad = _Vad
    mod.__version__ = "0.3.1-cyra-shim"
    sys.modules["webrtcvad"] = mod


def _install_scipy_compat() -> None:
    """resemblyzer importa scipy.ndimage.morphology (ruta eliminada en scipy>=1.14)."""
    if "scipy.ndimage.morphology" in sys.modules:
        return
    try:
        import scipy.ndimage as _ndi  # noqa: F401
        sys.modules["scipy.ndimage.morphology"] = _ndi
    except Exception:
        pass


def _ensure_voice_dependencies() -> bool:
    _install_webrtcvad_shim()
    _install_scipy_compat()
    try:
        import resemblyzer  # noqa: F401
        import torch  # noqa: F401
        return True
    except Exception:
        pass

    current_file = Path(__file__).resolve()
    possible_roots = [
        current_file.parent.parent,
        current_file.parent.parent.parent,
        Path(sys.executable).resolve().parent,
        Path(sys.executable).resolve().parent.parent,
        Path.cwd(),
    ]

    for root in possible_roots:
        sp = root / ".build-free" / "Lib" / "site-packages"
        if sp.exists():
            if str(sp) not in sys.path:
                sys.path.insert(0, str(sp))
            torch_lib = sp / "torch" / "lib"
            if torch_lib.exists() and hasattr(os, "add_dll_directory"):
                try:
                    os.add_dll_directory(str(torch_lib))
                except Exception:
                    pass
            try:
                import resemblyzer  # noqa: F401
                import torch  # noqa: F401
                return True
            except Exception:
                pass
    return False


class SpeakerGuard:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._encoder = None
        self._unlocked_until = 0.0
        self._failed_attempts: list[float] = []
        self._locked_until = 0.0
        self._pre_roll: deque[bytes] = deque(maxlen=22)
        self._utterance = bytearray()
        self._in_speech = False
        self._silent_chunks = 0
        self._verification_busy = False
        self._cfg = self._load()

    @staticmethod
    def _defaults() -> dict:
        return {"version": 1, "enabled": False, "threshold": 0.74, "profiles": {}, "root": {}}

    def _load(self) -> dict:
        data = self._defaults()
        try:
            if CONFIG_FILE.exists():
                loaded = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    data.update(loaded)
        except Exception:
            pass
        if not isinstance(data.get("profiles"), dict):
            data["profiles"] = {}
        if not isinstance(data.get("root"), dict):
            data["root"] = {}
        return data

    def _save(self) -> None:
        CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = CONFIG_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(self._cfg, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, CONFIG_FILE)

    @staticmethod
    def _backend_available() -> tuple[bool, str]:
        if _ensure_voice_dependencies():
            return True, "Resemblyzer local (CPU)"
        return False, "Componente biometrico local no instalado"

    def _load_encoder(self):
        with self._lock:
            if self._encoder is None:
                if not _ensure_voice_dependencies():
                    raise RuntimeError("Falta el componente local de identidad vocal (resemblyzer/torch).")
                try:
                    from resemblyzer import VoiceEncoder
                except Exception as exc:
                    raise RuntimeError("Falta el componente local de identidad vocal (resemblyzer/torch).") from exc
                self._encoder = VoiceEncoder("cpu")
            return self._encoder

    def has_profiles(self) -> bool:
        """Cheap metadata check for the audio callback; never load a backend."""
        return bool(self._cfg.get("profiles"))

    def status(self) -> dict:
        available, backend = self._backend_available()
        profiles = [{
            "uid": uid,
            "name": str(item.get("name") or "Usuario"),
            "email": str(item.get("email") or ""),
            "created_at": item.get("created_at"),
        } for uid, item in self._cfg.get("profiles", {}).items()]
        return {
            "ok": True, "enabled": bool(self._cfg.get("enabled", False)),
            "backend_available": available, "backend": backend,
            "profiles": profiles, "profiles_registered": len(profiles),
            "root_configured": bool(self._cfg.get("root", {}).get("hash")),
            "root_unlocked": time.time() < self._unlocked_until,
            "root_unlocked_seconds": max(0, int(self._unlocked_until - time.time())),
            "threshold": float(self._cfg.get("threshold", 0.74)),
            "privacy": "Solo se guardan vectores biometricos locales; no se conserva audio crudo.",
        }

    def set_enabled(self, enabled: bool) -> dict:
        enabled = bool(enabled)
        if enabled:
            available, _ = self._backend_available()
            if not available:
                return {"ok": False, "error": "Instala primero el componente de identidad vocal."}
            if not self._cfg.get("profiles"):
                return {"ok": False, "error": "Registra al menos una voz autorizada antes de activar el control."}
            if not self._cfg.get("root", {}).get("hash"):
                return {"ok": False, "error": "Configura primero una clave root de recuperacion."}
        self._cfg["enabled"] = enabled
        self._save()
        return {"ok": True, "enabled": enabled}

    def set_threshold(self, threshold: float) -> dict:
        value = max(0.68, min(float(threshold), 0.90))
        self._cfg["threshold"] = round(value, 3)
        self._save()
        return {"ok": True, "threshold": value}

    def set_root_password(self, password: str) -> dict:
        password = str(password or "")
        if len(password) < 8 or not any(c.isalpha() for c in password) or not any(c.isdigit() for c in password):
            return {"ok": False, "error": "La clave root debe tener 8 caracteres o mas, con letras y numeros."}
        salt = os.urandom(16)
        digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS)
        self._cfg["root"] = {"salt": salt.hex(), "hash": digest.hex(), "iterations": PBKDF2_ITERATIONS,
                             "updated_at": int(time.time())}
        self._save()
        return {"ok": True, "message": "Clave root guardada como hash seguro."}

    def unlock_root(self, password: str, minutes: int = 10) -> dict:
        now = time.time()
        if now < self._locked_until:
            return {"ok": False, "locked": True, "retry_after": int(self._locked_until - now) + 1,
                    "error": "Demasiados intentos. Espera antes de volver a probar."}
        root = self._cfg.get("root", {})
        if not root.get("hash"):
            return {"ok": False, "error": "Todavia no hay una clave root configurada."}
        try:
            digest = hashlib.pbkdf2_hmac("sha256", str(password or "").encode("utf-8"),
                                         bytes.fromhex(root["salt"]), int(root.get("iterations", PBKDF2_ITERATIONS))).hex()
            valid = hmac.compare_digest(digest, str(root["hash"]))
        except Exception:
            valid = False
        if not valid:
            self._failed_attempts = [t for t in self._failed_attempts if now - t < 900]
            self._failed_attempts.append(now)
            if len(self._failed_attempts) >= 5:
                self._locked_until = now + 300
                self._failed_attempts.clear()
            return {"ok": False, "error": "Clave root incorrecta.", "attempts_remaining": max(0, 5 - len(self._failed_attempts))}
        self._failed_attempts.clear()
        self._locked_until = 0.0
        self._unlocked_until = now + max(1, min(int(minutes), 30)) * 60
        return {"ok": True, "unlocked_seconds": int(self._unlocked_until - now)}

    @staticmethod
    def _pcm_to_float(pcm: bytes) -> np.ndarray:
        return np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0

    def _embedding(self, pcm: bytes, sample_rate: int = 16000) -> np.ndarray:
        if not _ensure_voice_dependencies():
            raise RuntimeError("Falta el componente local de identidad vocal (resemblyzer/torch).")
        if len(pcm) < sample_rate * 2:
            raise ValueError("La muestra de voz es demasiado corta.")
        wav = self._pcm_to_float(pcm)
        rms = float(np.sqrt(np.mean(np.square(wav)))) if wav.size else 0.0
        if rms < 0.008:
            raise ValueError("No se detecto voz suficiente. Acercate al microfono y vuelve a intentar.")
        from resemblyzer import preprocess_wav
        prepared = preprocess_wav(wav, source_sr=sample_rate)
        if prepared.size < sample_rate:
            raise ValueError("La muestra contiene muy poca voz util.")
        vector = np.asarray(self._load_encoder().embed_utterance(prepared), dtype=np.float32)
        norm = float(np.linalg.norm(vector))
        if not math.isfinite(norm) or norm <= 0:
            raise ValueError("No se pudo calcular una huella vocal valida.")
        return vector / norm

    def enroll_pcm(self, uid: str, name: str, email: str, samples: list[bytes]) -> dict:
        uid = str(uid or "").strip()
        if not uid:
            return {"ok": False, "error": "Se necesita una sesion valida para registrar la voz."}
        try:
            vectors = [self._embedding(sample) for sample in samples if sample]
            if len(vectors) < 2:
                return {"ok": False, "error": "Se necesitan al menos dos muestras validas."}
            mean = np.mean(np.stack(vectors), axis=0)
            mean /= np.linalg.norm(mean)
            self._cfg.setdefault("profiles", {})[uid] = {
                "name": str(name or "Usuario"), "email": str(email or ""),
                "embedding": [round(float(v), 8) for v in mean.tolist()],
                "created_at": int(time.time()), "sample_count": len(vectors), "backend": "resemblyzer",
            }
            self._save()
            return {"ok": True, "message": f"Voz de {name or 'Usuario'} registrada localmente.", "sample_count": len(vectors)}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def enroll_from_microphone(self, uid: str, name: str, email: str) -> dict:
        if not self._backend_available()[0]:
            return {"ok": False, "error": "Falta el componente local de identidad vocal (resemblyzer/torch)."}
        try:
            import sounddevice as sd
            samples: list[bytes] = []
            for _ in range(3):
                recording = sd.rec(int(3.5 * 16000), samplerate=16000, channels=1, dtype="int16")
                sd.wait()
                samples.append(np.asarray(recording, dtype=np.int16).tobytes())
                time.sleep(0.25)
            return self.enroll_pcm(uid, name, email, samples)
        except Exception as exc:
            return {"ok": False, "error": f"No se pudo capturar el microfono: {exc}"}

    def verify_pcm(self, pcm: bytes) -> dict:
        try:
            probe = self._embedding(pcm)
            best_uid, best_name, best_score = "", "", -1.0
            for uid, profile in self._cfg.get("profiles", {}).items():
                known = np.asarray(profile.get("embedding", []), dtype=np.float32)
                if known.shape != probe.shape:
                    continue
                score = float(np.dot(probe, known) / (np.linalg.norm(known) or 1.0))
                if score > best_score:
                    best_uid, best_name, best_score = uid, str(profile.get("name") or "Usuario"), score
            threshold = float(self._cfg.get("threshold", 0.74))
            recognized = bool(best_uid and best_score >= threshold)
            return {"ok": True, "recognized": recognized, "uid": best_uid if recognized else "",
                    "name": best_name if recognized else "", "confidence": round(max(0.0, best_score) * 100, 1),
                    "threshold": round(threshold * 100, 1)}
        except Exception as exc:
            return {"ok": False, "recognized": False, "error": str(exc)}

    def verify_from_microphone(self) -> dict:
        try:
            import sounddevice as sd
            recording = sd.rec(int(4.0 * 16000), samplerate=16000, channels=1, dtype="int16")
            sd.wait()
            return self.verify_pcm(np.asarray(recording, dtype=np.int16).tobytes())
        except Exception as exc:
            return {"ok": False, "recognized": False, "error": f"No se pudo capturar el microfono: {exc}"}

    def delete_profile(self, uid: str) -> dict:
        removed = self._cfg.setdefault("profiles", {}).pop(str(uid or ""), None)
        if not self._cfg["profiles"]:
            self._cfg["enabled"] = False
        self._save()
        return {"ok": True, "deleted": bool(removed)}

    def requires_gate(self) -> bool:
        return bool(self._cfg.get("enabled") and self._cfg.get("profiles") and time.time() >= self._unlocked_until)

    def feed_realtime_pcm(self, pcm: bytes, on_authorized: Callable[[bytes, dict], None],
                          on_denied: Callable[[dict], None]) -> str:
        """Retiene una frase, la verifica fuera del callback y decide su destino."""
        if not self.requires_gate():
            return "passthrough"
        samples = np.frombuffer(pcm, dtype=np.int16).astype(np.float32)
        rms = float(np.sqrt(np.mean(samples * samples))) / 32768.0 if samples.size else 0.0
        voiced = rms >= 0.012
        with self._lock:
            if self._verification_busy:
                return "busy"
            self._pre_roll.append(bytes(pcm))
            if not self._in_speech:
                if not voiced:
                    return "waiting"
                self._in_speech = True
                self._silent_chunks = 0
                self._utterance = bytearray().join(self._pre_roll)
            self._utterance.extend(pcm)
            self._silent_chunks = 0 if voiced else self._silent_chunks + 1
            duration = len(self._utterance) / (16000 * 2)
            if not ((duration >= 0.8 and self._silent_chunks >= 38) or duration >= 12.0):
                return "buffering"
            utterance = bytes(self._utterance)
            self._utterance.clear()
            self._pre_roll.clear()
            self._in_speech = False
            self._silent_chunks = 0
            self._verification_busy = True

        def _verify() -> None:
            try:
                result = self.verify_pcm(utterance)
                if result.get("recognized"):
                    on_authorized(utterance, result)
                else:
                    on_denied(result)
            finally:
                with self._lock:
                    self._verification_busy = False

        threading.Thread(target=_verify, name="CYRA-SpeakerGuard", daemon=True).start()
        return "verifying"


_INSTANCE: SpeakerGuard | None = None


def get_speaker_guard() -> SpeakerGuard:
    global _INSTANCE
    if _INSTANCE is None:
        _INSTANCE = SpeakerGuard()
    return _INSTANCE
