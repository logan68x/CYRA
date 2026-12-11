"""Creación local de Reels verticales con ComfyUI MiniMax H3 y FFmpeg."""
from __future__ import annotations

import json
import random
import shutil
import subprocess
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from actions import comfyui_bridge as comfy


VIDEO_EXTENSIONS = {".mp4", ".mov", ".m4v", ".webm"}
H3_MODELS = {
    "minimax_h3_fl2va_pruned_int8_convrot.safetensors",
    "qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors",
    "minimax_h3_video_vae_fp16.safetensors",
    "minimax_h3_audio_vae_fp32.safetensors",
}


def minimax_frame_count(duration_seconds: float) -> int:
    """Ajusta una duración al grid 17k+5 requerido por MiniMax H3 a 24 fps."""
    frames = max(5, round(float(duration_seconds) * 24))
    return frames + (5 - frames) % 17


def fit_narration_to_duration(text: str, duration_seconds: float) -> str:
    """Limita la locución a unas tres palabras por segundo para evitar cortes al final."""
    words = str(text or "").split()
    maximum = max(8, round(float(duration_seconds) * 3))
    if len(words) <= maximum:
        return " ".join(words)
    return " ".join(words[:maximum]).rstrip(".,;:!?") + "…"


def ensure_vertical_reel_prompt(text: str) -> str:
    """Añade composición 9:16 cuando el usuario sólo describe la escena."""
    prompt = str(text or "").strip()
    lowered = prompt.casefold()
    if "9:16" in lowered or "vertical" in lowered or "portrait" in lowered:
        return prompt
    return (
        "Instagram Reel vertical 9:16, composición segura para 1080x1920; "
        "mantener sujeto, rostro y texto importante dentro del centro del encuadre. "
        + prompt
    )


