# Cross-Session Memory - Developer Guide

## Overview

The cross-session memory system stores LLM interaction patterns in:
- **Neo4j**: Graph database for session/task/memory relationships
- **ChromaDB**: Vector database for semantic similarity search

## Architecture

```
                     ┌──────────────────────────────────────────┐
                     │              MCP Server                   │
                     │  log_interaction() → _save_to_memory()   │
                     └─────────────────┬────────────────────────┘
                                       │
            ┌──────────────────────────┴──────────────────────────┐
            │                                                      │
            ▼                                                      ▼
   ┌────────────────┐                                    ┌────────────────┐
   │    Neo4j       │                                    │   ChromaDB     │
   │ (Graph Store)  │                                    │ (Vector Store) │
   ├────────────────┤                                    ├────────────────┤
   │ Session        │                                    │ Memory content │
   │   ↓ CONTAINS   │                                    │ + embeddings   │
   │ TaskSegment    │                                    │ + metadata     │
   │   ↓ CONTAINS   │                                    │                │
   │ Memory         │                                    │                │
   └────────────────┘                                    └────────────────┘
```

## Files

| File | Purpose |
|------|---------|
| `memory/models.py` | TaskType, MemoryUnit, TaskSegment, Session |
| `memory/vector_store.py` | ChromaDB wrapper (VectorMemory) |
| `memory/graph_store.py` | Neo4j wrapper (GraphMemory) |
| `memory/memory.py` | Unified SemanticMemory layer |
| `memory/segmenter.py` | TaskSegmenter for task type detection |
| `mcp_server.py` | `_save_to_memory()` in pipeline |
| `api.py` | `/test/memory` and `/test/memory/stats` endpoints |

## Configuration

### Environment Variables

```bash
# Neo4j
SUPERNOVA_NEO4J_URI=bolt://localhost:7687
SUPERNOVA_NEO4J_USER=neo4j
SUPERNOVA_NEO4J_PASSWORD=supernova123

# ChromaDB
SUPERNOVA_CHROMA_DIR=/path/to/supernova/data/chromadb

# Disable memory (if needed)
SUPERNOVA_SKIP_MEMORY=1
```

### Docker Services

```bash
# Start Neo4j
docker-compose up -d neo4j

# Verify Neo4j is running
curl http://localhost:7474
```

---

## Known Issues & Why E2E Testing Was Added

### Issues Discovered During Implementation

1. **ChromaDB Read-Only File System Error**
   - **Problem**: MCP server runs from a different working directory, so relative path `./data/chromadb` failed with `OSError: Read-only file system: 'data'`
   - **Fix**: Use absolute path in `SUPERNOVA_CHROMA_DIR` config

2. **Coupled Save Logic**
   - **Problem**: Original `SemanticMemory` initialized both stores together. If ChromaDB failed during initialization, Neo4j never ran.
   - **Fix**: Refactored `_save_to_memory()` to save to Neo4j and ChromaDB **independently** with separate error handling

3. **Memory Nodes Missing Metadata**
   - **Problem**: Neo4j Memory nodes only had `id` field - no content, making it impossible to verify what was stored
   - **Fix**: Enhanced `link_memory()` to store `content_preview`, `task_type`, `codebase_name`, `importance_score` on Memory nodes

4. **MCP Server Not Reloading Code**
   - **Problem**: After code changes, MCP server still ran old code. Logs showed `[STEP 3/3]` instead of Step 7 (Memory)
   - **Fix**: Must restart MCP server after code changes (disable/re-enable in Antigravity settings)

5. **No Memory Step in Pipeline**
   - **Problem**: Memory save was only triggered for `interaction` type with `user_message`. Other log types (like `conversation`) skipped memory.
   - **Fix**: Added `_save_to_memory()` as Step 7 after judgement completes

### Why We Added E2E Testing API

The `/test/memory` endpoint was created because:

1. **MCP logs were unreliable** - Hard to tell if code changes took effect without restarting
2. **Debugging was difficult** - Errors in async MCP pipeline were buried in log files
3. **Need to validate both stores independently** - Verify Neo4j and ChromaDB receive data separately
4. **Reproducible testing** - Run anytime via curl without needing MCP interaction

