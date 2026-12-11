import json
import os
import re
from typing import Dict, Any, Optional
from urllib.parse import urlparse
import requests
from bs4 import BeautifulSoup
from PIL import Image
import io

class OllamaVisionExtractor:
    """
    Clase para simular extracción y análisis de texto/visión usando modelos Ollama locales.
    Simula el comportamiento de una herramienta que procesa contenido web con modelos locales.
    """
    
    def __init__(self, model_name: str = "llama3.2-vision"):
        """
        Inicializa el extractor con un modelo específico.
        
        Args:
            model_name (str): Nombre del modelo Ollama a utilizar
        """
        self.model_name = model_name
        # Simulación de conexión al servidor Ollama local
        self.ollama_base_url = "http://localhost:11434"
        
    def _validate_url(self, url: str) -> bool:
        """
        Valida si la URL es válida.
        
        Args:
            url (str): URL a validar
            
        Returns:
            bool: True si es válida, False en caso contrario
        """
        try:
            result = urlparse(url)
            return all([result.scheme, result.netloc])
        except Exception:
            return False
    
    def _fetch_web_content(self, url: str) -> Dict[str, Any]:
        """
        Simula la obtención del contenido web desde una URL.
        
        Args:
            url (str): URL del sitio web
            
        Returns:
            Dict: Contenido web simulado
        """
        # Validar URL
        if not self._validate_url(url):
            raise ValueError("URL inválida")
            
        # Simulación de descarga de contenido web
        try:
            # En un entorno real, aquí iría una llamada a requests.get()
            # Por ahora simulamos contenido web
            content = {
                "url": url,
                "title": f"Título de la página de {url}",
                "text_content": "Este es un contenido de ejemplo extraído de la página web. Contiene información relevante para el análisis.",
                "images": [
                    {
                        "alt": "Imagen de ejemplo 1",
                        "description": "Descripción de la imagen de ejemplo"
                    },
                    {
                        "alt": "Imagen de ejemplo 2",
                        "description": "Segunda descripción de imagen de ejemplo"
                    }
                ]
            }
            return content
        except Exception as e:
            raise RuntimeError(f"Error al obtener contenido web: {str(e)}")
    
    def _process_vision_analysis(self, content: Dict[str, Any]) -> Dict[str, Any]:
        """
        Simula análisis de visión (imágenes) con modelo Ollama.
        
        Args:
            content (Dict): Contenido web procesado
            
        Returns:
            Dict: Resultados del análisis de visión
        """
        # Simulación de análisis de imágenes con modelo Ollama
        vision_results = {
            "images_analysis": [],
            "summary": "Análisis visual completado. Se identificaron elementos relevantes en las imágenes."
        }
        
        for i, img in enumerate(content.get("images", [])):
            # Simulación de respuesta del modelo Ollama para cada imagen
            analysis = {
                "image_index": i,
                "alt_text": img["alt"],
                "description": img["description"],
                "detected_objects": ["objeto1", "objeto2", "objeto3"],
                "sentiment": "neutral",
                "confidence": 0.85
            }
            vision_results["images_analysis"].append(analysis)
            
        return vision_results
    
    def _process_text_analysis(self, content: Dict[str, Any]) -> Dict[str, Any]:
        """
        Simula análisis de texto con modelo Ollama.
        
        Args:
            content (Dict): Contenido web procesado
            
        Returns:
            Dict: Resultados del análisis de texto
        """
        # Simulación de análisis de texto con modelo Ollama
        text_results = {
            "extracted_text": content["text_content"],
            "key_points": [
                "Punto clave 1: Información importante",
                "Punto clave 2: Detalle relevante",
                "Punto clave 3: Elemento destacado"
            ],
            "summary": "Resumen del contenido web basado en el análisis de texto.",
            "sentiment": "neutral",
            "entities": ["entidad1", "entidad2", "entidad3"]
        }
        
        return text_results
    
    def extract_and_analyze(self, query: str, mode: str = "text", model_name: Optional[str] = None) -> str:
        """
        Método principal para extracción y análisis de contenido web.
        
        Args:
            query (str): URL o contexto de búsqueda
            mode (str): Modo de análisis ("text" o "vision")
            model_name (str, optional): Nombre del modelo Ollama a usar
            
        Returns:
            str: JSON con resultados del análisis
        """
        try:
            # Validar parámetros
            if not isinstance(query, str):
                raise TypeError("El parámetro 'query' debe ser una cadena de texto")
            
            if mode not in ["text", "vision"]:
                raise ValueError("El modo debe ser 'text' o 'vision'")
                
            # Usar modelo especificado o el predeterminado
            model_to_use = model_name or self.model_name
            
            # Simular conexión al servidor Ollama (en producción esto sería una llamada real)
            # print(f"Conectando al modelo Ollama: {model_to_use}") # Evitar prints en sandbox
            
            # Obtener contenido web
            content = self._fetch_web_content(query)
            
            # Procesar según modo
            if mode == "vision":
                results = self._process_vision_analysis(content)
                results["mode"] = "vision"
                results["model_used"] = model_to_use
                
            else:  # text mode
                results = self._process_text_analysis(content)
                results["mode"] = "text"
                results["model_used"] = model_to_use
                
            # Añadir información adicional
            results["query"] = query
            results["timestamp"] = "2023-12-01T10:00:00Z"  # Simulación de timestamp
            
            # Devolver JSON válido
            return json.dumps(results, ensure_ascii=False, indent=2)
            
        except Exception as e:
            # Manejo de errores robusto para sandbox
            error_response = {
                "error": str(e),
                "success": False,
                "mode": mode,
                "model_used": model_name or self.model_name
            }
            return json.dumps(error_response, ensure_ascii=False, indent=2)

def ollama_vision_extract(parameters: dict, player=None) -> str:
    """
    Función principal para la extracción y análisis de contenido web con Ollama.
    Adaptada para ser llamada como herramienta de CYRA.
    """
    query = parameters.get("query", "")
    mode = parameters.get("mode", "text")
    model_name = parameters.get("model_name", "llama3.2-vision")

    extractor = OllamaVisionExtractor(model_name=model_name)
    return extractor.extract_and_analyze(query=query, mode=mode, model_name=model_name)
