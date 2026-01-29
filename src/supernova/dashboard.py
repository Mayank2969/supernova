"""Dashboard API endpoints for Supernova data visualization.

Provides endpoints to view data across all databases:
- S3 (raw logs)
- Neo4j (graph: sessions, tasks, memories)
- ChromaDB (vector embeddings)
- OpenSearch (evaluations)
- PostgreSQL (metrics)
"""

import logging
from typing import Optional, List
from datetime import datetime

from fastapi import APIRouter, Query, HTTPException
from fastapi.responses import HTMLResponse, FileResponse
from pydantic import BaseModel

from supernova.config import get_settings

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


# ========== Response Models ==========

class DatabaseStatus(BaseModel):
    name: str
    status: str  # "connected", "error", "not_configured"
    message: str = ""
    count: int = 0


class StatsResponse(BaseModel):
    databases: List[DatabaseStatus]
    total_sessions: int = 0
    total_tasks: int = 0
    total_memories: int = 0
    total_evaluations: int = 0


class SessionSummary(BaseModel):
    id: str
    title: str
    codebase: str
    task_count: int = 0
    memory_count: int = 0


class MemoryItem(BaseModel):
    id: str
    content: str
    session_id: str
    task_type: str
    similarity: float = 0.0
    codebase: str = ""


class RelationshipNode(BaseModel):
    id: str
    type: str  # "session", "task", "memory"
    label: str
    metadata: dict = {}


class RelationshipEdge(BaseModel):
    source: str
    target: str
    type: str  # "contains", "relates_to"


class RelationshipsResponse(BaseModel):
    nodes: List[RelationshipNode]
    edges: List[RelationshipEdge]


# ========== Endpoints ==========

@router.get("/", response_class=HTMLResponse)
async def dashboard_page():
    """Serve the dashboard HTML page."""
    import os
    
    # Path to static dashboard file
    static_path = os.path.join(os.path.dirname(__file__), "static", "dashboard.html")
    
    if os.path.exists(static_path):
        with open(static_path, "r") as f:
            return HTMLResponse(content=f.read())
    else:
        # Return inline HTML if file not found
        return HTMLResponse(content=_get_inline_dashboard())


@router.get("/stats")
async def get_stats() -> StatsResponse:
    """Get aggregated stats from all databases."""
    settings = get_settings()
    databases = []
    
    total_sessions = 0
    total_tasks = 0
    total_memories = 0
    total_evaluations = 0
    
    # Check Neo4j
    try:
        from supernova.memory.graph_store import GraphMemory
        
        graph = GraphMemory(
            uri=settings.neo4j_uri,
            user=settings.neo4j_user,
            password=settings.neo4j_password,
        )
        try:
            stats = graph.stats()
            total_sessions = stats.get("sessions", 0)
            total_tasks = stats.get("tasks", 0)
            neo4j_memories = stats.get("memories", 0)
            databases.append(DatabaseStatus(
                name="Neo4j",
                status="connected",
                message=f"{total_sessions} sessions, {total_tasks} tasks",
                count=total_sessions,
            ))
        finally:
            graph.close()
    except Exception as e:
        databases.append(DatabaseStatus(
            name="Neo4j",
            status="error",
            message=str(e)[:50],
        ))
    
    # Check ChromaDB
    try:
        from supernova.memory.vector_store import VectorMemory
        
        vector = VectorMemory(persist_dir=settings.chroma_persist_dir)
        count = vector.count()
        total_memories = count
        databases.append(DatabaseStatus(
            name="ChromaDB",
            status="connected",
            message=f"{count} memories",
            count=count,
        ))
    except Exception as e:
        databases.append(DatabaseStatus(
            name="ChromaDB",
            status="error",
            message=str(e)[:50],
        ))
    
    # Check S3
    if settings.s3_bucket:
        try:
            from supernova.backends.s3 import S3Backend
            
            backend = S3Backend.from_settings(settings)
            client = backend._get_client()
            response = client.list_objects_v2(
                Bucket=settings.s3_bucket,
                Prefix=settings.s3_prefix,
                MaxKeys=1,
            )
            count = response.get("KeyCount", 0)
            databases.append(DatabaseStatus(
                name="S3",
                status="connected",
                message=f"Bucket: {settings.s3_bucket}",
                count=count,
            ))
        except Exception as e:
            databases.append(DatabaseStatus(
                name="S3",
                status="error",
                message=str(e)[:50],
            ))
    else:
        databases.append(DatabaseStatus(
            name="S3",
            status="not_configured",
        ))
    
    # Check OpenSearch
    if settings.opensearch_url:
        databases.append(DatabaseStatus(
            name="OpenSearch",
            status="connected",
            message=settings.opensearch_url[:30],
        ))
    else:
        databases.append(DatabaseStatus(
            name="OpenSearch",
            status="not_configured",
        ))
    
    return StatsResponse(
        databases=databases,
        total_sessions=total_sessions,
        total_tasks=total_tasks,
        total_memories=total_memories,
        total_evaluations=total_evaluations,
    )


