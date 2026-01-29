# Engineering Proposal: Reliability, Privacy, and High-Accuracy Memory

## 1. Reliability (P0): Local Persistence & Retry Logic
**Objective:** Eliminate data loss and ensure 100% durability.

*   **Solution: SQLite Write-Ahead Log (WAL).** 
    *   Instead of `queue.Queue`, we implement a `DiskQueue` backed by SQLite.
    *   Every `log_*` call immediately writes the payload to a local `pending_logs` table before returning success to the IDE.
    *   **The Worker:** The background worker pulls from SQLite, processes, and marks as `completed` only after S3/DB confirmation.
*   **Retry Strategy:** Implement exponential backoff for S3 and DB writes. If a backend is down, the log stays in SQLite until the connection is restored.
*   **Trade-off:** Minimal increase in local disk I/O latency (negligible for CLI/IDE use cases).

## 2. Privacy (P0): Multi-Stage Scrubbing Pipeline
**Objective:** Sanitize data before it touches any persistent store.

*   **Solution: The `ScrubbingMiddleware`.**
    *   **Stage 1 (Regex/Pattern):** High-speed redaction of API keys, Tokens (Github, OpenAI, AWS), and Emails.
    *   **Stage 2 (NLP/Presidio):** (Optional/Async) Use a lightweight model or library like `Microsoft Presidio` to mask Names and Locations.
*   **Selective Persistence:** Allow the user to prefix a prompt with `/private` to skip VectorDB/OpenSearch indexing while still logging the raw data to an encrypted S3 bucket.
*   **Trade-off:** Scrubbing adds ~50-100ms to the ingestion pipeline.

## 3. Read Path Optimization: Hybrid Retrieval & Context Compression
**Objective:** High accuracy retrieval with minimal tokens and latency.

*   **Solution A: Reciprocal Rank Fusion (RRF).**
    *   Instead of N+1 queries, we fetch top-K from **ChromaDB** (Semantic) and **OpenSearch** (Performance Score) in parallel.
    *   Use RRF to re-rank these results. Then, and only then, query **Neo4j** for the "Graph Neighbors" of the top 3 results to get related code files.
*   **Solution B: Context Summarization (The "Memory Map").**
    *   Instead of prepending raw logs, use an LLM (or BAML) to generate a **"Session TL;DR"**.
    *   Store these summaries in the VectorDB. When retrieving context, provide the *Summary* first, and only provide *Raw Details* if the agent explicitly requests them via a new `read_log_details` tool.
*   **Solution C: Conditional Retrieval.**
    *   The "Enhancer" should not run on every prompt. Use a lightweight classifier (or keyword trigger) to decide if context retrieval is necessary.
*   **Trade-off:** Summarization adds cost during ingestion but significantly reduces cost and increases accuracy during retrieval.

## 4. Unified Read Interface (User Perspective)
*   **Action:** Add a `query_memory` tool to the MCP Server. 
    *   Allows the agent to say: "Have I encountered this error before?" or "What was the design decision for the S3 backend?"
    *   This provides a direct, high-speed read path that bypasses the "prepending" logic, putting the agent in control of its own context.
