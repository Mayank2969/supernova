# Supernova - Implementation Plan

## Phase 1: HTTP Proxy Capture ✅ COMPLETE

### Goal
Capture raw LLM API traffic via HTTP proxy.

### What Was Built
- `proxy.py` - mitmproxy addon for LLM traffic interception
- CLI command `supernova proxy`
- Async queue + background S3 worker
- Support for: Anthropic, OpenAI, Google, Groq, Mistral, Cohere

### Result
Works for CLI tools and Python scripts. Does NOT work for Antigravity due to internal SDK bypassing proxy.

---

## Phase 2: File Watcher (Existing) ✅ WORKING

### What It Does
Watches `~/.gemini/antigravity/conversations/*.pb` for changes and uploads to S3.

### Limitation
Files are encrypted/encoded - cannot extract conversation content.

---

## Phase 3: Antigravity Native Capture ❌ BLOCKED

### Research Findings

| Approach | Result |
|----------|--------|
| VS Code Extension | ❌ Cannot intercept other extensions (security isolation) |
| Extension CDP Hook | ❌ No access to host BrowserWindow |
| Read .pb Files | ❌ Content is encrypted |
| HTTP Proxy (mitmproxy) | ❌ Antigravity uses internal endpoint, bypasses proxy |
| DNS interception | ❌ Did not work |
| Binary patching | ❌ Did not work |

### Key Discovery (elad12390/antigravity-proxy)

Antigravity does NOT use `generativelanguage.googleapis.com`. It uses:
```
https://daily-cloudcode-pa.sandbox.googleapis.com/v1internal:streamGenerateContent?alt=sse
```

The connection uses a complex **handshake + socket-based/TLS flow** that standard proxies cannot intercept.

### Status: ❌ NO WORKING SOLUTION

### Next Steps
1. Monitor `elad12390/antigravity-proxy` for updates
2. Request official export API from Google
3. Focus on tractable IDEs (Claude Code, Aider, Cursor)

---

## Phase 4: Semantic Processing (Future)

### Goal
Extract structured facts from raw LLM logs (mem0-style).

### Components
- Fact extraction via LLM
- Vector DB for semantic search
- Deduplication and quality filtering
- Graph relationships

### Deferred because
Raw capture must work first. Semantic layer can be added later as a processing pipeline on stored data.


