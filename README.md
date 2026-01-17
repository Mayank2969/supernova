# Supernova 🌟

**LLM interaction logger for AI coding assistants** - Captures conversations to S3 using MCP (Model Context Protocol).

## How It Works

Supernova is an MCP server that exposes logging tools. Configure your AI IDE (Antigravity, Cursor, etc.) to use Supernova, and conversations are automatically logged to S3.

```
AI IDE (Antigravity/Cursor)
        ↓
    Calls MCP tools
        ↓
    Supernova MCP Server
        ↓
    log_conversation() / log_interaction()
        ↓
    S3 / Local Storage
```

## Quick Start

### 1. Install

```bash
pip install supernova-logger[s3]
```

### 2. Configure Antigravity

Add to `~/.gemini/antigravity/mcp_config.json`:

```json
{
    "mcpServers": {
        "supernova": {
            "command": "supernova",
            "args": ["mcp"],
            "env": {
                "SUPERNOVA_S3_BUCKET": "your-bucket",
                "AWS_ACCESS_KEY_ID": "your-key",
                "AWS_SECRET_ACCESS_KEY": "your-secret"
            }
        }
    }
}
```

### 3. Use Antigravity

The agent now has access to these tools:
- `log_conversation` - Save conversation text
- `log_interaction` - Log user/assistant message pair  
- `log_code_change` - Track file modifications

### 4. View Logs

```bash
supernova logs           # List all logs
supernova get <key>      # View specific log
```

## Configuration

### Environment Variables

```bash
# S3 Storage
export SUPERNOVA_S3_BUCKET=my-bucket
export SUPERNOVA_S3_PREFIX=supernova

# AWS Credentials  
export AWS_ACCESS_KEY_ID=xxx
export AWS_SECRET_ACCESS_KEY=xxx
export AWS_ENDPOINT_URL=http://localhost:9000  # For MinIO
```

### Local Storage (Default)

Without S3 config, logs are saved to `~/.supernova/logs/`

## CLI Commands

```bash
supernova mcp        # Start MCP server (for IDE integration)
supernova logs       # List captured logs
supernova get <key>  # View specific log
supernova status     # Show configuration
supernova version    # Show version
```

## MCP Tools Exposed

### `log_conversation`
```json
{
    "content": "The conversation text to log",
    "conversation_id": "optional-id",
    "metadata": {"project": "myapp", "tags": ["debug"]}
}
```

### `log_interaction`
```json
{
    "user_message": "User's prompt",
    "assistant_response": "AI's response",
    "conversation_id": "optional-id"
}
```

### `log_code_change`
```json
{
    "file_path": "/path/to/file.py",
    "change_description": "Added error handling",
    "diff": "optional diff content",
    "reason": "User requested better error messages"
}
```

## Architecture

```
src/supernova/
├── cli.py         # CLI commands (typer)
├── mcp_server.py  # MCP server with logging tools
├── config.py      # Settings (pydantic-settings)
├── models.py      # Data models
└── backends/
    ├── s3.py      # S3 storage
    └── local.py   # Local file storage
```

## License

MIT
