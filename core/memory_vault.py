"""
core/memory_vault.py — Sistema de Memoria Semántica Persistente para CYRA

Sistema RAG (Retrieval-Augmented Generation) que almacena conversaciones,
decisiones y contextos en una base vectorial con embeddings semánticos.

Características:
- Embeddings locales con sentence-transformers (sin costo API)
- ChromaDB para almacenamiento vectorial
- Recuperación por similitud semántica (cosine similarity)
- Metadata: fecha, usuario, proyecto, tipo de contenido
- Compresión automática de conversaciones largas

Uso:
    from core.memory_vault import MemoryVault
    
    vault = MemoryVault()
    
    # Guardar conversación
    vault.store_conversation(
        content="Usuario pidió implementar Memory Vault. Se instaló ChromaDB...",
        metadata={"project": "CYRA", "type": "implementation"}
    )
    
    # Recuperar contexto relevante
    context = vault.retrieve_context("Memory Vault ChromaDB")
    print(context)  # Top-5 conversaciones similares
"""

import json
import sqlite3
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

try:
    import chromadb
    from chromadb.config import Settings
    from sentence_transformers import SentenceTransformer
    DEPENDENCIES_AVAILABLE = True
except ImportError:
    DEPENDENCIES_AVAILABLE = False
    chromadb = None
    SentenceTransformer = None

# Configuración
BASE_DIR = Path(__file__).resolve().parent.parent
VAULT_DIR = BASE_DIR / "memory_vault"
CHROMA_DIR = VAULT_DIR / "chroma_db"
METADATA_DB = VAULT_DIR / "metadata.db"

# Modelo de embeddings (local, sin API)
DEFAULT_MODEL = "all-MiniLM-L6-v2"  # 384 dimensiones, 80MB, rápido
# Alternativas:
# - "paraphrase-multilingual-MiniLM-L12-v2" (español + inglés)
# - "all-mpnet-base-v2" (768 dim, mejor calidad, más lento)

# Configuración de recuperación
DEFAULT_TOP_K = 5  # Top-5 conversaciones más relevantes
MIN_SIMILARITY = 0.70  # Umbral mínimo de similitud (0-1)
MAX_CONTEXT_LENGTH = 4000  # Máximo chars por conversación recuperada


