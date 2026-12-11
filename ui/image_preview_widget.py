"""
ui/image_preview_widget.py — Widget para visualizar imágenes generadas desde ComfyUI.

IMPLEMENTACIÓN:
- Se conecta a ComfyUI Desktop en localhost:8188
- Escucha eventos de generación y actualiza el widget automáticamente
- Muestra imágenes recientes con manejo de estado en tiempo real

REQUISITOS:
- PyQt5 (para interfaz gráfica)
- socket/websocket para comunicación con ComfyUI
"""

import os
import json
from pathlib import Path
from datetime import datetime
from typing import Callable, List

# Importaciones para PyQt5
import sys
from PyQt5.QtWidgets import (
    QFrame, QVBoxLayout, QLabel, QScrollArea, QPushButton,
    QHBoxLayout, QMessageBox, QLineEdit, QTextEdit,
    QWidget, QListWidget, QListWidgetItem,
)
from PyQt5.QtGui import QPixmap, QIcon, QFont
from PyQt5.QtCore import Qt, QTimer, pyqtSignal, QObject, QThread, QSize
# Alias para compatibilidad: thread = QThread (si el código original referenció 'thread')
thread = QThread


class ComfyUIClient(QObject):
    """Cliente asíncrono para conectar con ComfyUI Desktop y recibir eventos."""
    
    image_received = pyqtSignal(str)  # Emite la URL o path de la imagen recibida
    
    def __init__(self, host="127.0.0.1", port=8188, parent=None):
        super().__init__(parent)
        self.host = host
        self.port = port
        self.comfy_url = f"http://{host}:{port}"
        
        # Estado de conexión
        self.connected = False
        
        # Intervalo para verificar eventos
        self.check_timer = QTimer()
        self.check_timer.timeout.connect(self._check_events)
        
    def connect_to_comfyui(self):
        """Conecta con el endpoint de ComfyUI Desktop."""
        try:
            import requests
            response = requests.get(f"{self.comfy_url}", timeout=5)
            if response.status_code == 200:
                self.connected = True
                # Iniciar intervalo para monitorear eventos
                self.check_timer.start(1000)  # Verificar cada segundo
                return True
        except Exception as e:
            print(f"⚠️ Error al conectar con ComfyUI Desktop en localhost:{self.port}: {e}")
        
        self.connected = False
        return False
    
    def _check_events(self):
        """Revisa si hay nuevos eventos o imágenes para mostrar."""
        if not self.connected:
            # Reintentar conexión periódicamente
            self.connect_to_comfyui()
            return
        
        try:
            import requests
            
            # Verificar historial de output (endpoint /queue) con timeout seguro
            response = requests.get(f"{self.comfy_url}/queue", timeout=3)

            if response.status_code == 200:
                payload = response.json() or {}
                queue_data = payload.get("output") or {}
                if not isinstance(queue_data, dict):
                    queue_data = {}

                # Procesar cada output recibido
                for _key, value in queue_data.items():
                    image_paths = self._extract_image_from_output(value)

                    if image_paths:
                        for img_url in image_paths:
                            # Emitir señal con la URL o path de la imagen
                            self.image_received.emit(img_url)
                return
            
        except Exception as e:
            print(f"⚠️ Error al verificar eventos en ComfyUI: {e}")
    
    def _extract_image_from_output(self, output_data):
        """Extrae URLs o paths de imágenes del output de ComfyUI."""
        # Imágenes pueden venir como "images" o "path"/"url" en el output
        image_urls = []
        
        for key, value in output_data.items():
            try:
                output_details = json.loads(value) if isinstance(value, str) else value
                
                # Buscar campos de imagen típicos
                if isinstance(output_details, dict):
                    if "images" in output_details:
                        img_info = output_details["images"]
                        
                        for img_entry in img_info:
                            # ComfyUI envía imágenes en formato base64 o URL/local path
                            if "url" in img_entry or "path" in img_entry:
                                image_urls.append(img_entry.get("url") or img_entry.get("path"))
                    
                    elif "preview" in output_details:
                        # Preview directa de la imagen generada
                        preview_data = output_details["preview"]
                        if isinstance(preview_data, list) and len(preview_data) > 0:
                            image_urls.append(f"{self.comfy_url}/view/?uuid={preview_data[0]['native_hash']}&scale=max")
            
            except (json.JSONDecodeError, TypeError):
                continue
        
        return [url for url in image_urls if url and isinstance(url, str)]


