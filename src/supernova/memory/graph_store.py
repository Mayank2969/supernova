"""
Neo4j graph store for session/task/memory relationships.

Provides:
- Session -> TaskSegment -> Memory graph structure
- Relationship queries for cross-session discovery
- Task segment filtering by type/codebase
"""

import logging
from typing import Optional, List

from supernova.memory.models import Session, TaskSegment, TaskType

logger = logging.getLogger(__name__)


class GraphMemory:
    """
    Neo4j-backed graph for session/task/memory relationships.
    
    Graph Structure:
        (Session)-[:CONTAINS]->(TaskSegment)-[:CONTAINS]->(Memory)
        (Memory)-[:RELATES_TO]->(Memory)  # Optional cross-references
    
    Usage:
        graph = GraphMemory(uri="bolt://localhost:7687")
        graph.create_session(Session(id="s1", title="Feature X", codebase="supernova"))
        graph.create_task_segment(TaskSegment(...))
        graph.link_memory(memory_id="m1", task_segment_id="t1")
    """
    
    def __init__(
        self,
        uri: str = "bolt://localhost:7687",
        user: str = "neo4j",
        password: str = "supernova123",
    ):
        """
        Initialize Neo4j connection.
        
        Args:
            uri: Neo4j Bolt URI
            user: Username
            password: Password
        """
        self._uri = uri
        self._user = user
        self._password = password
        
        # Lazy initialization
        self._driver = None
    
    def _ensure_connected(self) -> None:
        """Lazy initialize Neo4j driver."""
        if self._driver is not None:
            return
        
        try:
            from neo4j import GraphDatabase
        except ImportError:
            raise ImportError(
                "neo4j is required. Install with: pip install 'supernova-logger[memory]'"
            )
        
        self._driver = GraphDatabase.driver(
            self._uri,
            auth=(self._user, self._password),
        )
        
        # Test connection and init schema
        self._init_schema()
        logger.info(f"GraphMemory connected to Neo4j at {self._uri}")
    
    def _init_schema(self) -> None:
        """Create indexes and constraints."""
        with self._driver.session() as session:
            # Constraints for unique IDs
            session.run(
                "CREATE CONSTRAINT session_id IF NOT EXISTS "
                "FOR (s:Session) REQUIRE s.id IS UNIQUE"
            )
            session.run(
                "CREATE CONSTRAINT task_segment_id IF NOT EXISTS "
                "FOR (t:TaskSegment) REQUIRE t.id IS UNIQUE"
            )
            session.run(
                "CREATE CONSTRAINT memory_id IF NOT EXISTS "
                "FOR (m:Memory) REQUIRE m.id IS UNIQUE"
            )
            
            # Index for task_type queries
            session.run(
                "CREATE INDEX task_type_idx IF NOT EXISTS "
                "FOR (t:TaskSegment) ON (t.task_type)"
            )
            
            # Index for codebase queries
            session.run(
                "CREATE INDEX codebase_idx IF NOT EXISTS "
                "FOR (s:Session) ON (s.codebase_name)"
            )
        
        logger.debug("Neo4j schema initialized")
    
    def close(self) -> None:
        """Close the driver connection."""
        if self._driver:
            self._driver.close()
            self._driver = None
            logger.info("GraphMemory connection closed")
    
    # ========== Session Operations ==========
    
    def create_session(self, session: Session) -> None:
        """
        Create or update a session node.
        
        Args:
            session: Session object to create
        """
        self._ensure_connected()
        
        with self._driver.session() as db_session:
            db_session.run(
                """
                MERGE (s:Session {id: $id})
                SET s.title = $title,
                    s.codebase_name = $codebase_name,
                    s.created_at = $created_at
                """,
                **session.to_neo4j_properties(),
            )
        logger.debug(f"Created session {session.id}")
    
    def get_session(self, session_id: str) -> Optional[dict]:
        """Get session by ID."""
        self._ensure_connected()
        
        with self._driver.session() as db_session:
            result = db_session.run(
                "MATCH (s:Session {id: $id}) RETURN s",
                id=session_id,
            )
            record = result.single()
            if record:
                return dict(record["s"])
        return None
    
    # ========== Task Segment Operations ==========
    
    def create_task_segment(self, segment: TaskSegment) -> None:
        """
        Create a task segment and link to session.
        
        Args:
            segment: TaskSegment object to create
        """
        self._ensure_connected()
        
        with self._driver.session() as db_session:
            db_session.run(
                """
                MATCH (s:Session {id: $session_id})
                MERGE (t:TaskSegment {id: $id})
                SET t.task_type = $task_type,
                    t.summary = $summary,
                    t.start_turn = $start_turn,
                    t.end_turn = $end_turn,
                    t.outcome = $outcome,
                    t.created_at = $created_at
                MERGE (s)-[:CONTAINS]->(t)
                """,
                session_id=segment.session_id,
                **segment.to_neo4j_properties(),
            )
        logger.debug(f"Created task segment {segment.id} ({segment.task_type.value})")
    
    def find_task_segments(
        self,
        task_type: Optional[TaskType] = None,
        codebase: Optional[str] = None,
        exclude_session: Optional[str] = None,
        limit: int = 100,
    ) -> List[dict]:
        """
        Find task segments matching criteria.
        
        Args:
            task_type: Filter by task type
            codebase: Filter by codebase name
            exclude_session: Exclude this session (for cross-session queries)
            limit: Maximum results
            
        Returns:
            List of task segment dictionaries
        """
        self._ensure_connected()
        
        # Build query dynamically
        query = "MATCH (s:Session)-[:CONTAINS]->(t:TaskSegment) WHERE 1=1"
        params = {"limit": limit}
        
        if task_type:
            query += " AND t.task_type = $task_type"
            params["task_type"] = task_type.value
        
        if codebase:
            query += " AND s.codebase_name = $codebase"
            params["codebase"] = codebase
        
        if exclude_session:
            query += " AND s.id <> $exclude_session"
            params["exclude_session"] = exclude_session
        
        query += " RETURN t, s.id as session_id LIMIT $limit"
        
        with self._driver.session() as db_session:
            result = db_session.run(query, **params)
            segments = []
            for record in result:
                seg_dict = dict(record["t"])
                seg_dict["session_id"] = record["session_id"]
                segments.append(seg_dict)
            return segments
    
    # ========== Memory Linking ==========
    
    def link_memory(
        self, 
        memory_id: str, 
        task_segment_id: str,
        content_preview: str = "",
        task_type: str = "",
        codebase_name: str = "",
        importance_score: float = 0.5,
    ) -> None:
        """
        Link a memory to its task segment with metadata for traceability.
        
        Full content is in ChromaDB; Neo4j stores metadata for visibility.
        
        Args:
            memory_id: Memory ID (same as in ChromaDB)
            task_segment_id: Task segment to link to
            content_preview: First 200 chars of content for visibility
            task_type: Task type (implementation, debugging, etc.)
            codebase_name: Codebase name
            importance_score: Importance score (0-1)
        """
        self._ensure_connected()
        
        with self._driver.session() as db_session:
            db_session.run(
                """
                MATCH (t:TaskSegment {id: $task_id})
                MERGE (m:Memory {id: $mem_id})
                SET m.content_preview = $preview,
                    m.task_type = $task_type,
                    m.codebase_name = $codebase,
                    m.importance_score = $importance,
                    m.created_at = datetime()
                MERGE (t)-[:CONTAINS]->(m)
                """,
                task_id=task_segment_id,
                mem_id=memory_id,
                preview=content_preview[:200] if content_preview else "",
                task_type=task_type,
                codebase=codebase_name,
                importance=importance_score,
            )
        logger.debug(f"Linked memory {memory_id} to task {task_segment_id}")
    
    def link_memories(self, source_id: str, target_id: str, relation: str = "RELATES_TO") -> None:
        """
        Create a relationship between two memories.
        
        Args:
            source_id: Source memory ID
            target_id: Target memory ID
            relation: Relationship type (default: RELATES_TO)
        """
        self._ensure_connected()
        
        with self._driver.session() as db_session:
            db_session.run(
                f"""
                MATCH (m1:Memory {{id: $source_id}})
                MATCH (m2:Memory {{id: $target_id}})
                MERGE (m1)-[:{relation}]->(m2)
                """,
                source_id=source_id,
                target_id=target_id,
            )
        logger.debug(f"Linked memory {source_id} -{relation}-> {target_id}")
    
    # ========== Query Operations ==========
    
    def get_session_summary(self, session_id: str) -> Optional[dict]:
        """
        Get summary of a session with task breakdown.
        
        Returns:
            Dict with title, codebase, and list of tasks with memory counts
        """
        self._ensure_connected()
        
        with self._driver.session() as db_session:
            result = db_session.run(
                """
                MATCH (s:Session {id: $id})
                OPTIONAL MATCH (s)-[:CONTAINS]->(t:TaskSegment)
                OPTIONAL MATCH (t)-[:CONTAINS]->(m:Memory)
                WITH s, t, count(m) as mem_count
                RETURN s.title as title,
                       s.codebase_name as codebase,
                       collect(DISTINCT {
                           id: t.id,
                           type: t.task_type,
                           summary: t.summary,
                           memory_count: mem_count
                       }) as tasks
                """,
                id=session_id,
            )
            
            record = result.single()
            if record:
                return {
                    "title": record["title"],
                    "codebase": record["codebase"],
                    "tasks": record["tasks"],
                }
        return None
    
    def get_memory_context(self, memory_id: str) -> Optional[dict]:
        """
        Get the context (session, task) for a memory.
        
        Returns:
            Dict with session_id, session_title, task_id, task_type
        """
        self._ensure_connected()
        
        with self._driver.session() as db_session:
            result = db_session.run(
                """
                MATCH (s:Session)-[:CONTAINS]->(t:TaskSegment)-[:CONTAINS]->(m:Memory {id: $id})
                RETURN s.id as session_id,
                       s.title as session_title,
                       t.id as task_id,
                       t.task_type as task_type
                """,
                id=memory_id,
            )
            
            record = result.single()
            if record:
                return dict(record)
        return None
    
    # ========== Cross-Session Discovery ==========
    
    def find_related_sessions(
        self,
        session_id: str,
        codebase: str,
        max_hops: int = 2,
        limit: int = 10,
    ) -> List[dict]:
        """
        Find sessions related via shared task types, files, or memory links.
        
        Uses graph traversal to discover relationships:
        - Same task_type in same codebase
        - Shared files_modified (future)
        - Memory RELATES_TO links (future)
        
        Args:
            session_id: Current session ID to find relations for
            codebase: Codebase name for filtering
            max_hops: Maximum relationship hops (default 2)
            limit: Maximum results
            
        Returns:
            List of related session dicts with relationship info
        """
        self._ensure_connected()
        
        with self._driver.session() as db_session:
            # Find sessions with matching task types in the same codebase
            result = db_session.run(
                """
                MATCH (s1:Session {id: $session_id})-[:CONTAINS]->(t1:TaskSegment)
                MATCH (s2:Session)-[:CONTAINS]->(t2:TaskSegment)
                WHERE s2.id <> $session_id 
                  AND s2.codebase_name = $codebase
                  AND t1.task_type = t2.task_type
                WITH s2, 
                     collect(DISTINCT t2.task_type) as shared_task_types,
                     count(DISTINCT t2) as task_count
                RETURN s2.id as session_id,
                       s2.title as session_title,
                       s2.codebase_name as codebase,
                       shared_task_types,
                       task_count,
                       1.0 * task_count / 5 as relevance_boost
                ORDER BY task_count DESC
                LIMIT $limit
                """,
                session_id=session_id,
                codebase=codebase,
                limit=limit,
            )
            
            sessions = []
            for record in result:
                sessions.append({
                    "session_id": record["session_id"],
                    "session_title": record["session_title"],
                    "codebase": record["codebase"],
                    "shared_task_types": record["shared_task_types"],
                    "task_count": record["task_count"],
                    "relevance_boost": min(record["relevance_boost"], 0.2),  # Cap at 0.2
                })
            
            logger.debug(f"Found {len(sessions)} related sessions for {session_id}")
            return sessions
    
    def get_session_task_types(self, session_id: str) -> List[str]:
        """
        Get all task types used in a session.
        
        Args:
            session_id: Session ID
            
        Returns:
            List of task type strings
        """
        self._ensure_connected()
        
        with self._driver.session() as db_session:
            result = db_session.run(
                """
                MATCH (s:Session {id: $id})-[:CONTAINS]->(t:TaskSegment)
                RETURN collect(DISTINCT t.task_type) as task_types
                """,
                id=session_id,
            )
            record = result.single()
            if record:
                return record["task_types"] or []
        return []
    
    # ========== Stats ==========
    
    def stats(self) -> dict:
        """Get graph statistics."""
        self._ensure_connected()
        
        with self._driver.session() as db_session:
            result = db_session.run(
                """
                MATCH (s:Session) WITH count(s) as sessions
                MATCH (t:TaskSegment) WITH sessions, count(t) as tasks
                MATCH (m:Memory) WITH sessions, tasks, count(m) as memories
                RETURN sessions, tasks, memories
                """
            )
            record = result.single()
            if record:
                return dict(record)
        return {"sessions": 0, "tasks": 0, "memories": 0}