def minimax_h3_reel_workflow(
    prompt: str,
    duration_seconds: float = 5.0,
    width: int = 480,
    height: int = 864,
    reference_name: str = "",
    seed: int | None = None,
    steps: int = 20,
) -> dict[str, Any]:
    """Workflow API vertical, con audio nativo, basado en la plantilla oficial H3."""
    width = max(256, min(768, int(width) // 32 * 32))
    height = max(448, min(1344, int(height) // 32 * 32))
    length = minimax_frame_count(duration_seconds)
    seed = int(seed if seed is not None else random.randrange(0, 2**63))
    conditioning_inputs: dict[str, Any] = {
        "clip": ["3", 0],
        "vae": ["4", 0],
        "prompt": str(prompt).strip(),
        "width": width,
        "height": height,
        "length": length,
    }
    workflow: dict[str, Any] = {
        "1": {"class_type": "UNETLoader", "inputs": {
            "unet_name": "minimax_h3_fl2va_pruned_int8_convrot.safetensors", "weight_dtype": "default",
        }},
        "2": {"class_type": "MiniMaxH3SigmaShift", "inputs": {
            "model": ["1", 0], "shift_video": 12.0, "shift_audio": 3.0,
        }},
        "3": {"class_type": "CLIPLoader", "inputs": {
            "clip_name": "qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors", "type": "minimax", "device": "default",
        }},
        "4": {"class_type": "VAELoader", "inputs": {"vae_name": "minimax_h3_video_vae_fp16.safetensors"}},
        "5": {"class_type": "VAELoader", "inputs": {"vae_name": "minimax_h3_audio_vae_fp32.safetensors"}},
        "6": {"class_type": "MiniMaxH3ImageToVideo", "inputs": conditioning_inputs},
        "7": {"class_type": "RandomNoise", "inputs": {"noise_seed": seed}},
        "8": {"class_type": "BasicGuider", "inputs": {"model": ["2", 0], "conditioning": ["6", 0]}},
        "9": {"class_type": "KSamplerSelect", "inputs": {"sampler_name": "res_multistep"}},
        "10": {"class_type": "BasicScheduler", "inputs": {
            "model": ["2", 0], "scheduler": "simple", "steps": max(8, min(int(steps), 30)), "denoise": 1.0,
        }},
        "11": {"class_type": "SamplerCustomAdvanced", "inputs": {
            "noise": ["7", 0], "guider": ["8", 0], "sampler": ["9", 0],
            "sigmas": ["10", 0], "latent_image": ["6", 1],
        }},
        "12": {"class_type": "VAEDecode", "inputs": {"samples": ["11", 1], "vae": ["4", 0]}},
        "13": {"class_type": "VAEDecodeAudio", "inputs": {"samples": ["11", 1], "vae": ["5", 0]}},
        "14": {"class_type": "CreateVideo", "inputs": {
            "images": ["12", 0], "audio": ["13", 0], "fps": 24.0, "bit_depth": 8,
        }},
        "15": {"class_type": "SaveVideo", "inputs": {
            "video": ["14", 0], "filename_prefix": "CYRA/Instagram/Reels/CYRA-H3",
            "format": "mp4", "codec": {"codec": "h264", "encoding": {"encoding": "re-encode", "crf": 21.0}},
        }},
    }
    if reference_name:
        workflow["16"] = {"class_type": "LoadImage", "inputs": {"image": reference_name}}
        conditioning_inputs["first_frame"] = ["16", 0]
    return workflow


def _find_binary(name: str) -> str:
    found = shutil.which(name)
    if found:
        return found
    candidates = list((Path.home() / "AppData/Local/Microsoft/WinGet/Packages").glob(f"**/{name}.exe"))
    return str(candidates[0]) if candidates else ""


def _normalise_for_instagram(source: Path, destination: Path, audio_path: str = "") -> dict[str, Any]:
    ffmpeg = _find_binary("ffmpeg")
    ffprobe = _find_binary("ffprobe")
    if not ffmpeg or not ffprobe:
        return {"ok": False, "error": "FFmpeg/FFprobe no está disponible para preparar el Reel."}
    destination.parent.mkdir(parents=True, exist_ok=True)
    command = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i", str(source)]
    external_audio = Path(audio_path).expanduser().resolve() if audio_path else None
    if external_audio and not external_audio.is_file():
        return {"ok": False, "error": "El audio externo seleccionado no existe."}
    if external_audio:
        command.extend(["-i", str(external_audio), "-map", "0:v:0", "-map", "1:a:0", "-af", "apad", "-shortest"])
    else:
        command.extend(["-map", "0:v:0", "-map", "0:a?"])
    command.extend([
        "-vf", "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1,fps=30",
        "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-movflags", "+faststart", str(destination),
    ])
    completed = subprocess.run(command, capture_output=True, text=True, timeout=600, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if completed.returncode != 0 or not destination.is_file():
        return {"ok": False, "error": "FFmpeg no pudo preparar el video para Instagram.", "detail": completed.stderr[-1500:]}
    probe = subprocess.run(
        [ffprobe, "-v", "error", "-show_entries", "format=duration:stream=codec_type,codec_name,width,height", "-of", "json", str(destination)],
        capture_output=True, text=True, timeout=30, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    try:
        metadata = json.loads(probe.stdout) if probe.returncode == 0 else {}
    except json.JSONDecodeError:
        metadata = {}
    return {"ok": True, "file": str(destination.resolve()), "metadata": metadata}


def reel_capability_status() -> dict[str, Any]:
    status = comfy.comfyui_status()
    available = {item for values in (status.get("models") or {}).values() for item in values}
    return {
        "ok": True,
        "ready": bool(status.get("api_online") and not (H3_MODELS - available) and _find_binary("ffmpeg")),
        "comfyui": status,
        "missing_models": sorted(H3_MODELS - available),
        "ffmpeg": _find_binary("ffmpeg"),
        "format": "MP4 H.264/AAC, 1080x1920, 30 fps",
        "duration_supported_seconds": [3, 15],
    }


def create_instagram_reel(parameters: dict[str, Any]) -> dict[str, Any]:
    """Genera un Reel y, por defecto, lo deja como borrador local de Instagram."""
    prompt = str(parameters.get("prompt") or parameters.get("brief") or parameters.get("text") or "").strip()
    if len(prompt) < 8:
        return {"ok": False, "error": "Describe la escena del Reel con un poco más de detalle."}
    if len(prompt) > 2500:
        return {"ok": False, "error": "La descripción del Reel es demasiado larga (máximo 2500 caracteres)."}
    prompt = ensure_vertical_reel_prompt(prompt)
    try:
        duration = float(parameters.get("duration_seconds") or parameters.get("duration") or 5)
    except (TypeError, ValueError):
        return {"ok": False, "error": "La duración debe ser un número entre 3 y 15 segundos."}
    if not 3 <= duration <= 15:
        return {"ok": False, "error": "MiniMax H3 admite en CYRA Reels de 3 a 15 segundos por generación."}

    status = comfy.comfyui_status()
    if not status.get("api_online") and status.get("desktop_installed"):
        comfy.start_comfyui_backend(wait_seconds=60)
        status = comfy.comfyui_status()
    available = {item for values in (status.get("models") or {}).values() for item in values}
    missing = sorted(H3_MODELS - available)
    if not status.get("api_online"):
        return {"ok": False, "error": "ComfyUI no está iniciado en el puerto local 8188.", "status": status}
    if missing:
        return {"ok": False, "error": "Faltan modelos de MiniMax H3 para crear video.", "missing": missing}

    reference = str(parameters.get("reference_image") or parameters.get("image_path") or "").strip()
    reference_name = ""
    if reference:
        try:
            reference_name = comfy._prepare_reference_image(reference)
        except ValueError as exc:
            return {"ok": False, "error": str(exc)}

    workflow = minimax_h3_reel_workflow(
        prompt=prompt,
        duration_seconds=duration,
        width=int(parameters.get("width") or 480),
        height=int(parameters.get("height") or 864),
        reference_name=reference_name,
        seed=parameters.get("seed"),
        steps=int(parameters.get("steps") or 20),
    )
    queued = comfy.queue_workflow(workflow, source="cyra-instagram-reel")
    if not queued.get("ok"):
        return {**queued, "provider": "comfyui-minimax-h3"}
    if parameters.get("wait", True) is False:
        return {**queued, "provider": "comfyui-minimax-h3", "status": "queued"}
    completed = comfy.wait_for_result(str(queued["prompt_id"]), timeout_seconds=900)
    if not completed.get("ok"):
        return {**completed, "provider": "comfyui-minimax-h3"}
    videos = [Path(item) for item in completed.get("files", []) if Path(item).suffix.lower() in VIDEO_EXTENSIONS]
    if not videos:
        return {"ok": False, "error": "ComfyUI terminó, pero no devolvió un archivo de video.", "files": completed.get("files", [])}

    output_dir = comfy.generated_storage_dir() / "Reels"
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    final_path = output_dir / f"CYRA-Reel-{stamp}-{uuid.uuid4().hex[:6]}.mp4"
    narration: dict[str, Any] = {}
    audio_path = str(parameters.get("audio_path") or "").strip()
    narration_text = str(
        parameters.get("narration_text")
        or parameters.get("voice_text")
        or (parameters.get("caption") if parameters.get("use_cyra_voice") else "")
        or (prompt if parameters.get("use_cyra_voice") else "")
    ).strip()
    if parameters.get("use_cyra_voice") and narration_text:
        narration_text = fit_narration_to_duration(narration_text, duration)
    if parameters.get("use_cyra_voice") and narration_text and not audio_path:
        from core.tts_service import synthesize_cyra_voice
        narration_dir = output_dir / f"audio-{stamp}-{uuid.uuid4().hex[:6]}"
        narration = synthesize_cyra_voice(narration_text, narration_dir)
        if not narration.get("ok"):
            return {
                **narration,
                "raw_file": str(videos[0]),
                "prompt_id": queued["prompt_id"],
                "error": f"El video se generó, pero falló la voz de CYRA: {narration.get('error', '')}",
            }
        audio_path = str(narration["file"])
    normalised = _normalise_for_instagram(videos[0], final_path, audio_path)
    if not normalised.get("ok"):
        return {**normalised, "raw_file": str(videos[0]), "prompt_id": queued["prompt_id"]}

    raw_result = comfy._move_results_to_storage(completed)
    caption = str(parameters.get("caption") or prompt).strip()
    draft: dict[str, Any] = {}
    if parameters.get("create_draft", True) is not False:
        from actions.social_media import create_draft
        draft = create_draft(caption, normalised["file"], "REELS", str(parameters.get("scheduled_at") or ""), "comfyui-minimax-h3", auto_generate_image=False)
    try:
        sidecar = Path(normalised["file"]).with_suffix(Path(normalised["file"]).suffix + ".json")
        sidecar.write_text(json.dumps({
            "kind": "reel",
            "prompt": prompt,
            "caption": caption,
            "narration_text": narration_text,
            "use_cyra_voice": bool(parameters.get("use_cyra_voice")),
            "duration_seconds": duration,
            "provider": "comfyui-minimax-h3",
            "created_at": datetime.now().isoformat(timespec="seconds"),
            "draft_id": draft.get("post_id") if isinstance(draft, dict) else "",
        }, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        pass
    return {
        "ok": True,
        "message": "Reel creado y guardado como borrador." if draft.get("ok") else "Reel creado correctamente.",
        "provider": "comfyui-minimax-h3",
        "file": normalised["file"],
        "raw_files": raw_result.get("files", completed.get("files", [])),
        "metadata": normalised.get("metadata", {}),
        "duration_requested": duration,
        "narration": narration,
        "prompt_id": queued["prompt_id"],
        "draft": draft,
        "published": False,
    }
