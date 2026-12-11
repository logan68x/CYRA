# -*- coding: utf-8 -*-
"""
file_processor.py -- Procesador universal de archivos para CYRA.

Soporta: PDF, Word/DOCX, TXT, CSV, Excel, JSON, XML, imágenes,
         audio, video, archivos comprimidos y presentaciones (PPTX).

Firma compatible con main.py:
    file_processor(parameters: dict, player=None, speak=None) -> str
"""

import os
import sys
import glob
import json
import zipfile
import tarfile

# ---------------------------------------------------------------------------
# Rutas de búsqueda estándar en Windows
# ---------------------------------------------------------------------------
_HOME = os.environ.get("USERPROFILE") or os.path.expanduser("~")
_SEARCH_DIRS = [
    _HOME,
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

# venv de Hermes para dependencias opcionales. Se deriva del perfil activo para
# que el paquete distribuible no dependa del nombre del usuario desarrollador.
_LOCAL_APP_DATA = os.environ.get("LOCALAPPDATA") or os.path.join(_HOME, "AppData", "Local")
_VENV_SITE = os.path.join(
    _LOCAL_APP_DATA, "hermes", "hermes-agent", "venv", "Lib", "site-packages"
)


def _inject_venv():
    """Agrega el venv de hermes al sys.path si no está ya."""
    if _VENV_SITE not in sys.path and os.path.isdir(_VENV_SITE):
        sys.path.insert(0, _VENV_SITE)


def _resolve_file(file_path: str) -> str | None:
    """
    Devuelve la ruta real del archivo.
    Si no se encuentra directamente, busca en carpetas comunes del usuario.
    """
    if file_path and os.path.isfile(file_path):
        return file_path

    if not file_path:
        return None

    name = os.path.basename(file_path)

    # Búsqueda recursiva en directorios comunes
    for directory in _SEARCH_DIRS:
        if not os.path.isdir(directory):
            continue
        for root, _, files in os.walk(directory):
            for f in files:
                if f.lower() == name.lower():
                    return os.path.join(root, f)

    # Último intento: glob en toda la carpeta del usuario (no recursivo)
    for directory in _SEARCH_DIRS:
        matches = glob.glob(os.path.join(directory, name))
        if matches:
            return matches[0]

    return None


# ===========================================================================
# PROCESADORES POR TIPO DE ARCHIVO
# ===========================================================================

# ---------------------------------------------------------------------------
# PDF
# ---------------------------------------------------------------------------
def _process_pdf(file_path: str, action: str, params: dict) -> str:
    _inject_venv()

    text = ""

    # Intento 1: PyMuPDF (fitz) – mejor calidad
    try:
        import fitz  # PyMuPDF
        doc = fitz.open(file_path)
        for page in doc:
            text += page.get_text()
        doc.close()
    except ImportError:
        pass

    # Intento 2: pypdf
    if not text.strip():
        try:
            import pypdf
            with open(file_path, "rb") as f:
                reader = pypdf.PdfReader(f)
                for page in reader.pages:
                    text += page.extract_text() or ""
        except ImportError:
            pass

    # Intento 3: PyPDF2
    if not text.strip():
        try:
            import PyPDF2
            with open(file_path, "rb") as f:
                reader = PyPDF2.PdfReader(f)
                for page in reader.pages:
                    text += page.extract_text() or ""
        except ImportError:
            pass

    if not text.strip():
        return "⚠️ No se pudo extraer texto del PDF. Puede estar escaneado o protegido."

    file_name = os.path.basename(file_path)

    if action in ("summarize", "resumen", "resumir"):
        preview = text[:1500].strip()
        return (
            f"📄 **Resumen de '{file_name}'** ({len(text):,} caracteres extraídos)\n\n"
            f"{preview}{'...' if len(text) > 1500 else ''}"
        )

    elif action in ("extract_text", "extraer_texto", "info"):
        return (
            f"📄 **Texto extraído de '{file_name}'** ({len(text):,} caracteres)\n\n{text}"
        )

    elif action == "to_word":
        try:
            from docx import Document
            out_path = file_path.replace(".pdf", "_convertido.docx")
            doc = Document()
            doc.add_heading(file_name, level=1)
            for para in text.split("\n"):
                if para.strip():
                    doc.add_paragraph(para.strip())
            doc.save(out_path)
            return f"✅ PDF convertido a Word: '{out_path}'"
        except ImportError:
            return "⚠️ python-docx no está instalado. No se pudo convertir a Word."

    else:
        # Acción desconocida → devolver texto completo
        return f"📄 **'{file_name}'** ({len(text):,} caracteres)\n\n{text}"


# ---------------------------------------------------------------------------
# Word / DOCX / TXT
# ---------------------------------------------------------------------------
def _process_word(file_path: str, action: str, params: dict) -> str:
    ext = os.path.splitext(file_path)[1].lower()
    file_name = os.path.basename(file_path)

    if ext == ".txt":
        with open(file_path, "r", encoding="utf-8", errors="replace") as f:
            text = f.read()
    else:
        _inject_venv()
        try:
            from docx import Document
            doc = Document(file_path)
            text = "\n".join(p.text for p in doc.paragraphs)
        except ImportError:
            return "⚠️ python-docx no está instalado."

    if action in ("summarize", "resumen"):
        preview = text[:1500]
        return f"📝 **Resumen de '{file_name}'**\n\n{preview}{'...' if len(text) > 1500 else ''}"
    elif action == "word_count":
        words = len(text.split())
        chars = len(text)
        return f"📊 '{file_name}': **{words} palabras**, {chars} caracteres."
    elif action == "to_bullet":
        bullets = "\n".join(
            f"• {line.strip()}" for line in text.split("\n") if line.strip()
        )
        return f"📋 **'{file_name}' en viñetas:**\n\n{bullets}"
    else:
        return f"📝 **Contenido de '{file_name}':**\n\n{text}"


# ---------------------------------------------------------------------------
# CSV / Excel
# ---------------------------------------------------------------------------
def _process_csv(file_path: str, action: str, params: dict) -> str:
    _inject_venv()
    file_name = os.path.basename(file_path)
    ext = os.path.splitext(file_path)[1].lower()

    try:
        import pandas as pd
        if ext in (".xlsx", ".xls", ".xlsm"):
            df = pd.read_excel(file_path)
        else:
            for sep in (",", ";", "\t"):
                try:
                    df = pd.read_csv(file_path, sep=sep, encoding="utf-8", errors="replace")
                    if len(df.columns) > 1:
                        break
                except Exception:
                    continue
    except ImportError:
        return "⚠️ pandas no está instalado. No se puede analizar el archivo."

    if action in ("analyze", "analizar", "info"):
        info_lines = [
            f"📊 **Análisis de '{file_name}'**",
            f"- Filas: {len(df):,} | Columnas: {len(df.columns)}",
            f"- Columnas: {', '.join(df.columns.tolist())}",
        ]
        nulls = df.isnull().sum()
        if nulls.any():
            null_cols = nulls[nulls > 0].to_dict()
            info_lines.append(f"- Valores nulos: {null_cols}")
        return "\n".join(info_lines)

    elif action == "stats":
        try:
            return f"📈 **Estadísticas de '{file_name}':**\n\n```\n{df.describe().to_string()}\n```"
        except Exception as e:
            return f"Error al calcular estadísticas: {e}"

    elif action == "filter":
        col = params.get("column")
        val = params.get("value")
        cond = params.get("condition", "equals")
        if not col or val is None:
            return "⚠️ Se necesitan 'column' y 'value' para filtrar."
        if cond == "contains":
            filtered = df[df[col].astype(str).str.contains(str(val), case=False, na=False)]
        elif cond == "gt":
            filtered = df[pd.to_numeric(df[col], errors="coerce") > float(val)]
        elif cond == "lt":
            filtered = df[pd.to_numeric(df[col], errors="coerce") < float(val)]
        else:
            filtered = df[df[col].astype(str) == str(val)]
        return f"🔍 **Filtro '{col}' {cond} '{val}':** {len(filtered)} filas\n\n```\n{filtered.head(20).to_string()}\n```"

    elif action == "sort":
        col = params.get("column")
        asc = params.get("ascending", True)
        if not col:
            return "⚠️ Se necesita 'column' para ordenar."
        sorted_df = df.sort_values(by=col, ascending=asc)
        return f"🔃 **'{file_name}' ordenado por '{col}':**\n\n```\n{sorted_df.head(20).to_string()}\n```"

    elif action == "convert":
        target_fmt = params.get("format", "csv").lower()
        out = file_path.rsplit(".", 1)[0] + f"_convertido.{target_fmt}"
        if target_fmt == "csv":
            df.to_csv(out, index=False)
        elif target_fmt in ("xlsx", "excel"):
            df.to_excel(out, index=False)
        elif target_fmt == "json":
            df.to_json(out, orient="records", force_ascii=False)
        else:
            return f"⚠️ Formato '{target_fmt}' no soportado para conversión."
        return f"✅ Archivo convertido a '{out}'"

    else:
        return f"📊 **Vista previa de '{file_name}'** ({len(df):,} filas × {len(df.columns)} cols)\n\n```\n{df.head(10).to_string()}\n```"


# ---------------------------------------------------------------------------
# JSON / XML
# ---------------------------------------------------------------------------
def _process_json(file_path: str, action: str, params: dict) -> str:
    file_name = os.path.basename(file_path)
    ext = os.path.splitext(file_path)[1].lower()

    if ext == ".json":
        try:
            with open(file_path, "r", encoding="utf-8", errors="replace") as f:
                data = json.load(f)
        except json.JSONDecodeError as e:
            return f"❌ JSON inválido: {e}"

        if action == "validate":
            return f"✅ '{file_name}' es un JSON válido."
        elif action == "format":
            out = file_path.replace(".json", "_formateado.json")
            with open(out, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            return f"✅ JSON formateado guardado en '{out}'"
        elif action in ("analyze", "analizar"):
            if isinstance(data, list):
                return f"📋 Lista JSON con {len(data)} elementos. Primer item: {str(data[0])[:300]}"
            elif isinstance(data, dict):
                return f"📋 Objeto JSON con claves: {list(data.keys())[:20]}"
            return f"📋 JSON tipo: {type(data).__name__}"
        elif action == "to_csv":
            try:
                import pandas as pd
                df = pd.DataFrame(data if isinstance(data, list) else [data])
                out = file_path.replace(".json", ".csv")
                df.to_csv(out, index=False)
                return f"✅ JSON convertido a CSV: '{out}'"
            except Exception as e:
                return f"❌ Error convirtiendo a CSV: {e}"
        else:
            preview = json.dumps(data, ensure_ascii=False, indent=2)[:2000]
            return f"📄 **'{file_name}':**\n\n```json\n{preview}\n```"

    elif ext in (".xml",):
        try:
            import xml.etree.ElementTree as ET
            tree = ET.parse(file_path)
            root = tree.getroot()
            if action == "validate":
                return f"✅ '{file_name}' es un XML válido. Raíz: <{root.tag}>"
            elif action in ("analyze", "analizar"):
                children = list(root)
                return f"📄 XML raíz: <{root.tag}>, {len(children)} hijos directos."
            else:
                import xml.dom.minidom
                with open(file_path, "r", encoding="utf-8", errors="replace") as f:
                    raw = f.read()
                pretty = xml.dom.minidom.parseString(raw).toprettyxml(indent="  ")
                return f"📄 **'{file_name}':**\n\n```xml\n{pretty[:2000]}\n```"
        except Exception as e:
            return f"❌ Error procesando XML: {e}"

    return "⚠️ Formato no reconocido."


# ---------------------------------------------------------------------------
# Imágenes
# ---------------------------------------------------------------------------
def _process_image(file_path: str, action: str, params: dict) -> str:
    _inject_venv()
    file_name = os.path.basename(file_path)

    try:
        from PIL import Image
    except ImportError:
        return (
            "⚠️ Pillow no está instalado. No se puede procesar la imagen.\n"
            f"Archivo: '{file_name}'"
        )

    try:
        img = Image.open(file_path)
    except Exception as e:
        return f"❌ Error abriendo imagen: {e}"

    w, h = img.size
    mode = img.mode
    fmt = img.format or os.path.splitext(file_path)[1].upper().lstrip(".")

    if action in ("info", "describe"):
        return (
            f"🖼️ **'{file_name}'**\n"
            f"- Dimensiones: {w} × {h} px\n"
            f"- Modo: {mode}\n"
            f"- Formato: {fmt}"
        )

    elif action == "resize":
        nw = params.get("width", w)
        nh = params.get("height", h)
        scale = params.get("scale")
        if scale:
            nw, nh = int(w * scale), int(h * scale)
        resized = img.resize((nw, nh), Image.LANCZOS)
        out = file_path.rsplit(".", 1)[0] + f"_resized.{fmt.lower()}"
        resized.save(out)
        return f"✅ Imagen redimensionada a {nw}×{nh}px: '{out}'"

    elif action == "compress":
        quality = params.get("quality", 70)
        out = file_path.rsplit(".", 1)[0] + f"_compressed.jpg"
        img.convert("RGB").save(out, "JPEG", quality=quality)
        orig = os.path.getsize(file_path)
        new = os.path.getsize(out)
        return f"✅ Imagen comprimida (calidad {quality}): '{out}' | {orig//1024}KB → {new//1024}KB"

    elif action == "convert":
        target = params.get("format", "png").lower()
        out = file_path.rsplit(".", 1)[0] + f"_converted.{target}"
        img.convert("RGB" if target == "jpg" else img.mode).save(out)
        return f"✅ Imagen convertida a {target.upper()}: '{out}'"

    elif action == "ocr":
        try:
            import pytesseract
            text = pytesseract.image_to_string(img, lang="spa+eng")
            return f"🔠 **OCR de '{file_name}':**\n\n{text.strip()}"
        except ImportError:
            return "⚠️ pytesseract no está instalado. No se puede realizar OCR."

    else:
        return f"🖼️ '{file_name}' | {w}×{h}px | {fmt}"


# ---------------------------------------------------------------------------
# Audio
# ---------------------------------------------------------------------------
def _process_audio(file_path: str, action: str, params: dict) -> str:
    _inject_venv()
    file_name = os.path.basename(file_path)
    size_mb = os.path.getsize(file_path) / (1024 * 1024)

    if action == "info":
        return (
            f"🎵 **'{file_name}'**\n"
            f"- Tamaño: {size_mb:.2f} MB\n"
            f"- Ruta: {file_path}"
        )

    elif action == "transcribe":
        try:
            import speech_recognition as sr
            r = sr.Recognizer()
            with sr.AudioFile(file_path) as source:
                audio = r.record(source)
            text = r.recognize_google(audio, language="es-AR")
            return f"🎤 **Transcripción de '{file_name}':**\n\n{text}"
        except ImportError:
            return "⚠️ SpeechRecognition no está instalado."
        except Exception as e:
            return f"❌ Error en transcripción: {e}"

    elif action in ("convert", "trim"):
        try:
            from pydub import AudioSegment
            seg = AudioSegment.from_file(file_path)

            if action == "trim":
                start_s = _parse_time(params.get("start", "0"))
                end_s = _parse_time(params.get("end", str(len(seg) / 1000)))
                seg = seg[int(start_s * 1000):int(end_s * 1000)]
                out = file_path.rsplit(".", 1)[0] + "_trimmed." + file_path.rsplit(".", 1)[1]
            else:
                target = params.get("format", "mp3")
                out = file_path.rsplit(".", 1)[0] + f"_converted.{target}"

            seg.export(out, format=out.rsplit(".", 1)[1])
            return f"✅ Audio procesado: '{out}'"
        except ImportError:
            return "⚠️ pydub no está instalado."

    return f"🎵 '{file_name}' ({size_mb:.2f} MB)"


# ---------------------------------------------------------------------------
# Video
# ---------------------------------------------------------------------------
def _process_video(file_path: str, action: str, params: dict) -> str:
    _inject_venv()
    file_name = os.path.basename(file_path)
    size_mb = os.path.getsize(file_path) / (1024 * 1024)

    if action == "info":
        return (
            f"🎬 **'{file_name}'**\n"
            f"- Tamaño: {size_mb:.2f} MB\n"
            f"- Ruta: {file_path}"
        )

    # Para operaciones de video se requiere ffmpeg o moviepy
    try:
        import subprocess
        result = subprocess.run(["ffmpeg", "-version"], capture_output=True, text=True, timeout=5)
        has_ffmpeg = result.returncode == 0
    except Exception:
        has_ffmpeg = False

    if action == "extract_audio":
        if not has_ffmpeg:
            return "⚠️ ffmpeg no está disponible para extraer audio."
        out = file_path.rsplit(".", 1)[0] + "_audio.mp3"
        subprocess.run(
            ["ffmpeg", "-i", file_path, "-q:a", "0", "-map", "a", out, "-y"],
            capture_output=True
        )
        return f"✅ Audio extraído: '{out}'"

    elif action == "trim":
        if not has_ffmpeg:
            return "⚠️ ffmpeg no está disponible para recortar video."
        start = params.get("start", "0")
        end = params.get("end", "")
        out = file_path.rsplit(".", 1)[0] + "_trimmed." + file_path.rsplit(".", 1)[1]
        cmd = ["ffmpeg", "-i", file_path, "-ss", str(start)]
        if end:
            cmd += ["-to", str(end)]
        cmd += ["-c", "copy", out, "-y"]
        subprocess.run(cmd, capture_output=True)
        return f"✅ Video recortado: '{out}'"

    elif action == "extract_frame":
        if not has_ffmpeg:
            return "⚠️ ffmpeg no está disponible para extraer frames."
        ts = params.get("timestamp", "00:00:01")
        out = file_path.rsplit(".", 1)[0] + f"_frame.jpg"
        subprocess.run(
            ["ffmpeg", "-i", file_path, "-ss", ts, "-vframes", "1", out, "-y"],
            capture_output=True
        )
        return f"✅ Frame extraído: '{out}'"

    return f"🎬 '{file_name}' ({size_mb:.2f} MB) – acción '{action}' no implementada sin ffmpeg."


# ---------------------------------------------------------------------------
# Archivos comprimidos
# ---------------------------------------------------------------------------
def _process_archive(file_path: str, action: str, params: dict) -> str:
    file_name = os.path.basename(file_path)
    ext = os.path.splitext(file_path)[1].lower()

    if action == "list":
        try:
            if ext == ".zip":
                with zipfile.ZipFile(file_path) as z:
                    names = z.namelist()
            elif ext in (".tar", ".gz", ".bz2", ".tgz"):
                with tarfile.open(file_path) as t:
                    names = t.getnames()
            else:
                return f"⚠️ Formato de archivo comprimido no soportado: {ext}"
            content = "\n".join(names[:50])
            return f"📦 **'{file_name}'** contiene {len(names)} archivos:\n\n```\n{content}\n```"
        except Exception as e:
            return f"❌ Error al listar '{file_name}': {e}"

    elif action == "extract":
        dest = params.get("destination", os.path.dirname(file_path))
        try:
            if ext == ".zip":
                with zipfile.ZipFile(file_path) as z:
                    z.extractall(dest)
            elif ext in (".tar", ".gz", ".bz2", ".tgz"):
                with tarfile.open(file_path) as t:
                    t.extractall(dest)
            else:
                return f"⚠️ Formato no soportado: {ext}"
            return f"✅ '{file_name}' extraído en: '{dest}'"
        except Exception as e:
            return f"❌ Error al extraer: {e}"

    return f"📦 '{file_name}'"


# ---------------------------------------------------------------------------
# Presentaciones (PPTX)
# ---------------------------------------------------------------------------
def _process_pptx(file_path: str, action: str, params: dict) -> str:
    _inject_venv()
    file_name = os.path.basename(file_path)

    try:
        from pptx import Presentation
    except ImportError:
        return "⚠️ python-pptx no está instalado. No se puede procesar la presentación."

    try:
        prs = Presentation(file_path)
    except Exception as e:
        return f"❌ Error abriendo '{file_name}': {e}"

    slides_text = []
    for i, slide in enumerate(prs.slides, 1):
        slide_lines = []
        for shape in slide.shapes:
            if hasattr(shape, "text") and shape.text.strip():
                slide_lines.append(shape.text.strip())
        slides_text.append(f"[Diapositiva {i}] " + " | ".join(slide_lines))

    full_text = "\n".join(slides_text)

    if action in ("summarize", "resumen"):
        preview = full_text[:1500]
        return f"📊 **Resumen de '{file_name}'** ({len(prs.slides)} diapositivas)\n\n{preview}"
    elif action in ("extract_text",):
        return f"📊 **Texto de '{file_name}':**\n\n{full_text}"
    else:
        return f"📊 **'{file_name}'** – {len(prs.slides)} diapositivas\n\n{full_text[:1000]}"


# ---------------------------------------------------------------------------
# Archivos de código
# ---------------------------------------------------------------------------
def _process_code(file_path: str, action: str, params: dict) -> str:
    file_name = os.path.basename(file_path)
    ext = os.path.splitext(file_path)[1].lstrip(".").lower()

    try:
        with open(file_path, "r", encoding="utf-8", errors="replace") as f:
            code = f.read()
    except Exception as e:
        return f"❌ Error leyendo '{file_name}': {e}"

    lines = code.split("\n")
    size_info = f"{len(lines)} líneas, {len(code):,} caracteres"

    if action in ("explain", "review", "document"):
        preview = code[:3000]
        return (
            f"💻 **'{file_name}'** ({ext.upper()}, {size_info})\n\n"
            f"```{ext}\n{preview}\n```\n\n"
            f"*(Texto completo disponible para análisis)*"
        )
    elif action in ("run",):
        return f"⚠️ La ejecución directa de código desde file_processor no está habilitada por seguridad."
    else:
        return f"💻 **'{file_name}'** ({size_info})\n\n```{ext}\n{code[:2000]}\n```"


# ---------------------------------------------------------------------------
# Utilidad de tiempo
# ---------------------------------------------------------------------------
def _parse_time(val: str) -> float:
    """Convierte 'HH:MM:SS' o segundos string a float segundos."""
    try:
        if ":" in str(val):
            parts = str(val).split(":")
            if len(parts) == 3:
                return int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
            elif len(parts) == 2:
                return int(parts[0]) * 60 + float(parts[1])
        return float(val)
    except Exception:
        return 0.0


# ===========================================================================
# PUNTO DE ENTRADA PRINCIPAL
# ===========================================================================
_EXT_MAP = {
    # PDF
    ".pdf": _process_pdf,
    # Word / texto
    ".docx": _process_word, ".doc": _process_word, ".txt": _process_word,
    ".md": _process_word, ".rtf": _process_word,
    # CSV / Excel
    ".csv": _process_csv, ".tsv": _process_csv,
    ".xlsx": _process_csv, ".xls": _process_csv, ".xlsm": _process_csv,
    # JSON / XML
    ".json": _process_json, ".xml": _process_json,
    # Imágenes
    ".jpg": _process_image, ".jpeg": _process_image, ".png": _process_image,
    ".gif": _process_image, ".bmp": _process_image, ".webp": _process_image,
    ".tiff": _process_image, ".tif": _process_image, ".heic": _process_image,
    # Audio
    ".mp3": _process_audio, ".wav": _process_audio, ".ogg": _process_audio,
    ".flac": _process_audio, ".m4a": _process_audio, ".aac": _process_audio,
    # Video
    ".mp4": _process_video, ".avi": _process_video, ".mov": _process_video,
    ".mkv": _process_video, ".wmv": _process_video, ".flv": _process_video,
    ".webm": _process_video,
    # Archivos comprimidos
    ".zip": _process_archive, ".tar": _process_archive, ".gz": _process_archive,
    ".bz2": _process_archive, ".tgz": _process_archive, ".7z": _process_archive,
    # Presentaciones
    ".pptx": _process_pptx, ".ppt": _process_pptx,
    # Código
    ".py": _process_code, ".js": _process_code, ".ts": _process_code,
    ".html": _process_code, ".css": _process_code, ".java": _process_code,
    ".cs": _process_code, ".cpp": _process_code, ".c": _process_code,
    ".go": _process_code, ".rs": _process_code, ".php": _process_code,
    ".rb": _process_code, ".sh": _process_code, ".bat": _process_code,
    ".ps1": _process_code, ".sql": _process_code, ".yaml": _process_code,
    ".yml": _process_code, ".toml": _process_code, ".ini": _process_code,
}


def file_processor(parameters: dict, player=None, speak=None) -> str:
    """
    Procesador universal de archivos para CYRA.

    Parámetros (en `parameters`):
        file_path   : Ruta completa o nombre del archivo.
        action      : Acción a realizar (extract_text, summarize, info, etc.)
        instruction : Instrucción libre adicional.
        + parámetros específicos por tipo (width, height, column, etc.)
    """
    file_path = parameters.get("file_path") or ""
    action = (parameters.get("action") or "extract_text").lower().strip()

    # Resolver ruta del archivo
    resolved = _resolve_file(file_path)
    if not resolved:
        if file_path:
            fname = os.path.basename(file_path)
            return (
                f"❌ No pude encontrar el archivo '{fname}'.\n"
                f"Buscado en: Descargas, Documentos, Escritorio y OneDrive.\n"
                f"Por favor, indique la ruta completa o arrastre el archivo a la interfaz."
            )
        return (
            "❌ No se proporcionó ninguna ruta de archivo. "
            "Por favor, arrastre el archivo a la interfaz o especifique su ruta."
        )

    # Detectar tipo por extensión
    ext = os.path.splitext(resolved)[1].lower()
    handler = _EXT_MAP.get(ext)

    if handler is None:
        # Intentar como texto plano
        try:
            with open(resolved, "r", encoding="utf-8", errors="replace") as f:
                content = f.read()
            return f"📄 **'{os.path.basename(resolved)}':**\n\n{content[:3000]}"
        except Exception:
            return (
                f"⚠️ El tipo de archivo '{ext}' no está soportado directamente.\n"
                f"Archivo: '{os.path.basename(resolved)}'"
            )

    try:
        result = handler(resolved, action, parameters)
        return result or f"✅ Acción '{action}' completada en '{os.path.basename(resolved)}'."
    except Exception as e:
        return (
            f"❌ Error procesando '{os.path.basename(resolved)}' (acción: '{action}'): {e}\n"
            f"Ruta: {resolved}"
        )
