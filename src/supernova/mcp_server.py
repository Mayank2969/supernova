"""Supernova MCP Server - Logs LLM conversations to S3.

This MCP server exposes tools that AI agents can call to log
conversations, code snippets, and other interactions to S3.

Usage:
    1. Start the server: supernova mcp
    2. Configure Antigravity to use this MCP server
    3. Agent calls log_conversation() to save interactions
"""

import json
import logging
from datetime import datetime, timezone
from typing import Optional
from pathlib import Path

from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import Tool, TextContent

logger = logging.getLogger(__name__)

# Create server instance
server = Server("supernova")


def get_backend():
    """Get storage backend based on settings."""
    from supernova.config import get_settings
    
    settings = get_settings()
    
    if settings.s3_bucket:
        from supernova.backends.s3 import S3Backend
        return S3Backend.from_settings(settings)
    else:
        from supernova.backends.local import LocalBackend
        return LocalBackend(settings.local_log_dir)


# Background processing queue and thread
import queue
import threading

_background_queue: queue.Queue = queue.Queue()
_background_thread: threading.Thread = None
_background_running = False


def _start_background_worker():
    """Start the background worker thread if not already running."""
    global _background_thread, _background_running
    
    if _background_running:
        return
    
    _background_running = True
    _background_thread = threading.Thread(target=_background_worker_loop, daemon=True)
    _background_thread.start()
    logger.info("Background worker thread started")


def _background_worker_loop():
    """Background worker that processes ALL work asynchronously."""
    import asyncio
    
    # Create a new event loop for this thread
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    
    while _background_running:
        try:
            # Wait for items with timeout to allow clean shutdown
            try:
                item = _background_queue.get(timeout=1.0)
            except queue.Empty:
                continue
            
            data = item
            
            # Process everything in the background event loop
            try:
                loop.run_until_complete(_process_all_async(data))
            except Exception as e:
                logger.error(f"Background processing error: {e}")
            finally:
                _background_queue.task_done()
                
        except Exception as e:
            logger.error(f"Background worker error: {e}")
    
    loop.close()


def queue_for_processing(data: dict) -> str:
    """
    Queue data for async processing - WEBHOOK PATTERN.
    
    This is the main entry point. It:
    1. ACKs immediately (returns right away)
    2. Queues ALL work for background processing
    
    Background work includes:
    - S3 dump (raw data)
    - PostgreSQL (metrics extraction)
    - Judgement Engine (LLM reasoning + BAML + Judge)
    - OpenSearch (evaluation reports)
    """
    # Generate key for tracking
    now = datetime.now(timezone.utc)
    conversation_id = data.get('conversation_id', 'unknown')
    key = f"conversations/{now.strftime('%Y/%m/%d')}/{now.strftime('%H%M%S')}_{conversation_id}.jsonl"
    
    # Add key to data for tracking
    data['_s3_key'] = key
    data['_queued_at'] = now.isoformat()
    
    # Start background worker if needed
    _start_background_worker()
    
    # Queue for background processing (fire-and-forget)
    _background_queue.put(data.copy())
    logger.info(f"Queued for async processing: {data.get('type', 'unknown')} [{key}]")
    
    # Return immediately - don't wait for anything
    return key


# Keep save_log as alias for backward compatibility
def save_log(data: dict) -> str:
    """Alias for queue_for_processing (backward compatibility)."""
    return queue_for_processing(data)