@router.get("/sessions")
async def list_sessions(
    limit: int = Query(default=50, le=200),
    codebase: Optional[str] = Query(default=None),
) -> List[SessionSummary]:
    """List all sessions with task/memory counts."""
    settings = get_settings()
    
    try:
        from supernova.memory.graph_store import GraphMemory
        
        graph = GraphMemory(
            uri=settings.neo4j_uri,
            user=settings.neo4j_user,
            password=settings.neo4j_password,
        )
        
        try:
            # Ensure driver is connected (lazy init)
            graph._ensure_connected()
            
            with graph._driver.session() as neo_session:
                query = """
                    MATCH (s:Session)
                    OPTIONAL MATCH (s)-[:CONTAINS]->(t:TaskSegment)
                    OPTIONAL MATCH (t)-[:CONTAINS]->(m:Memory)
                    WITH s, count(DISTINCT t) as task_count, count(DISTINCT m) as memory_count
                    RETURN s.id as id, 
                           s.title as title, 
                           s.codebase_name as codebase,
                           task_count,
                           memory_count
                    ORDER BY s.created_at DESC
                    LIMIT $limit
                """
                
                result = neo_session.run(query, limit=limit)
                
                sessions = []
                for record in result:
                    sessions.append(SessionSummary(
                        id=record["id"] or "",
                        title=record["title"] or "",
                        codebase=record["codebase"] or "",
                        task_count=record["task_count"] or 0,
                        memory_count=record["memory_count"] or 0,
                    ))
                
                return sessions
        finally:
            graph.close()
            
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error listing sessions: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/sessions/{session_id}")
async def get_session_detail(session_id: str) -> dict:
    """Get detailed session info with tasks and memories."""
    settings = get_settings()
    
    try:
        from supernova.memory.graph_store import GraphMemory
        
        graph = GraphMemory(
            uri=settings.neo4j_uri,
            user=settings.neo4j_user,
            password=settings.neo4j_password,
        )
        
        try:
            # Ensure driver is connected (lazy init)
            graph._ensure_connected()
            
            with graph._driver.session() as neo_session:
                session_result = neo_session.run(
                    """
                    MATCH (s:Session {id: $id})
                    RETURN s.id as id, s.title as title, s.codebase_name as codebase
                    """,
                    id=session_id,
                )
                session_record = session_result.single()
                
                if not session_record:
                    raise HTTPException(status_code=404, detail="Session not found")
                
                tasks_result = neo_session.run(
                    """
                    MATCH (s:Session {id: $id})-[:CONTAINS]->(t:TaskSegment)
                    OPTIONAL MATCH (t)-[:CONTAINS]->(m:Memory)
                    WITH t, count(m) as memory_count
                    RETURN t.id as id, t.task_type as task_type, t.summary as summary,
                           memory_count
                    """,
                    id=session_id,
                )
                
                tasks = []
                for record in tasks_result:
                    tasks.append({
                        "id": record["id"],
                        "task_type": record["task_type"],
                        "summary": record["summary"],
                        "memory_count": record["memory_count"],
                    })
                
                # Get memories from ChromaDB
                memories = []
                try:
                    from supernova.memory.vector_store import VectorMemory
                    
                    vector = VectorMemory(persist_dir=settings.chroma_persist_dir)
                    vector._ensure_initialized()
                    
                    result = vector._collection.get(
                        where={"session_id": {"$eq": session_id}},
                        limit=50,
                        include=["documents", "metadatas"],
                    )
                    
                    if result["documents"]:
                        for i, doc in enumerate(result["documents"]):
                            meta = result["metadatas"][i] if result["metadatas"] else {}
                            memories.append({
                                "id": result["ids"][i],
                                "content": doc[:200],
                                "task_type": meta.get("task_type"),
                                "task_segment_id": meta.get("task_segment_id"),
                            })
                except Exception as e:
                    logger.warning(f"Error fetching ChromaDB memories: {e}")
                
                return {
                    "session": {
                        "id": session_record["id"],
                        "title": session_record["title"],
                        "codebase": session_record["codebase"],
                    },
                    "tasks": tasks,
                    "memories": memories,
                }
        finally:
            graph.close()
            
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error getting session: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/memories")
async def search_memories(
    query: Optional[str] = Query(default=None),
    session_id: Optional[str] = Query(default=None),
    task_type: Optional[str] = Query(default=None),
    threshold: float = Query(default=0.3),
    limit: int = Query(default=20, le=100),
) -> List[MemoryItem]:
    """Search memories with optional semantic search."""
    settings = get_settings()
    
    try:
        from supernova.memory.vector_store import VectorMemory
        
        vector = VectorMemory(persist_dir=settings.chroma_persist_dir)
        
        if query:
            # Semantic search
            from supernova.memory.models import TaskType
            
            task_filter = None
            if task_type:
                try:
                    task_filter = TaskType(task_type)
                except ValueError:
                    pass
            
            results = vector.search(
                query=query,
                task_type_filter=task_filter,
                exclude_session=session_id,
                top_k=limit,
            )
            
            memories = []
            for r in results:
                if r["similarity"] >= threshold:
                    memories.append(MemoryItem(
                        id=r["id"],
                        content=r["content"][:300],
                        session_id=r.get("metadata", {}).get("session_id", ""),
                        task_type=r.get("metadata", {}).get("task_type", ""),
                        similarity=r["similarity"],
                        codebase=r.get("metadata", {}).get("codebase_name", ""),
                    ))
            
            return memories
        else:
            # Get all memories
            vector._ensure_initialized()
            
            where = {}
            if session_id:
                where["session_id"] = {"$eq": session_id}
            if task_type:
                where["task_type"] = {"$eq": task_type}
            
            result = vector._collection.get(
                limit=limit,
                where=where if where else None,
                include=["documents", "metadatas"],
            )
            
            memories = []
            if result["documents"]:
                for i, doc in enumerate(result["documents"]):
                    meta = result["metadatas"][i] if result["metadatas"] else {}
                    memories.append(MemoryItem(
                        id=result["ids"][i],
                        content=doc[:300],
                        session_id=meta.get("session_id", ""),
                        task_type=meta.get("task_type", ""),
                        similarity=1.0,
                        codebase=meta.get("codebase_name", ""),
                    ))
            
            return memories
            
    except Exception as e:
        logger.error(f"Error searching memories: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/relationships/{memory_id}")
