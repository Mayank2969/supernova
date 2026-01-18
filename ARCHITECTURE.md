# Supernova Architecture Documentation

> **Supernova** is an LLM ultimate judgement system designed to improve prompts by understanding current prompt behaviour and creating metrics. Future iterations will intercept conversations in real-time to improve prompts on-the-fly.

![Supernova Architecture](docs/supernova_architecture_v2_1768509848893.png)

---

## System Overview

Supernova evaluates and enhances LLM prompts through a multi-stage pipeline:

| Stage | Purpose |
|-------|---------|
| **Data Ingestion** | Capture prompts and session details from AI assistants |
| **Data Processing** | Extract quality metrics and persist to structured storage |
| **Prompt Judgement** | Evaluate and enhance prompts using LLM reasoning |

---

## Architecture Components

### 1. Data Ingestion Layer

```mermaid
flowchart TD
    subgraph Current["Current Implementation"] 
        AG[AI Assistant - Antigravity] --> MH[MCP Handler]
        MH --> MCP[SuperNova MCP Server]
    end
    
    subgraph Future["Future Implementation"]
        CC[AI Assistant - Claude Code] -.-> IH[Interceptor Handler]
    end
    
    MCP --> Core[Supernova Core]
    IH -.-> Core
    Core --> S3[(S3 Storage)]
```

#### Handler Architecture

> [!IMPORTANT]
> Supernova supports **multiple handler types** for different AI assistant integrations. The MCP Server is **only** used for MCP-based handlers, not for all integrations.

**Current: MCP Handler**
- Uses MCP Server Protocol for AI assistants like Antigravity
- MCP Server captures conversation data via tool calls

**Future: Interceptor Handler**
- For AI assistants like Claude Code
- Uses interceptor-based approach (different persistence flow)
- Does NOT use MCP Server

#### Captured Data Points

| Category | Fields |
|----------|--------|
| **Session** | `session_id`, `session_title`, `timestamp`, `codebase_name` |
| **Context** | `active_file_path`, `active_file_language`, `open_files_count`, `open_files_list` |
| **Request** | `request_char_count`, `request_has_code_blocks`, `request_duration_ms` |
| **Response** | `tools_invoked`, `files_read`, `response_char_count`, `files_modified`, `error_occurred`, `turn_number` |
| **Codebase** | `git_branch`, `has_dirty_working_tree`, `workspace_root`, `project_type`, `has_uncommitted_changes` |
| **Flow** | `is_follow_up`, `previous_request_id`, `time_since_last_request`, `conversation_turn_count` |

---

### 2. Data Processing Layer

```mermaid
flowchart LR
    S3[(S3)] --> W1[Worker 1: Data Extractor]
    W1 --> PG[(PostgreSQL)]
```

**Worker 1: Data Extractor**
- Pulls raw conversation data from S3
- Extracts quality metrics from input
- Builds structured table rows
- Persists to PostgreSQL for analytics

---

### 3. Prompt Judgement Engine

The core intelligence of Supernova operates through two parallel evaluation tracks:

#### Track A: Standalone Prompt Evaluation

Evaluates individual prompts in isolation.

```mermaid
flowchart TD
    A[Original User Prompt] --> B[LLM Reasoning]
    B --> |RAG: Best Practices| C[Enhanced Prompt]
    B --> |BAML: Structure| C
    A --> D[LLM Judge]
    C --> D
    D --> E[Evaluation Report]
    E --> OS[(OpenSearch)]
```

**Process Flow:**
1. Take the original user prompt
2. Apply reasoning LLM with:
   - **RAG**: Best practices from sources like [12-factor agents](https://github.com/humanlayer/12-factor-agents)
   - **[BAML](https://github.com/BoundaryML/baml)**: Open source tool to convert prompt into structured format
3. Generate enhanced prompt
4. Pass both prompts to separate **LLM Judge** for comparison
5. Judge produces evaluation report with improvements
6. Convert to document and persist in **OpenSearch**

---

#### Track B: Session/Task Prompt Evaluation

Evaluates prompts in the context of entire sessions.

```mermaid
flowchart TD
    S3[(S3)] --> A[Fetch Older Session Prompts]
    OS1[(OpenSearch)] --> B[Fetch Previous Enhanced Prompts]
    A --> C[LLM Reasoning + RAG + BAML]
    B --> C
    C --> D[Enhanced Session Prompt]
    D --> E[LLM Judge]
    F[Original Session Prompts] --> E
    E --> G[Session Evaluation Report]
    G --> OS2[(OpenSearch: New Docs)]
    G --> OS3[(OpenSearch: Update Existing)]
```

**Process Flow:**
1. Fetch older session prompts from S3
2. Fetch previous enhanced prompt documents from OpenSearch
3. Apply reasoning LLM with RAG + BAML
4. Generate enhanced overall session prompt
5. Pass to **LLM Judge** for comparison
6. Produce session evaluation report
7. Store new documents in OpenSearch
8. Update existing enhanced prompt documents

---

## Storage Architecture

| Storage | Purpose | Data Type |
|---------|---------|-----------|
| **S3** | Raw data dump, session prompts | Unstructured JSON/JSONL |
| **PostgreSQL** | Structured metrics tables | Relational metrics data |
| **OpenSearch** | Document search, evaluation reports | Indexed documents |

---

## Key Technologies

| Component | Technology |
|-----------|------------|
| AI Integration | MCP Server Protocol |
| Prompt Enhancement | RAG, [BAML](https://github.com/BoundaryML/baml) (open source tool to convert prompts into structured format) |
| LLM Reasoning | Configurable LLM provider |
| Best Practices | 12-factor agents guidelines |

---

## Future Roadmap

> [!NOTE]
> Tomorrow's vision includes real-time conversation interception to improve prompts on-the-fly.

- [ ] Real-time prompt interception middleware
- [ ] Native Claude Code integration handler
- [ ] Cross-session learning and pattern detection
- [ ] Automated prompt improvement suggestions

---

## MCP Server Tools

### `log_interaction`
Logs user-assistant interaction pairs with full context.

### `log_code_change`
Logs file modifications with path and description.

### `log_conversation`
Logs conversation content with optional metadata.