class ImagePreviewWidget(QFrame):
    """Widget de visualización de imágenes generadas."""
    
    def __init__(self, cyra_instance=None, parent=None):
        super().__init__(parent)
        self.cyra = cyra_instance
        
        # Configurar estilo base
        self.setStyleSheet("""
            ImagePreviewWidget { 
                background-color: #1a1a2e;
                border-radius: 10px;
                padding: 5px;
            }
            QLabel.subtitle {
                color: white;
                font-size: 18px;
                font-weight: bold;
                font-family: 'Segoe UI';
                margin-bottom: 15px;
            }
        """)
        
        # Layout principal
        layout = QVBoxLayout(self)
        self.layout().setSpacing(5)
        
        # Título
        title_label = QLabel("🖼️ Imágenes Generadas (ComfyUI)")
        title_label.setStyleSheet("QLabel { color: white; font-size: 18px; margin-bottom: 10px; }")
        layout.addWidget(title_label)
        
        # Scroll area para mostrar imágenes
        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll_area.setStyleSheet("""
            QScrollArea { background-color: transparent; border: none; }
        """)
        
        scroll_content = QWidget()  # Usando QWidget como contenedor
        scroll_layout = QVBoxLayout(scroll_content)
        scroll_layout.setSpacing(10)
        scroll_layout.addStretch()
        
        self.scroll_widget = scroll_content
        
        # Contenedor de imágenes generadas
        self.images_container = QListWidget()
        self.images_container.setObjectName("imagesList")
        self.images_container.setStyleSheet("""
            QListWidget { 
                background-color: transparent; 
                border: none; 
                font-family: 'Segoe UI';
                color: white;
            }
        """)
        
        # Conectar clic en item con apertura
        self.images_container.itemDoubleClicked.connect(self._open_image)
        
        scroll_layout.addWidget(self.images_container)
        scroll_layout.addStretch()
        self.scroll_area.setWidget(scroll_content)
        
        layout.addWidget(self.scroll_area)
        
        # Botón para activar conexión manual
        connect_btn = QPushButton("⚙️ Activar Conexión ComfyUI")
        connect_btn.setObjectName("connectBtn")
        connect_btn.setStyleSheet("""
            QPushButton { 
                background-color: #0f3460; 
                color: white;
                padding: 10px;
                border-radius: 5px;
                font-family: 'Segoe UI';
                font-size: 12px;
            }
            QPushButton:hover { background-color: #e94560; }
        """)
        
        connect_btn.clicked.connect(self._connect_to_comfyui)
        layout.addWidget(connect_btn)
        
        # Inicializar cliente ComfyUI
        self.comfy_client = ComfyUIClient()
        
        # Enlazar señales con recepción de imágenes
        if hasattr(self, 'comfy_client') and self.comfy_client:
            self.comfy_client.image_received.connect(self._on_image_received)
    
    def _connect_to_comfyui(self):
        """Activa conexión manual con ComfyUI Desktop."""
        connected = self.comfy_client.connect_to_comfyui()
        
        if connected:
            QMessageBox.information(
                self, 
                "Conexión Activada",
                "✅ Se ha activado la conexión con ComfyUI Desktop (localhost:8188).\n\nLas imágenes generadas aparecerán automáticamente en el widget después de un momento."
            )
        else:
            QMessageBox.warning(
                self,
                "Conexión Fallida",
                "⚠️ No se pudo establecer conexión con ComfyUI Desktop.\nVerifique que esté ejecutándose en localhost:8188 y tenga los permisos correspondientes."
            )
    
    def _on_image_received(self, image_url):
        """Procesa imágenes recibidas del cliente ComfyUI."""
        try:
            source_ref = str(image_url or "").strip()
            local_path = source_ref[7:] if source_ref.startswith("file://") else source_ref

            # Agregar item a la lista con visualización de preview
            list_item = QListWidgetItem()
            list_item.setData(Qt.UserRole, source_ref)
            list_item.setSizeHint(self._calculate_size_hint())

            # Crear elemento del widget para mostrar imagen
            img_label = QLabel()
            img_label.setStyleSheet("background-color: transparent; border-radius: 5px;")
            img_label.setFixedSize(100, 100)
            if os.path.exists(local_path):
                pixmap = QPixmap(local_path)
                if not pixmap.isNull():
                    pixmap = pixmap.scaled(img_label.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation)
                    img_label.setPixmap(pixmap)
                else:
                    img_label.setText("🖼️")
            else:
                img_label.setText("🌐 Preview")

            # Etiqueta con metadatos (timestamp, etc.)
            meta_label = QLabel(f"🕐 {datetime.now().strftime('%H:%M')}")
            meta_label.setFixedHeight(15)

            # Crear botón de apertura
            open_btn = QPushButton("🔍 Abrir en ComfyUI")
            open_btn.setObjectName("openBtn")
            open_btn.setStyleSheet("""
                QPushButton { 
                    background-color: #0f3460; 
                    color: white;
                    padding: 5px;
                    border-radius: 3px;
                    font-size: 10px;
                }
                QPushButton:hover { background-color: #e94560; }
            """)

            def _open_original():
                self._open_url_or_file(source_ref)

            open_btn.clicked.connect(_open_original)

            # Crear layout para el item
            item_widget = QWidget()
            item_layout = QHBoxLayout(item_widget)
            item_layout.addWidget(img_label)
            item_layout.addStretch()
            item_layout.addWidget(meta_label, alignment=Qt.AlignBottom)
            item_layout.addWidget(open_btn)

            self.images_container.addItem(list_item)
            self.images_container.setItemWidget(list_item, item_widget)
            list_item.setSizeHint(item_widget.sizeHint())

        except Exception as e:
            print(f"❌ Error al mostrar imagen recibida: {e}")

    def _open_url_or_file(self, source_ref: str) -> None:
        import webbrowser
        ref = str(source_ref or "").strip()
        if not ref:
            return
        local_path = ref[7:] if ref.startswith("file://") else ref
        if ref.startswith("http://") or ref.startswith("https://"):
            webbrowser.open(ref)
        elif os.path.exists(local_path):
            try:
                os.startfile(local_path)  # Windows solo
            except Exception:
                webbrowser.open(Path(local_path).resolve().as_uri())

    def _calculate_size_hint(self):
        """Calcula tamaño preferente para el widget de item."""
        height = max(110, self.fontMetrics().boundingRect("A").height() * 4)
        return QSize(260, height)

    def _open_image(self, item):
        """Abre la imagen en su original cuando se hace doble clic."""
        if item is None:
            return
        self._open_url_or_file(item.data(Qt.UserRole) or "")