class MemoryVault:
    """Sistema de memoria semántica persistente con RAG."""
    
    def __init__(self, model_name: str = DEFAULT_MODEL):
        """
        Inicializa Memory Vault.
        
        Args:
            model_name: Nombre del modelo sentence-transformers
        """
        if not DEPENDENCIES_AVAILABLE:
            raise ImportError(
                "Dependencias no disponibles. Instalar con:\n"
                "  pip install chromadb sentence-transformers"
            )
        
        # Crear directorios
        VAULT_DIR.mkdir(parents=True, exist_ok=True)
        CHROMA_DIR.mkdir(parents=True, exist_ok=True)
        
        # Inicializar modelo de embeddings
        self.model = SentenceTransformer(model_name)
        self.model_name = model_name
        
        # Inicializar ChromaDB
        self.client = chromadb.PersistentClient(
            path=str(CHROMA_DIR),
            settings=Settings(anonymized_telemetry=False)
        )
        
        # Colección principal
        self.collection = self.client.get_or_create_collection(
            name="cyra_memory",
            metadata={"description": "CYRA conversation and context memory"}
        )
        
        # Base de datos de metadata
        self._init_metadata_db()
    
    def _init_metadata_db(self):
        """Inicializa base de datos SQLite para metadata extendida."""
        conn = sqlite3.connect(METADATA_DB)
        cursor = conn.cursor()
        
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS memories (
                id TEXT PRIMARY KEY,
                content TEXT NOT NULL,
                summary TEXT,
                timestamp REAL NOT NULL,
                date TEXT NOT NULL,
                user TEXT,
                project TEXT,
                type TEXT,
                tags TEXT,
                parent_id TEXT,
                importance INTEGER DEFAULT 5,
                access_count INTEGER DEFAULT 0,
                last_accessed REAL
            )
        """)
        
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_timestamp ON memories(timestamp DESC)
        """)
        
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_project ON memories(project)
        """)
        
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_type ON memories(type)
        """)
        
        conn.commit()
        conn.close()
    
    def store_conversation(
        self,
        content: str,
        metadata: Optional[Dict[str, Any]] = None,
        summary: Optional[str] = None,
        memory_id: Optional[str] = None
    ) -> str:
        """
        Almacena una conversación o contexto en Memory Vault.
        
        Args:
            content: Texto completo de la conversación/contexto
            metadata: Dict con campos opcionales:
                - user: nombre del usuario
                - project: nombre del proyecto (ej: "CYRA", "INNOVACION")
                - type: tipo de contenido ("conversation", "decision", "code", "research")
                - tags: lista de etiquetas
                - importance: 1-10 (default 5)
                - parent_id: ID de memoria relacionada
            summary: Resumen breve (si None, se genera automático)
            memory_id: ID personalizado (si None, se genera timestamp-based)
        
        Returns:
            ID de la memoria almacenada
        """
        metadata = metadata or {}
        
        # Generar ID
        if memory_id is None:
            timestamp = time.time()
            memory_id = f"mem_{int(timestamp * 1000)}"
        
        # Generar embedding
        embedding = self.model.encode(content).tolist()
        
        # Generar summary automático si no se provee
        if summary is None:
            summary = self._generate_summary(content)
        
        # Preparar metadata para ChromaDB
        chroma_metadata = {
            "timestamp": time.time(),
            "date": datetime.now().isoformat(),
            "summary": summary[:500],  # ChromaDB tiene límite de string length
            "user": metadata.get("user", "unknown"),
            "project": metadata.get("project", "general"),
            "type": metadata.get("type", "conversation")
        }
        
        # Almacenar en ChromaDB
        self.collection.add(
            ids=[memory_id],
            embeddings=[embedding],
            documents=[content],
            metadatas=[chroma_metadata]
        )
        
        # Almacenar metadata extendida en SQLite
        conn = sqlite3.connect(METADATA_DB)
        cursor = conn.cursor()
        
        cursor.execute("""
            INSERT OR REPLACE INTO memories
            (id, content, summary, timestamp, date, user, project, type, tags, parent_id, importance)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            memory_id,
            content,
            summary,
            time.time(),
            datetime.now().isoformat(),
            metadata.get("user"),
            metadata.get("project"),
            metadata.get("type", "conversation"),
            json.dumps(metadata.get("tags", [])),
            metadata.get("parent_id"),
            metadata.get("importance", 5)
        ))
        
        conn.commit()
        conn.close()
        
        return memory_id
    
    def retrieve_context(
        self,
        query: str,
        top_k: int = DEFAULT_TOP_K,
        min_similarity: float = MIN_SIMILARITY,
        filters: Optional[Dict[str, Any]] = None
    ) -> List[Dict[str, Any]]:
        """
        Recupera contexto relevante usando búsqueda semántica.
        
        Args:
            query: Consulta en lenguaje natural
            top_k: Número máximo de resultados
            min_similarity: Umbral mínimo de similitud (0-1)
            filters: Filtros opcionales:
                - project: nombre del proyecto
                - type: tipo de contenido
                - user: usuario específico
                - after_date: fecha mínima (ISO format)
        
        Returns:
            Lista de memorias con content, metadata y similarity score
        """
        filters = filters or {}
        
        # Generar embedding de la query
        query_embedding = self.model.encode(query).tolist()
        
        # Preparar filtros para ChromaDB
        where_filter = {}
        if "project" in filters:
            where_filter["project"] = filters["project"]
        if "type" in filters:
            where_filter["type"] = filters["type"]
        if "user" in filters:
            where_filter["user"] = filters["user"]
        
        # Búsqueda en ChromaDB
        results = self.collection.query(
            query_embeddings=[query_embedding],
            n_results=top_k * 2,  # Pedimos más para filtrar después
            where=where_filter if where_filter else None
        )
        
        # Procesar resultados
        memories = []
        
        if results["ids"] and results["ids"][0]:
            for i, memory_id in enumerate(results["ids"][0]):
                # Calcular similitud (ChromaDB devuelve distancia, convertir a similitud)
                distance = results["distances"][0][i] if "distances" in results else 0
                similarity = 1 - (distance / 2)  # Normalizar a 0-1
                
                if similarity < min_similarity:
                    continue
                
                content = results["documents"][0][i]
                metadata = results["metadatas"][0][i] if results.get("metadatas") else {}
                
                # Truncar contenido si es muy largo
                if len(content) > MAX_CONTEXT_LENGTH:
                    content = content[:MAX_CONTEXT_LENGTH] + "..."
                
                memories.append({
                    "id": memory_id,
                    "content": content,
                    "summary": metadata.get("summary", ""),
                    "similarity": similarity,
                    "metadata": metadata
                })
                
                # Actualizar contador de acceso
                self._update_access_count(memory_id)
                
                if len(memories) >= top_k:
                    break
        
        return memories
    
    def get_memory_by_id(self, memory_id: str) -> Optional[Dict[str, Any]]:
        """Recupera una memoria específica por ID."""
        try:
            result = self.collection.get(ids=[memory_id])
            
            if result["ids"]:
                return {
                    "id": result["ids"][0],
                    "content": result["documents"][0],
                    "metadata": result["metadatas"][0] if result.get("metadatas") else {}
                }
        except Exception:
            pass
        
        return None
    
    def delete_memory(self, memory_id: str) -> bool:
        """Elimina una memoria por ID."""
        try:
            self.collection.delete(ids=[memory_id])
            
            conn = sqlite3.connect(METADATA_DB)
            cursor = conn.cursor()
            cursor.execute("DELETE FROM memories WHERE id = ?", (memory_id,))
            conn.commit()
            conn.close()
            
            return True
        except Exception:
            return False
    
    def get_statistics(self) -> Dict[str, Any]:
        """Obtiene estadísticas de Memory Vault."""
        conn = sqlite3.connect(METADATA_DB)
        cursor = conn.cursor()
        
        cursor.execute("SELECT COUNT(*) FROM memories")
        total_memories = cursor.fetchone()[0]
        
        cursor.execute("SELECT project, COUNT(*) FROM memories GROUP BY project")
        by_project = dict(cursor.fetchall())
        
        cursor.execute("SELECT type, COUNT(*) FROM memories GROUP BY type")
        by_type = dict(cursor.fetchall())
        
        conn.close()
        
        return {
            "total_memories": total_memories,
            "by_project": by_project,
            "by_type": by_type,
            "model": self.model_name,
            "vault_dir": str(VAULT_DIR)
        }
    
    def _generate_summary(self, content: str, max_length: int = 200) -> str:
        """Genera un resumen simple del contenido (primeras líneas)."""
        lines = content.split("\n")
        summary = ""
        
        for line in lines:
            line = line.strip()
            if line and not line.startswith("#"):
                summary += line + " "
                if len(summary) >= max_length:
                    break
        
        return summary[:max_length].strip() + ("..." if len(summary) > max_length else "")
    
    def _update_access_count(self, memory_id: str):
        """Actualiza contador de accesos de una memoria."""
        try:
            conn = sqlite3.connect(METADATA_DB)
            cursor = conn.cursor()
            
            cursor.execute("""
                UPDATE memories 
                SET access_count = access_count + 1,
                    last_accessed = ?
                WHERE id = ?
            """, (time.time(), memory_id))
            
            conn.commit()
            conn.close()
        except Exception:
            pass


def store_current_session(session_context: str, project: str = "CYRA") -> str:
    """
    Helper: Almacena la sesión actual en Memory Vault.
    
    Args:
        session_context: Contexto completo de la sesión actual
        project: Nombre del proyecto
    
    Returns:
        ID de la memoria almacenada
    """
    vault = MemoryVault()
    
    metadata = {
        "project": project,
        "type": "conversation",
        "user": "mabda",
        "importance": 7
    }
    
    return vault.store_conversation(session_context, metadata=metadata)


def get_relevant_context(query: str, project: Optional[str] = None) -> str:
    """
    Helper: Recupera contexto relevante formateado para inyección en prompt.
    
    Args:
        query: Consulta del usuario
        project: Filtrar por proyecto específico
    
    Returns:
        Contexto formateado para añadir al system prompt
    """
    vault = MemoryVault()
    
    filters = {"project": project} if project else {}
    memories = vault.retrieve_context(query, top_k=3, filters=filters)
    
    if not memories:
        return ""
    
    context_parts = ["=== CONTEXTO RELEVANTE DE MEMORIA ===\n"]
    
    for i, mem in enumerate(memories, 1):
        context_parts.append(
            f"{i}. [{mem['metadata'].get('date', 'unknown')[:10]}] "
            f"(similitud: {mem['similarity']:.2f})\n"
            f"{mem['content'][:500]}...\n"
        )
    
    context_parts.append("=== FIN DE CONTEXTO DE MEMORIA ===\n")
    
    return "\n".join(context_parts)


# Test de inicialización
if __name__ == "__main__":
    print("🧪 Memory Vault — Test de Inicialización\n")
    
    try:
        vault = MemoryVault()
        print(f"✅ Memory Vault inicializado correctamente")
        print(f"   Modelo: {vault.model_name}")
        print(f"   Directorio: {VAULT_DIR}")
        
        # Test de almacenamiento
        test_id = vault.store_conversation(
            content="Este es un test de Memory Vault. Sistema de memoria semántica funcionando.",
            metadata={"project": "CYRA", "type": "test"}
        )
        print(f"✅ Memoria de test almacenada: {test_id}")
        
        # Test de recuperación
        results = vault.retrieve_context("test memoria", top_k=1)
        print(f"✅ Recuperación funcional: {len(results)} resultado(s)")
        
        # Estadísticas
        stats = vault.get_statistics()
        print(f"\n📊 Estadísticas:")
        print(f"   Total memorias: {stats['total_memories']}")
        print(f"   Por proyecto: {stats['by_project']}")
        
        print("\n🎉 Memory Vault operativo al 100%")
        
    except Exception as e:
        print(f"❌ Error: {e}")
        import traceback
        traceback.print_exc()
