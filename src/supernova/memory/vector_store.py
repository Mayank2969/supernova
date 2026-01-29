"""
ChromaDB vector store for semantic memory search.

Provides:
- Embedding generation via sentence-transformers
- Persistent vector storage
- Filtered semantic search by task_type, codebase, session
"""

import logging
from pathlib import Path
from typing import Optional, List

from supernova.memory.models import MemoryUnit, TaskType

logger = logging.getLogger(__name__)


class VectorMemory:
    """
    ChromaDB-backed vector memory with task filtering.
    
    Usage:
        memory = VectorMemory(persist_dir="./data/chromadb")
        memory.add(MemoryUnit(content="Used pagination", ...))
        results = memory.search("How to paginate?", task_type=TaskType.IMPLEMENTATION)
    """
    
    def __init__(
        self,
        persist_dir: str = "./data/chromadb",
        embedding_model: str = "all-MiniLM-L6-v2",
        collection_name: str = "supernova_memory",
    ):
        """
        Initialize ChromaDB vector store.
        
        Args:
            persist_dir: Directory for persistent storage
            embedding_model: Sentence-transformer model name
            collection_name: ChromaDB collection name
        """
        self._persist_dir = Path(persist_dir)
        self._embedding_model_name = embedding_model
        self._collection_name = collection_name
        
        # Lazy initialization
        self._client = None
        self._collection = None
        self._embedder = None
    
    def _ensure_initialized(self) -> None:
        """Lazy initialize ChromaDB and embedder."""
        if self._client is not None:
            return
        
        try:
            import chromadb
            from chromadb.config import Settings
        except ImportError:
            raise ImportError(
                "chromadb is required. Install with: pip install 'supernova-logger[memory]'"
            )
        
        # Create directory
        self._persist_dir.mkdir(parents=True, exist_ok=True)
        
        # Initialize ChromaDB
        self._client = chromadb.PersistentClient(
            path=str(self._persist_dir),
            settings=Settings(anonymized_telemetry=False),
        )
        
        # Get or create collection
        self._collection = self._client.get_or_create_collection(
            name=self._collection_name,
            metadata={"hnsw:space": "cosine"},
        )
        
        logger.info(
            f"VectorMemory initialized: {self._collection.count()} items "
            f"in {self._persist_dir}"
        )
    
    def _ensure_embedder(self) -> None:
        """Lazy initialize the embedding model."""
        if self._embedder is not None:
            return
        
        try:
            from sentence_transformers import SentenceTransformer
        except ImportError:
            raise ImportError(
                "sentence-transformers is required. "
                "Install with: pip install 'supernova-logger[memory]'"
            )
        
        self._embedder = SentenceTransformer(self._embedding_model_name)
        logger.info(f"Loaded embedding model: {self._embedding_model_name}")
    
    def _embed(self, text: str) -> List[float]:
        """Generate embedding for text."""
        self._ensure_embedder()
        return self._embedder.encode(text).tolist()
    
    def add(self, memory: MemoryUnit) -> None:
        """
        Add a memory unit to the vector store.
        
        Args:
            memory: MemoryUnit to store
        """
        self._ensure_initialized()
        
        embedding = self._embed(memory.content)
        
        self._collection.add(
            ids=[memory.id],
            embeddings=[embedding],
            documents=[memory.content],
            metadatas=[memory.to_metadata()],
        )
        logger.debug(f"Added memory {memory.id}: {memory.content[:50]}...")
    
    def add_batch(self, memories: List[MemoryUnit]) -> None:
        """Add multiple memories in a batch."""
        self._ensure_initialized()
        
        if not memories:
            return
        
        embeddings = [self._embed(m.content) for m in memories]
        
        self._collection.add(
            ids=[m.id for m in memories],
            embeddings=embeddings,
            documents=[m.content for m in memories],
            metadatas=[m.to_metadata() for m in memories],
        )
        logger.info(f"Added {len(memories)} memories in batch")
    
    def search(
        self,
        query: str,
        task_type_filter: Optional[TaskType] = None,
        codebase_filter: Optional[str] = None,
        exclude_session: Optional[str] = None,
        top_k: int = 10,
    ) -> List[dict]:
        """
        Search memories with semantic similarity + filtering.
        
        Args:
            query: Search query text
            task_type_filter: Only return memories of this task type
            codebase_filter: Only return memories from this codebase
            exclude_session: Exclude memories from this session (for cross-session retrieval)
            top_k: Number of results to return
            
        Returns:
            List of dicts with keys: id, content, metadata, similarity
        """
        self._ensure_initialized()
        
        # Build where filter
        where_conditions = []
        
        if task_type_filter:
            where_conditions.append({
                "task_type": {"$eq": task_type_filter.value}
            })
        
        if codebase_filter:
            where_conditions.append({
                "codebase_name": {"$eq": codebase_filter}
            })
        
        if exclude_session:
            where_conditions.append({
                "session_id": {"$ne": exclude_session}
            })
        
        where = None
        if len(where_conditions) == 1:
            where = where_conditions[0]
        elif len(where_conditions) > 1:
            where = {"$and": where_conditions}
        
        # Query
        results = self._collection.query(
            query_texts=[query],
            n_results=top_k,
            where=where,
            include=["documents", "metadatas", "distances"],
        )
        
        # Format results
        memories = []
        if results["documents"] and results["documents"][0]:
            for i, doc in enumerate(results["documents"][0]):
                memories.append({
                    "id": results["ids"][0][i],
                    "content": doc,
                    "metadata": results["metadatas"][0][i],
                    "similarity": 1 - results["distances"][0][i],  # Distance to similarity
                })
        
        logger.debug(f"Search returned {len(memories)} results for: {query[:50]}...")
        return memories
    
    def delete(self, memory_id: str) -> None:
        """Delete a memory by ID."""
        self._ensure_initialized()
        self._collection.delete(ids=[memory_id])
        logger.debug(f"Deleted memory {memory_id}")
    
    def count(self) -> int:
        """Return total number of memories."""
        self._ensure_initialized()
        return self._collection.count()
    
    def clear(self) -> None:
        """Clear all memories (use with caution!)."""
        self._ensure_initialized()
        # Delete and recreate collection
        self._client.delete_collection(self._collection_name)
        self._collection = self._client.create_collection(
            name=self._collection_name,
            metadata={"hnsw:space": "cosine"},
        )
        logger.warning("Cleared all memories from vector store")
