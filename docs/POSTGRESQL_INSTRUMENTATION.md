# PostgreSQL as Instrumentation Layer - Supernova

> PostgreSQL is the **observability & telemetry backbone** for Supernova—tracking LLM behavior, worker performance, tool patterns, and system health. OpenSearch handles evaluations; Vector DB handles embeddings.

---

## Storage Architecture

```mermaid
flowchart TD
    subgraph Ingestion
        MCP[MCP Server] --> S3[(S3 Raw Logs)]
    end
    
    subgraph Processing
        S3 --> W1[Data Extractor]
        S3 --> W2[Judgement Worker]
    end
    
    subgraph Specialized Storage
        W1 --> PG[(PostgreSQL)]
        W2 --> OS[(OpenSearch)]
        W2 --> VDB[(Vector DB)]
    end
    
    subgraph Purpose
        PG --> I["📊 INSTRUMENTATION
        • LLM Call Telemetry
        • Worker Performance  
        • Tool Usage Patterns
        • Error Tracking
        • Cost Accounting"]
        
        OS --> E["📄 EVALUATIONS
        • Prompt Reports
        • Enhancement Docs
        • Quality Scores
        • Text Search"]
        
        VDB --> S["🧠 SEMANTIC
        • Prompt Embeddings
        • Similarity Search
        • RAG Retrieval"]
    end
    
    style PG fill:#4CAF50
    style OS fill:#2196F3
    style VDB fill:#9C27B0
```

---

## Current State: Gaps in Instrumentation

### What's There

| Field | Value for Instrumentation |
|-------|---------------------------|
| `tools_invoked` | ✅ Which tools, but no duration/success per tool |
| `files_modified` | ✅ Count only, no sizes |
| `error_occurred` | ✅ Boolean flag only |
| `turn_number` | ✅ Conversation position |

### What's Missing

| Category | Missing Instrumentation | Why It Matters |
|----------|------------------------|----------------|
| **LLM Telemetry** | Model, tokens, latency, cost | Can't track spend or optimize model selection |
| **Worker Metrics** | Run times, batch sizes, queue depth | Can't identify bottlenecks |
| **Tool Details** | Duration per tool, retry count, failure reasons | Can't optimize tool performance |
| **Error Context** | Error types, messages, stack traces | Can't debug systematically |
| **Storage Ops** | S3/OpenSearch latencies, cache hits | Can't tune infrastructure |

---

## Proposed Instrumentation Schema

### 1. LLM Call Telemetry

Track every LLM invocation across the system:

```sql
CREATE TABLE llm_calls (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    
    -- Context
    session_id VARCHAR(255),
    component VARCHAR(50) NOT NULL,        -- 'enhancer', 'judge', 'analyzer', 'rag'
    operation VARCHAR(50) NOT NULL,        -- 'enhance_prompt', 'evaluate', 'classify_intent'
    
    -- LLM Details
    provider VARCHAR(30) NOT NULL,         -- 'google', 'openai', 'anthropic'
    model VARCHAR(100) NOT NULL,           -- 'gemini-2.0-flash-exp', 'gpt-4o'
    
    -- Token Accounting
    tokens_input INT NOT NULL,
    tokens_output INT NOT NULL,
    tokens_total INT GENERATED ALWAYS AS (tokens_input + tokens_output) STORED,
    
    -- Performance
    latency_ms INT NOT NULL,
    
    -- Cost (calculated from provider pricing)
    cost_usd DECIMAL(10, 6),
    
    -- Outcome
    success BOOLEAN NOT NULL DEFAULT true,
    error_type VARCHAR(100),               -- 'rate_limit', 'timeout', 'invalid_response'
    
    -- Timing
    started_at TIMESTAMPTZ NOT NULL,
    completed_at TIMESTAMPTZ NOT NULL,
    
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX idx_llm_calls_session ON llm_calls(session_id);
CREATE INDEX idx_llm_calls_component ON llm_calls(component);
CREATE INDEX idx_llm_calls_model ON llm_calls(model);
CREATE INDEX idx_llm_calls_time ON llm_calls(started_at);
```

#### Sample Queries