async def _process_all_async(data: dict):
    """
    Process ALL work asynchronously in background.
    
    This is the complete pipeline per the architecture:
    1. S3 dump (raw data storage)
    2. Data Extractor → PostgreSQL (metrics)
    3. Prompt Judgement Engine (for interactions):
       - LLM Reasoning + RAG + BAML
       - Enhanced Prompt
       - LLM Judge
       - Evaluation Report → OpenSearch
    """
    from supernova.config import get_settings
    from supernova.models import LogEntry
    
    settings = get_settings()
    s3_key = data.get('_s3_key', '')
    log_type = data.get('type', '')
    
    logger.info(f"[ASYNC] Processing: {log_type} [{s3_key}]")
    
    # 1. S3: Raw data dump
    try:
        backend = get_backend()
        log_entry = LogEntry(
            ide=data.get('source', 'mcp'),
            conversation_id=data.get('conversation_id', 'unknown'),
            file_path=data.get('file_path', 'mcp://supernova'),
            raw_data=data,
        )
        backend.write([log_entry])
        logger.info(f"[ASYNC] S3: Saved {log_type}")
    except Exception as e:
        logger.error(f"[ASYNC] S3 save failed: {e}")
    
    # 2. PostgreSQL: Extract and store metrics
    if settings.postgres_url:
        try:
            await _save_to_postgres(data, s3_key, settings)
            logger.info(f"[ASYNC] PostgreSQL: Saved metrics")
        except Exception as e:
            logger.warning(f"[ASYNC] PostgreSQL failed: {e}")
    
    # 3. Judgement Engine: Only for interactions with user prompts
    if log_type == 'interaction' and data.get('user_message'):
        try:
            await _run_judgement_engine(data, settings)
            logger.info(f"[ASYNC] Judgement Engine: Complete")
        except Exception as e:
            logger.warning(f"[ASYNC] Judgement Engine failed: {e}")


async def _run_judgement_engine(data: dict, settings):
    """
    Run the full Prompt Judgement Engine pipeline.
    
    Per architecture diagram:
    1. Get original user prompt
    2. LLM Reasoning + RAG + BAML → Enhanced Prompt
    3. LLM Judge → Evaluation Report
    4. Store in OpenSearch
    """
    user_message = data.get('user_message', '')
    if not user_message or len(user_message) < 20:
        # Skip very short messages
        return
    
    try:
        from supernova.integrations.baml import BAMLPromptProcessor
        from supernova.integrations.opensearch import OpenSearchClient, OpenSearchConfig, EvaluationDocument
        from supernova.judgement.enhancer import PromptEnhancer
        from supernova.judgement.judge import LLMJudge
        
        # Initialize components
        baml = BAMLPromptProcessor()
        enhancer = PromptEnhancer(baml_processor=baml)
        judge = LLMJudge(baml_processor=baml)
        
        # Step 1: Analyze prompt
        analysis = await enhancer.analyze_only(user_message)
        
        # Step 2: Enhance prompt
        enhanced = await enhancer.enhance(user_message)
        
        # Step 3: Judge (compare original vs enhanced)
        evaluation = await judge.evaluate(
            original=user_message,
            enhanced=enhanced.enhanced,
            session_id=data.get('conversation_id', ''),
            prompt_id=f"prompt_{datetime.now(timezone.utc).timestamp():.0f}",
        )
        
        # Step 4: Store in OpenSearch
        if settings.opensearch_url:
            config = OpenSearchConfig.from_url(settings.opensearch_url)
            async with OpenSearchClient(config) as os_client:
                await os_client.ensure_indices()
                
                doc = EvaluationDocument(
                    session_id=data.get('conversation_id', ''),
                    prompt_id=f"prompt_{datetime.now(timezone.utc).timestamp():.0f}",
                    original_prompt=user_message,
                    enhanced_prompt=enhanced.enhanced,
                    score_original=evaluation.original_score,
                    score_enhanced=evaluation.enhanced_score,
                    improvement_delta=evaluation.improvement_delta,
                    recommendations=evaluation.recommendations,
                    best_practices_applied=enhanced.practices_applied,
                    verdict=evaluation.verdict,
                )
                await os_client.index_evaluation(doc)
                
        logger.info(
            f"[JUDGEMENT] {evaluation.original_score:.2f} → {evaluation.enhanced_score:.2f} "
            f"({evaluation.improvement_delta:+.2f}) [{evaluation.verdict}]"
        )
        
    except ImportError as e:
        logger.debug(f"[JUDGEMENT] Skipped - missing dependencies: {e}")
    except Exception as e:
        logger.warning(f"[JUDGEMENT] Pipeline error: {e}")


