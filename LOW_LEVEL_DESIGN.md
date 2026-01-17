# Supernova Low-Level Design

> Detailed technical design for the Supernova LLM prompt judgement system.

---

## Table of Contents

1. [Module Structure](#module-structure)
2. [Data Ingestion Layer](#data-ingestion-layer)
3. [Data Processing Layer](#data-processing-layer)
4. [Prompt Judgement Engine](#prompt-judgement-engine)
5. [Storage Layer](#storage-layer)
6. [API Layer](#api-layer)
7. [Configuration & Settings](#configuration--settings)
8. [Data Models](#data-models)
9. [Required Modules](#required-modules)

---

## Module Structure

```
src/supernova/
├── __init__.py
├── __main__.py
├── config.py              # Settings management (pydantic-settings)
├── models.py              # Core data models (Pydantic)
├── mcp_server.py          # MCP Protocol handler
├── api.py                 # REST API (FastAPI)
├── cli.py                 # CLI entry point
├── capture.py             # Data capture utilities
│
├── backends/              # Storage backends
│   ├── __init__.py
│   ├── base.py            # Abstract StorageBackend
│   ├── s3.py              # S3Backend implementation
│   └── local.py           # LocalBackend (fallback)
│
├── handlers/              # [REQUIRED] AI assistant handlers
│   ├── __init__.py
│   ├── base.py            # Abstract Handler interface
│   ├── mcp_handler.py     # MCP-based handler (Antigravity)
│   └── interceptor.py     # [REQUIRED] Interceptor handler (Claude Code)
│
├── workers/               # [REQUIRED] Data processing workers
│   ├── __init__.py
│   ├── data_extractor.py  # Worker 1: S3 → PostgreSQL
│   └── scheduler.py       # Job scheduling
│
├── judgement/             # [REQUIRED] Prompt judgement engine
│   ├── __init__.py
│   ├── engine.py          # Core judgement logic
│   ├── enhancer.py        # Prompt enhancement (RAG + BAML)
│   ├── judge.py           # LLM Judge comparison
│   └── rag/               # RAG implementation
│       ├── __init__.py
│       ├── embeddings.py  # Embedding generation
│       └── retriever.py   # Best practices retrieval
│
└── integrations/          # [REQUIRED] External integrations
    ├── __init__.py
    ├── baml.py            # BAML structured prompts
    ├── opensearch.py      # OpenSearch client
    └── postgres.py        # PostgreSQL client
```

---

## Data Ingestion Layer

### MCP Handler (Current Implementation)

The MCP Server is the primary ingestion mechanism for MCP-compatible AI assistants.

```mermaid
sequenceDiagram
    participant AI as AI Assistant (Antigravity)
    participant MCP as MCP Server
    participant Backend as StorageBackend
    participant S3 as S3 Storage

    AI->>MCP: Tool Call (log_interaction)
    MCP->>MCP: Validate & Parse Arguments
    MCP->>MCP: Create LogEntry
    MCP->>Backend: get_backend()
    Backend-->>MCP: S3Backend instance
    MCP->>S3: write(entries)
    S3-->>MCP: Success
    MCP-->>AI: TextContent response
```

#### File: `mcp_server.py`

| Function | Description |
|----------|-------------|
| `get_backend()` | Factory function, returns S3Backend or LocalBackend |
| `save_log(data)` | Wraps data in LogEntry, writes to backend |
| `list_tools()` | Exposes available MCP tools |
| `call_tool(name, args)` | Dispatch handler for tool calls |
| `run_server()` | Starts stdio-based MCP server |

#### MCP Tools

| Tool | Purpose | Required Args | Optional Args |
|------|---------|---------------|---------------|
| `log_conversation` | Log general conversation | `content` | `conversation_id`, `metadata` |
| `log_interaction` | Log user-assistant pair | `user_message`, `assistant_response` | `conversation_id`, `metadata` |
| `log_code_change` | Log file modification | `file_path`, `change_description` | `reason`, `diff` |

---

### Handler Interface (Required)

```python
# handlers/base.py
from abc import ABC, abstractmethod
from typing import AsyncIterator
from supernova.models import LogEntry

class Handler(ABC):
    """Abstract base for AI assistant handlers."""
    
    @abstractmethod
    async def connect(self) -> None:
        """Establish connection to AI assistant."""
        pass
    
    @abstractmethod
    async def stream_events(self) -> AsyncIterator[LogEntry]:
        """Stream captured events as LogEntry objects."""
        pass
    
    @abstractmethod
    async def disconnect(self) -> None:
        """Clean up connection."""
        pass
```

| Handler | AI Assistant | Transport | Status |
|---------|--------------|-----------|--------|
| `MCPHandler` | Antigravity | MCP Protocol (stdio) | ✅ Implemented |
| `InterceptorHandler` | Claude Code | File system / IPC | 🔧 Required |

---

## Data Processing Layer

### Worker 1: Data Extractor (Required)

Responsible for pulling raw JSONL from S3 and extracting structured metrics to PostgreSQL.

```mermaid
flowchart LR
    subgraph Input
        S3[(S3 JSONL)]
    end
    
    subgraph Worker["Worker 1: Data Extractor"]
        Poll[Poll for New Files]
        Parse[Parse JSONL]
        Extract[Extract Metrics]
        Transform[Transform to Rows]
    end
    
    subgraph Output
        PG[(PostgreSQL)]
    end
    
    S3 --> Poll --> Parse --> Extract --> Transform --> PG
```

#### Design: `workers/data_extractor.py`

```python
class DataExtractor:
    """Worker that extracts metrics from S3 logs to PostgreSQL."""
    
    def __init__(
        self,
        s3_client: S3Backend,
        pg_client: PostgresClient,
        poll_interval: int = 60,
    ):
        self._s3 = s3_client
        self._pg = pg_client
        self._interval = poll_interval
        self._last_processed: Optional[str] = None
    
    async def run(self) -> None:
        """Main worker loop."""
        while True:
            await self._process_new_files()
            await asyncio.sleep(self._interval)
    
    async def _process_new_files(self) -> None:
        """Fetch and process new S3 objects."""
        files = await self._s3.list_objects_since(self._last_processed)
        for file_key in files:
            entries = await self._s3.read_jsonl(file_key)
            metrics = [self._extract_metrics(e) for e in entries]
            await self._pg.insert_batch(metrics)
            self._last_processed = file_key
    
    def _extract_metrics(self, entry: LogEntry) -> dict:
        """Extract quality metrics from raw log entry."""
        raw = entry.raw_data
        return {
            "session_id": raw.get("conversation_id"),
            "timestamp": entry.timestamp,
            "request_char_count": raw.get("metadata", {}).get("request_char_count"),
            "response_char_count": raw.get("metadata", {}).get("response_char_count"),
            "tools_invoked": raw.get("metadata", {}).get("tools_invoked", []),
            "files_modified": raw.get("metadata", {}).get("files_modified", 0),
            "error_occurred": raw.get("metadata", {}).get("error_occurred", False),
            "turn_number": raw.get("metadata", {}).get("turn_number"),
            # ... additional metrics
        }
```

#### PostgreSQL Schema

```sql
-- Quality metrics table
CREATE TABLE conversation_metrics (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    session_id VARCHAR(255) NOT NULL,
    timestamp TIMESTAMPTZ NOT NULL,
    
    -- Request metrics
    request_char_count INT,
    request_has_code_blocks BOOLEAN,
    request_duration_ms INT,
    
    -- Response metrics
    response_char_count INT,
    tools_invoked TEXT[],
    files_read INT,
    files_modified INT,
    error_occurred BOOLEAN DEFAULT FALSE,
    turn_number INT,
    
    -- Context metrics
    active_file_path TEXT,
    active_file_language VARCHAR(50),
    open_files_count INT,
    
    -- Codebase metrics
    git_branch VARCHAR(255),
    has_dirty_working_tree BOOLEAN,
    project_type VARCHAR(100),
    
    -- Flow metrics
    is_follow_up BOOLEAN,
    conversation_turn_count INT,
    
    -- Indexing
    created_at TIMESTAMPTZ DEFAULT NOW(),
    raw_s3_key TEXT
);

CREATE INDEX idx_metrics_session ON conversation_metrics(session_id);
CREATE INDEX idx_metrics_timestamp ON conversation_metrics(timestamp);
CREATE INDEX idx_metrics_project_type ON conversation_metrics(project_type);
```

---

## Prompt Judgement Engine

The core intelligence layer that evaluates and enhances prompts.

### Track A: Standalone Prompt Evaluation

```mermaid
sequenceDiagram
    participant Input as Original Prompt
    participant RAG as RAG Retriever
    participant BAML as BAML Parser
    participant Enhancer as Prompt Enhancer
    participant Judge as LLM Judge
    participant OS as OpenSearch

    Input->>RAG: Fetch best practices
    RAG-->>Enhancer: Relevant context
    Input->>BAML: Structure prompt
    BAML-->>Enhancer: Structured format
    Enhancer->>Enhancer: Apply LLM reasoning
    Enhancer-->>Judge: Enhanced prompt
    Input-->>Judge: Original prompt
    Judge->>Judge: Compare & evaluate
    Judge->>OS: Store evaluation report
```

#### Design: `judgement/enhancer.py`

```python
from typing import Optional
from dataclasses import dataclass

@dataclass
class EnhancedPrompt:
    """Result of prompt enhancement."""
    original: str
    enhanced: str
    reasoning: str
    best_practices_used: list[str]
    structure_changes: dict

class PromptEnhancer:
    """Enhances prompts using RAG + BAML + LLM reasoning."""
    
    def __init__(
        self,
        llm_client: LLMClient,
        rag_retriever: RAGRetriever,
        baml_parser: BAMLParser,
    ):
        self._llm = llm_client
        self._rag = rag_retriever
        self._baml = baml_parser
    
    async def enhance(self, prompt: str) -> EnhancedPrompt:
        """Enhance a single prompt."""
        # 1. Retrieve best practices
        practices = await self._rag.retrieve(prompt, top_k=5)
        
        # 2. Parse into structured format
        structured = await self._baml.parse(prompt)
        
        # 3. Apply LLM reasoning
        enhanced = await self._llm.generate(
            system_prompt=ENHANCEMENT_SYSTEM_PROMPT,
            user_prompt=self._build_enhancement_prompt(
                original=prompt,
                practices=practices,
                structured=structured,
            ),
        )
        
        return EnhancedPrompt(
            original=prompt,
            enhanced=enhanced.content,
            reasoning=enhanced.reasoning,
            best_practices_used=[p.id for p in practices],
            structure_changes=structured.diff(enhanced.structure),
        )
```

#### Design: `judgement/judge.py`

```python
@dataclass
class EvaluationReport:
    """Result of LLM judge comparison."""
    original_score: float  # 0-1
    enhanced_score: float  # 0-1
    improvement_delta: float
    categories: dict[str, CategoryScore]
    recommendations: list[str]
    verdict: str  # "improved" | "unchanged" | "degraded"

class LLMJudge:
    """Compares original vs enhanced prompts."""
    
    EVALUATION_CATEGORIES = [
        "clarity",
        "specificity",
        "actionability",
        "context_completeness",
        "constraint_definition",
    ]
    
    def __init__(self, llm_client: LLMClient):
        self._llm = llm_client
    
    async def evaluate(
        self,
        original: str,
        enhanced: str,
    ) -> EvaluationReport:
        """Compare and score original vs enhanced prompt."""
        response = await self._llm.generate(
            system_prompt=JUDGE_SYSTEM_PROMPT,
            user_prompt=self._build_comparison_prompt(original, enhanced),
            response_format=EvaluationReport,  # Structured output
        )
        return response
```

### Track B: Session Prompt Evaluation

Extends Track A with session context.

```python
class SessionEvaluator:
    """Evaluates prompts in session context."""
    
    def __init__(
        self,
        enhancer: PromptEnhancer,
        judge: LLMJudge,
        s3_client: S3Backend,
        opensearch: OpenSearchClient,
    ):
        self._enhancer = enhancer
        self._judge = judge
        self._s3 = s3_client
        self._os = opensearch
    
    async def evaluate_session(self, session_id: str) -> SessionReport:
        """Evaluate all prompts in a session with context."""
        # 1. Fetch session prompts from S3
        prompts = await self._s3.get_session_prompts(session_id)
        
        # 2. Fetch previous enhanced docs from OpenSearch
        previous = await self._os.search(
            index="enhanced_prompts",
            query={"term": {"session_id": session_id}},
        )
        
        # 3. Enhance with session context
        enhanced = await self._enhancer.enhance_with_context(
            prompts=prompts,
            previous_enhancements=previous,
        )
        
        # 4. Judge session-level improvements
        report = await self._judge.evaluate_session(
            original_session=prompts,
            enhanced_session=enhanced,
        )
        
        # 5. Persist results
        await self._os.upsert_documents(report.documents)
        
        return report
```

---

## Storage Layer

### Backend Interface

```python
# backends/base.py
class StorageBackend(ABC):
    """Abstract base class for storage backends."""
    
    @abstractmethod
    def write(self, entries: list[LogEntry]) -> None:
        """Write batch of log entries to storage."""
        pass
    
    @abstractmethod
    def is_available(self) -> bool:
        """Check if backend is available/configured."""
        pass
```

### S3Backend (Implemented)

| Method | Description |
|--------|-------------|
| `__init__(bucket, prefix, ...)` | Initialize with S3 connection params |
| `from_settings(settings)` | Factory from Settings object |
| `_get_client()` | Lazy-load boto3 client |
| `write(entries)` | Write batch as JSONL to S3 |
| `is_available()` | Check bucket accessibility |

#### S3 Key Structure

```
s3://{bucket}/{prefix}/{YYYY}/{MM}/{DD}/{HH-MM-SS}-{uuid8}.jsonl
```

Example: `s3://supernova-logs/supernova/2026/01/16/14-30-00-a1b2c3d4.jsonl`

### Storage Summary

| Storage | Purpose | Format | Current Status |
|---------|---------|--------|----------------|
| S3 | Raw log dump | JSONL (partitioned by date) | ✅ Implemented |
| PostgreSQL | Structured metrics | Relational tables | 🔧 Required |
| OpenSearch | Evaluation reports | Indexed JSON docs | 🔧 Required |

---

## API Layer

### REST API (FastAPI)

#### File: `api.py`

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/health` | GET | Health check |
| `/logs` | GET | List logs from S3 |
| `/logs/latest` | GET | Get most recent MCP log |
| `/logs/{key}` | GET | Get specific log by S3 key |

#### Required Endpoints

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/metrics` | GET | Query PostgreSQL metrics |
| `/evaluations` | GET | Query OpenSearch evaluations |
| `/evaluations/{id}` | GET | Get specific evaluation report |
| `/prompts/enhance` | POST | Trigger prompt enhancement |
| `/sessions/{id}/evaluate` | POST | Trigger session evaluation |

---

## Configuration & Settings

### File: `config.py`

Settings are managed via Pydantic Settings with environment variable binding:

| Setting | Env Var | Default | Description |
|---------|---------|---------|-------------|
| `s3_bucket` | `SUPERNOVA_S3_BUCKET` | `None` | S3 bucket name |
| `s3_prefix` | `SUPERNOVA_S3_PREFIX` | `"supernova"` | Key prefix |
| `s3_region` | `SUPERNOVA_S3_REGION` | `None` | AWS region |
| `aws_access_key_id` | `AWS_ACCESS_KEY_ID` | `None` | AWS credentials |
| `aws_secret_access_key` | `AWS_SECRET_ACCESS_KEY` | `None` | AWS credentials |
| `aws_endpoint_url` | `AWS_ENDPOINT_URL` | `None` | Custom endpoint (MinIO) |
| `batch_size` | `SUPERNOVA_BATCH_SIZE` | `100` | Batch size for writes |
| `flush_interval` | `SUPERNOVA_FLUSH_INTERVAL` | `5.0` | Seconds between flushes |

### Required Settings

| Setting | Env Var | Description |
|---------|---------|-------------|
| `postgres_url` | `SUPERNOVA_POSTGRES_URL` | PostgreSQL connection |
| `opensearch_url` | `SUPERNOVA_OPENSEARCH_URL` | OpenSearch endpoint |
| `llm_provider` | `SUPERNOVA_LLM_PROVIDER` | LLM provider (gemini/openai) |
| `llm_api_key` | `SUPERNOVA_LLM_API_KEY` | LLM API key |

---

## Data Models

### File: `models.py`

#### `Interaction`

```python
class Interaction(BaseModel):
    """Single LLM interaction extracted from IDE conversation."""
    
    id: str = Field(default_factory=lambda: str(uuid4()))
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    
    # Source
    ide: str              # antigravity, claude_code, cursor
    conversation_id: str
    file_path: str
    
    # Content
    role: str             # user, assistant, system
    content: str
    
    # Metadata
    model: Optional[str] = None
    tokens: Optional[int] = None
    metadata: dict[str, Any] = Field(default_factory=dict)
```

#### `LogEntry`

```python
class LogEntry(BaseModel):
    """Batch of interactions to persist."""
    
    id: str = Field(default_factory=lambda: str(uuid4()))
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    
    ide: str
    conversation_id: str
    file_path: str
    
    # Raw data for maximum flexibility
    raw_data: dict[str, Any]
    
    # Extracted interactions (optional)
    interactions: list[Interaction] = Field(default_factory=list)
```

### Required Models

```python
# For PostgreSQL metrics
class ConversationMetrics(BaseModel):
    """Structured metrics extracted from raw logs."""
    session_id: str
    timestamp: datetime
    request_char_count: int
    response_char_count: int
    tools_invoked: list[str]
    files_modified: int
    error_occurred: bool
    # ... additional fields per schema

# For OpenSearch evaluations
class EvaluationDocument(BaseModel):
    """Evaluation report stored in OpenSearch."""
    id: str
    session_id: str
    prompt_id: str
    original_prompt: str
    enhanced_prompt: str
    score_original: float
    score_enhanced: float
    improvement_delta: float
    categories: dict[str, float]
    recommendations: list[str]
    created_at: datetime
```

---

## Required Modules

### RAG Integration

```python
# judgement/rag/retriever.py
class RAGRetriever:
    """Retrieves best practices for prompt enhancement."""
    
    def __init__(
        self,
        embedding_model: EmbeddingModel,
        vector_store: VectorStore,
    ):
        self._embeddings = embedding_model
        self._store = vector_store
    
    async def retrieve(
        self,
        query: str,
        top_k: int = 5,
    ) -> list[BestPractice]:
        """Retrieve relevant best practices."""
        embedding = await self._embeddings.embed(query)
        results = await self._store.search(embedding, top_k=top_k)
        return [BestPractice.from_doc(r) for r in results]
```

### BAML Integration

> **Package**: `pip install baml-py`
> **Docs**: [docs.boundaryml.com](https://docs.boundaryml.com)

BAML (Basically a Made-up Language) is a DSL for building reliable AI workflows with typed inputs/outputs.

#### File Structure

```
src/supernova/
├── baml_src/                    # BAML source files
│   ├── prompt_analysis.baml     # Prompt analysis functions
│   ├── prompt_enhancement.baml  # Enhancement functions
│   ├── evaluation.baml          # Judge evaluation functions
│   └── clients.baml             # LLM client definitions
│
└── integrations/
    └── baml.py                  # Python wrapper
```

#### BAML Source: `baml_src/clients.baml`

```baml
// LLM Client definitions
client<llm> GeminiFlash {
  provider google-ai
  options {
    model "gemini-2.0-flash"
    api_key env.GOOGLE_API_KEY
  }
}

client<llm> DefaultLLM {
  provider fallback
  options {
    strategy [GeminiFlash]
  }
}
```

#### BAML Source: `baml_src/prompt_analysis.baml`

```baml
class PromptComponent {
  type "instruction" | "context" | "constraint" | "example" | "output_format"
  content string
  line_start int
  line_end int
}

class PromptStructure {
  components PromptComponent[]
  has_clear_goal bool
  has_constraints bool
  has_examples bool
  estimated_complexity "simple" | "moderate" | "complex"
}

class PromptIssue {
  severity "low" | "medium" | "high"
  category "clarity" | "specificity" | "context" | "format"
  description string
  suggestion string
}

class PromptAnalysis {
  structure PromptStructure
  issues PromptIssue[]
  overall_score float @description("0.0 to 1.0")
  summary string
}

function AnalyzePrompt(prompt: string) -> PromptAnalysis {
  client DefaultLLM
  prompt #"
    Analyze the following prompt structure and issues.
    {{ ctx.output_format }}
    
    PROMPT: {{ prompt }}
  "#
}
```

#### BAML Source: `baml_src/evaluation.baml`

```baml
class CategoryScore {
  category string
  score float
  reasoning string
}

class EvaluationReport {
  original_score float
  enhanced_score float
  improvement_delta float
  categories CategoryScore[]
  recommendations string[]
  verdict "improved" | "unchanged" | "degraded"
}

function JudgePrompts(original: string, enhanced: string) -> EvaluationReport {
  client DefaultLLM
  prompt #"
    Compare prompts as an impartial judge.
    {{ ctx.output_format }}
    
    ORIGINAL: {{ original }}
    ENHANCED: {{ enhanced }}
  "#
}
```

#### Python Integration: `integrations/baml.py`

```python
"""BAML integration for structured prompt processing."""

from baml_client import b
from baml_client.types import PromptAnalysis, EnhancedPrompt, EvaluationReport


class BAMLPromptProcessor:
    """Processes prompts using BAML for structured analysis."""
    
    async def analyze(self, prompt: str) -> PromptAnalysis:
        """Analyze prompt structure and identify issues."""
        return await b.AnalyzePrompt(prompt)
    
    async def judge(self, original: str, enhanced: str) -> EvaluationReport:
        """Compare original vs enhanced prompts."""
        return await b.JudgePrompts(original=original, enhanced=enhanced)
    
    async def full_pipeline(self, prompt: str, best_practices: list):
        """Full pipeline: analyze → enhance → judge."""
        analysis = await self.analyze(prompt)
        enhanced = await b.EnhancePrompt(prompt, analysis, best_practices)
        report = await self.judge(prompt, enhanced.enhanced)
        return analysis, enhanced, report


# Streaming support
class BAMLStreamingProcessor:
    """Streaming processor for partial results."""
    
    async def analyze_streaming(self, prompt: str):
        stream = b.stream.AnalyzePrompt(prompt)
        async for partial in stream:
            yield partial
```

#### Setup

```bash
pip install baml-py
baml-cli generate  # Creates baml_client/ with typed models
```

---

## Appendix: IDE Path Auto-Detection

```python
# config.py
IDE_PATHS = {
    "antigravity": Path.home() / ".gemini" / "antigravity" / "conversations",
    "claude_code": Path.home() / ".claude" / "projects",
    "cursor": Path.home() / "Library" / "Application Support" / "Cursor" / "User" / "workspaceStorage",
}
```

---

## Summary

| Layer | Current Status | Key Files |
|-------|----------------|-----------|
| Data Ingestion | ✅ MCP Handler | `mcp_server.py` |
| Storage Backend | ✅ S3Backend | `backends/s3.py` |
| REST API | ✅ Basic | `api.py` |
| Data Processing | 🔧 Required | `workers/` |
| Prompt Judgement | 🔧 Required | `judgement/` |
| RAG/BAML | 🔧 Required | `integrations/` |