```sql
-- Daily LLM spend by model
SELECT 
    DATE_TRUNC('day', started_at) AS day,
    model,
    SUM(cost_usd) AS total_cost,
    COUNT(*) AS calls,
    AVG(latency_ms) AS avg_latency_ms
FROM llm_calls
WHERE started_at > NOW() - INTERVAL '7 days'
GROUP BY day, model
ORDER BY day DESC, total_cost DESC;

-- Error rate by provider
SELECT 
    provider,
    COUNT(*) FILTER (WHERE success = false)::FLOAT / COUNT(*) AS error_rate,
    COUNT(*) AS total_calls
FROM llm_calls
GROUP BY provider;
```

---

### 2. Worker Run Metrics

Track each worker execution:

```sql
CREATE TABLE worker_runs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    
    -- Worker Identity
    worker_type VARCHAR(50) NOT NULL,      -- 'data_extractor', 'judgement', 'embedding'
    worker_instance VARCHAR(100),          -- For distributed workers
    
    -- Batch Processing
    files_processed INT NOT NULL DEFAULT 0,
    records_processed INT NOT NULL DEFAULT 0,
    records_failed INT NOT NULL DEFAULT 0,
    
    -- Performance
    duration_ms INT NOT NULL,
    memory_mb INT,                         -- Peak memory usage
    
    -- Status
    status VARCHAR(20) NOT NULL,           -- 'success', 'partial', 'failed'
    error_message TEXT,
    
    -- Timing
    started_at TIMESTAMPTZ NOT NULL,
    completed_at TIMESTAMPTZ NOT NULL,
    
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX idx_worker_runs_type ON worker_runs(worker_type);
CREATE INDEX idx_worker_runs_time ON worker_runs(started_at);
CREATE INDEX idx_worker_runs_status ON worker_runs(status);
```

---

### 3. Tool Invocation Details

Granular tool-level metrics (expanding on `tools_invoked`):

```sql
CREATE TABLE tool_invocations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    
    -- Context
    session_id VARCHAR(255),
    metric_id UUID REFERENCES conversation_metrics(id),
    
    -- Tool Details
    tool_name VARCHAR(100) NOT NULL,       -- 'view_file', 'run_command', 'grep_search'
    tool_category VARCHAR(50),             -- 'file_ops', 'search', 'execution', 'browser'
    
    -- Performance
    duration_ms INT,
    retries INT DEFAULT 0,
    
    -- Outcome
    success BOOLEAN NOT NULL,
    error_type VARCHAR(100),
    
    -- Data Volume
    input_bytes INT,
    output_bytes INT,
    
    invoked_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX idx_tool_inv_session ON tool_invocations(session_id);
CREATE INDEX idx_tool_inv_name ON tool_invocations(tool_name);
CREATE INDEX idx_tool_inv_time ON tool_invocations(invoked_at);
```

#### Sample Queries

```sql
-- Tool reliability ranking
SELECT 
    tool_name,
    COUNT(*) AS total_calls,
    COUNT(*) FILTER (WHERE success) * 100.0 / COUNT(*) AS success_rate,
    AVG(duration_ms) AS avg_duration,
    PERCENTILE_CONT(0.95) WITHIN GROUP (ORDER BY duration_ms) AS p95_duration
FROM tool_invocations
WHERE invoked_at > NOW() - INTERVAL '24 hours'
GROUP BY tool_name
ORDER BY total_calls DESC;
```

---

### 4. Error Event Tracking

Structured error logging for debugging:

```sql
CREATE TABLE error_events (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    
    -- Context
    session_id VARCHAR(255),
    component VARCHAR(50) NOT NULL,        -- 'mcp_server', 'worker', 'api', 'llm'
    operation VARCHAR(100),                -- 'log_interaction', 'enhance_prompt'
    
    -- Error Details
    error_type VARCHAR(100) NOT NULL,      -- 'ValidationError', 'LLMTimeout', 'S3Error'
    error_message TEXT NOT NULL,
    error_code VARCHAR(50),
    stack_trace TEXT,
    
    -- Request Context (for debugging)
    request_id VARCHAR(100),
    request_summary TEXT,                  -- First 500 chars of input
    
    -- Severity
    severity VARCHAR(20) NOT NULL,         -- 'debug', 'info', 'warning', 'error', 'critical'
    
    occurred_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX idx_errors_type ON error_events(error_type);
CREATE INDEX idx_errors_component ON error_events(component);
CREATE INDEX idx_errors_severity ON error_events(severity);
CREATE INDEX idx_errors_time ON error_events(occurred_at);
```

