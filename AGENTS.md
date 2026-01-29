# AGENTS.md - Developer Guide for AI Coding Agents

## Project Overview

**Supernova** is a zero-friction LLM interaction logger that captures AI coding assistant conversations. It's an MCP (Model Context Protocol) server with multiple storage backends (S3, PostgreSQL, OpenSearch) and prompt evaluation capabilities.

**Tech Stack:** Python 3.9+, Typer (CLI), FastAPI (API), Pydantic (config/models), MCP, boto3 (S3), asyncpg (PostgreSQL)

---

## Build, Lint & Test Commands

### Environment Setup
```bash
# Create virtual environment
python -m venv .venv
source .venv/bin/activate  # On Windows: .venv\Scripts\activate

# Install dependencies
pip install -e .                    # Core only
pip install -e ".[s3]"             # With S3 support
pip install -e ".[api]"            # With API server
pip install -e ".[all,dev]"        # Everything including dev tools
```

### Testing
```bash
# Run all tests (when tests/ directory exists)
pytest

# Run specific test file
pytest scripts/test_pipeline.py

# Run with verbose output
pytest -v

# Run with coverage
pytest --cov=supernova --cov-report=html

# Run async tests
pytest -v -s scripts/test_pipeline.py
```

### Linting & Formatting
**Note:** No linters/formatters currently configured. Recommended to add:
```bash
# (To be added to pyproject.toml)
ruff check src/          # Fast Python linter
ruff format src/         # Fast formatter
mypy src/               # Type checking
```

### Running the Application
```bash
# Start MCP server (for IDE integration)
supernova mcp

# Capture from Antigravity via CDP
supernova capture --port 9222

# Start REST API server
supernova serve --port 8000 --reload

# CLI utilities
supernova status         # Show configuration
supernova logs           # List captured logs
supernova get <key>      # View specific log
supernova version        # Show version
```

### Docker/Local Testing
```bash
# Start MinIO for local S3 testing
bash scripts/local-test.sh

# Run pipeline test (requires PostgreSQL + OpenSearch)
python scripts/test_pipeline.py
```

---

## Code Style Guidelines

### Import Organization
Follow this order (standard Python convention):
```python
# 1. Standard library imports
import asyncio
import logging
from datetime import datetime
from pathlib import Path
from typing import Optional, Any

# 2. Third-party imports
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
import typer

# 3. Local application imports
from supernova.config import get_settings
from supernova.backends.s3 import S3Backend
from supernova.models import LogEntry
```

**Important:** Use absolute imports from `supernova.*`, not relative imports.

### Type Hints
- **Always use type hints** for function parameters and return values
- Use modern syntax: `list[str]`, `dict[str, Any]` (Python 3.9+)
- Use `Optional[T]` for nullable types
- Use `Protocol` for duck-typed interfaces

```python
from typing import Optional, Protocol

def process_logs(entries: list[LogEntry]) -> None:
    """Process log entries."""
    pass

class StorageBackend(Protocol):
    """Protocol for storage backends."""
    def write(self, entries: list[LogEntry]) -> None: ...
```

### Docstrings
- Use Google-style docstrings for modules, classes, and functions
- Keep them concise but informative
- Include usage examples for CLI commands and complex functions

```python
def log_interaction(
    user_message: str,
    assistant_response: str,
    conversation_id: Optional[str] = None,
) -> str:
    """Log a user-assistant interaction.
    
    Args:
        user_message: The user's prompt
        assistant_response: The assistant's response
        conversation_id: Optional conversation identifier
        
    Returns:
        The S3 key where the interaction was stored
    """
```

### Naming Conventions
- **Functions/variables:** `snake_case` (e.g., `get_settings`, `log_entry`)
- **Classes:** `PascalCase` (e.g., `StorageBackend`, `LogEntry`)
- **Constants:** `UPPER_SNAKE_CASE` (e.g., `IDE_PATHS`, `DEFAULT_PORT`)
- **Private members:** Prefix with `_` (e.g., `_client`, `_get_s3_client`)
- **Environment variables:** `SUPERNOVA_*` prefix for app-specific vars

