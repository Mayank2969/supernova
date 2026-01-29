# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

**Supernova** is an LLM interaction logger and prompt evaluation system that captures AI coding assistant conversations. It's built as an MCP (Model Context Protocol) server with multi-stage data processing: ingestion → storage → metrics extraction → prompt judgement.

**Tech Stack:** Python 3.9+, Typer (CLI), FastAPI (API), Pydantic (config/models), MCP Protocol, boto3 (S3), asyncpg (PostgreSQL), OpenSearch, ChromaDB, Neo4j, BAML

## Essential Commands

### Environment Setup
```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate

# Install variants
pip install -e .                    # Core only
pip install -e ".[s3]"             # With S3 support
pip install -e ".[api]"            # With API server
pip install -e ".[memory]"         # With cross-session memory (Neo4j + ChromaDB)
pip install -e ".[all,dev]"        # Everything including dev tools
```

### Running Services
```bash
# Start MCP server (for IDE integration like Antigravity)
supernova mcp

# Start REST API server
supernova serve --port 8000 --reload

# CLI utilities
supernova status         # Show configuration
supernova logs           # List captured logs
supernova get <key>      # View specific log
supernova version        # Show version
```

### Testing
```bash
# Run all tests
pytest

# Run with verbose output
pytest -v

# Run with coverage
pytest --cov=supernova --cov-report=html

# Run async tests
pytest -v -s scripts/test_pipeline.py

# Run specific test file
pytest scripts/test_pipeline.py
```

### Docker Services
```bash
# Start all services (Neo4j, PostgreSQL, OpenSearch, MinIO)
docker-compose up -d

# Start specific service
docker-compose up -d neo4j

# Stop services
docker-compose down

# View logs
docker logs supernova-neo4j
```

### Local Testing
```bash
# Start MinIO for local S3 testing
bash scripts/local-test.sh

# Run full pipeline test (requires PostgreSQL + OpenSearch)
python scripts/test_pipeline.py
```

## Architecture Overview

Supernova processes LLM conversations through a multi-stage pipeline:

```
AI Assistant (Antigravity/etc.)
    ↓ MCP Protocol
MCP Server (mcp_server.py)
    ↓ Batched writes
S3 (raw JSONL logs)
    ↓ Workers poll
Data Extractor Worker → PostgreSQL (metrics/instrumentation)
Judgement Worker → OpenSearch (evaluations) + Vector DB (embeddings)
Memory System → Neo4j (graph) + ChromaDB (vectors)
```

### Storage Responsibilities

| Storage | Purpose | Data Type |
|---------|---------|-----------|
| **S3** | Raw dump of all interactions | JSONL with date partitioning |
| **PostgreSQL** | System instrumentation & telemetry | LLM calls, worker runs, tool metrics, errors |
| **OpenSearch** | Prompt evaluations & reports | Enhanced prompts, quality scores |
| **Vector DB (ChromaDB)** | Semantic similarity search | Prompt embeddings for RAG retrieval |
| **Neo4j** | Cross-session memory graph | Session → Task → Memory relationships |

### Module Structure

```
src/supernova/
├── cli.py              # Typer CLI entry point
├── api.py              # FastAPI REST API
├── config.py           # Pydantic settings (env vars)
├── models.py           # Core data models (LogEntry, Interaction)
├── mcp_server.py       # MCP Protocol handler (stdio-based)
│
├── backends/           # Storage backends
│   ├── base.py         # Abstract StorageBackend
│   ├── s3.py           # S3Backend implementation
│   └── local.py        # LocalBackend (fallback)
│
├── handlers/           # AI assistant handlers (planned)
│   ├── base.py         # Abstract Handler interface
│   ├── mcp_handler.py  # MCP-based handler (Antigravity)
│   └── interceptor.py  # Interceptor handler (Claude Code) - TODO
│
├── workers/            # Data processing workers (planned)
│   ├── data_extractor.py  # Worker 1: S3 → PostgreSQL - TODO
│   └── scheduler.py       # Job scheduling - TODO
│
├── judgement/          # Prompt judgement engine
│   ├── engine.py       # Core judgement logic
│   ├── enhancer.py     # Prompt enhancement (RAG + BAML)
│   └── judge.py        # LLM Judge comparison
│
├── memory/             # Cross-session memory
│   ├── models.py       # TaskType, MemoryUnit, TaskSegment, Session
│   ├── vector_store.py # ChromaDB wrapper
│   ├── graph_store.py  # Neo4j wrapper
│   ├── memory.py       # Unified SemanticMemory layer
│   └── segmenter.py    # Task type detection
│
└── integrations/       # External integrations
    ├── baml.py         # BAML structured prompts
    ├── opensearch.py   # OpenSearch client
    └── postgres.py     # PostgreSQL client
```

