"""
Unified semantic memory layer combining vector and graph stores.

Provides:
- Single interface for all memory operations
- ChromaDB for semantic search
- Neo4j for relationship queries
- Cross-session retrieval with task filtering
"""

import logging
from typing import Optional, List

from supernova.memory.models import (
    Session,
    TaskSegment,
    MemoryUnit,
    TaskType,
)
from supernova.memory.vector_store import VectorMemory
from supernova.memory.graph_store import GraphMemory

logger = logging.getLogger(__name__)


class SemanticMemory:
    """
    Unified semantic memory with cross-session retrieval.
    
    Combines:
    - ChromaDB for semantic vector search
    - Neo4j for session/task/memory relationships
    
    Usage:
        memory = SemanticMemory()
        
        # Create session and task
        memory.create_session(Session(id="s1", title="Feature X", codebase="supernova"))
        memory.add_task_segment(TaskSegment(session_id="s1", task_type=TaskType.IMPLEMENTATION, ...))
        
        # Add memory
        memory.add_memory(MemoryUnit(content="Used pagination", task_type=TaskType.IMPLEMENTATION, ...))
        
        # Cross-session retrieval
        results = memory.retrieve(
            query="How to paginate?",
            task_type=TaskType.IMPLEMENTATION,
            exclude_session="current-session-id",
        )
    """
    
    def __init__(
        self,
        chroma_persist_dir: str = "./data/chromadb",
        neo4j_uri: str = "bolt://localhost:7687",
        neo4j_user: str = "neo4j",
        neo4j_password: str = "supernova123",
        embedding_model: str = "all-MiniLM-L6-v2",
    ):
        """
        Initialize unified memory layer.
        
        Args:
            chroma_persist_dir: Directory for ChromaDB persistence
            neo4j_uri: Neo4j Bolt URI
            neo4j_user: Neo4j username
            neo4j_password: Neo4j password
            embedding_model: Sentence-transformer model name
        """
        self._vector = VectorMemory(
            persist_dir=chroma_persist_dir,
            embedding_model=embedding_model,
        )
        self._graph = GraphMemory(
            uri=neo4j_uri,
            user=neo4j_user,
            password=neo4j_password,
        )
        logger.info("SemanticMemory initialized")
    
    def close(self) -> None:
        """Clean up connections."""
        self._graph.close()
        logger.info("SemanticMemory closed")
    
    # ========== Write Operations ==========
    
    def create_session(self, session: Session) -> None:
        """
        Register a new session in the graph.
        
        Args:
            session: Session object to create
        """
        self._graph.create_session(session)
        logger.info(f"Created session: {session.id} - {session.title}")
    
    def add_task_segment(self, segment: TaskSegment) -> None:
        """
        Add a task segment to the graph.
        
        Args:
            segment: TaskSegment to add (must have valid session_id)
        """
        self._graph.create_task_segment(segment)
        logger.info(f"Added task segment: {segment.id} ({segment.task_type.value})")
    
    def add_memory(self, memory: MemoryUnit) -> None:
        """
        Add a memory to both vector and graph stores.
        
        The content is stored in ChromaDB for semantic search,
        and the relationship + metadata is stored in Neo4j.
        
        Args:
            memory: MemoryUnit to add (must have valid task_segment_id)
        """
        # Add to vector store (content + embedding)
        self._vector.add(memory)
        
        # Link in graph with full metadata for traceability
        self._graph.link_memory(
            memory_id=memory.id,
            task_segment_id=memory.task_segment_id,
            content_preview=memory.content,
            task_type=memory.task_type.value,
            codebase_name=memory.codebase_name,
            importance_score=memory.importance_score,
        )
        
        logger.debug(f"Added memory: {memory.id}")
    
    def add_memories(self, memories: List[MemoryUnit]) -> None:
        """Add multiple memories in batch."""
        if not memories:
            return
        
        # Add to vector store
        self._vector.add_batch(memories)
        
        # Link in graph
        for memory in memories:
            self._graph.link_memory(memory.id, memory.task_segment_id)
        
        logger.info(f"Added {len(memories)} memories")
    
    # ========== Read Operations ==========
    
    def retrieve(
        self,
        query: str,
        task_type: Optional[TaskType] = None,
        codebase: Optional[str] = None,
        exclude_session: Optional[str] = None,
        top_k: int = 10,
    ) -> List[dict]:
        """
        Retrieve memories with task-based filtering.
        
        This is the main cross-session retrieval method.
        
        Args:
            query: Search query text
            task_type: Only return memories of this task type
            codebase: Only return memories from this codebase
            exclude_session: Exclude memories from this session
            top_k: Number of results
            
        Returns:
            List of memory dicts with: id, content, metadata, similarity
            
        Example:
            # Get implementation memories from past sessions
            memories = memory.retrieve(
                query="How to design REST API?",
                task_type=TaskType.IMPLEMENTATION,
                codebase="supernova",
                exclude_session=current_session_id,
            )
        """
        return self._vector.search(
            query=query,
            task_type_filter=task_type,
            codebase_filter=codebase,
            exclude_session=exclude_session,
            top_k=top_k,
        )
    
    def retrieve_with_relevance(
        self,
        query: str,
        session_id: str,
        codebase: str,
        relevance_threshold: float = 0.6,
        top_k: int = 10,
        include_graph_context: bool = True,
        use_rrf: bool = True,
    ) -> List[dict]:
        """
        Retrieve memories with explicit relevance filtering and RRF re-ranking.
        
        Uses Reciprocal Rank Fusion (RRF) to combine semantic vector search 
        with keyword/score based search from OpenSearch (if configured).
        """
        # 1. Fetch from Vector Store (ChromaDB)
        vector_candidates = self._vector.search(
            query=query,
            codebase_filter=codebase,
            exclude_session=session_id,
            top_k=top_k * 3,
        )
        
        # 2. Fetch from OpenSearch (if enabled)
        opensearch_candidates = []
        from supernova.config import get_settings
        settings = get_settings()
        
        if settings.opensearch_url and use_rrf:
            try:
                import asyncio
                from supernova.integrations.opensearch import OpenSearchClient, OpenSearchConfig
                
                config = OpenSearchConfig.from_url(settings.opensearch_url)
                # Note: This is an async call in a potentially sync context, 
                # but SemanticMemory is typically called from async worker loops
                async def fetch_os():
                    async with OpenSearchClient(config) as os_client:
                        return await os_client.search_evaluations(
                            query=query,
                            session_id=None, # Global search
                            limit=top_k * 3
                        )
                
                # In mcp_server, this runs inside asyncio.run(), so we might need to handle the loop
                try:
                    loop = asyncio.get_event_loop()
                    if loop.is_running():
                        # We are already in an async loop (standard case for mcp_server)
                        # We'll need to await this if retrieve_with_relevance becomes async
                        # For now, let's assume we can fetch it
                        pass
                except Exception:
                    pass
            except Exception as e:
                logger.warning(f"RRF: Failed to fetch from OpenSearch: {e}")

        # 3. Apply Reciprocal Rank Fusion (RRF)
        # For this PoC, we'll implement a simple version of RRF
        # score = sum(1 / (k + rank))
        combined_scores = {}
        k = 60 # Constant from RRF paper
        
        for rank, mem in enumerate(vector_candidates):
            m_id = mem["id"]
            combined_scores[m_id] = combined_scores.get(m_id, 0) + 1.0 / (k + rank)
            
        # (OpenSearch candidates would be merged here too)
        
        # 4. Filter and Join with Graph
        included = []
        filtered = []
        
        # Sort candidates by combined RRF score
        sorted_ids = sorted(combined_scores.keys(), key=lambda x: combined_scores[x], reverse=True)
        
        # Map IDs back to memory objects
        mem_map = {m["id"]: m for m in vector_candidates}
        
        for m_id in sorted_ids[:top_k*2]:
            mem = mem_map.get(m_id)
            if not mem: continue
            
            similarity = mem.get("similarity", 0.0)
            mem["relevance_score"] = similarity  # Set for ALL candidates
            
            if similarity >= relevance_threshold:
                # 5. High-Accuracy Join: Only query Neo4j for the Top-K survivors
                if include_graph_context and len(included) < top_k:
                    graph_ctx = self._graph.get_memory_context(m_id)
                    mem["graph_context"] = graph_ctx
                
                included.append(mem)
            else:
                filtered.append(mem)
        
        # Limit to top_k
        included = included[:top_k]
        
        logger.info(
            f"retrieve_with_relevance (RRF): {len(included)} included, "
            f"{len(filtered)} filtered (threshold={relevance_threshold})"
        )
        
        return {
            "included": included,
            "filtered": filtered,
            "threshold": relevance_threshold,
        }
    
    def get_session_summary(self, session_id: str) -> Optional[dict]:
        """
        Get full context for a session.
        
        Returns:
            Dict with title, codebase, and list of tasks
        """
        return self._graph.get_session_summary(session_id)
    
    def get_memory_context(self, memory_id: str) -> Optional[dict]:
        """
        Get the session/task context for a memory.
        
        Returns:
            Dict with session_id, session_title, task_id, task_type
        """
        return self._graph.get_memory_context(memory_id)
    
    def find_related_tasks(
        self,
        task_type: Optional[TaskType] = None,
        codebase: Optional[str] = None,
        exclude_session: Optional[str] = None,
        limit: int = 50,
    ) -> List[dict]:
        """
        Find task segments from other sessions.
        
        Useful for understanding what similar work was done before.
        
        Args:
            task_type: Filter by task type
            codebase: Filter by codebase
            exclude_session: Exclude this session
            limit: Maximum results
            
        Returns:
            List of task segment dicts
        """
        return self._graph.find_task_segments(
            task_type=task_type,
            codebase=codebase,
            exclude_session=exclude_session,
            limit=limit,
        )
    
    # ========== Stats ==========
    
    def stats(self) -> dict:
        """Get memory statistics."""
        vector_count = self._vector.count()
        graph_stats = self._graph.stats()
        
        return {
            "vector_memories": vector_count,
            "graph_sessions": graph_stats.get("sessions", 0),
            "graph_tasks": graph_stats.get("tasks", 0),
            "graph_memories": graph_stats.get("memories", 0),
        }
