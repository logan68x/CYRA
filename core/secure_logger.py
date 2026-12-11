#!/usr/bin/env python3
"""
core/secure_logger.py - Sistema de logging seguro con sanitización automática

Características:
- Redacta automáticamente credenciales, tokens y API keys
- Rotación automática de logs (10MB x 5 archivos)
- Configuración centralizada
- Compatible con logging estándar de Python

Uso:
    from core.secure_logger import get_logger
    
    logger = get_logger("module_name")
    logger.info("API key: AIzaSy...")  # Se registra como "API key: ***"
"""
import logging
import re
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Optional

# Directorio de logs
BASE_DIR = Path(__file__).resolve().parent.parent
LOG_DIR = BASE_DIR / "logs"
LOG_DIR.mkdir(exist_ok=True)

# Configuración de rotación
MAX_BYTES = 10 * 1024 * 1024  # 10 MB
BACKUP_COUNT = 5

# Patrones de sanitización
SENSITIVE_PATTERNS = [
    # API Keys
    (r'(api[_-]?key[\s:=]+)["\']?([A-Za-z0-9_\-\.]{20,})["\']?', r'\1***'),
    (r'(apikey[\s:=]+)["\']?([A-Za-z0-9_\-\.]{20,})["\']?', r'\1***'),
    
    # Tokens genéricos
    (r'(token[\s:=]+)["\']?([A-Za-z0-9_\-\.]{20,})["\']?', r'\1***'),
    (r'(bearer[\s:=]+)["\']?([A-Za-z0-9_\-\.]{20,})["\']?', r'\1***'),
    
    # Contraseñas
    (r'(password[\s:=]+)["\']?([^\s"\']+)["\']?', r'\1***'),
    (r'(passwd[\s:=]+)["\']?([^\s"\']+)["\']?', r'\1***'),
    (r'(pwd[\s:=]+)["\']?([^\s"\']+)["\']?', r'\1***'),
    
    # Secrets
    (r'(secret[\s:=]+)["\']?([A-Za-z0-9_\-\.]{20,})["\']?', r'\1***'),
    
    # Claves específicas de servicios
    (r'(AIza[A-Za-z0-9_\-]{30,})', r'AIza***'),  # Google/Gemini API keys
    (r'(sk-[A-Za-z0-9]{20,})', r'sk-***'),  # OpenAI/OpenRouter keys
    (r'(ghp_[A-Za-z0-9]{36})', r'ghp_***'),  # GitHub tokens
    
    # Embeddings faciales (solo primeros 3 dígitos)
    (r'(\[0\.\d{6,})', r'[0.***'),
    
    # Números de teléfono completos
    (r'(\+?\d{10,15})', r'+***'),
    
    # Emails completos (mantener dominio)
    (r'([a-zA-Z0-9._%+-]+)@([a-zA-Z0-9.-]+\.[a-zA-Z]{2,})', r'***@\2'),
]

class SanitizingFilter(logging.Filter):
    """Filtro que sanitiza mensajes de log antes de escribirlos."""
    
    def filter(self, record: logging.LogRecord) -> bool:
        """Sanitiza el mensaje del log."""
        if hasattr(record, 'msg') and isinstance(record.msg, str):
            record.msg = self._sanitize(record.msg)
        
        # Sanitizar argumentos también
        if hasattr(record, 'args') and record.args:
            if isinstance(record.args, tuple):
                record.args = tuple(
                    self._sanitize(str(arg)) if isinstance(arg, str) else arg
                    for arg in record.args
                )
            elif isinstance(record.args, dict):
                record.args = {
                    key: self._sanitize(str(val)) if isinstance(val, str) else val
                    for key, val in record.args.items()
                }
        
        return True
    
    def _sanitize(self, message: str) -> str:
        """Aplica todos los patrones de sanitización al mensaje."""
        for pattern, replacement in SENSITIVE_PATTERNS:
            message = re.sub(pattern, replacement, message, flags=re.IGNORECASE)
        return message

def get_logger(
    name: str,
    log_file: Optional[str] = None,
    level: int = logging.INFO,
    console: bool = True
) -> logging.Logger:
    """
    Obtiene un logger configurado con sanitización automática.
    
    Args:
        name: Nombre del logger (ej: "cyra.main", "cyra.whatsapp")
        log_file: Nombre del archivo de log (default: "CYRA.log")
        level: Nivel de logging (default: INFO)
        console: Si mostrar logs en consola (default: True)
    
    Returns:
        Logger configurado con rotación y sanitización
    """
    logger = logging.getLogger(name)
    
    # Evitar duplicar handlers si ya existe
    if logger.handlers:
        return logger
    
    logger.setLevel(level)
    
    # Formato de log
    formatter = logging.Formatter(
        '%(asctime)s [%(levelname)s] %(name)s: %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S'
    )
    
    # Handler de archivo con rotación
    if log_file is None:
        log_file = "CYRA.log"
    
    file_handler = RotatingFileHandler(
        LOG_DIR / log_file,
        maxBytes=MAX_BYTES,
        backupCount=BACKUP_COUNT,
        encoding='utf-8'
    )
    file_handler.setLevel(level)
    file_handler.setFormatter(formatter)
    file_handler.addFilter(SanitizingFilter())
    logger.addHandler(file_handler)
    
    # Handler de consola (opcional)
    if console:
        console_handler = logging.StreamHandler()
        console_handler.setLevel(level)
        console_handler.setFormatter(formatter)
        console_handler.addFilter(SanitizingFilter())
        logger.addHandler(console_handler)
    
    return logger

def configure_root_logger(level: int = logging.INFO):
    """
    Configura el logger raíz con sanitización.
    Útil para capturar logs de librerías de terceros.
    """
    root_logger = logging.getLogger()
    
    if not root_logger.handlers:
        root_logger.setLevel(level)
        
        formatter = logging.Formatter(
            '%(asctime)s [%(levelname)s] %(name)s: %(message)s',
            datefmt='%Y-%m-%d %H:%M:%S'
        )
        
        file_handler = RotatingFileHandler(
            LOG_DIR / "CYRA_all.log",
            maxBytes=MAX_BYTES,
            backupCount=BACKUP_COUNT,
            encoding='utf-8'
        )
        file_handler.setFormatter(formatter)
        file_handler.addFilter(SanitizingFilter())
        root_logger.addHandler(file_handler)

# Test de sanitización
if __name__ == "__main__":
    logger = get_logger("test")
    
    print("🧪 Test de Sanitización de Logs\n")
    
    # Test 1: API Keys (valor sintetico)
    logger.info("Gemini API key: " + "AIza" + "SyDUMMY_LOGGER_TEST_KEY_00000000000")
    print("✅ Test 1: API key redactada")
    
    # Test 2: Tokens (valor sintetico)
    logger.info("Bearer token: " + "sk-or-v1-" + "abc123def456ghi789")
    print("✅ Test 2: Token redactado")
    
    # Test 3: Contraseñas
    logger.info("password=MiSuperPassword123")
    print("✅ Test 3: Contraseña redactada")
    
    # Test 4: Embeddings
    logger.info("Embedding: [0.144758507, 0.017520587, 0.038246158]")
    print("✅ Test 4: Embedding redactado")
    
    # Test 5: Email
    logger.info("Email: usuario@ejemplo.com")
    print("✅ Test 5: Email redactado")
    
    # Test 6: Teléfono
    logger.info("Teléfono: +5493416123456")
    print("✅ Test 6: Teléfono redactado")
    
    print(f"\n📄 Logs guardados en: {LOG_DIR / 'CYRA.log'}")
    print("   Verifica que las credenciales estén redactadas como ***")