## Important Implementation Patterns

### 1. MCP Server Logging
**Critical:** MCP server communicates via stdio (JSON-RPC). Never log to stderr during protocol communication - use file logging only.

```python
# In mcp_server.py
logger = logging.getLogger(__name__)
# Logs go to ~/.supernova/mcp.log, NOT stderr
```

### 2. Storage Backend Pattern
All backends implement the `StorageBackend` protocol:

```python
from supernova.backends.base import StorageBackend

class CustomBackend(StorageBackend):
    def write(self, entries: list[LogEntry]) -> None:
        """Write batch of log entries."""
        pass

    def is_available(self) -> bool:
        """Check if backend is configured."""
        pass
```

Factory pattern in `mcp_server.py`:
```python
def get_backend() -> StorageBackend:
    settings = get_settings()
    if settings.s3_bucket:
        return S3Backend.from_settings(settings)
    return LocalBackend.from_settings(settings)
```

### 3. Configuration Management
Use Pydantic Settings with environment variables:

```python
from pydantic_settings import BaseSettings
from functools import lru_cache

class Settings(BaseSettings):
    s3_bucket: Optional[str] = Field(default=None, validation_alias="SUPERNOVA_S3_BUCKET")

    model_config = {
        "env_file": ".env",
        "extra": "ignore",
    }

@lru_cache()
def get_settings() -> Settings:
    """Singleton settings instance."""
    return Settings()
```

### 4. BAML Integration
BAML provides structured LLM outputs. Located in `baml_src/` directory:

```bash
# Generate Python client from BAML files
baml-cli generate
```

BAML files define:
- `clients.baml` - LLM client configurations
- `prompt_analysis.baml` - Prompt structure analysis
- `evaluation.baml` - Judge evaluation functions

Usage:
```python
from supernova.integrations.baml import BAMLPromptProcessor

processor = BAMLPromptProcessor()
analysis = await processor.analyze(prompt)
report = await processor.judge(original, enhanced)
```

### 5. Cross-Session Memory Architecture

**Independent Save Pattern:** Memory saves to Neo4j and ChromaDB independently with separate error handling.

```python
# In mcp_server.py - _save_to_memory()
# Save to Neo4j (graph relationships)
try:
    await graph_store.save_session(session)
except Exception as e:
    logger.error(f"Neo4j save failed: {e}")

# Save to ChromaDB (vector search) - INDEPENDENT
try:
    await vector_store.add_memory(memory_unit)
except Exception as e:
    logger.error(f"ChromaDB save failed: {e}")
```

**Critical:** ChromaDB requires absolute paths in `SUPERNOVA_CHROMA_DIR` because MCP server runs from different working directory.

### 6. Prompt Judgement Tracks

**Track A (Standalone):** Individual prompt evaluation
```
Original Prompt → RAG (best practices) + BAML (structure) → Enhanced Prompt
                                                               ↓
                                          LLM Judge (compare both)
                                                               ↓
                                          OpenSearch (evaluation report)
```

**Track B (Session-based):** Contextual evaluation
```
S3 (older session prompts) + OpenSearch (previous enhancements)
                                          ↓
                      RAG + BAML → Enhanced Session Prompt
                                          ↓
                      LLM Judge → OpenSearch (new + updated docs)
```

### 7. PostgreSQL as Instrumentation Layer

PostgreSQL tracks system behavior, NOT conversation content:
- `llm_calls` - Token usage, latency, cost per LLM invocation
- `worker_runs` - Batch processing metrics, duration, memory
- `tool_invocations` - Tool-level duration, success rates
- `error_events` - Structured error logging with stack traces
- `cost_daily` - Daily rollups for cost tracking

See `docs/POSTGRESQL_INSTRUMENTATION.md` for detailed schema.

## Key Environment Variables

