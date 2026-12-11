# -*- coding: utf-8 -*-
"""Handler del módulo de documentos (carga perezosa).

Sprint 4 — Adopción de `@cyra_tool` (Camino 1).
"""
from __future__ import annotations


# ---------------------------------------------------------------------------
# Legacy — INTACTAS.
# ---------------------------------------------------------------------------
def file_controller(parameters: dict, player=None, speak=None):
    from actions.file_controller import file_controller as _impl
    return _impl(parameters, player=player)


def file_processor(parameters: dict, player=None, speak=None):
    from actions.file_processor import file_processor as _impl
    params = dict(parameters or {})
    # Si no viene file_path, usar el archivo activo de la interfaz.
    if not params.get("file_path") and getattr(player, "current_file", None):
        params["file_path"] = player.current_file
    return _impl(parameters=params, player=player, speak=speak)


def document_creator(parameters: dict, player=None, speak=None):
    from actions.document_creator import document_creator as _impl
    return _impl(parameters, player=player)


# ---------------------------------------------------------------------------
# v2 — adoptadas con @cyra_tool.
#
# IMPORTANTE: file_processor_v2 acepta file_path opcional; si no viene,
# el decorator + handler intentará leer player.current_file. Como el
# decorator corre fuera del loop de UI, ese fallback no funciona aquí
# (player es None). Por eso el caller debe pasar file_path explícito
# o llamar a file_processor (legacy).
# ---------------------------------------------------------------------------
def _legacy_params(**kwargs) -> dict:
    return {k: v for k, v in kwargs.items() if v is not None and v != ""}


def _file_controller_v2_impl(action: str = "list", path: str = "",
                              source: str = "", destination: str = "",
                              recursive: bool = False) -> dict:
    """Controla el sistema de archivos: listar, mover, copiar, borrar, crear.

    Args:
        action: "list" | "move" | "copy" | "delete" | "mkdir" | "rename".
        path: ruta actual.
        source: ruta origen (para move/copy).
        destination: ruta destino (para move/copy).
        recursive: si True, aplica recursivamente.
    """
    resolved_path = path or source
    params = _legacy_params(
        action=action,
        path=resolved_path,
        destination=destination,
        new_name=destination if action == "rename" and destination else "",
    )
    if recursive:
        params["recursive"] = True
    from actions.file_controller import file_controller as _impl
    out = _impl(params, player=None)
    if isinstance(out, dict):
        return out
    return {"ok": True, "data": out}


def _file_processor_v2_impl(action: str = "process", file_path: str = "",
                             target_format: str = "",
                             operation: str = "") -> dict:
    """Procesa un archivo: convertir formato, comprimir, extraer texto, etc.

    Args:
        action: "process" | "convert" | "compress" | "extract_text" | "summarize".
        file_path: ruta al archivo (REQUERIDO; sin fallback a current_file).
        target_format: formato destino (pdf, docx, txt, etc.).
        operation: operación adicional específica del formato.
    """
    if not file_path:
        return {"ok": False, "error": "file_path es requerido en v2"}
    params = _legacy_params(action=action, file_path=file_path,
                            target_format=target_format, operation=operation)
    from actions.file_processor import file_processor as _impl
    out = _impl(parameters=params, player=None, speak=None)
    if isinstance(out, dict):
        return out
    return {"ok": True, "data": out}


def _document_creator_v2_impl(doc_type: str = "pdf", title: str = "",
                              content: str = "", template: str = "",
                              output_path: str = "") -> dict:
    """Crea un documento nuevo (PDF, Word, Excel o Presentación en PDF).

    Args:
        doc_type: "pdf" | "docx" | "xlsx" | "pptx" (o "word"/"excel"/"presentation").
        title: título del documento.
        content: contenido (markdown, texto plano, o JSON según template).
        template: reservado para compatibilidad (no requerido por legacy).
        output_path: ruta de salida; si no, usa la carpeta por defecto.
    """
    normalized_type = str(doc_type or "pdf").lower().strip()
    type_map = {
        "docx": "word",
        "xlsx": "excel",
        "pptx": "presentation",
        "ppt": "presentation",
    }
    action = type_map.get(normalized_type, normalized_type)
    params = _legacy_params(
        action=action,
        title=title,
        content=content,
        template=template,
        save_path=output_path,
    )
    from actions.document_creator import document_creator as _impl
    out = _impl(params, player=None)
    if isinstance(out, dict):
        return out
    return {"ok": True, "data": out}


try:
    from core.tool_decorators import cyra_tool

    file_controller_v2 = cyra_tool(
        name="file_controller_v2",
        description=(
            "Controla el sistema de archivos: list, move, copy, delete, mkdir, "
            "rename. Soporta recursive=True."
        ),
        permissions=["filesystem"],
        latency_hint="fast",
        dry_run_safe=True,   # sólo previsualiza si safety.dry_run activo
    )(_file_controller_v2_impl)

    file_processor_v2 = cyra_tool(
        name="file_processor_v2",
        description=(
            "Procesa un archivo: convierte formato, comprime, extrae texto, "
            "resume. Requiere file_path explícito."
        ),
        permissions=["filesystem"],
        latency_hint="medium",
        dry_run_safe=True,
    )(_file_processor_v2_impl)

    document_creator_v2 = cyra_tool(
        name="document_creator_v2",
        description=(
            "Crea un documento nuevo: PDF (portada, títulos, tablas), Word "
            "(editable), Excel (multi-hoja), PowerPoint (diapositivas)."
        ),
        permissions=["filesystem"],
        latency_hint="medium",
        dry_run_safe=True,
    )(_document_creator_v2_impl)

except Exception:  # noqa: BLE001
    file_controller_v2 = _file_controller_v2_impl
    file_processor_v2 = _file_processor_v2_impl
    document_creator_v2 = _document_creator_v2_impl