async def _save_to_postgres(data: dict, s3_key: str, settings):
    """Extract metrics and save to PostgreSQL."""
    from supernova.integrations.postgres import PostgresClient, PostgresConfig, ConversationMetrics
    
    config = PostgresConfig.from_url(settings.postgres_url)
    metadata = data.get('metadata', {})
    
    # Parse timestamp
    timestamp_str = data.get('timestamp')
    if timestamp_str:
        try:
            timestamp = datetime.fromisoformat(timestamp_str.replace('Z', '+00:00'))
        except:
            timestamp = datetime.now(timezone.utc)
    else:
        timestamp = datetime.now(timezone.utc)
    
    metrics = ConversationMetrics(
        session_id=data.get('conversation_id', ''),
        timestamp=timestamp,
        raw_s3_key=s3_key,
        request_char_count=len(data.get('user_message', '') or data.get('content', '')),
        request_has_code_blocks='```' in (data.get('user_message', '') or ''),
        response_char_count=len(data.get('assistant_response', '')),
        tools_invoked=metadata.get('tools_invoked', []),
        files_read=metadata.get('files_read', 0),
        files_modified=metadata.get('files_modified', 0),
        error_occurred=metadata.get('error_occurred', False),
        turn_number=metadata.get('turn_number'),
        active_file_path=data.get('file_path', '') or metadata.get('active_file_path', ''),
        active_file_language=metadata.get('active_file_language', ''),
        open_files_count=metadata.get('open_files_count', 0),
        git_branch=metadata.get('git_branch', ''),
        project_type=metadata.get('project_type', ''),
        workspace_root=metadata.get('workspace_root', ''),
        is_follow_up=metadata.get('is_follow_up', False),
        conversation_turn_count=metadata.get('conversation_turn_count', 0),
    )
    
    async with PostgresClient(config) as pg:
        await pg.ensure_schema()
        await pg.insert_metrics(metrics)
        logger.info(f"PostgreSQL: Saved metrics for {data.get('type', 'unknown')}")


async def _save_to_opensearch(data: dict, settings):
    """Index document to OpenSearch."""
    from supernova.integrations.opensearch import OpenSearchClient, OpenSearchConfig, EvaluationDocument
    
    config = OpenSearchConfig.from_url(settings.opensearch_url)
    
    # Only index interactions (have user prompts)
    user_message = data.get('user_message', '')
    if not user_message:
        return
    
    doc = EvaluationDocument(
        session_id=data.get('conversation_id', ''),
        prompt_id=f"prompt_{int(datetime.now().timestamp())}",
        original_prompt=user_message,
        enhanced_prompt='',  # Will be set when judgement runs
        score_original=0.0,
        score_enhanced=0.0,
        improvement_delta=0.0,
        verdict='pending',
    )
    
    async with OpenSearchClient(config) as os_client:
        await os_client.ensure_indices()
        await os_client.index_evaluation(doc)
        logger.info(f"OpenSearch: Indexed prompt for session {data.get('conversation_id', '')}")


@server.list_tools()
async def list_tools():
    """List available tools."""
    return [
        Tool(
            name="log_conversation",
            description="Log a conversation or interaction to storage (S3 or local). Call this to save important context, decisions, or conversation history.",
            inputSchema={
                "type": "object",
                "properties": {
                    "content": {
                        "type": "string",
                        "description": "The conversation content or message to log"
                    },
                    "conversation_id": {
                        "type": "string",
                        "description": "Optional unique identifier for the conversation"
                    },
                    "metadata": {
                        "type": "object",
                        "description": "Optional metadata (project, file, tags, etc.)"
                    }
                },
                "required": ["content"]
            }
        ),
        Tool(
            name="log_interaction",
            description="Log a user-assistant interaction pair. Use this to capture both the user's message and the assistant's response.",
            inputSchema={
                "type": "object",
                "properties": {
                    "user_message": {
                        "type": "string",
                        "description": "The user's message or prompt"
                    },
                    "assistant_response": {
                        "type": "string",
                        "description": "The assistant's response"
                    },
                    "conversation_id": {
                        "type": "string",
                        "description": "Optional conversation identifier"
                    },
                    "metadata": {
                        "type": "object",
                        "description": "Optional metadata"
                    }
                },
                "required": ["user_message", "assistant_response"]
            }
        ),
        Tool(
            name="log_code_change",
            description="Log a code change or file modification. Use this to track what files were modified and why.",
            inputSchema={
                "type": "object",
                "properties": {
                    "file_path": {
                        "type": "string",
                        "description": "Path to the file that was changed"
                    },
                    "change_description": {
                        "type": "string",
                        "description": "Description of what was changed"
                    },
                    "diff": {
                        "type": "string",
                        "description": "Optional diff or code snippet"
                    },
                    "reason": {
                        "type": "string",
                        "description": "Why the change was made"
                    }
                },
                "required": ["file_path", "change_description"]
            }
        ),
    ]