```bash
# S3 Storage
SUPERNOVA_S3_BUCKET=my-bucket
SUPERNOVA_S3_PREFIX=supernova
AWS_ACCESS_KEY_ID=xxx
AWS_SECRET_ACCESS_KEY=xxx
AWS_ENDPOINT_URL=http://localhost:9000  # For MinIO

# PostgreSQL (instrumentation)
SUPERNOVA_POSTGRES_URL=postgresql://user:pass@localhost:5432/supernova

# OpenSearch (evaluations)
SUPERNOVA_OPENSEARCH_URL=http://localhost:9200

# Cross-Session Memory
SUPERNOVA_NEO4J_URI=bolt://localhost:7687
SUPERNOVA_NEO4J_USER=neo4j
SUPERNOVA_NEO4J_PASSWORD=supernova123
SUPERNOVA_CHROMA_DIR=/absolute/path/to/supernova/data/chromadb  # MUST be absolute

# LLM Provider
SUPERNOVA_LLM_PROVIDER=gemini  # or openai
SUPERNOVA_LLM_API_KEY=xxx

# Feature Flags
SUPERNOVA_SKIP_MEMORY=1  # Disable cross-session memory
```

## MCP Tools Exposed

The MCP server exposes three tools to AI assistants:

| Tool | Purpose | Required Args |
|------|---------|---------------|
| `log_conversation` | Log general conversation text | `content` |
| `log_interaction` | Log user-assistant message pair | `user_message`, `assistant_response` |
| `log_code_change` | Log file modification | `file_path`, `change_description` |

All tools support optional `conversation_id` and `metadata` parameters.

## Development Notes

### Import Style
Use absolute imports from `supernova.*`, not relative imports:
```python
from supernova.config import get_settings
from supernova.backends.s3 import S3Backend
from supernova.models import LogEntry
```

### Async Patterns
Use `async def` for async functions, `async with` for context managers:
```python
async def test_postgres():
    from supernova.integrations.postgres import PostgresClient

    async with PostgresClient(config) as pg:
        await pg.ensure_schema()
        results = await pg.query_by_session(session_id)
```

### Error Handling
Use specific exceptions with helpful messages for missing dependencies:
```python
try:
    import boto3
except ImportError:
    raise ImportError(
        "boto3 is required for S3 backend. "
        "Install with: pip install supernova-logger[s3]"
    )
```

### Logging vs CLI Output
- Application code: Use `logging.getLogger(__name__)`
- CLI commands: Use `rich.Console` for formatted output
- MCP server: File logging only (never stderr)

### Common Pitfalls

1. **MCP Server Not Reloading Code**: After code changes, MCP server must be manually restarted in IDE settings (disable/re-enable).

2. **ChromaDB Path Issues**: Always use absolute paths in `SUPERNOVA_CHROMA_DIR` - relative paths fail when MCP server runs from different directory.

3. **Memory Save Failures**: Neo4j and ChromaDB saves are independent - one can succeed while the other fails. Check both separately.

4. **S3 Key Structure**: Keys are date-partitioned: `{prefix}/{YYYY}/{MM}/{DD}/{HH-MM-SS}-{uuid8}.jsonl`

## Testing Cross-Session Memory

```bash
# Test via API endpoint
curl -X POST http://localhost:8000/test/memory \
  -H "Content-Type: application/json" \
  -d '{"user_message": "Implement pagination", "conversation_id": "test-123"}'

# Get memory stats
curl http://localhost:8000/test/memory/stats

# Verify in Neo4j (http://localhost:7474)
MATCH (s:Session)-[:CONTAINS]->(t:TaskSegment)-[:CONTAINS]->(m:Memory)
RETURN s.title, t.task_type, m.content_preview

# Check MCP logs
tail -f ~/.supernova/mcp.log | grep MEMORY
```

## Reference Documents

- `ARCHITECTURE.md` - High-level system design with diagrams
- `LOW_LEVEL_DESIGN.md` - Detailed module design and schemas
- `AGENTS.md` - Developer guide with code style patterns
- `docs/dev.md` - Cross-session memory implementation notes
- `docs/POSTGRESQL_INSTRUMENTATION.md` - PostgreSQL schema for telemetry
- `README.md` - User-facing setup and usage guide

## Current Implementation Status

| Component | Status |
|-----------|--------|
| MCP Server | ✅ Implemented |
| S3 Backend | ✅ Implemented |
| Local Backend | ✅ Implemented |
| REST API (basic) | ✅ Implemented |
| Cross-Session Memory | ✅ Implemented (Neo4j + ChromaDB) |
| BAML Integration | ✅ Implemented |
| Prompt Judgement Engine | 🔧 Partial (enhancer/judge implemented) |
| Data Extractor Worker | 🔧 Required |
| PostgreSQL Instrumentation | 🔧 Required |
| OpenSearch Integration | 🔧 Required |
| Interceptor Handler (Claude Code) | 🔧 Required |
