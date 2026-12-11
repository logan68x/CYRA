# -*- coding: utf-8 -*-
"""
document_generator.py — Generador de documentos Word (.docx) para los Agentes de CYRA.
Permite que agentes como Adam (Marketing) o Bog (Ciberseguridad) exporten reportes,
propuestas y listas de verificación a formato Word (.docx).
"""

import os
from pathlib import Path
from datetime import datetime

BASE_DIR = Path(__file__).resolve().parent.parent
DOC_DIR = BASE_DIR / "doc"


def _ensure_doc_dir():
    DOC_DIR.mkdir(parents=True, exist_ok=True)


def generate_agent_docx(agent_name: str, title: str, subtitle: str, content: str, filename: str = None) -> dict:
    """
    Genera un documento Word (.docx) estilizado con el contenido creado por el agente.
    Returns: {"success": True, "path": ".../doc/archivo.docx", "filename": "archivo.docx"}
    """
    _ensure_doc_dir()

    if not filename:
        safe_title = "".join(c for c in title if c.isalnum() or c in (" ", "_", "-")).strip().replace(" ", "_")
        filename = f"{agent_name.lower()}_{safe_title}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.docx"

    if not filename.endswith(".docx"):
        filename += ".docx"

    file_path = DOC_DIR / filename

    try:
        import docx
        from docx.shared import Inches, Pt, RGBColor
        from docx.enum.text import WD_ALIGN_PARAGRAPH
        from docx.enum.table import WD_TABLE_ALIGNMENT

        doc = docx.Document()

        # Configurar márgenes
        sections = doc.sections
        for section in sections:
            section.top_margin = Inches(1)
            section.bottom_margin = Inches(1)
            section.left_margin = Inches(1)
            section.right_margin = Inches(1)

        # Encabezado principal
        title_p = doc.add_paragraph()
        title_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        title_run = title_p.add_run(title)
        title_run.font.name = 'Calibri'
        title_run.font.size = Pt(24)
        title_run.font.bold = True
        title_run.font.color.rgb = RGBColor(14, 165, 233)  # CYRA Blue (#0ea5e9)

        # Subtítulo
        if subtitle:
            sub_p = doc.add_paragraph()
            sub_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            sub_run = sub_p.add_run(subtitle)
            sub_run.font.name = 'Calibri'
            sub_run.font.size = Pt(13)
            sub_run.font.italic = True
            sub_run.font.color.rgb = RGBColor(100, 116, 139)

        # Línea divisoria
        doc.add_paragraph().add_run("____________________________________________________").font.color.rgb = RGBColor(226, 232, 240)

        # Metadatos del Agente
        meta_p = doc.add_paragraph()
        meta_p.add_run(f"Generado por: ").bold = True
        meta_p.add_run(f"Agente {agent_name.capitalize()} (CYRA Virtual Office)\n")
        meta_p.add_run(f"Fecha: ").bold = True
        meta_p.add_run(f"{datetime.now().strftime('%d/%m/%Y %H:%M:%S')}\n")

        # Contenido principal procesado por párrafos
        lines = content.split("\n")
        for line in lines:
            line_str = line.strip()
            if not line_str:
                continue

            if line_str.startswith("# "):
                h = doc.add_heading(level=1)
                h_run = h.add_run(line_str[2:])
                h_run.font.color.rgb = RGBColor(15, 23, 42)
            elif line_str.startswith("## "):
                h = doc.add_heading(level=2)
                h_run = h.add_run(line_str[3:])
                h_run.font.color.rgb = RGBColor(30, 41, 59)
            elif line_str.startswith("### "):
                h = doc.add_heading(level=3)
                h_run = h.add_run(line_str[4:])
                h_run.font.color.rgb = RGBColor(51, 65, 85)
            elif line_str.startswith("- ") or line_str.startswith("* "):
                p = doc.add_paragraph(style='List Bullet')
                p.add_run(line_str[2:])
            elif line_str.startswith("1. ") or line_str.startswith("2. ") or line_str.startswith("3. "):
                p = doc.add_paragraph(style='List Number')
                p.add_run(line_str[3:])
            else:
                doc.add_paragraph(line_str)

        # Pie de página
        footer = sections[0].footer
        f_p = footer.paragraphs[0]
        f_p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        f_run = f_p.add_run(f"CYRA HQ Virtual Office — Documento Oficial de Agente")
        f_run.font.size = Pt(9)
        f_run.font.color.rgb = RGBColor(148, 163, 184)

        doc.save(file_path)
        return {
            "success": True,
            "path": str(file_path),
            "filename": filename,
            "message": f"Documento Word guardado exitosamente en: doc/{filename}"
        }

    except Exception as e:
        print(f"[document_generator] Error creando docx: {e}")
        return {
            "success": False,
            "error": str(e),
            "path": None
        }