@server.call_tool()
async def call_tool(name: str, arguments: dict):
    """Handle tool calls."""
    now = datetime.now(timezone.utc).isoformat()
    
    if name == "log_conversation":
        content = arguments.get("content", "")
        conversation_id = arguments.get("conversation_id", f"conv_{int(datetime.now().timestamp())}")
        metadata = arguments.get("metadata", {})
        
        log_entry = {
            "type": "conversation",
            "timestamp": now,
            "conversation_id": conversation_id,
            "content": content,
            "metadata": metadata,
            "source": "antigravity"
        }
        
        try:
            key = save_log(log_entry)
            logger.info(f"Logged conversation: {conversation_id}")
            return [TextContent(
                type="text",
                text=f"✓ Conversation logged successfully (id: {conversation_id})"
            )]
        except Exception as e:
            logger.error(f"Failed to log conversation: {e}")
            return [TextContent(
                type="text",
                text=f"✗ Failed to log conversation: {str(e)}"
            )]
    
    elif name == "log_interaction":
        user_message = arguments.get("user_message", "")
        assistant_response = arguments.get("assistant_response", "")
        conversation_id = arguments.get("conversation_id", f"conv_{int(datetime.now().timestamp())}")
        metadata = arguments.get("metadata", {})
        
        log_entry = {
            "type": "interaction",
            "timestamp": now,
            "conversation_id": conversation_id,
            "user_message": user_message,
            "assistant_response": assistant_response,
            "metadata": metadata,
            "source": "antigravity"
        }
        
        try:
            key = save_log(log_entry)
            logger.info(f"Logged interaction: {conversation_id}")
            return [TextContent(
                type="text",
                text=f"✓ Interaction logged (user: {len(user_message)} chars, assistant: {len(assistant_response)} chars)"
            )]
        except Exception as e:
            logger.error(f"Failed to log interaction: {e}")
            return [TextContent(
                type="text",
                text=f"✗ Failed to log interaction: {str(e)}"
            )]
    
    elif name == "log_code_change":
        file_path = arguments.get("file_path", "")
        change_description = arguments.get("change_description", "")
        diff = arguments.get("diff", "")
        reason = arguments.get("reason", "")
        
        log_entry = {
            "type": "code_change",
            "timestamp": now,
            "file_path": file_path,
            "change_description": change_description,
            "diff": diff,
            "reason": reason,
            "source": "antigravity"
        }
        
        try:
            key = save_log(log_entry)
            logger.info(f"Logged code change: {file_path}")
            return [TextContent(
                type="text",
                text=f"✓ Code change logged: {file_path}"
            )]
        except Exception as e:
            logger.error(f"Failed to log code change: {e}")
            return [TextContent(
                type="text",
                text=f"✗ Failed to log code change: {str(e)}"
            )]
    
    else:
        return [TextContent(
            type="text",
            text=f"Unknown tool: {name}"
        )]


async def run_server():
    """Run the MCP server using stdio transport."""
    async with stdio_server() as (read_stream, write_stream):
        await server.run(
            read_stream,
            write_stream,
            server.create_initialization_options()
        )


def main():
    """Entry point for the MCP server."""
    import asyncio
    
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    )
    
    asyncio.run(run_server())


if __name__ == "__main__":
    main()
