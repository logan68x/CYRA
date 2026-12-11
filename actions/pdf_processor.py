# -*- coding: utf-8 -*-
"""
pdf_processor.py -- Procesamiento, gestión y búsqueda en PDFs para CYRA.

Provee todas las funciones necesarias para la interfaz y el motor de IA:
  - upload_pdf()                : recibe PDF en base64, lo guarda y extrae texto
  - get_pdf_status()            : estado de un documento por doc_id
  - list_pdf_documents()        : lista todos los docs de una sesión
  - delete_pdf_document()       : elimina un documento
  - get_pdf_text()              : texto plano de un documento por doc_id
  - query_pdf_context()         : búsqueda de contexto RAG para la interfaz/API
  - get_pdf_capabilities()      : declara capacidades de PDF para CYRA
  - export_to_obsidian()        : exporta documento a nota de Obsidian
  - get_active_pdf_context()    : inyección de contexto RAG en main.py antes de llamar a la IA
  - execute_query_document_pdf(): handler para la herramienta query_document_pdf
  - pdf_processor()             : acción legacy para archivos locales
"""

import os
import sys
import base64
import uuid
import json
import time
import glob
import re

# ---------------------------------------------------------------------------
# Directorios y Entorno
# ---------------------------------------------------------------------------
_HOME       = os.environ.get("USERPROFILE") or os.path.expanduser("~")
_LOCAL_APP_DATA = os.environ.get("LOCALAPPDATA") or os.path.join(_HOME, "AppData", "Local")
_VENV_SITE  = os.path.join(
    _LOCAL_APP_DATA, "hermes", "hermes-agent", "venv", "Lib", "site-packages"
)
_STORAGE    = os.path.join(os.path.dirname(__file__), "..", "storage", "pdf_docs")

_SEARCH_DIRS = [
    _STORAGE,
    os.path.join(_HOME, "Downloads"),
    os.path.join(_HOME, "Descargas"),
    os.path.join(_HOME, "Documents"),
    os.path.join(_HOME, "Documentos"),
    os.path.join(_HOME, "Desktop"),
    os.path.join(_HOME, "Escritorio"),
    os.path.join(_HOME, "OneDrive"),
    os.path.join(_HOME, "OneDrive", "Documents"),
    os.path.join(_HOME, "OneDrive", "Documentos"),
]

os.makedirs(_STORAGE, exist_ok=True)


def _inject_venv():
    if _VENV_SITE not in sys.path and os.path.isdir(_VENV_SITE):
        sys.path.insert(0, _VENV_SITE)


# ---------------------------------------------------------------------------
# Extracción de texto (Multi-backend)
# ---------------------------------------------------------------------------
def _extract_text_from_path(file_path: str) -> tuple[str, str]:
    """
    Extrae texto usando PyMuPDF (fitz) -> pdfminer -> pypdf -> PyPDF2.
    Devuelve tuple: (texto_extraido, nombre_backend)
    """
    if not file_path or not os.path.isfile(file_path):
        return "", "none"

    _inject_venv()

    # 1) PyMuPDF (fitz)
    try:
        import fitz
        doc = fitz.open(file_path)
        pages_text = []
        for i, page in enumerate(doc, 1):
            t = page.get_text()
            if t.strip():
                pages_text.append(f"[Página {i}]\n{t.strip()}")
        doc.close()
        full_text = "\n\n".join(pages_text)
        if full_text.strip():
            return full_text, "PyMuPDF"
    except Exception:
        pass

    # 2) pdfminer.high_level
    try:
        from pdfminer.high_level import extract_text as pdfminer_extract
        text = pdfminer_extract(file_path)
        if text and text.strip():
            return text.strip(), "pdfminer"
    except Exception:
        pass

    # 3) pypdf
    try:
        import pypdf
        with open(file_path, "rb") as f:
            reader = pypdf.PdfReader(f)
            pages_text = []
            for i, p in enumerate(reader.pages, 1):
                t = p.extract_text() or ""
                if t.strip():
                    pages_text.append(f"[Página {i}]\n{t.strip()}")
            full_text = "\n\n".join(pages_text)
            if full_text.strip():
                return full_text, "pypdf"
    except Exception:
        pass

    # 4) PyPDF2
    try:
        import PyPDF2
        with open(file_path, "rb") as f:
            reader = PyPDF2.PdfReader(f)
            pages_text = []
            for i, p in enumerate(reader.pages, 1):
                t = p.extract_text() or ""
                if t.strip():
                    pages_text.append(f"[Página {i}]\n{t.strip()}")
            full_text = "\n\n".join(pages_text)
            if full_text.strip():
                return full_text, "PyPDF2"
    except Exception:
        pass

    return "", "none"


