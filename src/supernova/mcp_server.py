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
    
    # Note: BAML logging is controlled by BAML_LOG=off env var (set in mcp_config.json)
    # This prevents BAML's verbose output from corrupting MCP's JSON-RPC stream
    
    while _background_running:
        try:
            # Wait for items with timeout to allow clean shutdown
            try:
                item = _background_queue.get(timeout=1.0)
            except queue.Empty:
                continue
            
            data = item
            
            # Process everything using asyncio.run() for proper event loop lifecycle
            # This ensures each task has a fresh event loop, fixing BAML async compatibility
            try:
                asyncio.run(_process_all_async(data))
            except Exception as e:
                logger.error(f"Background processing error: {e}")
            finally:
                _background_queue.task_done()
                
        except Exception as e:
            logger.error(f"Background worker error: {e}")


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
    import time
    import os
    from supernova.config import get_settings
    from supernova.models import LogEntry
    
    pipeline_start = time.time()
    settings = get_settings()
    s3_key = data.get('_s3_key', '')
    log_type = data.get('type', '')
    conv_id = data.get('conversation_id', 'unknown')[:8]
    
    logger.info(f"[PIPELINE START] type={log_type} conv={conv_id} key={s3_key}")
    
    # 1. S3: Raw data dump
    step_start = time.time()
    try:
        backend = get_backend()
        log_entry = LogEntry(
            ide=data.get('source', 'mcp'),
            conversation_id=data.get('conversation_id', 'unknown'),
            file_path=data.get('file_path', 'mcp://supernova'),
            raw_data=data,
        )
        backend.write([log_entry])
        logger.info(f"[STEP 1/3] S3: ✓ Saved in {time.time() - step_start:.2f}s")
    except Exception as e:
        logger.error(f"[STEP 1/3] S3: ✗ FAILED in {time.time() - step_start:.2f}s - {e}")
    
    # 2. PostgreSQL: Extract and store metrics
    step_start = time.time()
    if settings.postgres_url:
        try:
            await _save_to_postgres(data, s3_key, settings)
            logger.info(f"[STEP 2/3] PostgreSQL: ✓ Saved in {time.time() - step_start:.2f}s")
        except Exception as e:
            logger.warning(f"[STEP 2/3] PostgreSQL: ✗ FAILED in {time.time() - step_start:.2f}s - {e}")
    else:
        logger.info(f"[STEP 2/3] PostgreSQL: SKIPPED (not configured)")
    
    # 3. Judgement Engine: Only for interactions with user prompts
    # Can be disabled with SUPERNOVA_SKIP_JUDGEMENT=1 env var if BAML is causing issues
    step_start = time.time()
    skip_judgement = os.environ.get('SUPERNOVA_SKIP_JUDGEMENT', '').lower() in ('1', 'true', 'yes')
    
    if skip_judgement:
        logger.info(f"[STEP 3/3] Judgement: SKIPPED (SUPERNOVA_SKIP_JUDGEMENT=1)")
    elif log_type == 'interaction' and data.get('user_message'):
        user_msg_preview = data.get('user_message', '')[:50].replace('\n', ' ')
        logger.info(f"[STEP 3/3] Judgement: Starting for '{user_msg_preview}...'")
        try:
            await _run_judgement_engine(data, settings)
            logger.info(f"[STEP 3/3] Judgement: ✓ Complete in {time.time() - step_start:.2f}s")
        except Exception as e:
            import traceback
            logger.error(f"[STEP 3/3] Judgement: ✗ FAILED in {time.time() - step_start:.2f}s - {type(e).__name__}: {e}")
            logger.error(f"[STEP 3/3] Traceback: {traceback.format_exc()}")
    else:
        skip_reason = 'not interaction' if log_type != 'interaction' else 'no user_message'
        logger.info(f"[STEP 3/3] Judgement: SKIPPED ({skip_reason})")
    
    logger.info(f"[PIPELINE END] Total time: {time.time() - pipeline_start:.2f}s")