```bash
# Quick validation
curl -X POST http://localhost:8000/test/memory \
  -H "Content-Type: application/json" \
  -d '{"user_message": "test", "conversation_id": "test-123"}'
```

---

## E2E Testing

### 1. Test Memory API Endpoint

```bash
# Test memory persistence
curl -X POST http://localhost:8000/test/memory \
  -H "Content-Type: application/json" \
  -d '{"user_message": "Implement pagination", "conversation_id": "test-123"}'

# Expected response:
# {
#   "status": "success",
#   "neo4j": {"status": "success", "stats": {...}},
#   "chromadb": {"status": "success", "count": N}
# }
```

### 2. Get Memory Stats

```bash
curl http://localhost:8000/test/memory/stats

# Expected response:
# {
#   "neo4j": {"status": "success", "stats": {"sessions": N, "tasks": N, "memories": N}},
#   "chromadb": {"status": "success", "count": N}
# }
```

### 3. Verify Neo4j Directly

Open http://localhost:7474 (neo4j / supernova123)

```cypher
-- See all nodes
MATCH (n) RETURN labels(n), count(n)

-- See full graph
MATCH (s:Session)-[:CONTAINS]->(t:TaskSegment)-[:CONTAINS]->(m:Memory)
RETURN s.title, t.task_type, m.content_preview

-- Find specific session
MATCH (s:Session {id: "test-123"})-[*]->(n)
RETURN s, n
```

### 4. Verify ChromaDB Directly

```python
import chromadb

client = chromadb.PersistentClient(path='./data/chromadb')
coll = client.get_collection('supernova_memory')

print(f"Count: {coll.count()}")

# Get all memories
results = coll.get(include=['documents', 'metadatas'])
for doc, meta in zip(results['documents'], results['metadatas']):
    print(f"- [{meta['task_type']}] {doc[:50]}...")
```

### 5. Test MCP Pipeline (via log_interaction)

After restarting MCP server, new interactions should appear in logs:

```
[MEMORY] Saving to Neo4j...
[MEMORY] Neo4j: ✓ Session=xxx, Task=implementation
[MEMORY] Saving to ChromaDB (...)...
[MEMORY] ChromaDB: ✓ Added memory xxx
[MEMORY] ✓ Saved to both Neo4j + ChromaDB in X.XXs
```

Check MCP logs:
```bash
tail -f ~/.supernova/mcp.log | grep MEMORY
```

---

## Troubleshooting

### Neo4j Connection Failed

```bash
# Check Neo4j is running
docker ps | grep neo4j

# Check logs
docker logs supernova-neo4j

# Restart Neo4j
docker-compose restart neo4j
```

### ChromaDB Permission Error

If you see `Read-only file system: 'data'`:

1. Set absolute path in `.env`:
   ```
   SUPERNOVA_CHROMA_DIR=/absolute/path/to/supernova/data/chromadb
   ```

2. Ensure directory exists and is writable:
   ```bash
   mkdir -p /path/to/supernova/data/chromadb
   ```

### MCP Server Not Using New Code

After changing code, restart the MCP server:
1. Antigravity Settings → MCP Servers
2. Disable `supernova`
3. Re-enable it

---

## Data Model

### Session
```python
Session(
    id="conv-uuid",
    title="Feature Implementation",
    codebase_name="supernova",
)
```

### TaskSegment
```python
TaskSegment(
    id="task-123",
    session_id="conv-uuid",
    task_type=TaskType.IMPLEMENTATION,  # or DEBUGGING, TESTING, etc.
    summary="Implementing pagination",
    start_turn=0,
    end_turn=3,
    outcome="success",
)
```

### MemoryUnit
```python
MemoryUnit(
    id="mem-123",
    content="Used cursor-based pagination for large datasets",
    session_id="conv-uuid",
    task_segment_id="task-123",
    task_type=TaskType.IMPLEMENTATION,
    codebase_name="supernova",
    importance_score=0.8,
)
```
