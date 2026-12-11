# -*- coding: utf-8 -*-
"""Handler del módulo de generación de imágenes (carga perezosa).

Sprint 2 — Adopción controlada de `core.tool_decorators` + `ConfigRegistry`.

Este módulo expone DOS formas de llamar a la herramienta:

  1) `image_generation(parameters, player=None, speak=None)` — firma legacy
     usada por el despachador clásico de CYRA. Se conserva intacta para no
     romper ningún caller existente (main.py, otros módulos, tests).

  2) `image_generation_v2(...)` — nueva función decorada con `@cyra_tool`.
     Tiene la firma moderna (kwargs), genera JSON schema automático, se
     audita por sí sola, soporta dry-run y reporta secretos faltantes.

Cuando el resto de los handlers vaya migrando al decorador, esta segunda
forma será la referencia. Por ahora ambas coexisten.

NOTA: NO importamos ConfigRegistry en el path de import para no introducir
ciclos; el wrapper v2 sí lo hace en runtime, no al cargar el módulo.
"""


def image_generation(parameters: dict, player=None, speak=None):
    """Firma legacy — delegada a actions.image_generation."""
    from actions.image_generation import image_generation as _impl
    return _impl(parameters, player=player)


# ---------------------------------------------------------------------------
# Variante v2: misma lógica, decorada con @cyra_tool.
# ---------------------------------------------------------------------------
def _image_generation_v2(action: str = "generate",
                         prompt: str = "",
                         aspect_ratio: str = "1:1",
                         count: int = 1,
                         wait: bool = True,
                         template: str = "cyra_brand",
                         reference_image: str = "",
                         width: int = 0,
                         height: int = 0) -> dict:
    """Genera o gestiona imágenes vía ComfyUI local.

    Acciones:
      - status / providers / discover → devuelve estado del backend.
      - open / start / desktop        → abre ComfyUI Desktop.
      - import_reference / import     → importa imagen de referencia.
      - generate                      → genera imagen(es) según prompt.
    """
    from actions.image_generation import image_generation as _legacy
    params = {
        "action": action,
        "prompt": prompt,
        "aspect_ratio": aspect_ratio,
        "count": count,
        "wait": wait,
        "template": template,
        "reference_image": reference_image,
        "width": width or None,
        "height": height or None,
    }
    # _legacy ya devuelve dict; no le pasamos player/speak porque v2 no está
    # atado al ciclo de voz (eso lo hace el wrapper legacy si hace falta).
    out = _legacy({k: v for k, v in params.items() if v is not None})
    if not isinstance(out, dict):
        return {"ok": True, "data": out}
    return out


# Aplicar decorador perezoso para no romper si el core está ausente.
try:
    from core.tool_decorators import cyra_tool
    image_generation_v2 = cyra_tool(
        name="image_generation_v2",
        description=(
            "Genera o gestiona imágenes vía ComfyUI local. "
            "Acepta action=status|generate|open|import_reference, prompt, "
            "aspect_ratio (1:1, 16:9, 9:16, 4:3, 3:4), count, width, height, "
            "template, reference_image."
        ),
        permissions=["network", "filesystem"],
        latency_hint="slow",
        dry_run_safe=True,
    )(_image_generation_v2)
except Exception:  # noqa: BLE001
    # Fallback: si el core no está (caso patológico), exponer sin decorador.
    image_generation_v2 = _image_generation_v2