def _count_pages(file_path: str) -> int:
    _inject_venv()
    try:
        import fitz
        doc = fitz.open(file_path)
        n = len(doc)
        doc.close()
        return n
    except Exception:
        pass
    try:
        import pypdf
        with open(file_path, "rb") as f:
            return len(pypdf.PdfReader(f).pages)
    except Exception:
        pass
    try:
        import PyPDF2
        with open(file_path, "rb") as f:
            return len(PyPDF2.PdfReader(f).pages)
    except Exception:
        pass
    return 0


def _resolve_local_pdf(name_or_path: str) -> str | None:
    """Resuelve un nombre o ruta parcial a una ruta absoluta existente."""
    if not name_or_path:
        return None
    if os.path.isfile(name_or_path):
        return name_or_path

    filename = os.path.basename(name_or_path)

    for d in _SEARCH_DIRS:
        if not os.path.isdir(d):
            continue
        exact = os.path.join(d, filename)
        if os.path.isfile(exact):
            return exact

    # Búsqueda case-insensitive / parcial
    clean_target = filename.lower()
    for d in _SEARCH_DIRS:
        if not os.path.isdir(d):
            continue
        try:
            for f in os.listdir(d):
                if f.lower() == clean_target or clean_target in f.lower():
                    full = os.path.join(d, f)
                    if os.path.isfile(full) and full.lower().endswith(".pdf"):
                        return full
        except Exception:
            continue

    return None


# ---------------------------------------------------------------------------
# Gestión de Índice (JSON)
# ---------------------------------------------------------------------------
_META_FILE = os.path.join(_STORAGE, "_index.json")


