"""Shared local ComfyUI bridge used by CYRA and its Hermes contractor team."""
from __future__ import annotations

import json
import random
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from typing import Any


BASE_URL = "http://127.0.0.1:8188"
DESKTOP_EXE = Path.home() / "AppData/Local/Programs/Comfy Desktop/Comfy Desktop.exe"
DESKTOP_CONFIG_DIR = Path.home() / "AppData/Roaming/Comfy Desktop"


def _active_comfy_root() -> Path:
    """Sigue la instalación local que Comfy Desktop marcó como más reciente."""
    registry = DESKTOP_CONFIG_DIR / "installations.json"
    try:
        records = json.loads(registry.read_text(encoding="utf-8-sig"))
        local = [
            item for item in records
            if isinstance(item, dict)
            and item.get("sourceId") == "standalone"
            and item.get("installPath")
        ]
        local.sort(
            key=lambda item: float(item.get("lastLaunchedAt") or 0),
            reverse=True,
        )
        for item in local:
            candidate = Path(str(item["installPath"]))
            if (candidate / "ComfyUI/main.py").is_file():
                return candidate
    except Exception:
        pass
    candidates = sorted(
        (path for path in (Path.home() / "ComfyUI-Installs").glob("ComfyUI*") if (path / "ComfyUI/main.py").is_file()),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )
    return candidates[0] if candidates else Path.home() / "ComfyUI-Installs/ComfyUI"


COMFY_ROOT = _active_comfy_root()
BACKEND_PYTHON = COMFY_ROOT / "ComfyUI/.venv/Scripts/python.exe"
BACKEND_MAIN = COMFY_ROOT / "ComfyUI/main.py"
MODEL_PATHS = DESKTOP_CONFIG_DIR / "shared_model_paths.yaml"
INPUT_DIR = Path.home() / "ComfyUI-Shared/input"
OUTPUT_DIR = Path.home() / "ComfyUI-Shared/output"
PROJECT_ROOT = Path(__file__).resolve().parent.parent
BRAND_IMAGE_DIR = PROJECT_ROOT / "assets" / "img"


def _storage_config_file() -> Path:
    base = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else PROJECT_ROOT
    return base / "config" / "generated_images.json"


def generated_storage_dir() -> Path:
    """Folder selected by the owner for images created through CYRA."""
    try:
        payload = json.loads(_storage_config_file().read_text(encoding="utf-8"))
        selected = Path(str(payload.get("storage_dir") or "")).expanduser().resolve()
        if selected.is_dir():
            return selected
    except Exception:
        pass
    return OUTPUT_DIR.resolve()


