import os
import subprocess
import mammoth
from docx import Document
from reportlab.lib.pagesizes import letter
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, PageBreak
from reportlab.lib.styles import getSampleStyleSheet
import time

def create_and_show_document(parameters: dict, player=None):
    title = parameters.get("title", "Documento")
    content = parameters.get("content", "Contenido vacío")
    action = parameters.get("action", "pdf")
    
    timestamp = int(time.time())
    file_path = os.path.join(os.path.expanduser("~"), "Desktop", f"{title}_{timestamp}.{action}")

    try:
        if action == "pdf":
            doc = SimpleDocTemplate(file_path, pagesize=letter)
            styles = getSampleStyleSheet()
            story = []
            
            # Título y contenido simple para demostración
            story.append(Paragraph(title, styles['Title']))
            story.append(Spacer(1, 12))
            
            # Simplificar el contenido para que sea manejable en el documento
            story.append(Paragraph(content.replace('\n', '<br/>'), styles['Normal']))
            
            doc.build(story)
        elif action == "word":
            document = Document()
            document.add_heading(title, 0)
            document.add_paragraph(content)
            document.save(file_path)
        
        # Abrir el archivo automáticamente
        if os.name == 'nt':
            os.startfile(file_path)
        else:
            subprocess.run(['xdg-open', file_path] if os.uname()[0] != 'Darwin' else ['open', file_path])
        
        return f"Documento '{title}' creado y abierto en: {file_path}"
    except Exception as e:
        return f"Error al crear o abrir el documento: {e}"