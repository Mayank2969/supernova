# High-Standard User Perspective: Architectural Gaps

As a user/agent relying on Supernova for "Infinite Memory" and "Prompt Judgement," several architectural flaws currently break the trust and utility of the system.

### 1. The "Amnesia" Risk (Reliability - P0)
*   **Volatile In-Memory Queue:** The system currently queues interactions in RAM. If the Supernova server crashes or the IDE restarts, the last several interactions (potentially the most critical ones containing recent context) are lost forever. For a "logger," losing data is a terminal failure.
*   **Silent Failures:** If the S3 backend or PostgreSQL is down, the interaction is simply dropped after a failed attempt. There is no "Retry with Persistence," meaning my agent's history has "holes" that it isn't even aware of.

### 2. Privacy & Trust Erosion (Scrubbing - P0)
*   **Secret & PII Leakage:** Every API key, password, or customer email I mention in a prompt is currently stored in plaintext across four different databases (S3, Postgres, OpenSearch, VectorDB).
*   **No "Opt-Out" Context:** There is no way to mark a specific interaction as "sensitive" to prevent it from being stored in the semantic memory (VectorDB), potentially leading to leakage in future prompt enhancements.

### 3. Context Dilution & High Latency (Read Path)
*   **The "Context Stuffing" Problem:** The current read flow prepends raw historical interactions to my prompts. This increases token costs significantly and distracts the LLM with low-signal data, often making the "enhanced" prompt worse than the original.
*   **Latency-Accuracy Trade-off:** Retrieving context from three separate stores (Neo4j for relations, Chroma for semantics, OpenSearch for scores) takes too long. If retrieval takes 5-10 seconds, the "agentic" experience feels sluggish and disconnected.
*   **Stale Metrics:** The "Relevance Score" used for enhancement is often based on simple keyword or vector similarity. It doesn't take into account whether the *outcome* of that past interaction was successful (Feedback Loop gap).

### 4. Fragmented User Experience (Data Silos)
*   **Query Blindness:** As a user, I cannot easily "search" my own memory through the CLI/Agent. I have to hope the "Enhancer" finds the right context. There is no transparent "Google for my AI interactions" that is both fast and accurate.
*   **Tool Call Overhead:** The agent has to wait for background processing to finish before it can "see" its own logs in the knowledge base, creating a lag in self-correction.