def set_generated_storage_dir(path_value: str) -> dict[str, Any]:
    try:
        selected = Path(str(path_value or "")).expanduser().resolve(strict=True)
        if not selected.is_dir():
            return {"ok": False, "error": "La ubicación seleccionada no es una carpeta."}
        config_file = _storage_config_file()
        config_file.parent.mkdir(parents=True, exist_ok=True)
        config_file.write_text(
            json.dumps({"storage_dir": str(selected)}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return {"ok": True, "storage_dir": str(selected)}
    except Exception as exc:
        return {"ok": False, "error": f"No se pudo guardar la carpeta elegida: {exc}"}


def _move_results_to_storage(result: dict[str, Any]) -> dict[str, Any]:
    """Move completed CYRA jobs from ComfyUI's spool into the chosen archive."""
    if not result.get("ok") or not result.get("files"):
        return result
    target_root = generated_storage_dir()
    try:
        if target_root == OUTPUT_DIR.resolve():
            return result
    except OSError:
        return result
    moved: list[str] = []
    warnings: list[str] = []
    for path_value in result.get("files") or []:
        source = Path(str(path_value)).resolve()
        try:
            relative = source.relative_to(OUTPUT_DIR.resolve())
            destination = target_root / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            if destination.exists():
                destination = destination.with_name(f"{destination.stem}-{uuid.uuid4().hex[:8]}{destination.suffix}")
            shutil.move(str(source), str(destination))
            moved.append(str(destination.resolve()))
        except Exception as exc:
            moved.append(str(source))
            warnings.append(str(exc))
    updated = {**result, "files": moved, "storage_dir": str(target_root)}
    if warnings:
        updated["storage_warning"] = "Algún archivo permaneció en la salida de ComfyUI: " + "; ".join(warnings)
    return updated

CYRA_BRAND_PROMPT = (
    "CYRA digital brain, elegant feminine artificial intelligence, translucent cyan and magenta "
    "neural particles, refined futuristic technology, cinematic light, premium editorial composition, "
    "clean focal point, sophisticated dark background, no text, Instagram campaign artwork"
)


def _is_file(path: Path) -> bool:
    try:
        return path.is_file()
    except (OSError, PermissionError):
        return False


def _request(path: str, payload: dict[str, Any] | None = None, timeout: float = 5.0) -> Any:
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        f"{BASE_URL}{path}", data=data,
        headers={"Content-Type": "application/json", "User-Agent": "CYRA-ComfyUI/1.0"},
        method="POST" if data is not None else "GET",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def _loader_values(info: dict[str, Any], node: str, field: str) -> list[str]:
    value = info.get(node, {}).get("input", {}).get("required", {}).get(field, [])
    if isinstance(value, list) and value and isinstance(value[0], list):
        return [str(item) for item in value[0] if item]
    return []


def comfyui_status() -> dict[str, Any]:
    """Return a non-secret status snapshot for both CYRA and Hermes."""
    desktop_exe_available = _is_file(DESKTOP_EXE)
    local_backend_available = _is_file(BACKEND_PYTHON) and _is_file(BACKEND_MAIN)
    result: dict[str, Any] = {
        "ok": True,
        "service": "comfyui-desktop",
        "url": BASE_URL,
        # Las versiones actuales de ComfyUI Desktop pueden registrar una
        # instalación standalone sin dejar el ejecutable en la ruta histórica.
        "desktop_installed": desktop_exe_available or local_backend_available,
        "desktop_path": str(DESKTOP_EXE if desktop_exe_available else COMFY_ROOT) if (desktop_exe_available or local_backend_available) else "",
        "backend_path": str(BACKEND_MAIN) if local_backend_available else "",
        "api_online": False,
        "ready": False,
        "output_dir": str(OUTPUT_DIR),
        "consumers": ["CYRA", "Hermes (tercerizado)"],
        "models": {},
        "model_count": 0,
    }
    try:
        stats = _request("/system_stats", timeout=2.5)
        info = _request("/object_info", timeout=8.0)
        models = {
            "checkpoints": _loader_values(info, "CheckpointLoaderSimple", "ckpt_name"),
            "diffusion_models": _loader_values(info, "UNETLoader", "unet_name"),
            "text_encoders": _loader_values(info, "CLIPLoader", "clip_name"),
            "vae": _loader_values(info, "VAELoader", "vae_name"),
        }
        device = ((stats.get("devices") or [{}])[0])
        model_count = len({item for values in models.values() for item in values})
        result.update({
            "api_online": True,
            "ready": model_count > 0,
            "models": models,
            "model_count": model_count,
            "python": (stats.get("system") or {}).get("python_version", ""),
            "device": device.get("name", ""),
            "vram_total": device.get("vram_total", 0),
        })
    except Exception as exc:
        result["error"] = str(exc)
    return result


def start_comfyui_backend(wait_seconds: int = 30) -> dict[str, Any]:
    """Start the shared API when Comfy Desktop did not start it."""
    current = comfyui_status()
    if current.get("api_online"):
        return {"ok": True, "started": False, "already_online": True, "status": current}
    missing = [
        str(path) for path in (BACKEND_PYTHON, BACKEND_MAIN, MODEL_PATHS)
        if not _is_file(path)
    ]
    if missing:
        return {"ok": False, "error": "No se encontró la instalación completa de ComfyUI.", "missing": missing}
    INPUT_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    creationflags = 0
    if hasattr(subprocess, "CREATE_NO_WINDOW"):
        creationflags |= subprocess.CREATE_NO_WINDOW
    if hasattr(subprocess, "DETACHED_PROCESS"):
        creationflags |= subprocess.DETACHED_PROCESS
    try:
        subprocess.Popen(
            [
                str(BACKEND_PYTHON), "-s", str(BACKEND_MAIN),
                "--enable-manager",
                "--disable-dynamic-vram",
                "--lowvram",
                "--disable-async-offload",
                "--cache-none",
                "--extra-model-paths-config", str(MODEL_PATHS),
                "--input-directory", str(INPUT_DIR),
                "--output-directory", str(OUTPUT_DIR),
            ],
            cwd=str(COMFY_ROOT),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=creationflags,
        )
    except Exception as exc:
        return {"ok": False, "error": str(exc)}
    deadline = time.monotonic() + max(3, min(int(wait_seconds), 60))
    while time.monotonic() < deadline:
        status = comfyui_status()
        if status.get("api_online"):
            return {"ok": True, "started": True, "status": status}
        time.sleep(1.0)
    return {"ok": False, "started": True, "error": "ComfyUI está iniciándose; vuelve a comprobar en unos segundos."}


def open_comfyui_desktop() -> dict[str, Any]:
    if not _is_file(DESKTOP_EXE) and _is_file(BACKEND_PYTHON) and _is_file(BACKEND_MAIN):
        backend = start_comfyui_backend()
        return {
            "ok": bool(backend.get("ok")),
            "desktop_started": False,
            "backend_started": bool(backend.get("started") or backend.get("already_online")),
            "path": str(COMFY_ROOT),
            "backend": backend,
        }
    if not _is_file(DESKTOP_EXE):
        return {"ok": False, "error": "ComfyUI Desktop no está instalado."}
    try:
        subprocess.Popen([str(DESKTOP_EXE)], cwd=str(DESKTOP_EXE.parent))
        backend = start_comfyui_backend()
        return {
            "ok": bool(backend.get("ok")),
            "desktop_started": True,
            "path": str(DESKTOP_EXE),
            "backend": backend,
        }
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def _resolution_for(aspect_ratio: str, width: int | None = None, height: int | None = None) -> tuple[int, int]:
    """Resolución del tamaño elegido: píxeles explícitos o relación de aspecto."""
    if width and height:
        return max(256, min(int(width), 2048)), max(256, min(int(height), 2048))
    sizes = {
        "1:1": (768, 768), "4:3": (768, 576), "3:4": (576, 768),
        "16:9": (768, 432), "9:16": (432, 768),
    }
    return sizes.get(str(aspect_ratio), sizes["1:1"])


def z_image_workflow(
    prompt: str,
    aspect_ratio: str = "1:1",
    count: int = 1,
    seed: int | None = None,
    width: int | None = None,
    height: int | None = None,
) -> dict[str, Any]:
    """Build the installed Z-Image Turbo workflow shown in ComfyUI Desktop."""
    # La RTX 5060 Laptop dispone de 8 GB. Estas resoluciones reducen el pico de
    # memoria y luego Instagram puede escalar el resultado sin cargar un segundo modelo.
    width, height = _resolution_for(aspect_ratio, width, height)
    seed = int(seed if seed is not None else random.SystemRandom().randrange(0, 2**63))
    count = max(1, min(int(count or 1), 4))
    negative = "low quality, blurry, distorted anatomy, extra limbs, watermark, unreadable text"
    return {
        "1": {"class_type": "UNETLoader", "inputs": {"unet_name": "z_image_turbo_bf16.safetensors", "weight_dtype": "default"}},
        "2": {"class_type": "ModelSamplingAuraFlow", "inputs": {"model": ["1", 0], "shift": 3.0}},
        "3": {"class_type": "CLIPLoader", "inputs": {"clip_name": "qwen_3_4b.safetensors", "type": "lumina2", "device": "default"}},
        "4": {"class_type": "CLIPTextEncode", "inputs": {"text": str(prompt).strip(), "clip": ["3", 0]}},
        "5": {"class_type": "CLIPTextEncode", "inputs": {"text": negative, "clip": ["3", 0]}},
        "6": {"class_type": "EmptySD3LatentImage", "inputs": {"width": width, "height": height, "batch_size": count}},
        "7": {"class_type": "KSampler", "inputs": {"model": ["2", 0], "positive": ["4", 0], "negative": ["5", 0], "latent_image": ["6", 0], "seed": seed, "steps": 8, "cfg": 1.0, "sampler_name": "res_multistep", "scheduler": "simple", "denoise": 1.0}},
        "8": {"class_type": "VAELoader", "inputs": {"vae_name": "ae.safetensors"}},
        "9": {"class_type": "VAEDecode", "inputs": {"samples": ["7", 0], "vae": ["8", 0]}},
        "10": {"class_type": "SaveImage", "inputs": {"images": ["9", 0], "filename_prefix": "CYRA/Instagram/CYRA"}},
    }


def _copy_to_references(source: Path) -> Path:
    """Copia una imagen a la carpeta de referencias de ComfyUI con nombre único."""
    target_dir = INPUT_DIR / "CYRA_REFERENCES"
    target_dir.mkdir(parents=True, exist_ok=True)
    filename = f"{source.stem[:60]}-{uuid.uuid4().hex[:8]}.png"
    destination = target_dir / filename
    try:
        from PIL import Image
        with Image.open(source) as image:
            rgba = image.convert("RGBA")
            background = Image.new("RGBA", rgba.size, (6, 10, 20, 255))
            background.alpha_composite(rgba)
            background.convert("RGB").save(destination, format="PNG")
    except Exception:
        # Una copia directa mantiene disponible la referencia si Pillow no
        # pudiera interpretar un archivo que ComfyUI sí admite.
        destination = target_dir / f"{source.stem[:60]}-{uuid.uuid4().hex[:8]}{source.suffix.lower()}"
        shutil.copy2(source, destination)
    return destination


def _prepare_reference_image(path_value: str) -> str:
    """Copia una referencia autorizada al input de ComfyUI y devuelve su ruta relativa."""
    try:
        source = Path(str(path_value or "")).expanduser().resolve(strict=True)
    except (OSError, ValueError):
        raise ValueError("La imagen de referencia no existe.")
    if not source.is_file() or source.suffix.lower() not in {".png", ".jpg", ".jpeg", ".webp"}:
        raise ValueError("La referencia debe ser una imagen PNG, JPG o WebP.")
    try:
        relative = source.relative_to(INPUT_DIR.resolve())
        return relative.as_posix()
    except ValueError:
        pass
    allowed_roots = (OUTPUT_DIR.resolve(), generated_storage_dir().resolve(), BRAND_IMAGE_DIR.resolve())
    if not any(_is_relative_to(source, root) for root in allowed_roots):
        raise ValueError("La imagen de referencia no pertenece a la galería autorizada de CYRA.")
    destination = _copy_to_references(source)
    return f"CYRA_REFERENCES/{destination.name}"


def _is_relative_to(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def import_reference_image(path_value: str) -> dict[str, Any]:
    """Importa una imagen externa elegida por el usuario a las referencias de ComfyUI."""
    try:
        source = Path(str(path_value or "")).expanduser().resolve(strict=True)
    except (OSError, ValueError):
        return {"ok": False, "error": "La imagen no existe."}
    if not source.is_file() or source.suffix.lower() not in {".png", ".jpg", ".jpeg", ".webp"}:
        return {"ok": False, "error": "La referencia debe ser una imagen PNG, JPG o WebP."}
    try:
        destination = _copy_to_references(source)
    except Exception as exc:
        return {"ok": False, "error": f"No se pudo anexar la imagen: {exc}"}
    return {
        "ok": True,
        "path": str(destination.resolve()),
        "name": destination.name,
        "reference": f"CYRA_REFERENCES/{destination.name}",
        "size": destination.stat().st_size,
    }


def cyra_reference_workflow(
    prompt: str,
    reference_name: str,
    aspect_ratio: str = "1:1",
    width: int | None = None,
    height: int | None = None,
    seed: int | None = None,
    denoise: float = 0.36,
) -> dict[str, Any]:
    """Integra una imagen de CYRA usando el modelo de imagen estable ya instalado."""
    seed = int(seed if seed is not None else random.SystemRandom().randrange(0, 2**63))
    denoise = max(0.25, min(float(denoise), 0.78))
    width, height = _resolution_for(aspect_ratio, width, height)
    negative = (
        "different woman, different identity, changed face, changed age, changed ethnicity, natural eyes, "
        "missing facial plates, missing armor, low quality, blurry, duplicate person, distorted face, "
        "extra limbs, watermark, text"
    )
    return {
        "1": {"class_type": "UNETLoader", "inputs": {"unet_name": "z_image_turbo_bf16.safetensors", "weight_dtype": "default"}},
        "2": {"class_type": "ModelSamplingAuraFlow", "inputs": {"model": ["1", 0], "shift": 3.0}},
        "3": {"class_type": "CLIPLoader", "inputs": {"clip_name": "qwen_3_4b.safetensors", "type": "lumina2", "device": "default"}},
        "4": {"class_type": "CLIPTextEncode", "inputs": {"text": str(prompt).strip(), "clip": ["3", 0]}},
        "5": {"class_type": "CLIPTextEncode", "inputs": {"text": negative, "clip": ["3", 0]}},
        "6": {"class_type": "LoadImage", "inputs": {"image": reference_name}},
        "7": {"class_type": "ImageScale", "inputs": {"image": ["6", 0], "upscale_method": "lanczos", "width": width, "height": height, "crop": "center"}},
        "8": {"class_type": "VAELoader", "inputs": {"vae_name": "ae.safetensors"}},
        "9": {"class_type": "VAEEncode", "inputs": {"pixels": ["7", 0], "vae": ["8", 0]}},
        "10": {"class_type": "KSampler", "inputs": {"model": ["2", 0], "positive": ["4", 0], "negative": ["5", 0], "latent_image": ["9", 0], "seed": seed, "steps": 8, "cfg": 1.0, "sampler_name": "res_multistep", "scheduler": "simple", "denoise": denoise}},
        "11": {"class_type": "VAEDecode", "inputs": {"samples": ["10", 0], "vae": ["8", 0]}},
        "12": {"class_type": "SaveImage", "inputs": {"images": ["11", 0], "filename_prefix": "CYRA/Instagram/CYRA-Reference"}},
    }


def cyra_faceid_workflow(
    prompt: str,
    reference_name: str,
    aspect_ratio: str = "1:1",
    seed: int | None = None,
) -> dict[str, Any]:
    """Create a new scene while preserving CYRA's facial identity with FaceID."""
    sizes = {
        "1:1": (512, 512), "4:3": (640, 480), "3:4": (480, 640),
        "16:9": (640, 360), "9:16": (360, 640),
    }
    width, height = sizes.get(str(aspect_ratio), sizes["1:1"])
    seed = int(seed if seed is not None else random.SystemRandom().randrange(0, 2**63))
    positive = (
        "portrait of the exact same CYRA woman from the identity reference, consistent facial geometry, "
        "same age and recognizable facial features, long dark brown hair, glowing amber cybernetic eyes, "
        "clearly visible black metallic forehead plate and cheek plates matching the reference, intense glowing "
        "amber-orange cybernetic irises, elegant black android armor with subtle amber and cyan lights, "
        f"photorealistic, cinematic editorial lighting, sharp detailed face, {str(prompt).strip()}, no text"
    )
    negative = (
        "different person, changed identity, changed face, changed age, changed ethnicity, brown natural eyes, "
        "missing facial plates, plain human forehead, natural eyes, missing cybernetic details, deformed face, "
        "asymmetrical eyes, duplicate person, "
        "extra limbs, low quality, blurry, cartoon, watermark, logo, letters, text"
    )
    return {
        "1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": "DreamShaper_8_pruned.safetensors"}},
        "2": {"class_type": "IPAdapterUnifiedLoaderFaceID", "inputs": {"model": ["1", 0], "preset": "FACEID PLUS V2", "lora_strength": 0.75, "provider": "CPU"}},
        "3": {"class_type": "LoadImage", "inputs": {"image": reference_name}},
        "4": {"class_type": "IPAdapterFaceID", "inputs": {
            "model": ["2", 0], "ipadapter": ["2", 1], "image": ["3", 0],
            "weight": 1.05, "weight_faceidv2": 1.35, "weight_type": "linear",
            "combine_embeds": "concat", "start_at": 0.0, "end_at": 0.9,
            "embeds_scaling": "K+V w/ C penalty",
        }},
        "5": {"class_type": "CLIPTextEncode", "inputs": {"text": positive, "clip": ["1", 1]}},
        "6": {"class_type": "CLIPTextEncode", "inputs": {"text": negative, "clip": ["1", 1]}},
        # FaceID alone preserves biometric features but can discard CYRA's
        # non-human plates and amber eyes. The reference latent anchors those
        # defining details while still allowing a controlled scene variation.
        "7": {"class_type": "ImageScale", "inputs": {"image": ["3", 0], "upscale_method": "lanczos", "width": width, "height": height, "crop": "center"}},
        "11": {"class_type": "VAEEncode", "inputs": {"pixels": ["7", 0], "vae": ["1", 2]}},
        "8": {"class_type": "KSampler", "inputs": {"model": ["4", 0], "positive": ["5", 0], "negative": ["6", 0], "latent_image": ["11", 0], "seed": seed, "steps": 22, "cfg": 4.5, "sampler_name": "dpmpp_2m", "scheduler": "karras", "denoise": 0.28}},
        "9": {"class_type": "VAEDecode", "inputs": {"samples": ["8", 0], "vae": ["1", 2]}},
        "10": {"class_type": "SaveImage", "inputs": {"images": ["9", 0], "filename_prefix": "CYRA/Instagram/CYRA-FaceID"}},
    }


def queue_workflow(workflow: dict[str, Any], source: str = "cyra") -> dict[str, Any]:
    if not isinstance(workflow, dict) or not workflow or len(workflow) > 500:
        return {"ok": False, "error": "Workflow de ComfyUI inválido."}
    try:
        response = _request(
            "/prompt",
            {"prompt": workflow, "client_id": f"{source}-{uuid.uuid4().hex}"},
            timeout=15.0,
        )
        prompt_id = str(response.get("prompt_id") or "")
        return {"ok": bool(prompt_id), "prompt_id": prompt_id, "number": response.get("number"), "node_errors": response.get("node_errors", {})}
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:2000]
        return {"ok": False, "error": f"ComfyUI rechazó el workflow ({exc.code}).", "detail": detail}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def wait_for_result(prompt_id: str, timeout_seconds: int = 240) -> dict[str, Any]:
    deadline = time.monotonic() + max(5, min(int(timeout_seconds), 900))
    connection_failures = 0
    while time.monotonic() < deadline:
        try:
            history = _request(f"/history/{prompt_id}", timeout=5.0)
            connection_failures = 0
            item = history.get(prompt_id) or {}
            outputs = item.get("outputs") or {}
            files: list[str] = []
            def collect_saved_files(value: Any) -> None:
                """Recoge previews guardados por SaveImage, SaveVideo y nodos futuros."""
                if isinstance(value, dict):
                    filename = str(value.get("filename") or "")
                    if filename:
                        subfolder = str(value.get("subfolder") or "")
                        candidate = (OUTPUT_DIR / subfolder / filename).resolve()
                        try:
                            candidate.relative_to(OUTPUT_DIR.resolve())
                        except ValueError:
                            return
                        if str(candidate) not in files:
                            files.append(str(candidate))
                    for nested in value.values():
                        collect_saved_files(nested)
                elif isinstance(value, list):
                    for nested in value:
                        collect_saved_files(nested)

            collect_saved_files(outputs)
            if files:
                return {"ok": True, "prompt_id": prompt_id, "files": files}
            status = item.get("status") or {}
            if status.get("status_str") == "error":
                return {"ok": False, "prompt_id": prompt_id, "error": "ComfyUI informó un error durante la ejecución.", "status": "error"}
            if status.get("completed") and not files:
                return {"ok": False, "prompt_id": prompt_id, "error": "ComfyUI completó el flujo sin producir archivos."}
        except Exception as exc:
            connection_failures += 1
            if connection_failures >= 5:
                return {
                    "ok": False,
                    "prompt_id": prompt_id,
                    "error": "ComfyUI dejó de responder mientras generaba el contenido.",
                    "detail": str(exc),
                }
        time.sleep(1.0)
    return {"ok": False, "prompt_id": prompt_id, "error": "ComfyUI continúa procesando; consulta el historial más tarde."}


