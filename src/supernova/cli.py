"""Supernova CLI - command line interface."""

import logging
import os
import sys
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.table import Table

from supernova import __version__
from supernova.config import get_settings

app = typer.Typer(
    name="supernova",
    help="Zero-friction LLM interaction logger - captures AI coding assistant conversations to S3",
    no_args_is_help=True,
)
console = Console()


def setup_logging(verbose: bool = False) -> None:
    """Set up logging configuration."""
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    )


@app.command()
def version() -> None:
    """Show version."""
    console.print(f"supernova {__version__}")


@app.command()
def capture(
    port: int = typer.Option(9222, "--port", "-p", help="Chrome DevTools Protocol port"),
    verbose: bool = typer.Option(False, "--verbose", "-v", help="Verbose output"),
    poll_interval: float = typer.Option(2.0, "--interval", "-i", help="Polling interval in seconds"),
) -> None:
    """Capture conversations from Antigravity using CDP.
    
    This captures all visible text from Antigravity IDE by connecting
    to its Chrome DevTools Protocol port and extracting page content.
    
    Usage:
        1. Launch Antigravity with: --remote-debugging-port=9222
        2. Run: supernova capture
        3. Use Antigravity normally - conversations are captured
    """
    import asyncio
    
    setup_logging(verbose)
    
    from supernova.capture import CDPCapture
    from supernova.config import get_settings
    
    settings = get_settings()
    
    console.print(f"[bold green]🚀 Starting Supernova CDP Capture[/bold green]")
    console.print(f"   CDP Port: {port}")
    console.print(f"   Poll Interval: {poll_interval}s")
    if settings.s3_bucket:
        console.print(f"   Storage: s3://{settings.s3_bucket}/{settings.s3_prefix}")
    else:
        console.print(f"   Storage: {settings.local_log_dir}")
    console.print()
    console.print("[dim]Make sure Antigravity is running with:[/dim]")
    console.print(f"   --remote-debugging-port={port}")
    console.print()
    
    # Choose backend based on settings
    if settings.s3_bucket:
        from supernova.backends.s3 import S3Backend
        backend = S3Backend.from_settings(settings)
    else:
        from supernova.backends.local import LocalBackend
        backend = LocalBackend(settings.local_log_dir)
    
    capture_client = CDPCapture(
        port=port,
        poll_interval=poll_interval,
        backend=backend,
    )
    
    try:
        asyncio.run(capture_client.run())
    except KeyboardInterrupt:
        console.print("\n[yellow]Stopped capture[/yellow]")


@app.command()
def mcp(
    verbose: bool = typer.Option(False, "--verbose", "-v", help="Verbose output"),
) -> None:
    """Start the Supernova MCP server.
    
    This starts an MCP server that exposes logging tools for AI agents.
    Configure Antigravity to use this server to capture conversations.
    
    Tools exposed:
        - log_conversation: Log conversation text
        - log_interaction: Log user/assistant message pair
        - log_code_change: Log file modifications
    
    Configuration:
        Add to ~/.gemini/antigravity/mcp_config.json:
        {
            "mcpServers": {
                "supernova": {
                    "command": "supernova",
                    "args": ["mcp"]
                }
            }
        }
    """
    # MCP servers use stdio for JSON-RPC, so we can't print to stdout
    # Logging goes to stderr which is fine
    import sys
    import logging
    
    # Configure logging to stderr only
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
        stream=sys.stderr,
    )
    
    from supernova.mcp_server import main as run_mcp
    run_mcp()


@app.command()
def serve(
    host: str = typer.Option("0.0.0.0", "--host", "-h", help="Host to bind to"),
    port: int = typer.Option(8000, "--port", "-p", help="Port to bind to"),
    reload: bool = typer.Option(False, "--reload", help="Enable auto-reload"),
) -> None:
    """Start the REST API server."""
    try:
        import uvicorn
    except ImportError:
        console.print("[red]uvicorn not installed. Run: pip install supernova-logger[api][/red]")
        raise typer.Exit(1)
    
    settings = get_settings()
    
    console.print(f"[bold green]🚀 Starting Supernova API Server[/bold green]")
    console.print(f"   Host: {host}:{port}")
    if settings.s3_bucket:
        console.print(f"   S3:   s3://{settings.s3_bucket}/{settings.s3_prefix}")
    console.print()
    console.print("[dim]API Endpoints:[/dim]")
    console.print("   GET /health             - Health check")
    console.print("   GET /logs               - List all logs")
    console.print("   GET /logs/latest        - Get latest log entry")
    console.print("   GET /logs/{key}         - Get specific log file")
    console.print("   GET /metrics/latest     - Last 5 PostgreSQL metrics")
    console.print("   GET /evaluations/latest - Last 5 OpenSearch evaluations")
    console.print()
    
    uvicorn.run(
        "supernova.api:app",
        host=host,
        port=port,
        reload=reload,
    )