### Error Handling
- Use specific exception types, not bare `except:`
- Log errors with context using the `logging` module
- Fail gracefully with user-friendly messages in CLI commands
- Raise `ImportError` with install instructions for optional dependencies

```python
import logging

logger = logging.getLogger(__name__)

try:
    client.put_object(Bucket=bucket, Key=key, Body=body)
    logger.debug(f"Wrote {len(entries)} entries to s3://{bucket}/{key}")
except ImportError:
    raise ImportError(
        "boto3 is required for S3 backend. "
        "Install with: pip install supernova-logger[s3]"
    )
except Exception as e:
    logger.error(f"Failed to write to S3: {e}")
    raise
```

### Async Code
- Use `async def` for async functions
- Use `await` for async calls
- Use `asyncio.run()` for entry points
- Use `async with` for async context managers

```python
async def test_postgres():
    """Test PostgreSQL connection."""
    from supernova.integrations.postgres import PostgresClient
    
    async with PostgresClient(config) as pg:
        await pg.ensure_schema()
        results = await pg.query_by_session(session_id)
```

### Configuration
- Use `pydantic-settings` for all configuration
- Environment variables for runtime config
- Use `@lru_cache()` for singleton settings instances
- Provide sensible defaults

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
    return Settings()
```

### Logging
- Use module-level loggers: `logger = logging.getLogger(__name__)`
- Log levels: DEBUG for verbose details, INFO for key events, ERROR for failures
- **Important:** Don't use `print()` except in CLI display code
- For CLI output, use `rich.Console` for formatted display

```python
import logging
from rich.console import Console

logger = logging.getLogger(__name__)
console = Console()

# In application code
logger.debug("Processing batch of 10 entries")
logger.info("Connected to PostgreSQL")
logger.error(f"Failed to connect: {error}")

# In CLI commands only
console.print("[bold green]✅ Success![/bold green]")
```

---

## Architecture Notes

### Storage Backends
- **S3Backend**: Primary storage, writes JSONL to S3 with date partitioning
- **LocalBackend**: Fallback storage to `~/.supernova/logs/`
- All backends implement `StorageBackend` protocol

### MCP Server
- Entry point: `supernova mcp`
- Exposes tools: `log_conversation`, `log_interaction`, `log_code_change`
- Communicates via stdio using JSON-RPC
- Logs to `~/.supernova/mcp.log` (never to stderr during protocol communication)

### Data Flow
```
MCP Tools → Queue → S3 (raw) → Worker (extractor) → PostgreSQL (metrics)
                              → Judge → OpenSearch (evaluations)
```

### Key Files
- `cli.py` - Typer CLI commands
- `config.py` - Pydantic settings with environment variables
- `models.py` - Data models (LogEntry, Interaction)
- `mcp_server.py` - MCP protocol implementation
- `backends/` - Storage backends (S3, local)
- `integrations/` - External services (PostgreSQL, OpenSearch, BAML)
- `judgement/` - Prompt evaluation engine

---

## Common Patterns

### Factory Methods
Use `@classmethod` for alternative constructors:
```python
@classmethod
def from_settings(cls, settings) -> "S3Backend":
    return cls(bucket=settings.s3_bucket, prefix=settings.s3_prefix)
```

### Lazy Initialization
Load expensive resources on first use:
```python
def _get_client(self):
    if self._client is None:
        self._client = boto3.client("s3", **kwargs)
    return self._client
```

### Rich CLI Display
```python
from rich.table import Table

table = Table(title="Supernova Status")
table.add_column("Property", style="cyan")
table.add_column("Value", style="green")
table.add_row("Version", __version__)
console.print(table)
```

---

## References

- [Architecture Doc](ARCHITECTURE.md) - System design and data flow
- [README](README.md) - User-facing setup and usage
- [MCP Protocol](https://github.com/anthropics/mcp) - Model Context Protocol spec
- [12-factor agents](https://github.com/humanlayer/12-factor-agents) - Best practices for LLM agents

---

**Generated for AI coding agents operating in the Supernova repository**