async def get_relationships(memory_id: str) -> RelationshipsResponse:
    """Get relationship graph for a memory/prompt."""
    settings = get_settings()
    nodes = []
    edges = []
    
    try:
        from supernova.memory.graph_store import GraphMemory
        
        graph = GraphMemory(
            uri=settings.neo4j_uri,
            user=settings.neo4j_user,
            password=settings.neo4j_password,
        )
        
        try:
            # Ensure driver is connected (lazy init)
            graph._ensure_connected()
            
            with graph._driver.session() as neo_session:
                result = neo_session.run(
                    """
                    MATCH (m:Memory {id: $id})<-[:CONTAINS]-(t:TaskSegment)<-[:CONTAINS]-(s:Session)
                    RETURN m.id as memory_id, m.content_preview as content,
                           t.id as task_id, t.task_type as task_type,
                           s.id as session_id, s.title as session_title
                    """,
                    id=memory_id,
                )
                
                record = result.single()
                if record:
                    # Add nodes
                    nodes.append(RelationshipNode(
                        id=record["session_id"],
                        type="session",
                        label=record["session_title"] or record["session_id"][:15],
                        metadata={"full_id": record["session_id"]},
                    ))
                    nodes.append(RelationshipNode(
                        id=record["task_id"],
                        type="task",
                        label=record["task_type"] or "task",
                        metadata={"task_type": record["task_type"]},
                    ))
                    nodes.append(RelationshipNode(
                        id=record["memory_id"],
                        type="memory",
                        label=(record["content"] or "")[:30],
                        metadata={"content": record["content"]},
                    ))
                    
                    # Add edges
                    edges.append(RelationshipEdge(
                        source=record["session_id"],
                        target=record["task_id"],
                        type="contains",
                    ))
                    edges.append(RelationshipEdge(
                        source=record["task_id"],
                        target=record["memory_id"],
                        type="contains",
                    ))
                    
                    related = neo_session.run(
                        """
                        MATCH (t1:TaskSegment {id: $task_id})
                        MATCH (s2:Session)-[:CONTAINS]->(t2:TaskSegment)
                        WHERE t2.task_type = t1.task_type AND s2.id <> $session_id
                        RETURN DISTINCT s2.id as id, s2.title as title
                        LIMIT 5
                        """,
                        task_id=record["task_id"],
                        session_id=record["session_id"],
                    )
                    
                    for r in related:
                        nodes.append(RelationshipNode(
                            id=r["id"],
                            type="related_session",
                            label=r["title"] or r["id"][:15],
                            metadata={"full_id": r["id"]},
                        ))
                        edges.append(RelationshipEdge(
                            source=record["task_id"],
                            target=r["id"],
                            type="relates_to",
                        ))
        finally:
            graph.close()
            
    except Exception as e:
        logger.error(f"Error getting relationships: {e}")
    
    return RelationshipsResponse(nodes=nodes, edges=edges)


