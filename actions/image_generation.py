"""Generación visual local compartida por CYRA y ComfyUI Desktop."""
from actions.comfyui_bridge import comfyui_status, generate_image, import_reference_image, open_comfyui_desktop


def image_generation(parameters: dict, player=None):
    action = str(parameters.get("action", "generate")).lower()
    if action in {"status", "providers", "discover"}:
        return {"ok": True, "providers": {"comfyui": comfyui_status()}}
    if action in {"open", "start", "desktop"}:
        return open_comfyui_desktop()
    if action in {"import_reference", "import", "attach"}:
        return import_reference_image(str(parameters.get("reference_image") or parameters.get("path") or ""))
    prompt = str(parameters.get("prompt") or "").strip()
    if not prompt:
        return {"ok": False, "error": "Falta la descripción de la imagen."}
    try:
        width = int(parameters.get("width") or 0) or None
    except (TypeError, ValueError):
        width = None
    try:
        height = int(parameters.get("height") or 0) or None
    except (TypeError, ValueError):
        height = None
    return generate_image(
        prompt,
        str(parameters.get("aspect_ratio") or "1:1"),
        int(parameters.get("count") or 1),
        wait=bool(parameters.get("wait", True)),
        template=str(parameters.get("template") or "cyra_brand"),
        reference_image=str(parameters.get("reference_image") or ""),
        width=width,
        height=height,
    )