---

### 5. Cost Accounting (Aggregated)

Daily rollups for cost tracking:

```sql
CREATE TABLE cost_daily (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    
    date DATE NOT NULL,
    
    -- LLM Costs
    llm_cost_usd DECIMAL(10, 4),
    llm_calls_count INT,
    llm_tokens_total BIGINT,
    
    -- By Provider
    cost_by_provider JSONB,                -- {"google": 0.45, "openai": 1.20}
    
    -- By Operation
    cost_by_operation JSONB,               -- {"enhance": 0.80, "judge": 0.60}
    
    -- Storage Costs (if tracked)
    s3_requests_count INT,
    opensearch_queries_count INT,
    
    created_at TIMESTAMPTZ DEFAULT NOW(),
    
    UNIQUE(date)
);

CREATE INDEX idx_cost_date ON cost_daily(date);
```

---

## Instrumentation Collection Points

Where to instrument in Supernova:

```mermaid
flowchart TD
    subgraph MCP["MCP Server (mcp_server.py)"]
        A[log_interaction] --> I1[Instrument: tool_invocations]
        B[_extract_and_save_metrics] --> I2[Instrument: llm_calls]
        C[_run_judgement_pipeline] --> I3[Instrument: llm_calls, worker_runs]
    end
    
    subgraph Workers["Workers"]
        D[DataExtractor.run] --> I4[Instrument: worker_runs]
        E[PromptEnhancer.enhance] --> I5[Instrument: llm_calls]
        F[LLMJudge.evaluate] --> I6[Instrument: llm_calls]
    end
    
    subgraph Errors["Error Handling"]
        G[try/except blocks] --> I7[Instrument: error_events]
    end
    
    I1 --> PG[(PostgreSQL)]
    I2 --> PG
    I3 --> PG
    I4 --> PG
    I5 --> PG
    I6 --> PG
    I7 --> PG
```

---

## Enhanced `conversation_metrics` Table

Keep the existing table but add FK links and outcome fields:

```sql
ALTER TABLE conversation_metrics ADD COLUMN (
    -- Link to detailed telemetry
    llm_call_ids UUID[],                   -- References llm_calls.id
    
    -- Aggregated metrics from detail tables
    total_llm_latency_ms INT,
    total_llm_cost_usd DECIMAL(10, 6),
    tool_success_rate FLOAT,
    
    -- Outcome signals (from judgement pipeline)
    prompt_quality_score FLOAT,            -- From OpenSearch evaluation
    improvement_delta FLOAT,
    judgement_status VARCHAR(20)           -- 'pending', 'completed', 'skipped', 'failed'
);
```

---

## Dashboard Use Cases

| Dashboard | Key Metrics | Tables Used |
|-----------|-------------|-------------|
| **Cost Dashboard** | Daily spend, cost per session, model comparison | `llm_calls`, `cost_daily` |
| **Performance Dashboard** | P95 latencies, throughput, queue depth | `llm_calls`, `worker_runs` |
| **Reliability Dashboard** | Error rates, tool success rates, retry patterns | `error_events`, `tool_invocations` |
| **Usage Analytics** | Sessions/day, tools distribution, project types | `conversation_metrics`, `tool_invocations` |
| **LLM Efficiency** | Tokens per prompt, cache hit rate, model selection | `llm_calls` |

---

## Summary

| Aspect | Before | After |
|--------|--------|-------|
| **Focus** | Conversation counts | System behavior |
| **LLM Tracking** | None | Full telemetry (latency, cost, tokens) |
| **Workers** | None | Run metrics, batch stats |
| **Tools** | List only | Per-tool duration, success rate |
| **Errors** | Boolean | Structured events with context |
| **Cost** | None | Daily rollups, per-model, per-operation |

> [!IMPORTANT]
> PostgreSQL becomes the **single source of truth for operational metrics**—answering "how is the system behaving?" while OpenSearch answers "how good are the prompts?" and Vector DB answers "what's semantically similar?"