@router.get("/recent")
async def get_recent_activity(limit: int = Query(default=10, le=50)) -> List[dict]:
    """Get recent activity across all databases."""
    settings = get_settings()
    activity = []
    
    # Get recent from S3
    if settings.s3_bucket:
        try:
            from supernova.backends.s3 import S3Backend
            import json
            
            backend = S3Backend.from_settings(settings)
            client = backend._get_client()
            
            response = client.list_objects_v2(
                Bucket=settings.s3_bucket,
                Prefix=settings.s3_prefix,
                MaxKeys=limit,
            )
            
            for obj in reversed(response.get("Contents", [])[:5]):
                resp = client.get_object(Bucket=settings.s3_bucket, Key=obj["Key"])
                content = resp["Body"].read().decode("utf-8")
                
                for line in content.strip().split("\n")[-1:]:
                    if line:
                        entry = json.loads(line)
                        raw = entry.get("raw_data", {})
                        activity.append({
                            "source": "S3",
                            "type": raw.get("type", "unknown"),
                            "timestamp": raw.get("timestamp"),
                            "preview": (raw.get("user_message") or raw.get("content", ""))[:100],
                            "conversation_id": raw.get("conversation_id"),
                        })
        except Exception as e:
            logger.warning(f"Error fetching S3 activity: {e}")
    
    return activity[:limit]