@app.command()
def status() -> None:
    """Show supernova status and configuration."""
    settings = get_settings()
    
    table = Table(title="Supernova Status")
    table.add_column("Property", style="cyan")
    table.add_column("Value", style="green")
    
    # Version
    table.add_row("Version", __version__)
    
    # S3 config
    if settings.s3_bucket:
        table.add_row("S3 Bucket", f"s3://{settings.s3_bucket}/{settings.s3_prefix}")
        if settings.aws_endpoint_url:
            table.add_row("S3 Endpoint", settings.aws_endpoint_url)
    else:
        table.add_row("Storage", f"Local: {settings.local_log_dir}")
    
    console.print(table)


@app.command("logs")
def logs_list(
    limit: int = typer.Option(20, "--limit", "-n", help="Number of logs to show"),
    date: Optional[str] = typer.Option(None, "--date", "-d", help="Filter by date (YYYY/MM/DD)"),
) -> None:
    """List logged conversations from S3/local storage."""
    settings = get_settings()
    
    if settings.s3_bucket:
        _list_s3_logs(settings, limit, date)
    else:
        _list_local_logs(settings, limit, date)


def _get_s3_client(settings):
    """Create S3 client with credentials from settings."""
    import boto3
    
    kwargs = {}
    if settings.aws_endpoint_url:
        kwargs["endpoint_url"] = settings.aws_endpoint_url
    if settings.aws_access_key_id and settings.aws_secret_access_key:
        kwargs["aws_access_key_id"] = settings.aws_access_key_id
        kwargs["aws_secret_access_key"] = settings.aws_secret_access_key
    if settings.s3_region:
        kwargs["region_name"] = settings.s3_region
    
    return boto3.client("s3", **kwargs)


def _list_s3_logs(settings, limit: int, date_filter: Optional[str]) -> None:
    """List logs from S3."""
    try:
        client = _get_s3_client(settings)
        
        prefix = settings.s3_prefix
        if date_filter:
            prefix = f"{settings.s3_prefix}/{date_filter}"
        
        response = client.list_objects_v2(
            Bucket=settings.s3_bucket,
            Prefix=prefix,
            MaxKeys=limit,
        )
        
        if "Contents" not in response:
            console.print("[yellow]No logs found[/yellow]")
            return
        
        table = Table(title=f"Logs in s3://{settings.s3_bucket}")
        table.add_column("Key", style="cyan")
        table.add_column("Size", style="green")
        table.add_column("Modified", style="dim")
        
        for obj in response["Contents"]:
            table.add_row(
                obj["Key"],
                f"{obj['Size']:,} bytes",
                obj["LastModified"].strftime("%Y-%m-%d %H:%M:%S"),
            )
        
        console.print(table)
        console.print(f"\n[dim]Use 'supernova get <key>' to view log contents[/dim]")
        
    except Exception as e:
        console.print(f"[red]Error listing S3 logs: {e}[/red]")


def _list_local_logs(settings, limit: int, date_filter: Optional[str]) -> None:
    """List logs from local storage."""
    log_dir = settings.local_log_dir
    
    if not log_dir.exists():
        console.print("[yellow]No logs found[/yellow]")
        return
    
    files = sorted(log_dir.rglob("*.jsonl"), reverse=True)[:limit]
    
    if not files:
        console.print("[yellow]No logs found[/yellow]")
        return
    
    table = Table(title=f"Logs in {log_dir}")
    table.add_column("File", style="cyan")
    table.add_column("Size", style="green")
    
    for f in files:
        table.add_row(str(f.relative_to(log_dir)), f"{f.stat().st_size:,} bytes")
    
    console.print(table)


@app.command("get")
def logs_get(
    key: str = typer.Argument(..., help="Log key/path to retrieve"),
    raw: bool = typer.Option(False, "--raw", "-r", help="Output raw JSON"),
) -> None:
    """Get and display a specific log file."""
    import json
    
    settings = get_settings()
    
    if settings.s3_bucket:
        content = _get_s3_log(settings, key)
    else:
        content = _get_local_log(settings, key)
    
    if content is None:
        return
    
    if raw:
        console.print(content)
    else:
        _pretty_print_log(content)


def _get_s3_log(settings, key: str) -> Optional[str]:
    """Get log from S3."""
    try:
        client = _get_s3_client(settings)
        
        response = client.get_object(Bucket=settings.s3_bucket, Key=key)
        return response["Body"].read().decode("utf-8")
        
    except Exception as e:
        console.print(f"[red]Error getting S3 log: {e}[/red]")
        return None


def _get_local_log(settings, key: str) -> Optional[str]:
    """Get log from local storage."""
    filepath = settings.local_log_dir / key
    
    if not filepath.exists():
        console.print(f"[red]File not found: {filepath}[/red]")
        return None
    
    return filepath.read_text()


def _pretty_print_log(content: str) -> None:
    """Pretty print JSONL log content."""
    import json
    from rich.json import JSON
    from rich.panel import Panel
    
    lines = content.strip().split("\n")
    
    for i, line in enumerate(lines, 1):
        try:
            data = json.loads(line)
            console.print(Panel(
                JSON.from_data(data),
                title=f"Entry {i}",
                border_style="blue",
            ))
        except json.JSONDecodeError:
            console.print(f"[yellow]Invalid JSON on line {i}[/yellow]")
            console.print(line)


if __name__ == "__main__":
    app()
