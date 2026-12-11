import sys
from PyQt5.QtWidgets import QWidget, QVBoxLayout, QPushButton, QLabel, QLineEdit, QMessageBox
from actions import spotify_control

class SpotifyConfigWidget(QWidget):
    def __init__(self):
        super().__init__()
        self.layout = QVBoxLayout()
        self.label = QLabel("Configuración de Spotify")
        self.layout.addWidget(self.label)

        self.client_id_input = QLineEdit()
        self.client_id_input.setPlaceholderText("Client ID")
        self.layout.addWidget(self.client_id_input)

        self.client_secret_input = QLineEdit()
        self.client_secret_input.setPlaceholderText("Client Secret")
        self.layout.addWidget(self.client_secret_input)

        self.save_button = QPushButton("Guardar y Conectar")
        self.save_button.clicked.connect(self.save_config)
        self.layout.addWidget(self.save_button)
        
        self.setLayout(self.layout)

    def save_config(self):
        client_id = self.client_id_input.text()
        client_secret = self.client_secret_input.text()
        # Aquí se guardaría la configuración en un archivo o base de datos y se intentaría conectar
        # Por ahora, solo mostramos un mensaje simulado
        QMessageBox.information(self, "Configuración", "Configuración de Spotify guardada. Intentando conectar...")

# Nota: La integración real en el sidebar requeriría modificar main.py y la estructura de la UI,
# lo cual es un proceso complejo de auto-edición que excede una simple creación de archivo.
# Este es un widget de configuración simulado.
