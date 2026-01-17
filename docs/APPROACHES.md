# Capture Approaches Analysis

## Overview

This document analyzes different approaches for capturing LLM interactions from AI coding assistants.

---

## Approach 1: HTTP Proxy (mitmproxy)

### How It Works
```
IDE → HTTP Proxy (8080) → LLM API
         ↓
    Supernova Queue → S3
```

### Pros
- Works for any HTTP-based LLM client
- Captures raw request/response
- IDE-agnostic
- No code modification needed

### Cons
- Requires SSL certificate installation
- Apps may bypass proxy (e.g., Antigravity)
- Adds network hop

### Status: ✅ Implemented
Works for: curl, Python, most CLI tools
Does NOT work for: Antigravity (bypasses proxy)

---

## Approach 2: File System Watcher

### How It Works
```
IDE writes → ~/.gemini/antigravity/conversations/*.pb
                    ↓
            Supernova Watcher → S3
```

### Pros
- No proxy complexity
- Works without any configuration
- Captures file changes reliably

### Cons
- Data may be encrypted (Antigravity)
- Only captures final state, not in-flight
- IDE-specific paths

### Status: ✅ Implemented
Works for: Metadata, conversation IDs
Limitation: Content is encrypted

---

## Approach 3: VS Code Extension

### How It Works
```
User Request → VS Code Extension (hook) → LLM API
                        ↓
                Supernova Logger → S3
```

### Pros
- Native integration
- Access to unencrypted data
- Can capture before storage

### Cons
- Requires extension development
- Tight coupling to IDE internals
- May break with updates

### Status: ❌ NOT FEASIBLE (Research Complete)

**Research Findings:**
- VS Code extensions CANNOT intercept other extensions' messages (security isolation)
- Extensions cannot access host BrowserWindow/CDP
- No global chat hook API exists
- Stored `.pb` files are encrypted

---

## Approach 4: Mem0-Style Wrapper

### How It Works
```
App Code → Mem0 Layer → LLM API
              ↓
        Fact Extraction → Vector DB + S3
```

### Pros
- Intelligent context compression
- Semantic search built-in
- Cross-session memory

### Cons
- Requires app code modification
- Can't capture closed-source apps
- Adds LLM call overhead

### Status: ❌ Not Suitable
Cannot inject into Antigravity or other closed-source IDEs.

---

## Approach 5: System Daemon + gRPC Proxy 🆕

### How It Works (Theory)
```
User installs → supernova install
                      ↓
            Daemon sets pf/iptables rules
                      ↓
Antigravity → daily-cloudcode-pa.sandbox.googleapis.com
                      ↓ (intercepted)
            Supernova gRPC Proxy (localhost)
                      ↓
            Capture → Forward to real API → S3
```

### ⚠️ Research Findings (elad12390/antigravity-proxy)

**Someone already tried this - it does NOT work reliably!**

| Attempted Approach | Result |
|-------------------|--------|
| mitmproxy MITM | ❌ Does not intercept Antigravity's internal endpoint |
| HTTP_PROXY/HTTPS_PROXY env vars | ❌ Ignored |
| DNS interception via /etc/hosts | ❌ Did not work |
| Binary patching language server | ❌ Did not work |

### Why It's Hard

1. **Internal Endpoint**: Antigravity does NOT use public `generativelanguage.googleapis.com`
   ```
   Uses: https://daily-cloudcode-pa.sandbox.googleapis.com/v1internal:streamGenerateContent?alt=sse
   ```

2. **Complex Connection Flow**: Handshake + socket-based/TLS flow, not simple HTTP

3. **SSL/TLS Encrypted Tunnel**: Even with CONNECT tunneling, content is encrypted end-to-end

4. **Possible Certificate Pinning**: May reject non-Google certificates

### Potential Solutions (Unverified)

| Approach | Description | Feasibility |
|----------|-------------|-------------|
| Frida Dynamic Instrumentation | Hook SSL functions at runtime | 🔬 High effort, fragile |
| mitmproxy + CA cert install | Full TLS MITM with user cert trust | ⚠️ May not work if pinned |
| Electron binary patching | Modify the IDE to disable pinning | 🔬 Very high effort |
| Wait for Google API | Official MCP or export feature | ❓ Unknown timeline |

### Status: ❌ NOT FEASIBLE (with current research)

---

## Recommendation

| IDE | Best Approach | Status |
|-----|---------------|--------|
| CLI tools (curl, Python) | HTTP Proxy | ✅ Working |
| Aider | File Watcher (Markdown) | ✅ Easy |
| Claude Code | File Watcher (JSONL) | ✅ Easy |
| Cursor | SQLite DB Watcher | ⚠️ Medium |
| Windsurf | PB File Parser | ⚠️ Encrypted |
| **Antigravity** | **No working solution yet** | ❌ Blocked |

---

## Next Steps for Antigravity

1. **Monitor `elad12390/antigravity-proxy`** for updates
2. **Request official API** from Google for conversation export
3. **Investigate Frida-based SSL bypass** (high effort)
4. **Focus on other IDEs** (Claude Code, Aider, Cursor) which are tractable

---

## Approach 6: MCP Server (IMPLEMENTED) ✅

### How It Works
```
AI IDE (Antigravity/Cursor)
        ↓
    Agent calls MCP tools
        ↓
    Supernova MCP Server
        ↓
    log_conversation() / log_interaction()
        ↓
    S3 / Local Storage
```

### Tools Exposed
- `log_conversation` - Save conversation text
- `log_interaction` - Log user/assistant message pair
- `log_code_change` - Track file modifications

### Setup
1. Install: `pip install supernova-logger[s3]`
2. Add to `~/.gemini/antigravity/mcp_config.json`:
```json
{
    "mcpServers": {
        "supernova": {
            "command": "supernova",
            "args": ["mcp"]
        }
    }
}
```

### Status: ✅ WORKING

Not fully automatic (agent must call tools), but provides a working solution.