def _get_inline_dashboard() -> str:
    """Return inline dashboard HTML with full interactivity."""
    return """<!DOCTYPE html>
<html>
<head>
    <title>Supernova Dashboard</title>
    <style>
        * { box-sizing: border-box; margin: 0; padding: 0; }
        body { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; background: #0d1117; color: #c9d1d9; min-height: 100vh; }
        .container { max-width: 1400px; margin: 0 auto; padding: 20px; }
        h1 { color: #58a6ff; margin-bottom: 20px; }
        h2 { color: #58a6ff; margin: 20px 0 12px 0; font-size: 18px; }
        .tabs { display: flex; gap: 10px; margin-bottom: 20px; border-bottom: 1px solid #30363d; padding-bottom: 10px; }
        .tab { padding: 10px 20px; background: #21262d; border: none; color: #8b949e; cursor: pointer; border-radius: 6px 6px 0 0; transition: all 0.2s; }
        .tab:hover { background: #30363d; }
        .tab.active { background: #238636; color: #fff; }
        .panel { display: none; }
        .panel.active { display: block; }
        
        /* Cards */
        .card { background: #161b22; border: 1px solid #30363d; border-radius: 8px; padding: 16px; margin-bottom: 16px; }
        .card h3 { color: #58a6ff; margin-bottom: 12px; display: flex; align-items: center; gap: 8px; }
        
        /* Status indicators */
        .status { display: inline-block; width: 12px; height: 12px; border-radius: 50%; }
        .status.connected { background: #3fb950; box-shadow: 0 0 8px #3fb950; }
        .status.error { background: #f85149; }
        .status.not_configured { background: #8b949e; }
        
        /* Grid */
        .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(280px, 1fr)); gap: 16px; }
        
        /* Clickable rows */
        .clickable-row { 
            padding: 16px; 
            background: #21262d; 
            border: 1px solid #30363d;
            border-radius: 8px; 
            margin-bottom: 8px; 
            cursor: pointer; 
            transition: all 0.2s;
        }
        .clickable-row:hover { 
            background: #30363d; 
            border-color: #58a6ff;
            transform: translateX(4px);
        }
        .clickable-row.selected {
            border-color: #238636;
            background: #1a2b1a;
        }
        
        /* Session row */
        .session-row { display: flex; justify-content: space-between; align-items: center; }
        .session-info h4 { color: #c9d1d9; margin-bottom: 4px; }
        .session-info small { color: #8b949e; }
        .session-stats { display: flex; gap: 16px; }
        .stat { text-align: center; }
        .stat-value { font-size: 24px; font-weight: bold; color: #58a6ff; }
        .stat-label { font-size: 12px; color: #8b949e; }
        
        /* Memory row */
        .memory-row { position: relative; }
        .memory-header { display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 8px; }
        .memory-id { font-family: monospace; color: #58a6ff; font-size: 14px; }
        .memory-similarity { 
            color: #3fb950; 
            font-weight: bold; 
            background: rgba(63, 185, 80, 0.1);
            padding: 2px 8px;
            border-radius: 12px;
        }
        .memory-content { color: #8b949e; font-size: 14px; line-height: 1.5; }
        .memory-meta { display: flex; gap: 8px; margin-top: 8px; flex-wrap: wrap; }
        
        /* Badges */
        .badge { 
            display: inline-block; 
            padding: 4px 10px; 
            background: #30363d; 
            border-radius: 16px; 
            font-size: 12px;
            color: #8b949e;
        }
        .badge.task-type { background: #1f3a5f; color: #58a6ff; }
        .badge.session { background: #2d1f3a; color: #a371f7; }
        
        /* Detail panel */
        .detail-panel {
            background: #0d1117;
            border: 1px solid #238636;
            border-radius: 8px;
            padding: 20px;
            margin-top: 16px;
        }
        .detail-header {
            display: flex;
            justify-content: space-between;
            align-items: center;
            margin-bottom: 16px;
            padding-bottom: 12px;
            border-bottom: 1px solid #30363d;
        }
        .close-btn {
            background: none;
            border: none;
            color: #8b949e;
            font-size: 24px;
            cursor: pointer;
        }
        .close-btn:hover { color: #f85149; }
        
        /* Relationship graph */
        .graph-container {
            display: flex;
            gap: 20px;
            flex-wrap: wrap;
        }
        .graph-node {
            background: #21262d;
            border: 2px solid #30363d;
            border-radius: 8px;
            padding: 16px;
            min-width: 200px;
            text-align: center;
        }
        .graph-node.session { border-color: #a371f7; }
        .graph-node.task { border-color: #58a6ff; }
        .graph-node.memory { border-color: #3fb950; }
        .graph-node.related { border-color: #f0883e; }
        .graph-node-type { font-size: 12px; color: #8b949e; text-transform: uppercase; margin-bottom: 8px; }
        .graph-node-label { font-weight: bold; }
        .graph-arrow { 
            display: flex; 
            align-items: center; 
            color: #8b949e;
            font-size: 24px;
        }
        
        /* Search */
        .search-box {
            display: flex;
            gap: 12px;
            margin-bottom: 20px;
        }
        .search-input { 
            flex: 1;
            padding: 12px 16px; 
            background: #21262d; 
            border: 1px solid #30363d; 
            border-radius: 8px; 
            color: #c9d1d9; 
            font-size: 16px;
        }
        .search-input:focus { border-color: #58a6ff; outline: none; }
        .search-btn {
            padding: 12px 24px;
            background: #238636;
            border: none;
            border-radius: 8px;
            color: #fff;
            cursor: pointer;
            font-weight: bold;
        }
        .search-btn:hover { background: #2ea043; }
        
        /* Dropdown */
        select.dropdown {
            padding: 12px 16px;
            background: #21262d;
            border: 1px solid #30363d;
            border-radius: 8px;
            color: #c9d1d9;
            font-size: 16px;
            width: 100%;
            cursor: pointer;
        }
        
        /* Loading */
        .loading { color: #8b949e; font-style: italic; padding: 20px; text-align: center; }
        
        /* Empty state */
        .empty-state {
            text-align: center;
            padding: 40px;
            color: #8b949e;
        }
        .empty-state h3 { color: #58a6ff; margin-bottom: 12px; }
        
        /* Two column layout */
        .two-col {
            display: grid;
            grid-template-columns: 1fr 1fr;
            gap: 20px;
        }
        @media (max-width: 900px) {
            .two-col { grid-template-columns: 1fr; }
        }
        
        /* Action buttons */
        .action-btn {
            padding: 6px 12px;
            background: #238636;
            border: none;
            border-radius: 4px;
            color: #fff;
            cursor: pointer;
            font-size: 12px;
            margin-left: 8px;
        }
        .action-btn:hover { background: #2ea043; }
        .action-btn.secondary {
            background: #30363d;
            color: #8b949e;
        }
        
        /* Modal overlay */
        .modal-overlay {
            display: none;
            position: fixed;
            top: 0;
            left: 0;
            width: 100%;
            height: 100%;
            background: rgba(0, 0, 0, 0.8);
            z-index: 1000;
            overflow-y: auto;
            padding: 40px 20px;
        }
        .modal-overlay.active { display: block; }
        .modal-content {
            max-width: 900px;
            margin: 0 auto;
            background: #161b22;
            border: 1px solid #30363d;
            border-radius: 12px;
            padding: 24px;
            position: relative;
        }
        .modal-close {
            position: absolute;
            top: 16px;
            right: 16px;
            background: none;
            border: none;
            color: #8b949e;
            font-size: 28px;
            cursor: pointer;
            width: 40px;
            height: 40px;
            border-radius: 50%;
            display: flex;
            align-items: center;
            justify-content: center;
        }
        .modal-close:hover { background: #30363d; color: #f85149; }
    </style>
</head>
<body>
    <div class="container">
        <h1>🌟 Supernova Dashboard</h1>
        
        <div class="tabs">
            <button class="tab active" onclick="showTab('overview')">📊 Overview</button>
            <button class="tab" onclick="showTab('sessions')">📁 Sessions</button>
            <button class="tab" onclick="showTab('memories')">🧠 Memories</button>
            <button class="tab" onclick="showTab('relationships')">🔗 Relationships</button>
        </div>
        
        <!-- Overview -->
        <div id="overview" class="panel active">
            <div class="grid" id="db-status"></div>
            
            <h2>📋 Recent Sessions (Click to explore)</h2>
            <div id="recent-sessions"></div>
        </div>
        
        <!-- Sessions -->
        <div id="sessions" class="panel">
            <h2>All Sessions</h2>
            <p style="color:#8b949e;margin-bottom:16px;">Click any session to see its tasks and memories</p>
            <div id="sessions-list"></div>
            <div id="session-detail"></div>
        </div>
        
        <!-- Memories -->
        <div id="memories" class="panel">
            <div class="search-box">
                <input type="text" class="search-input" id="memory-search" placeholder="Search memories semantically (e.g., 'caching vector store')">
                <button class="search-btn" onclick="searchMemories()">🔍 Search</button>
            </div>
            <p style="color:#8b949e;margin-bottom:16px;">Click any memory to view its relationships and cross-session links</p>
            <div id="memory-results"></div>
        </div>
        
        <!-- Relationships -->
        <div id="relationships" class="panel">
            <h2>Explore Memory Relationships</h2>
            <p style="color:#8b949e;margin-bottom:16px;">Select a memory to see its session, task, and cross-session connections</p>
            
            <select class="dropdown" id="memory-dropdown" onchange="loadRelationshipsFromDropdown()">
                <option value="">-- Select a memory --</option>
            </select>
            
            <div id="relationship-graph" style="margin-top:20px;"></div>
        </div>
    </div>
    
    <!-- Modal for session/memory details -->
    <div id="detail-modal" class="modal-overlay" onclick="if(event.target===this)closeModal()">
        <div class="modal-content">
            <button class="modal-close" onclick="closeModal()">&times;</button>
            <div id="modal-body"></div>
        </div>
    </div>
    
    <script>
        let allMemories = [];
        let allSessions = [];
        
        // ==================== TAB SWITCHING ====================
        function showTab(name) {
            document.querySelectorAll('.tab').forEach(t => t.classList.remove('active'));
            document.querySelectorAll('.panel').forEach(p => p.classList.remove('active'));
            document.getElementById(name).classList.add('active');
            event.target.classList.add('active');
            
            // Load data when switching tabs
            if (name === 'sessions') loadAllSessions();
            if (name === 'memories') loadAllMemories();
            if (name === 'relationships') populateMemoryDropdown();
        }
        
        // ==================== OVERVIEW ====================
        async function loadStats() {
            try {
                const res = await fetch('/dashboard/stats');
                const data = await res.json();
                
                let html = '';
                data.databases.forEach(db => {
                    const icon = db.name === 'Neo4j' ? '🔷' : 
                                 db.name === 'ChromaDB' ? '🧠' :
                                 db.name === 'S3' ? '📦' : '🔍';
                    html += `<div class="card">
                        <h3><span class="status ${db.status}"></span>${icon} ${db.name}</h3>
                        <p style="color:#c9d1d9;font-size:14px;">${db.message || db.status}</p>
                        ${db.count ? `<p style="margin-top:8px;"><span style="font-size:28px;font-weight:bold;color:#58a6ff;">${db.count}</span> <span style="color:#8b949e;">items</span></p>` : ''}
                    </div>`;
                });
                html += `<div class="card">
                    <h3>📊 Totals</h3>
                    <div style="display:flex;gap:24px;margin-top:12px;">
                        <div><span style="font-size:28px;font-weight:bold;color:#a371f7;">${data.total_sessions}</span><br><small style="color:#8b949e;">Sessions</small></div>
                        <div><span style="font-size:28px;font-weight:bold;color:#58a6ff;">${data.total_tasks}</span><br><small style="color:#8b949e;">Tasks</small></div>
                        <div><span style="font-size:28px;font-weight:bold;color:#3fb950;">${data.total_memories}</span><br><small style="color:#8b949e;">Memories</small></div>
                    </div>
                </div>`;
                document.getElementById('db-status').innerHTML = html;
            } catch (e) {
                document.getElementById('db-status').innerHTML = `<div class="card"><p>Error: ${e}</p></div>`;
            }
        }
        
        async function loadRecentSessions() {
            try {
                const res = await fetch('/dashboard/sessions?limit=5');
                allSessions = await res.json();
                
                if (allSessions.length === 0) {
                    document.getElementById('recent-sessions').innerHTML = '<div class="empty-state"><h3>No sessions yet</h3><p>Sessions will appear here as you interact with the system</p></div>';
                    return;
                }
                
                let html = '';
                allSessions.slice(0, 5).forEach(s => {
                    html += renderSessionRow(s);
                });
                document.getElementById('recent-sessions').innerHTML = html;
            } catch (e) {
                document.getElementById('recent-sessions').innerHTML = `<p class="loading">Error: ${e}</p>`;
            }
        }
        
        function renderSessionRow(s) {
            return `<div class="clickable-row" onclick="loadSessionDetail('${s.id}')">
                <div class="session-row">
                    <div class="session-info">
                        <h4>${s.title || 'Untitled Session'}</h4>
                        <small><code>${s.id}</code></small>
                    </div>
                    <div class="session-stats">
                        <div class="stat">
                            <div class="stat-value">${s.task_count}</div>
                            <div class="stat-label">Tasks</div>
                        </div>
                        <div class="stat">
                            <div class="stat-value">${s.memory_count}</div>
                            <div class="stat-label">Memories</div>
                        </div>
                    </div>
                </div>
                <div class="memory-meta">
                    <span class="badge session">${s.codebase || 'unknown'}</span>
                </div>
            </div>`;
        }
        
        // ==================== SESSIONS ====================
        async function loadAllSessions() {
            const container = document.getElementById('sessions-list');
            container.innerHTML = '<p class="loading">Loading sessions...</p>';
            
            try {
                const res = await fetch('/dashboard/sessions?limit=50');
                allSessions = await res.json();
                
                if (allSessions.length === 0) {
                    container.innerHTML = '<div class="empty-state"><h3>No sessions found</h3></div>';
                    return;
                }
                
                let html = '';
                allSessions.forEach(s => {
                    html += renderSessionRow(s);
                });
                container.innerHTML = html;
            } catch (e) {
                container.innerHTML = `<p class="loading">Error: ${e}</p>`;
            }
        }
        
        async function loadSessionDetail(sessionId) {
            // Show modal
            const modal = document.getElementById('detail-modal');
            const modalBody = document.getElementById('modal-body');
            modal.classList.add('active');
            modalBody.innerHTML = '<p class="loading">Loading session details...</p>';
            
            // Highlight selected row
            document.querySelectorAll('.clickable-row').forEach(r => r.classList.remove('selected'));
            if (event && event.currentTarget) event.currentTarget.classList.add('selected');
            
            try {
                const res = await fetch(`/dashboard/sessions/${encodeURIComponent(sessionId)}`);
                const data = await res.json();
                
                let html = `
                    <h2 style="color:#58a6ff;margin-bottom:8px;">📁 ${data.session.title}</h2>
                    <p style="color:#8b949e;margin-bottom:20px;"><code>${data.session.id}</code></p>
                    
                    <div class="two-col">
                        <div>
                            <h3 style="color:#58a6ff;margin-bottom:12px;">📋 Tasks (${data.tasks.length})</h3>
                            ${data.tasks.length === 0 ? '<p style="color:#8b949e;">No tasks in this session</p>' : ''}
                            ${data.tasks.map(t => `
                                <div style="background:#21262d;padding:12px;border-radius:6px;margin-bottom:8px;border:1px solid #30363d;">
                                    <span class="badge task-type">${t.task_type || 'unknown'}</span>
                                    <span class="badge">${t.memory_count} memories</span>
                                    <p style="margin-top:8px;color:#c9d1d9;font-size:14px;">${(t.summary || 'No summary').substring(0, 150)}...</p>
                                </div>
                            `).join('')}
                        </div>
                        <div>
                            <h3 style="color:#3fb950;margin-bottom:12px;">🧠 Memories (${data.memories.length})</h3>
                            ${data.memories.length === 0 ? '<p style="color:#8b949e;">No memories stored</p>' : ''}
                            ${data.memories.map(m => `
                                <div class="clickable-row" onclick="event.stopPropagation();viewMemoryRelationships('${m.id}')" style="margin-bottom:8px;">
                                    <div class="memory-id">${m.id}</div>
                                    <span class="badge task-type">${m.task_type || 'unknown'}</span>
                                    <p style="color:#8b949e;font-size:13px;margin-top:8px;">${(m.content || '').substring(0, 100)}...</p>
                                    <button class="action-btn" style="margin-top:8px;">🔗 View Relationships</button>
                                </div>
                            `).join('')}
                        </div>
                    </div>
                `;
                
                modalBody.innerHTML = html;
            } catch (e) {
                modalBody.innerHTML = `<p style="color:#f85149;">Error: ${e}</p>`;
            }
        }
        
        function closeModal() {
            document.getElementById('detail-modal').classList.remove('active');
        }
        
        // ==================== MEMORIES ====================
        async function loadAllMemories() {
            const container = document.getElementById('memory-results');
            container.innerHTML = '<p class="loading">Loading all memories...</p>';
            
            try {
                const res = await fetch('/dashboard/memories?limit=50');
                allMemories = await res.json();
                renderMemoryList(allMemories);
            } catch (e) {
                container.innerHTML = `<p>Error: ${e}</p>`;
            }
        }
        
        async function searchMemories() {
            const query = document.getElementById('memory-search').value;
            const container = document.getElementById('memory-results');
            
            if (!query) {
                loadAllMemories();
                return;
            }
            
            container.innerHTML = '<p class="loading">Searching...</p>';
            
            try {
                const res = await fetch(`/dashboard/memories?query=${encodeURIComponent(query)}&limit=20&threshold=0.2`);
                const memories = await res.json();
                allMemories = memories;
                renderMemoryList(memories, true);
            } catch (e) {
                container.innerHTML = `<p>Error: ${e}</p>`;
            }
        }
        
        function renderMemoryList(memories, showSimilarity = false) {
            const container = document.getElementById('memory-results');
            
            if (memories.length === 0) {
                container.innerHTML = '<div class="empty-state"><h3>No memories found</h3><p>Try a different search query</p></div>';
                return;
            }
            
            let html = '';
            memories.forEach(m => {
                html += `<div class="clickable-row memory-row" onclick="viewMemoryRelationships('${m.id}')">
                    <div class="memory-header">
                        <div class="memory-id">${m.id}</div>
                        ${showSimilarity ? `<div class="memory-similarity">${(m.similarity * 100).toFixed(1)}% match</div>` : ''}
                    </div>
                    <div class="memory-content">${m.content}</div>
                    <div class="memory-meta">
                        <span class="badge task-type">${m.task_type || 'unknown'}</span>
                        <span class="badge session">Session: ${m.session_id.substring(0, 15)}...</span>
                        ${m.codebase ? `<span class="badge">${m.codebase}</span>` : ''}
                    </div>
                    <button class="action-btn" style="margin-top:12px;">🔗 View Relationships</button>
                </div>`;
            });
            container.innerHTML = html;
        }
        
        // ==================== RELATIONSHIPS ====================
        async function populateMemoryDropdown() {
            const dropdown = document.getElementById('memory-dropdown');
            
            // Get all memories if not loaded
            if (allMemories.length === 0) {
                try {
                    const res = await fetch('/dashboard/memories?limit=50');
                    allMemories = await res.json();
                } catch (e) {
                    dropdown.innerHTML = '<option value="">Error loading memories</option>';
                    return;
                }
            }
            
            let html = '<option value="">-- Select a memory to explore --</option>';
            allMemories.forEach(m => {
                const preview = (m.content || '').substring(0, 50);
                html += `<option value="${m.id}">[${m.task_type}] ${m.id.substring(0, 15)}... - ${preview}...</option>`;
            });
            dropdown.innerHTML = html;
        }
        
        function loadRelationshipsFromDropdown() {
            const memoryId = document.getElementById('memory-dropdown').value;
            if (memoryId) {
                loadRelationships(memoryId);
            }
        }
        
        function viewMemoryRelationships(memoryId) {
            // Switch to relationships tab and load
            document.querySelectorAll('.tab').forEach(t => t.classList.remove('active'));
            document.querySelectorAll('.panel').forEach(p => p.classList.remove('active'));
            document.getElementById('relationships').classList.add('active');
            document.querySelectorAll('.tab')[3].classList.add('active');
            
            populateMemoryDropdown().then(() => {
                document.getElementById('memory-dropdown').value = memoryId;
                loadRelationships(memoryId);
            });
        }
        
        async function loadRelationships(memoryId) {
            const container = document.getElementById('relationship-graph');
            container.innerHTML = '<p class="loading">Loading relationships...</p>';
            
            try {
                const res = await fetch(`/dashboard/relationships/${encodeURIComponent(memoryId)}`);
                const data = await res.json();
                
                if (data.nodes.length === 0) {
                    container.innerHTML = '<div class="empty-state"><h3>No relationships found</h3><p>This memory may not have graph relationships stored</p></div>';
                    return;
                }
                
                // Render visual graph
                let html = '<div class="graph-container">';
                
                // Find nodes by type
                const sessionNode = data.nodes.find(n => n.type === 'session');
                const taskNode = data.nodes.find(n => n.type === 'task');
                const memoryNode = data.nodes.find(n => n.type === 'memory');
                const relatedNodes = data.nodes.filter(n => n.type === 'related_session');
                
                if (sessionNode) {
                    html += `<div class="graph-node session">
                        <div class="graph-node-type">📁 Session</div>
                        <div class="graph-node-label">${sessionNode.label}</div>
                        <small style="color:#8b949e;">${sessionNode.metadata?.full_id?.substring(0, 20)}...</small>
                    </div>`;
                    html += '<div class="graph-arrow">→</div>';
                }
                
                if (taskNode) {
                    html += `<div class="graph-node task">
                        <div class="graph-node-type">📋 Task</div>
                        <div class="graph-node-label">${taskNode.label || taskNode.metadata?.task_type}</div>
                    </div>`;
                    html += '<div class="graph-arrow">→</div>';
                }
                
                if (memoryNode) {
                    html += `<div class="graph-node memory">
                        <div class="graph-node-type">🧠 Memory</div>
                        <div class="graph-node-label">${memoryNode.label}</div>
                    </div>`;
                }
                
                html += '</div>';
                
                // Related sessions
                if (relatedNodes.length > 0) {
                    html += `<h3 style="color:#f0883e;margin:24px 0 12px 0;">🔗 Related Sessions (same task type)</h3>`;
                    html += '<div class="graph-container">';
                    relatedNodes.forEach(n => {
                        html += `<div class="graph-node related" onclick="loadSessionDetail('${n.metadata?.full_id}')" style="cursor:pointer;">
                            <div class="graph-node-type">📁 Related</div>
                            <div class="graph-node-label">${n.label}</div>
                            <button class="action-btn secondary" style="margin-top:8px;">View Session</button>
                        </div>`;
                    });
                    html += '</div>';
                }
                
                container.innerHTML = html;
            } catch (e) {
                container.innerHTML = `<p>Error: ${e}</p>`;
            }
        }
        
        // ==================== INITIALIZATION ====================
        document.getElementById('memory-search').addEventListener('keypress', function(e) {
            if (e.key === 'Enter') searchMemories();
        });
        
        // Load initial data
        loadStats();
        loadRecentSessions();
    </script>
</body>
</html>"""