async def _run_judgement_engine(data: dict, settings):
    """
    Run the full Prompt Judgement Engine pipeline.
    
    Per architecture diagram:
    1. Get original user prompt
    2. LLM Reasoning + RAG + BAML → Enhanced Prompt
    3. LLM Judge → Evaluation Report
    4. Store in OpenSearch
    """
    import os
    
    user_message = data.get('user_message', '')
    if not user_message or len(user_message) < 20:
        # Skip very short messages
        return
    
    # BAML requires API keys as OS environment variables, not just pydantic settings.
    # Export API keys from settings to os.environ before BAML client initializes.
    if settings.gemini_api_key and 'GEMINI_API_KEY' not in os.environ:
        os.environ['GEMINI_API_KEY'] = settings.gemini_api_key
        logger.debug("Exported GEMINI_API_KEY to os.environ for BAML")
    if settings.openai_api_key and 'OPENAI_API_KEY' not in os.environ:
        os.environ['OPENAI_API_KEY'] = settings.openai_api_key
        logger.debug("Exported OPENAI_API_KEY to os.environ for BAML")
    
    import time
    import asyncio
    
    # Timeout for each LLM call (in seconds)
    LLM_TIMEOUT = 60
    
    try:
        logger.info(f"[JUDGEMENT] Importing dependencies...")
        from supernova.integrations.baml import BAMLPromptProcessor
        from supernova.integrations.opensearch import OpenSearchClient, OpenSearchConfig, EvaluationDocument
        from supernova.judgement.enhancer import PromptEnhancer
        from supernova.judgement.judge import LLMJudge
        
        # Initialize components
        logger.info(f"[JUDGEMENT] Initializing BAML, Enhancer, Judge...")
        baml = BAMLPromptProcessor()
        enhancer = PromptEnhancer(baml_processor=baml)
        judge = LLMJudge(baml_processor=baml)
        
        # Step 1: Analyze prompt (with timeout)
        step_start = time.time()
        logger.info(f"[JUDGEMENT 1/4] Analyzing prompt ({len(user_message)} chars)...")
        try:
            analysis = await asyncio.wait_for(
                enhancer.analyze_only(user_message),
                timeout=LLM_TIMEOUT
            )
            logger.info(f"[JUDGEMENT 1/4] Analysis: ✓ score={analysis.overall_score:.2f} in {time.time() - step_start:.2f}s")
        except asyncio.TimeoutError:
            logger.error(f"[JUDGEMENT 1/4] TIMEOUT after {LLM_TIMEOUT}s - skipping enhancement")
            return
        
        # Step 2: Enhance prompt using PRE-COMPUTED analysis (avoids redundant BAML call)
        step_start = time.time()
        logger.info(f"[JUDGEMENT 2/4] Enhancing prompt with pre-computed analysis...")
        try:
            enhanced = await asyncio.wait_for(
                enhancer.enhance_with_analysis(user_message, analysis),
                timeout=LLM_TIMEOUT
            )
            logger.info(f"[JUDGEMENT 2/4] Enhanced: ✓ {len(enhanced.enhanced)} chars, {len(enhanced.practices_applied)} practices in {time.time() - step_start:.2f}s")
        except asyncio.TimeoutError:
            logger.error(f"[JUDGEMENT 2/4] TIMEOUT after {LLM_TIMEOUT}s - skipping judgement")
            return
        
        # Step 3: Judge (compare original vs enhanced) (with timeout)
        step_start = time.time()
        logger.info(f"[JUDGEMENT 3/4] Judging original vs enhanced...")
        try:
            evaluation = await asyncio.wait_for(
                judge.evaluate(
                    original=user_message,
                    enhanced=enhanced.enhanced,
                    session_id=data.get('conversation_id', ''),
                    prompt_id=f"prompt_{datetime.now(timezone.utc).timestamp():.0f}",
                ),
                timeout=LLM_TIMEOUT
            )
            logger.info(f"[JUDGEMENT 3/4] Judge: ✓ {evaluation.original_score:.2f}→{evaluation.enhanced_score:.2f} [{evaluation.verdict}] in {time.time() - step_start:.2f}s")
        except asyncio.TimeoutError:
            logger.error(f"[JUDGEMENT 3/4] TIMEOUT after {LLM_TIMEOUT}s - skipping OpenSearch")
            return
        
        # Step 4: Store in OpenSearch
        step_start = time.time()
        if settings.opensearch_url:
            logger.info(f"[JUDGEMENT 4/4] Indexing to OpenSearch ({settings.opensearch_url})...")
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
                    judgement_type="standalone",  # Per-prompt evaluation
                    key_improvements=evaluation.key_improvements,
                )
                await os_client.index_evaluation(doc)
                logger.info(f"[JUDGEMENT 4/4] OpenSearch: ✓ Indexed standalone evaluation in {time.time() - step_start:.2f}s")
                
                # Step 5: Session-level evaluation (if enough prompts in session)
                session_id = data.get('conversation_id', '')
                if session_id:
                    step_start = time.time()
                    logger.info(f"[JUDGEMENT 5/5] Checking for session evaluation (session={session_id[:8]}...)...")
                    
                    # Fetch existing standalone evaluations for this session
                    existing_evals = await os_client.search_evaluations(
                        session_id=session_id,
                        limit=50
                    )
                    
                    # Only run session evaluation if we have 3+ standalone evaluations
                    # Note: Old records may not have judgement_type field, treat missing as standalone
                    standalone_evals = [
                        e for e in existing_evals 
                        if e.get('judgement_type', 'standalone') != 'session'
                    ]
                    
                    if len(standalone_evals) >= 3:
                        logger.info(f"[JUDGEMENT 5/5] Running session evaluation for {len(standalone_evals)} prompts...")
                        
                        try:
                            # Combine all original prompts from the session
                            combined_original_prompts = []
                            combined_enhanced_prompts = []
                            
                            for i, e in enumerate(standalone_evals[:10], 1):  # Limit to last 10
                                original = e.get('original_prompt', '')
                                enhanced = e.get('enhanced_prompt', '')
                                
                                if original:
                                    combined_original_prompts.append(f"[Prompt {i}]\n{original}")
                                if enhanced:
                                    combined_enhanced_prompts.append(f"[Prompt {i}]\n{enhanced}")
                            
                            # Create combined session prompts
                            combined_original = "\n\n---\n\n".join(combined_original_prompts)
                            combined_enhanced = "\n\n---\n\n".join(combined_enhanced_prompts)
                            
                            logger.info(f"[JUDGEMENT 5/5] Combined {len(combined_original_prompts)} original prompts, {len(combined_enhanced_prompts)} enhanced prompts")
                            
                            # Judge the combined session prompts (original vs enhanced)
                            session_evaluation = await asyncio.wait_for(
                                judge.evaluate(
                                    original=combined_original,
                                    enhanced=combined_enhanced,
                                    session_id=session_id,
                                    prompt_id=f"session_{datetime.now(timezone.utc).timestamp():.0f}",
                                ),
                                timeout=LLM_TIMEOUT
                            )
                            
                            logger.info(f"[JUDGEMENT 5/5] Session judge: {session_evaluation.original_score:.2f} → {session_evaluation.enhanced_score:.2f}")
                            
                            # Calculate session efficiency metrics using LLM-based reasoning
                            prompt_count = len(standalone_evals)
                            
                            # Calculate average scores from standalone evaluations
                            avg_original = sum(e.get('score_original', 0.0) for e in standalone_evals) / prompt_count
                            avg_enhanced = sum(e.get('score_enhanced', 0.0) for e in standalone_evals) / prompt_count
                            avg_prompt_len = sum(len(e.get('original_prompt', '')) for e in standalone_evals) // prompt_count
                            
                            # Use LLM to estimate cost savings based on research
                            logger.info(f"[JUDGEMENT 6/6] Estimating cost savings via LLM reasoning...")
                            try:
                                cost_estimate = await asyncio.wait_for(
                                    baml.estimate_cost_savings(
                                        prompt_count=prompt_count,
                                        average_original_score=avg_original,
                                        average_enhanced_score=avg_enhanced,
                                        average_prompt_length=avg_prompt_len,
                                    ),
                                    timeout=LLM_TIMEOUT
                                )
                                
                                iterations_saved = cost_estimate.estimated_iterations_saved
                                cost_savings = cost_estimate.estimated_cost_savings_usd
                                reasoning = getattr(cost_estimate, 'reasoning', 'LLM-based estimate')
                                confidence = getattr(cost_estimate, 'confidence', 'medium')
                                
                                logger.info(f"[JUDGEMENT 6/6] LLM estimate: {iterations_saved} iterations, ${cost_savings:.3f} USD ({confidence} confidence)")
                            except Exception as e:
                                # Fallback to simple heuristic
                                logger.warning(f"[JUDGEMENT 6/6] LLM cost estimate failed, using fallback: {e}")
                                improvement = session_evaluation.improvement_delta
                                iterations_saved = int(improvement * prompt_count * 2)
                                cost_savings = round(iterations_saved * 0.06, 3)
                                reasoning = "Fallback: improvement_delta * prompt_count * 2, $0.06 per iteration"
                                confidence = "low"
                            
                            # Store session evaluation document
                            session_doc = EvaluationDocument(
                                session_id=session_id,
                                prompt_id=f"session_{datetime.now(timezone.utc).timestamp():.0f}",
                                original_prompt=combined_original,
                                enhanced_prompt=combined_enhanced,
                                score_original=session_evaluation.original_score,
                                score_enhanced=session_evaluation.enhanced_score,
                                improvement_delta=session_evaluation.improvement_delta,
                                recommendations=session_evaluation.recommendations,
                                verdict=session_evaluation.verdict,
                                judgement_type="session",
                                key_improvements=session_evaluation.key_improvements,
                                prompt_count=prompt_count,
                                estimated_iterations_saved=iterations_saved,
                                estimated_cost_savings_usd=cost_savings,
                                cost_savings_reasoning=reasoning,
                                cost_savings_confidence=confidence,
                            )
                            await os_client.index_evaluation(session_doc)
                            logger.info(f"[JUDGEMENT] Session evaluation indexed in {time.time() - step_start:.2f}s")
                            
                        except asyncio.TimeoutError:
                            logger.warning(f"[JUDGEMENT 5/5] Session evaluation TIMEOUT after {LLM_TIMEOUT}s")
                        except Exception as e:
                            logger.warning(f"[JUDGEMENT 5/5] Session evaluation failed: {type(e).__name__}: {e}")
                    else:
                        logger.info(f"[JUDGEMENT 5/5] Session evaluation SKIPPED (only {len(standalone_evals)} standalone evals, need 3+)")
        else:
            logger.warning(f"[JUDGEMENT 4/4] OpenSearch: SKIPPED (not configured)")
                
        logger.info(
            f"[JUDGEMENT COMPLETE] {evaluation.original_score:.2f} → {evaluation.enhanced_score:.2f} "
            f"(+{evaluation.improvement_delta:.2f}) [{evaluation.verdict}]"
        )
        
    except ImportError as e:
        logger.error(f"[JUDGEMENT] ✗ ImportError - missing dependencies: {e}")
    except Exception as e:
        import traceback
        logger.error(f"[JUDGEMENT] ✗ Pipeline error: {type(e).__name__}: {e}")
        logger.error(f"[JUDGEMENT] Traceback:\n{traceback.format_exc()}")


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
    import sys
    import os
    from pathlib import Path
    
    # CRITICAL: MCP uses stdout for JSON-RPC communication.
    # NO output should go to stdout or stderr during initialization
    # because it can interfere with the protocol handshake.
    
    # Create log directory silently
    log_dir = Path.home() / ".supernova"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / "mcp.log"
    
    # Redirect stdout to devnull during import/setup, then to stderr
    # after initialization is complete. Keep original stdout for MCP.
    original_stdout = sys.stdout
    
    # COMPLETELY SUPPRESS all logging until after MCP handshake
    # The MCP library uses stdio, so we can't have any output during init
    logging.disable(logging.CRITICAL)  # Disable ALL logging temporarily
    
    # Remove any existing handlers from root logger
    root_logger = logging.getLogger()
    for handler in root_logger.handlers[:]:
        root_logger.removeHandler(handler)
    
    # Setup file handler ONLY (no stderr during startup)
    file_handler = logging.FileHandler(log_file, mode='a')
    file_handler.setFormatter(logging.Formatter("%(asctime)s - %(name)s - %(levelname)s - %(message)s"))
    
    # Configure root logger with only file handler initially
    root_logger.setLevel(logging.INFO)
    root_logger.addHandler(file_handler)
    
    # Suppress noisy loggers
    logging.getLogger("urllib3").setLevel(logging.WARNING)
    logging.getLogger("botocore").setLevel(logging.WARNING)
    logging.getLogger("boto3").setLevel(logging.WARNING)
    logging.getLogger("opensearch").setLevel(logging.WARNING)
    
    # Re-enable logging after handlers are set up
    logging.disable(logging.NOTSET)
    
    # NOW log to file only (stderr handler added later)
    logger.info("=== MCP Server Starting ===")
    logger.info(f"Log file: {log_file}")
    logger.info(f"PID: {os.getpid()}")
    
    # Run the server - logging will go to file only
    asyncio.run(run_server())


if __name__ == "__main__":
    main()