def generate_image(
    prompt: str,
    aspect_ratio: str = "1:1",
    count: int = 1,
    wait: bool = True,
    template: str = "cyra_brand",
    reference_image: str = "",
    width: int | None = None,
    height: int | None = None,
) -> dict[str, Any]:
    status = comfyui_status()
    if not status.get("api_online") and status.get("desktop_installed"):
        startup = start_comfyui_backend(wait_seconds=60)
        if isinstance(startup.get("status"), dict):
            status = startup["status"]
        else:
            status = comfyui_status()
    if not status.get("api_online"):
        return {"ok": False, "provider": "comfyui", "error": "ComfyUI Desktop está instalado, pero su servidor local 8188 no está iniciado.", "status": status}
    available = {item for values in (status.get("models") or {}).values() for item in values}
    template = str(template or "cyra_brand").strip().lower()
    required = (
        {"DreamShaper_8_pruned.safetensors"}
        if template == "cyra_faceid"
        else {"z_image_turbo_bf16.safetensors", "qwen_3_4b.safetensors", "ae.safetensors"}
    )
    missing = sorted(required - available)
    if missing:
        return {"ok": False, "provider": "comfyui", "error": "Faltan modelos para la plantilla seleccionada.", "missing": missing}
    final_prompt = str(prompt or "").strip()
    if template == "cyra_brand":
        final_prompt = f"{CYRA_BRAND_PROMPT}. Campaign topic: {final_prompt}"
        workflow = z_image_workflow(final_prompt, aspect_ratio, min(int(count or 1), 1), width=width, height=height)
    elif template == "cyra_reference":
        if not reference_image:
            return {"ok": False, "provider": "comfyui", "error": "Selecciona una imagen de CYRA como referencia."}
        try:
            reference_name = _prepare_reference_image(reference_image)
        except ValueError as exc:
            return {"ok": False, "provider": "comfyui", "error": str(exc)}
        final_prompt = (
            "Use the supplied image as the exact same CYRA character. Preserve her facial geometry, age, "
            "skin, smile, glowing amber eyes, dark hair, forehead and cheek metal plates, armor and chest core. "
            "Do not replace her with another woman and do not redesign her face. Integrate the existing CYRA "
            f"character naturally into this scene: {final_prompt}. No text."
        )
        workflow = cyra_reference_workflow(final_prompt, reference_name, aspect_ratio, width, height)
    elif template == "cyra_faceid":
        if not reference_image:
            return {"ok": False, "provider": "comfyui", "error": "Selecciona una imagen frontal de CYRA para preservar su identidad."}
        try:
            reference_name = _prepare_reference_image(reference_image)
        except ValueError as exc:
            return {"ok": False, "provider": "comfyui", "error": str(exc)}
        workflow = cyra_faceid_workflow(final_prompt, reference_name, aspect_ratio)
    else:
        return {"ok": False, "provider": "comfyui", "error": "Plantilla visual no reconocida."}
    queued = queue_workflow(workflow, source="cyra-instagram")
    if not queued.get("ok") or not wait:
        return {**queued, "provider": "comfyui", "template": template}
    completed = wait_for_result(str(queued["prompt_id"]))
    return {**_move_results_to_storage(completed), "provider": "comfyui", "template": template}