def _load_index() -> dict:
    if os.path.isfile(_META_FILE):
        try:
            with open(_META_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {}


def _save_index(index: dict):
    with open(_META_FILE, "w", encoding="utf-8") as f:
        json.dump(index, f, ensure_ascii=False, indent=2)


# ---------------------------------------------------------------------------
# API Pública (Interfaz UI & Backend)
# ---------------------------------------------------------------------------

def upload_pdf(base64_data: str, filename: str, session_id: str = "default") -> dict:
    """Sube y procesa un PDF en base64 desde el frontend o watcher."""
    try:
        if "," in base64_data:
            base64_data = base64_data.split(",", 1)[1]

        raw_bytes = base64.b64decode(base64_data)

        doc_id    = str(uuid.uuid4())[:12]
        safe_name = filename.replace("/", "_").replace("\\", "_")
        pdf_path  = os.path.join(_STORAGE, f"{doc_id}_{safe_name}")
        txt_path  = pdf_path + ".txt"

        with open(pdf_path, "wb") as f:
            f.write(raw_bytes)

        text, backend = _extract_text_from_path(pdf_path)
        page_count    = _count_pages(pdf_path)

        if text.strip():
            with open(txt_path, "w", encoding="utf-8") as f:
                f.write(text)

        chunk_size  = 600
        chunks      = [text[i:i+chunk_size] for i in range(0, len(text), chunk_size) if text[i:i+chunk_size].strip()]
        chunk_count = len(chunks)

        index = _load_index()
        index[doc_id] = {
            "doc_id":      doc_id,
            "filename":    safe_name,
            "session_id":  session_id,
            "pdf_path":    pdf_path,
            "txt_path":    txt_path,
            "page_count":  page_count,
            "chunk_count": chunk_count,
            "char_count":  len(text),
            "backend":     backend,
            "status":      "ready" if text.strip() else "empty",
            "uploaded_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        }
        _save_index(index)

        return {
            "ok":          True,
            "doc_id":      doc_id,
            "status":      "ready" if text.strip() else "empty",
            "filename":    safe_name,
            "page_count":  page_count,
            "chunk_count": chunk_count,
            "message":     f"PDF '{safe_name}' indexado ({page_count} páginas, {chunk_count} fragmentos).",
        }
    except Exception as e:
        return {"ok": False, "error": str(e)}


def get_pdf_status(doc_id: str) -> dict:
    try:
        index = _load_index()
        if doc_id not in index:
            return {"ok": False, "error": f"Documento '{doc_id}' no encontrado."}
        doc = index[doc_id]
        return {
            "ok":          True,
            "doc_id":      doc_id,
            "status":      doc.get("status", "unknown"),
            "filename":    doc.get("filename", ""),
            "page_count":  doc.get("page_count", 0),
            "chunk_count": doc.get("chunk_count", 0),
        }
    except Exception as e:
        return {"ok": False, "error": str(e)}


def list_pdf_documents(session_id: str = "default") -> dict:
    try:
        index = _load_index()
        docs  = [
            v for v in index.values()
            if session_id in ("all", "*") or v.get("session_id") == session_id
        ]
        return {"ok": True, "documents": docs, "count": len(docs)}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def delete_pdf_document(doc_id: str) -> dict:
    try:
        index = _load_index()
        if doc_id not in index:
            return {"ok": False, "error": f"Documento '{doc_id}' no encontrado."}

        doc = index.pop(doc_id)
        for p in (doc.get("pdf_path"), doc.get("txt_path")):
            if p and os.path.isfile(p):
                try:
                    os.remove(p)
                except Exception:
                    pass

        _save_index(index)
        return {"ok": True, "message": f"Documento '{doc.get('filename', doc_id)}' eliminado."}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def get_pdf_text(doc_id: str) -> str:
    try:
        index = _load_index()
        if doc_id in index:
            txt_path = index[doc_id].get("txt_path")
            if txt_path and os.path.isfile(txt_path):
                with open(txt_path, "r", encoding="utf-8", errors="replace") as f:
                    return f.read()
            pdf_path = index[doc_id].get("pdf_path")
            if pdf_path and os.path.isfile(pdf_path):
                text, _ = _extract_text_from_path(pdf_path)
                return text

        # Si doc_id es una ruta local directa
        resolved = _resolve_local_pdf(doc_id)
        if resolved:
            text, _ = _extract_text_from_path(resolved)
            return text
        return ""
    except Exception:
        return ""


def get_pdf_capabilities() -> dict:
    """Devuelve las capacidades del motor de procesamiento PDF."""
    _inject_venv()
    has_fitz     = False
    has_pdfminer = False
    has_pypdf    = False

    try:
        import fitz
        has_fitz = True
    except Exception:
        pass

    try:
        from pdfminer.high_level import extract_text
        has_pdfminer = True
    except Exception:
        pass

    try:
        import pypdf
        has_pypdf = True
    except Exception:
        pass

    return {
        "enabled": True,
        "status":  "active",
        "supports": [
            "extract_text",
            "search_rag",
            "summarize",
            "obsidian_export",
            "base64_upload"
        ],
        "limits": {
            "max_file_size_mb": 25
        },
        "backends": {
            "fitz": has_fitz,
            "pdfminer": has_pdfminer,
            "pypdf": has_pypdf
        },
        "ocr_info": {
            "available": has_fitz
        }
    }


def export_to_obsidian(doc_id: str) -> dict:
    """Exporta el documento PDF procesado a una nota Markdown para Obsidian."""
    try:
        text = get_pdf_text(doc_id)
        index = _load_index()
        doc_info = index.get(doc_id, {})
        filename = doc_info.get("filename", f"doc_{doc_id}.pdf")

        if not text.strip():
            return {"ok": False, "error": f"No hay texto disponible para exportar del documento '{filename}'."}

        title = os.path.splitext(filename)[0]
        obsidian_dirs = [
            os.path.join(_HOME, "Documents", "Obsidian Vault"),
            os.path.join(_HOME, "Documentos", "Obsidian Vault"),
            os.path.join(_HOME, "OneDrive", "Documentos", "Obsidian Vault"),
            os.path.join(_STORAGE, "obsidian_exports")
        ]

        target_dir = None
        for d in obsidian_dirs:
            if os.path.isdir(d):
                target_dir = d
                break
        if not target_dir:
            target_dir = os.path.join(_STORAGE, "obsidian_exports")
            os.makedirs(target_dir, exist_ok=True)

        note_name = f"PDF_{title}.md"
        note_path = os.path.join(target_dir, note_name)

        content = (
            f"# {title}\n\n"
            f"- **Archivo Original:** {filename}\n"
            f"- **Fecha de Exportación:** {time.strftime('%Y-%m-%d %H:%M:%S')}\n"
            f"- **Páginas:** {doc_info.get('page_count', 'N/A')}\n\n"
            f"--- \n\n"
            f"## Contenido Extraído\n\n"
            f"{text}\n"
        )

        with open(note_path, "w", encoding="utf-8") as f:
            f.write(content)

        return {"ok": True, "note_path": note_path, "message": f"Exportado exitosamente a '{note_path}'"}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def query_pdf_context(query: str, doc_ids: list = None, session_id: str = "default") -> dict:
    """
    Busca fragmentos relevantes en PDFs activos o especificados.
    Retorna: {ok, found, context_text, sources, chunks_retrieved}
    """
    try:
        index = _load_index()
        target_docs = []

        if doc_ids:
            for d in doc_ids:
                if d in index:
                    target_docs.append(index[d])
                else:
                    # Intentar resolver como ruta o nombre local
                    resolved = _resolve_local_pdf(d)
                    if resolved:
                        t, _ = _extract_text_from_path(resolved)
                        target_docs.append({
                            "doc_id": d,
                            "filename": os.path.basename(resolved),
                            "txt_content": t
                        })
        else:
            target_docs = [
                v for v in index.values()
                if session_id in ("all", "*") or v.get("session_id") == session_id
            ]

        # Si no hay documentos en índice pero la consulta menciona PDFs en Downloads/Documents (ej. Loteria)
        if not target_docs:
            keywords = re.findall(r'\b\w{3,}\b', query.lower())
            for kw in keywords:
                if kw in ("pdf", "loteria", "loterias", "reporte", "catalogo", "documento"):
                    # Buscar PDFs locales en Descargas/Documentos
                    for d in _SEARCH_DIRS:
                        if not os.path.isdir(d):
                            continue
                        for f in os.listdir(d):
                            if f.lower().endswith(".pdf") and (kw in f.lower() or "loteria" in f.lower()):
                                full_p = os.path.join(d, f)
                                text, _ = _extract_text_from_path(full_p)
                                if text.strip():
                                    target_docs.append({
                                        "doc_id": f,
                                        "filename": f,
                                        "txt_content": text
                                    })

        if not target_docs:
            return {"ok": True, "found": False, "context_text": "", "sources": [], "chunks_retrieved": 0}

        query_terms = [w.lower() for w in re.findall(r'\w+', query) if len(w) > 2]
        retrieved_snippets = []
        sources = []

        for doc in target_docs:
            fname = doc.get("filename", "documento.pdf")
            if "txt_content" in doc:
                text = doc["txt_content"]
            elif "txt_path" in doc and os.path.isfile(doc["txt_path"]):
                with open(doc["txt_path"], "r", encoding="utf-8", errors="replace") as f:
                    text = f.read()
            else:
                text, _ = _extract_text_from_path(doc.get("pdf_path", ""))

            if not text.strip():
                continue

            # Dividir en párrafos / bloques
            blocks = [b.strip() for b in text.split("\n\n") if b.strip()]
            matched_blocks = []

            for b in blocks:
                score = sum(1 for term in query_terms if term in b.lower())
                if score > 0 or not query_terms:
                    matched_blocks.append((score, b))

            matched_blocks.sort(key=lambda x: x[0], reverse=True)
            top_blocks = [b for _, b in matched_blocks[:5]] if matched_blocks else blocks[:3]

            for block in top_blocks:
                retrieved_snippets.append(f"[Documento: {fname}]\n{block}")

            if fname not in sources:
                sources.append(fname)

        context_text = "\n\n---\n\n".join(retrieved_snippets)
        found = len(retrieved_snippets) > 0

        return {
            "ok":               True,
            "found":            found,
            "context_text":     context_text,
            "sources":          sources,
            "chunks_retrieved": len(retrieved_snippets)
        }
    except Exception as e:
        return {"ok": False, "error": str(e)}


def get_active_pdf_context(query_text: str = "", session_id: str = "default") -> str:
    """
    Inyección de contexto RAG para main.py antes de enviar la solicitud al LLM.
    Devuelve un string con el contexto formateado o "" si no hay datos.
    """
    try:
        res = query_pdf_context(query=query_text, session_id=session_id)
        if res.get("ok") and res.get("found") and res.get("context_text"):
            sources_str = ", ".join(res.get("sources", []))
            return (
                f"--- CONTEXTO DE DOCUMENTOS PDF ADJUNTOS ({sources_str}) ---\n"
                f"{res['context_text']}\n"
                f"--- FIN DEL CONTEXTO PDF ---"
            )
    except Exception:
        pass
    return ""


def execute_query_document_pdf(parameters: dict, session_id: str = "default") -> str:
    """
    Handler para la herramienta `query_document_pdf`.
    Recibe dict con {"query": "...", "doc_ids": [...] o "file_path": "..."}.
    """
    try:
        query   = parameters.get("query", "")
        doc_ids = parameters.get("doc_ids", [])
        file_path = parameters.get("file_path", "")

        if file_path and not doc_ids:
            doc_ids = [file_path]

        res = query_pdf_context(query=query, doc_ids=doc_ids, session_id=session_id)

        if res.get("ok") and res.get("context_text"):
            return f"Resultados para la consulta '{query}':\n\n{res['context_text']}"

        # Si no hubo resultados en query_pdf_context, intentar resolver archivos locales directamente
        search_targets = doc_ids or ["Loteria1.pdf", "loteria2.pdf", "loteria3.pdf"]
        direct_snippets = []

        for target in search_targets:
            resolved = _resolve_local_pdf(str(target))
            if resolved:
                t, backend = _extract_text_from_path(resolved)
                if t.strip():
                    fname = os.path.basename(resolved)
                    direct_snippets.append(f"[Documento: {fname} (vía {backend})]\n{t[:1500]}")

        if direct_snippets:
            return f"Información extraída de los documentos PDF:\n\n" + "\n\n---\n\n".join(direct_snippets)

        return "No se encontró información relevante en los documentos PDF consultados."
    except Exception as e:
        return f"Error al procesar la consulta en el documento PDF: {str(e)}"


# ---------------------------------------------------------------------------
# Función Legacy
# ---------------------------------------------------------------------------
def pdf_processor(parameters: dict, player=None, speak=None) -> str:
    """Acción directa sobre un archivo PDF local."""
    try:
        file_path = parameters.get("file_path", "")
        action    = parameters.get("action", "extract_text").lower()

        resolved = _resolve_local_pdf(file_path)
        if not resolved:
            return f"Error: No se encontró el archivo PDF '{file_path}'."

        text, backend = _extract_text_from_path(resolved)
        fname = os.path.basename(resolved)

        if not text.strip():
            return f"No se pudo extraer texto del PDF '{fname}' (backend: {backend})."

        if action in ("summarize", "resumen"):
            summary = text[:1000] + "..." if len(text) > 1000 else text
            return f"Resumen de '{fname}':\n{summary}"
        else:
            return f"Texto extraído de '{fname}' ({len(text)} caracteres):\n\n{text[:3000]}"
    except Exception as e:
        return f"Error en pdf_processor: {str(e)}"
