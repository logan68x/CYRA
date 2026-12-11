"""Windows CoreAudio recovery isolated from CYRA's long-running process.

COM pointer finalization in comtypes/pycaw can raise a native access violation on
Python 3.14. Running the operation in a short-lived helper prevents that native
failure from closing CYRA itself.
"""

from __future__ import annotations

import gc
import json
import os
import subprocess
import sys
import time
from pathlib import Path


def _recover_in_worker(minimum_volume: float = 0.8) -> dict:
    """Touch CoreAudio only inside the disposable helper process."""

    from ctypes import POINTER, cast

    from comtypes import CLSCTX_ALL, CoInitialize, CoUninitialize
    from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume

    microphone = device = interface = volume = None
    CoInitialize()
    try:
        microphone = AudioUtilities.GetMicrophone()
        device = AudioUtilities.CreateDevice(microphone)
        interface = microphone.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
        volume = cast(interface, POINTER(IAudioEndpointVolume))
        previous = float(volume.GetMasterVolumeLevelScalar())
        target = max(previous, min(1.0, max(0.0, float(minimum_volume))))

        # Only unmute if muted; never mute an active microphone
        if volume.GetMute():
            volume.SetMute(0, None)
            time.sleep(0.1)

        if previous < target:
            volume.SetMasterVolumeLevelScalar(target, None)

        return {
            "ok": not bool(volume.GetMute()),
            "device": str(getattr(device, "FriendlyName", "micrófono predeterminado")),
            "volume": round(float(volume.GetMasterVolumeLevelScalar()) * 100),
        }
    finally:
        # Release every COM proxy before CoUninitialize. The helper is still
        # disposable because a native failure cannot always be caught here.
        volume = interface = device = microphone = None
        gc.collect()
        CoUninitialize()


def recover_default_microphone(minimum_volume: float = 0.8) -> dict:
    """Recover the default microphone in a crash-contained helper process."""

    if getattr(sys, "frozen", False):
        return {
            "ok": False,
            "safe_fallback": True,
            "error": (
                "La recuperación COM automática está desactivada en esta edición "
                "empaquetada para evitar un cierre nativo de CYRA."
            ),
        }

    project_root = Path(__file__).resolve().parent.parent
    environment = os.environ.copy()
    environment["PYTHONUTF8"] = "1"
    environment["PYTHONIOENCODING"] = "utf-8"
    previous_pythonpath = environment.get("PYTHONPATH", "")
    environment["PYTHONPATH"] = str(project_root) + (os.pathsep + previous_pythonpath if previous_pythonpath else "")
    command = [
        sys.executable,
        "-m",
        "core.microphone_recovery",
        "--worker",
        str(float(minimum_volume)),
    ]
    try:
        completed = subprocess.run(
            command,
            cwd=str(project_root),
            env=environment,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except subprocess.TimeoutExpired:
        return {"ok": False, "isolated": True, "error": "La recuperación aislada del micrófono excedió 15 segundos."}
    except OSError as exc:
        return {"ok": False, "isolated": True, "error": f"No se pudo iniciar la recuperación aislada: {exc}"}

    if completed.returncode != 0:
        return {
            "ok": False,
            "isolated": True,
            "helper_exit_code": completed.returncode,
            "error": "El auxiliar de audio falló, pero CYRA permaneció protegida.",
        }
    result = None
    for line in reversed(completed.stdout.strip().splitlines()):
        line = line.strip()
        if line.startswith("{") and line.endswith("}"):
            try:
                result = json.loads(line)
                break
            except json.JSONDecodeError:
                continue
    if not result:
        return {"ok": False, "isolated": True, "error": "El auxiliar de audio no devolvió un resultado válido."}
    return {**result, "isolated": True}


def _worker_main() -> int:
    try:
        minimum = float(sys.argv[2]) if len(sys.argv) > 2 else 0.8
        print(json.dumps(_recover_in_worker(minimum), ensure_ascii=False), flush=True)
        return 0
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False), flush=True)
        return 1


if __name__ == "__main__" and "--worker" in sys.argv:
    raise SystemExit(_worker_main())
