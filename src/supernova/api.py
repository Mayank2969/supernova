"""REST API server for supernova logs."""

import json
from typing import Optional
from datetime import datetime

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from supernova.config import get_settings
from supernova.backends.s3 import S3Backend

app = FastAPI(
    title="Supernova API",
    description="REST API for LLM interaction logs",
    version="0.1.0",
)

# Include dashboard router
from supernova.dashboard import router as dashboard_router
app.include_router(dashboard_router)


class LogListResponse(BaseModel):
    """Response for listing logs."""
    bucket: str
    prefix: str
    logs: list[dict]
    count: int


class LogEntry(BaseModel):
    """Single log entry."""
    id: str
    timestamp: str
    ide: str
    conversation_id: str
    file_path: str
    raw_data: dict
    interactions: list


class LogDetailResponse(BaseModel):
    """Response for getting a specific log."""
    key: str
    entries: list[LogEntry]
    count: int


def _get_s3_client():
    """Create S3 client from settings."""
    import boto3
    settings = get_settings()
    
    kwargs = {}
    if settings.aws_endpoint_url:
        kwargs["endpoint_url"] = settings.aws_endpoint_url
    if settings.aws_access_key_id and settings.aws_secret_access_key:
        kwargs["aws_access_key_id"] = settings.aws_access_key_id
        kwargs["aws_secret_access_key"] = settings.aws_secret_access_key
    if settings.s3_region:
        kwargs["region_name"] = settings.s3_region
    
    return boto3.client("s3", **kwargs)


@app.get("/health")
async def health_check():
    """Health check endpoint."""
    return {"status": "healthy", "timestamp": datetime.utcnow().isoformat()}


@app.get("/logs", response_model=LogListResponse)
async def list_logs(
    limit: int = Query(default=100, le=1000, description="Max logs to return"),
    date: Optional[str] = Query(default=None, description="Filter by date (YYYY/MM/DD)"),
    ide: Optional[str] = Query(default=None, description="Filter by IDE name"),
):
    """
    List all logs from S3.
    
    Returns metadata about each log file in the bucket.
    """
    settings = get_settings()
    
    if not settings.s3_bucket:
        raise HTTPException(status_code=500, detail="S3 bucket not configured")
    
    try:
        client = _get_s3_client()
        
        prefix = settings.s3_prefix
        if date:
            prefix = f"{settings.s3_prefix}/{date}"
        
        response = client.list_objects_v2(
            Bucket=settings.s3_bucket,
            Prefix=prefix,
            MaxKeys=limit,
        )
        
        logs = []
        for obj in response.get("Contents", []):
            logs.append({
                "key": obj["Key"],
                "size": obj["Size"],
                "last_modified": obj["LastModified"].isoformat(),
            })
        
        return LogListResponse(
            bucket=settings.s3_bucket,
            prefix=prefix,
            logs=logs,
            count=len(logs),
        )
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error listing logs: {str(e)}")




@app.get("/logs/latest")
async def get_latest_log():
    """
    Get the most recent MCP log entry with human-readable content.
    
    Filters for logs from the MCP server (type: conversation/interaction/code_change).
    """
    settings = get_settings()
    
    if not settings.s3_bucket:
        raise HTTPException(status_code=500, detail="S3 bucket not configured")
    
    try:
        client = _get_s3_client()
        
        # List recent objects (sorted by LastModified descending)
        paginator = client.get_paginator('list_objects_v2')
        all_objects = []
        
        for page in paginator.paginate(Bucket=settings.s3_bucket, Prefix=settings.s3_prefix):
            all_objects.extend(page.get('Contents', []))
        
        if not all_objects:
            raise HTTPException(status_code=404, detail="No logs found")
        
        # Sort by LastModified, most recent first
        all_objects.sort(key=lambda x: x['LastModified'], reverse=True)
        
        # Find the first log with MCP data (human-readable content)
        for obj in all_objects:
            response = client.get_object(Bucket=settings.s3_bucket, Key=obj['Key'])
            content = response['Body'].read().decode('utf-8')
            
            # Parse JSONL entries
            for line in reversed(content.strip().split('\n')):
                if not line:
                    continue
                try:
                    entry = json.loads(line)
                    raw_data = entry.get('raw_data', {})
                    
                    # Check if this is an MCP log (has type field with known values)
                    log_type = raw_data.get('type', '')
                    if log_type in ('conversation', 'interaction', 'code_change'):
                        # This is a human-readable MCP log
                        return {
                            "key": obj['Key'],
                            "last_modified": obj['LastModified'].isoformat(),
                            "type": log_type,
                            "timestamp": raw_data.get('timestamp'),
                            "conversation_id": raw_data.get('conversation_id'),
                            "content": raw_data.get('content'),
                            "user_message": raw_data.get('user_message'),
                            "assistant_response": raw_data.get('assistant_response'),
                            "file_path": raw_data.get('file_path'),
                            "change_description": raw_data.get('change_description'),
                            "metadata": raw_data.get('metadata', {}),
                        }
                except json.JSONDecodeError:
                    continue
        
        raise HTTPException(status_code=404, detail="No MCP logs found. Only encrypted file watcher logs available.")
        
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error getting latest log: {str(e)}")


@app.get("/logs/{key:path}")
async def get_log(key: str):
    """
    Get a specific log file as JSON.
    
    The key is the S3 object key (e.g., supernova/2026/01/08/12-30-00-abc123.jsonl)
    """
    settings = get_settings()
    
    if not settings.s3_bucket:
        raise HTTPException(status_code=500, detail="S3 bucket not configured")
    
    try:
        client = _get_s3_client()
        
        response = client.get_object(Bucket=settings.s3_bucket, Key=key)
        content = response["Body"].read().decode("utf-8")
        
        # Parse JSONL content
        entries = []
        for line in content.strip().split("\n"):
            if line:
                entries.append(json.loads(line))
        
        return {
            "key": key,
            "entries": entries,
            "count": len(entries),
        }
        
    except client.exceptions.NoSuchKey:
        raise HTTPException(status_code=404, detail=f"Log not found: {key}")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error getting log: {str(e)}")


@app.get("/metrics/latest")
async def get_latest_metrics(limit: int = Query(default=5, le=50)):
    """
    Get the last N metrics from PostgreSQL.
    
    Returns conversation metrics extracted from logs.
    """
    settings = get_settings()
    
    if not settings.postgres_url:
        raise HTTPException(status_code=500, detail="PostgreSQL not configured (SUPERNOVA_POSTGRES_URL)")
    
    try:
        from supernova.integrations.postgres import PostgresClient, PostgresConfig
        
        config = PostgresConfig.from_url(settings.postgres_url)
        
        async with PostgresClient(config) as pg:
            results = await pg.query_recent(limit=limit)
            
            # Convert to JSON-serializable format
            entries = []
            for row in results:
                entry = dict(row)
                # Convert datetime to string
                for key, value in entry.items():
                    if hasattr(value, 'isoformat'):
                        entry[key] = value.isoformat()
                    elif isinstance(value, (list, tuple)):
                        entry[key] = list(value)
                entries.append(entry)
            
            return {
                "source": "postgresql",
                "table": "conversation_metrics",
                "count": len(entries),
                "entries": entries,
            }
            
    except ImportError:
        raise HTTPException(status_code=500, detail="asyncpg not installed. Run: pip install asyncpg")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"PostgreSQL error: {str(e)}")


@app.get("/evaluations/latest")
async def get_latest_evaluations(limit: int = Query(default=5, le=50)):
    """
    Get the last N evaluation reports from OpenSearch.
    
    Returns prompt evaluations from the Judgement Engine.
    """
    settings = get_settings()
    
    if not settings.opensearch_url:
        raise HTTPException(status_code=500, detail="OpenSearch not configured (SUPERNOVA_OPENSEARCH_URL)")
    
    try:
        from supernova.integrations.opensearch import OpenSearchClient, OpenSearchConfig
        
        config = OpenSearchConfig.from_url(settings.opensearch_url)
        
        async with OpenSearchClient(config) as os_client:
            results = await os_client.search_evaluations(limit=limit)
            
            return {
                "source": "opensearch",
                "index": "supernova-evaluations",
                "count": len(results),
                "entries": results,
            }
            
    except ImportError:
        raise HTTPException(status_code=500, detail="opensearch-py not installed. Run: pip install opensearch-py")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"OpenSearch error: {str(e)}")


class TestPipelineRequest(BaseModel):
    """Request for testing the Judgement Engine pipeline."""
    user_message: str = "Let's research Bangalore events for couples"
    conversation_id: str = "test-api-pipeline"


@app.post("/test/pipeline")
async def test_pipeline(request: TestPipelineRequest):
    """
    Test the full Judgement Engine pipeline synchronously.
    
    This endpoint runs the same flow as MCP's queue_for_processing but
    synchronously, allowing us to debug any issues.
    """
    import time
    import os
    
    settings = get_settings()
    results = {
        "status": "starting",
        "steps": {},
        "timings": {},
        "errors": [],
    }
    
    total_start = time.time()
    
    # Export API keys for BAML
    if settings.gemini_api_key and 'GEMINI_API_KEY' not in os.environ:
        os.environ['GEMINI_API_KEY'] = settings.gemini_api_key
    
    user_message = request.user_message
    
    try:
        # Step 1: Analysis
        step_start = time.time()
        results["steps"]["1_analysis"] = {"status": "starting"}
        
        from supernova.integrations.baml import BAMLPromptProcessor
        from supernova.judgement.enhancer import PromptEnhancer
        from supernova.judgement.judge import LLMJudge
        
        baml = BAMLPromptProcessor()
        enhancer = PromptEnhancer(baml_processor=baml)
        judge = LLMJudge(baml_processor=baml)
        
        results["steps"]["1_analysis"] = {"status": "analyzing", "prompt_len": len(user_message)}
        analysis = await enhancer.analyze_only(user_message)
        results["timings"]["1_analysis"] = time.time() - step_start
        results["steps"]["1_analysis"] = {
            "status": "complete",
            "score": analysis.overall_score,
            "issues_count": len(analysis.issues),
        }
        
        # Step 2: Enhancement
        step_start = time.time()
        results["steps"]["2_enhance"] = {"status": "starting"}
        enhanced = await enhancer.enhance(user_message)
        results["timings"]["2_enhance"] = time.time() - step_start
        results["steps"]["2_enhance"] = {
            "status": "complete",
            "enhanced_len": len(enhanced.enhanced),
            "practices_applied": len(enhanced.practices_applied),
        }
        
        # Step 3: Judgement
        step_start = time.time()
        results["steps"]["3_judge"] = {"status": "starting"}
        evaluation = await judge.evaluate(
            original=user_message,
            enhanced=enhanced.enhanced,
            session_id=request.conversation_id,
            prompt_id=f"test_{int(time.time())}",
        )
        results["timings"]["3_judge"] = time.time() - step_start
        results["steps"]["3_judge"] = {
            "status": "complete",
            "original_score": evaluation.original_score,
            "enhanced_score": evaluation.enhanced_score,
            "verdict": evaluation.verdict,
        }
        
        # Step 4: OpenSearch (optional)
        if settings.opensearch_url:
            step_start = time.time()
            results["steps"]["4_opensearch"] = {"status": "starting"}
            try:
                from supernova.integrations.opensearch import OpenSearchClient, OpenSearchConfig, EvaluationDocument
                
                config = OpenSearchConfig.from_url(settings.opensearch_url)
                async with OpenSearchClient(config) as os_client:
                    await os_client.ensure_indices()
                    
                    doc = EvaluationDocument(
                        session_id=request.conversation_id,
                        prompt_id=f"test_{int(time.time())}",
                        original_prompt=user_message,
                        enhanced_prompt=enhanced.enhanced,
                        score_original=evaluation.original_score,
                        score_enhanced=evaluation.enhanced_score,
                        improvement_delta=evaluation.enhanced_score - evaluation.original_score,
                        verdict=evaluation.verdict,
                        category_scores={c.category: c.score for c in evaluation.category_scores},
                        key_improvements=evaluation.key_improvements,
                        recommendations=evaluation.recommendations,
                    )
                    await os_client.index_evaluation(doc)
                    
                results["timings"]["4_opensearch"] = time.time() - step_start
                results["steps"]["4_opensearch"] = {"status": "complete"}
            except Exception as e:
                results["steps"]["4_opensearch"] = {"status": "error", "error": str(e)}
                results["errors"].append(f"OpenSearch: {e}")
        
        results["status"] = "complete"
        results["total_time"] = time.time() - total_start
        
    except Exception as e:
        import traceback
        results["status"] = "error"
        results["error"] = str(e)
        results["traceback"] = traceback.format_exc()
        results["total_time"] = time.time() - total_start
    
    return results


@app.post("/test/session")
async def test_session_judgement():
    """
    Test the session judgement flow.
    
    Creates 3 standalone evaluations for a test session,
    then triggers session-level judgement.
    """
    import time
    import os
    
    settings = get_settings()
    session_id = f"test-session-{int(time.time())}"
    
    results = {
        "session_id": session_id,
        "standalone_evaluations": [],
        "session_evaluation": None,
        "errors": [],
    }
    
    # Export API keys
    if settings.gemini_api_key and 'GEMINI_API_KEY' not in os.environ:
        os.environ['GEMINI_API_KEY'] = settings.gemini_api_key
    
    test_prompts = [
        "Research Bangalore events for couples this weekend",
        "Find romantic restaurants in Koramangala with outdoor seating",
        "What are the best coffee shops for working in Indiranagar",
    ]
    
    try:
        from supernova.integrations.baml import BAMLPromptProcessor
        from supernova.judgement.enhancer import PromptEnhancer
        from supernova.judgement.judge import LLMJudge
        from supernova.integrations.opensearch import OpenSearchClient, OpenSearchConfig, EvaluationDocument
        
        baml = BAMLPromptProcessor()
        enhancer = PromptEnhancer(baml_processor=baml)
        judge = LLMJudge(baml_processor=baml)
        
        if not settings.opensearch_url:
            raise ValueError("OpenSearch not configured")
        
        config = OpenSearchConfig.from_url(settings.opensearch_url)
        
        async with OpenSearchClient(config) as os_client:
            await os_client.ensure_indices()
            
            # Step 1: Create 3 standalone evaluations
            for i, prompt in enumerate(test_prompts, 1):
                step_start = time.time()
                
                # Analyze
                analysis = await enhancer.analyze_only(prompt)
                
                # Enhance
                enhanced = await enhancer.enhance_with_analysis(prompt, analysis)
                
                # Judge
                evaluation = await judge.evaluate(
                    original=prompt,
                    enhanced=enhanced.enhanced,
                    session_id=session_id,
                    prompt_id=f"prompt_{i}_{int(time.time())}",
                )
                
                # Store standalone evaluation
                doc = EvaluationDocument(
                    session_id=session_id,
                    prompt_id=f"prompt_{i}_{int(time.time())}",
                    original_prompt=prompt,
                    enhanced_prompt=enhanced.enhanced,
                    score_original=evaluation.original_score,
                    score_enhanced=evaluation.enhanced_score,
                    improvement_delta=evaluation.improvement_delta,
                    verdict=evaluation.verdict,
                    judgement_type="standalone",
                    key_improvements=evaluation.key_improvements,
                    recommendations=evaluation.recommendations,
                )
                await os_client.index_evaluation(doc)
                
                results["standalone_evaluations"].append({
                    "prompt_num": i,
                    "original": prompt[:50] + "...",
                    "score_original": evaluation.original_score,
                    "score_enhanced": evaluation.enhanced_score,
                    "time": time.time() - step_start,
                })
            
            # Step 2: Session judgement
            step_start = time.time()
            
            # Fetch all standalone evaluations for this session
            existing_evals = await os_client.search_evaluations(session_id=session_id, limit=10)
            standalone_evals = [e for e in existing_evals if e.get('judgement_type') == 'standalone']
            
            if len(standalone_evals) >= 3:
                # Combine prompts
                combined_original = "\n\n---\n\n".join([
                    f"[Prompt {i+1}]\n{e.get('original_prompt', '')}" 
                    for i, e in enumerate(standalone_evals)
                ])
                combined_enhanced = "\n\n---\n\n".join([
                    f"[Prompt {i+1}]\n{e.get('enhanced_prompt', '')}" 
                    for i, e in enumerate(standalone_evals)
                ])
                
                # Judge combined session
                session_evaluation = await judge.evaluate(
                    original=combined_original,
                    enhanced=combined_enhanced,
                    session_id=session_id,
                    prompt_id=f"session_{int(time.time())}",
                )
                
                # Calculate efficiency metrics
                prompt_count = len(standalone_evals)
                improvement = session_evaluation.improvement_delta
                iterations_saved = int(improvement * prompt_count * 2)
                cost_savings = round(iterations_saved * 0.02, 3)  # $0.02 per interaction
                
                # Store session evaluation
                session_doc = EvaluationDocument(
                    session_id=session_id,
                    prompt_id=f"session_{int(time.time())}",
                    original_prompt=combined_original,
                    enhanced_prompt=combined_enhanced,
                    score_original=session_evaluation.original_score,
                    score_enhanced=session_evaluation.enhanced_score,
                    improvement_delta=session_evaluation.improvement_delta,
                    verdict=session_evaluation.verdict,
                    judgement_type="session",
                    key_improvements=session_evaluation.key_improvements,
                    recommendations=session_evaluation.recommendations,
                    prompt_count=prompt_count,
                    estimated_iterations_saved=iterations_saved,
                    estimated_cost_savings_usd=cost_savings,
                )
                await os_client.index_evaluation(session_doc)
                
                results["session_evaluation"] = {
                    "prompts_combined": len(standalone_evals),
                    "score_original": session_evaluation.original_score,
                    "score_enhanced": session_evaluation.enhanced_score,
                    "improvement": session_evaluation.improvement_delta,
                    "verdict": session_evaluation.verdict,
                    "iterations_saved": iterations_saved,
                    "cost_savings_usd": cost_savings,
                    "time": time.time() - step_start,
                }
            else:
                results["errors"].append(f"Only {len(standalone_evals)} standalone evals found, need 3+")
        
        results["status"] = "complete"
        
    except Exception as e:
        import traceback
        results["status"] = "error"
        results["error"] = str(e)
        results["traceback"] = traceback.format_exc()
    
    return results


class TestMemoryRequest(BaseModel):
    """Request for testing memory persistence."""
    user_message: str = "Implement cursor-based pagination for the API"
    conversation_id: str = "test-memory-e2e"


@app.post("/test/memory")
async def test_memory(request: TestMemoryRequest):
    """
    Test memory persistence to Neo4j and ChromaDB E2E.
    
    This validates that data flows correctly to both stores.
    """
    import time
    from datetime import timezone
    
    settings = get_settings()
    results = {
        "status": "starting",
        "neo4j": {"status": "pending"},
        "chromadb": {"status": "pending"},
        "errors": [],
    }
    
    total_start = time.time()
    session_id = request.conversation_id
    user_message = request.user_message
    
    try:
        from supernova.memory.segmenter import TaskSegmenter
        from supernova.memory.models import TaskType, Session, TaskSegment, MemoryUnit
        
        # Detect task type
        segmenter = TaskSegmenter()
        task_type = segmenter.detect_task_type(user_message)
        results["task_type"] = task_type.value
        
        task_segment_id = f"task_{int(time.time())}"
        memory_id = f"mem_{int(time.time())}"
        
        memory_content = (
            f"Original: {user_message[:300]}\n"
            f"Test memory for E2E validation\n"
            f"Task type: {task_type.value}"
        )
        
        # === 1. Save to Neo4j ===
        try:
            from supernova.memory.graph_store import GraphMemory
            
            results["neo4j"]["status"] = "connecting"
            results["neo4j"]["uri"] = settings.neo4j_uri
            
            graph = GraphMemory(
                uri=settings.neo4j_uri,
                user=settings.neo4j_user,
                password=settings.neo4j_password,
            )
            
            try:
                # Create session
                graph.create_session(Session(
                    id=session_id,
                    title=f"E2E Test {session_id[:8]}",
                    codebase_name="supernova",
                ))
                
                # Create task segment
                graph.create_task_segment(TaskSegment(
                    id=task_segment_id,
                    session_id=session_id,
                    task_type=task_type,
                    summary=user_message[:200],
                    start_turn=0,
                    end_turn=0,
                    outcome="success",
                ))
                
                # Link memory with metadata
                graph.link_memory(
                    memory_id=memory_id,
                    task_segment_id=task_segment_id,
                    content_preview=memory_content,
                    task_type=task_type.value,
                    codebase_name="supernova",
                    importance_score=0.8,
                )
                
                # Get stats
                stats = graph.stats()
                results["neo4j"]["status"] = "success"
                results["neo4j"]["stats"] = stats
                results["neo4j"]["session_id"] = session_id
                results["neo4j"]["task_segment_id"] = task_segment_id
                results["neo4j"]["memory_id"] = memory_id
                
            finally:
                graph.close()
                
        except Exception as e:
            import traceback
            results["neo4j"]["status"] = "error"
            results["neo4j"]["error"] = str(e)
            results["neo4j"]["traceback"] = traceback.format_exc()
            results["errors"].append(f"Neo4j: {e}")
        
        # === 2. Save to ChromaDB ===
        try:
            from supernova.memory.vector_store import VectorMemory
            
            results["chromadb"]["status"] = "connecting"
            results["chromadb"]["persist_dir"] = settings.chroma_persist_dir
            
            vector = VectorMemory(persist_dir=settings.chroma_persist_dir)
            
            vector.add(MemoryUnit(
                id=memory_id,
                content=memory_content,
                session_id=session_id,
                task_segment_id=task_segment_id,
                task_type=task_type,
                codebase_name="supernova",
                importance_score=0.8,
            ))
            
            # Get count
            count = vector.count()
            results["chromadb"]["status"] = "success"
            results["chromadb"]["count"] = count
            results["chromadb"]["memory_id"] = memory_id
            
        except Exception as e:
            import traceback
            results["chromadb"]["status"] = "error"
            results["chromadb"]["error"] = str(e)
            results["chromadb"]["traceback"] = traceback.format_exc()
            results["errors"].append(f"ChromaDB: {e}")
        
        # Summary
        results["total_time"] = time.time() - total_start
        if results["neo4j"]["status"] == "success" and results["chromadb"]["status"] == "success":
            results["status"] = "success"
        elif results["neo4j"]["status"] == "success" or results["chromadb"]["status"] == "success":
            results["status"] = "partial"
        else:
            results["status"] = "failed"
            
    except ImportError as e:
        results["status"] = "error"
        results["error"] = f"Missing dependencies: {e}"
    except Exception as e:
        import traceback
        results["status"] = "error"
        results["error"] = str(e)
        results["traceback"] = traceback.format_exc()
    
    return results


@app.get("/test/memory/stats")
async def get_memory_stats():
    """Get current memory store stats."""
    settings = get_settings()
    results = {
        "neo4j": {"status": "pending"},
        "chromadb": {"status": "pending"},
    }
    
    # Neo4j stats
    try:
        from supernova.memory.graph_store import GraphMemory
        
        graph = GraphMemory(
            uri=settings.neo4j_uri,
            user=settings.neo4j_user,
            password=settings.neo4j_password,
        )
        try:
            results["neo4j"]["stats"] = graph.stats()
            results["neo4j"]["status"] = "success"
        finally:
            graph.close()
    except Exception as e:
        results["neo4j"]["status"] = "error"
        results["neo4j"]["error"] = str(e)
    
    # ChromaDB stats
    try:
        from supernova.memory.vector_store import VectorMemory
        
        vector = VectorMemory(persist_dir=settings.chroma_persist_dir)
        results["chromadb"]["count"] = vector.count()
        results["chromadb"]["persist_dir"] = settings.chroma_persist_dir
        results["chromadb"]["status"] = "success"
    except Exception as e:
        results["chromadb"]["status"] = "error"
        results["chromadb"]["error"] = str(e)
    
    return results


@app.get("/memories")
async def get_memories(
    query: Optional[str] = Query(default=None, description="Search query for semantic similarity"),
    task_type: Optional[str] = Query(default=None, description="Filter by task type (debugging, implementation, testing, etc)"),
    limit: int = Query(default=20, le=100, description="Max memories to return"),
):
    """
    Get memories from ChromaDB.
    
    Without query: Returns all memories (up to limit)
    With query: Returns semantically similar memories
    """
    settings = get_settings()
    
    try:
        from supernova.memory.vector_store import VectorMemory
        from supernova.memory.models import TaskType
        
        vector = VectorMemory(persist_dir=settings.chroma_persist_dir)
        
        if query:
            # Semantic search
            task_filter = None
            if task_type:
                try:
                    task_filter = TaskType(task_type)
                except ValueError:
                    pass
            
            results = vector.search(
                query=query,
                task_type_filter=task_filter,
                top_k=limit,
            )
            
            return {
                "source": "chromadb",
                "persist_dir": settings.chroma_persist_dir,
                "query": query,
                "task_type_filter": task_type,
                "count": len(results),
                "memories": results,
            }
        else:
            # Get all memories (raw ChromaDB access)
            vector._ensure_initialized()
            
            # Build where filter for task_type
            where = None
            if task_type:
                where = {"task_type": {"$eq": task_type}}
            
            raw_results = vector._collection.get(
                limit=limit,
                where=where,
                include=["documents", "metadatas"],
            )
            
            memories = []
            if raw_results["documents"]:
                for i, doc in enumerate(raw_results["documents"]):
                    memories.append({
                        "id": raw_results["ids"][i],
                        "content": doc,
                        "metadata": raw_results["metadatas"][i] if raw_results["metadatas"] else {},
                    })
            
            return {
                "source": "chromadb",
                "persist_dir": settings.chroma_persist_dir,
                "total_count": vector.count(),
                "returned_count": len(memories),
                "task_type_filter": task_type,
                "memories": memories,
            }
            
    except ImportError as e:
        raise HTTPException(status_code=500, detail=f"ChromaDB dependencies not installed: {e}")
    except Exception as e:
        import traceback
        raise HTTPException(status_code=500, detail=f"ChromaDB error: {e}\n{traceback.format_exc()}")


class TestCrossSessionRequest(BaseModel):
    """Request for testing cross-session enhancement."""
    user_message: str = "Implement caching for the vector search API"
    session_id: str = "test-cross-session"
    codebase_name: str = "supernova"
    relevance_threshold: float = 0.4  # Lower for testing


@app.post("/test/cross-session")
async def test_cross_session(request: TestCrossSessionRequest):
    """
    Test cross-session enhancement with relevance filtering.
    
    This endpoint:
    1. Creates mock session data (if not exists)
    2. Retrieves memories with relevance filtering
    3. Shows what context is included vs filtered
    4. Demonstrates the cross-session enhancement flow
    """
    import time
    import tempfile
    
    settings = get_settings()
    results = {
        "status": "starting",
        "steps": {},
        "data_persisted": {},
        "errors": [],
    }
    
    total_start = time.time()
    
    try:
        from supernova.memory.models import Session, TaskSegment, MemoryUnit, TaskType
        from supernova.memory.memory import SemanticMemory
        from supernova.judgement.cross_session import (
            CrossSessionEnhancer,
            CrossSessionConfig,
        )
        
        # Step 1: Setup memory (use temp dir for ChromaDB if no persistence configured)
        results["steps"]["1_setup"] = {"status": "starting"}
        
        persist_dir = settings.chroma_persist_dir or tempfile.mkdtemp()
        
        try:
            memory = SemanticMemory(
                chroma_persist_dir=persist_dir,
                neo4j_uri=settings.neo4j_uri,
                neo4j_user=settings.neo4j_user,
                neo4j_password=settings.neo4j_password,
            )
            results["steps"]["1_setup"]["neo4j"] = "connected"
        except Exception as e:
            results["steps"]["1_setup"]["neo4j"] = f"failed: {e}"
            # Continue with vector-only
            from supernova.memory.vector_store import VectorMemory
            memory = None
            vector_only = VectorMemory(persist_dir=persist_dir)
            results["steps"]["1_setup"]["mode"] = "vector_only"
        
        results["steps"]["1_setup"]["status"] = "complete"
        results["steps"]["1_setup"]["persist_dir"] = persist_dir
        
        # Step 2: Create mock past sessions (if memory available)
        results["steps"]["2_create_mock_data"] = {"status": "starting"}
        
        mock_memories = [
            # Database implementation (HIGH relevance for caching query)
            MemoryUnit(
                id="mock-vec-impl",
                content="Implemented ChromaDB vector store with persistent client. Used cosine similarity and hnsw index for fast retrieval.",
                session_id="session-past-db",
                task_segment_id="task-db-1",
                task_type=TaskType.IMPLEMENTATION,
                codebase_name="supernova",
                importance_score=0.9,
            ),
            # Debugging (MEDIUM relevance)
            MemoryUnit(
                id="mock-debug-1",
                content="Fixed timeout issue by implementing connection pooling and retry logic for Neo4j connections.",
                session_id="session-past-debug",
                task_segment_id="task-debug-1",
                task_type=TaskType.DEBUGGING,
                codebase_name="supernova",
                importance_score=0.7,
            ),
            # General exploration (LOW relevance for caching query)
            MemoryUnit(
                id="mock-explore-1",
                content="Supernova is a system for capturing and analyzing LLM conversations to improve prompt quality through automated enhancement.",
                session_id="session-past-explore",
                task_segment_id="task-explore-1",
                task_type=TaskType.EXPLORATION,
                codebase_name="supernova",
                importance_score=0.3,
            ),
            # Caching related (VERY HIGH relevance)
            MemoryUnit(
                id="mock-cache-1",
                content="Implemented LRU cache for embedding generation to avoid recomputing embeddings for repeated queries. Used functools.lru_cache.",
                session_id="session-past-cache",
                task_segment_id="task-cache-1",
                task_type=TaskType.IMPLEMENTATION,
                codebase_name="supernova",
                importance_score=0.95,
            ),
        ]
        
        if memory:
            # Create sessions
            for sess_id in ["session-past-db", "session-past-debug", "session-past-explore", "session-past-cache"]:
                try:
                    memory.create_session(Session(
                        id=sess_id,
                        title=f"Past Session: {sess_id}",
                        codebase_name="supernova",
                    ))
                except:
                    pass  # Session may already exist
            
            # Create task segments
            segments = [
                TaskSegment(id="task-db-1", session_id="session-past-db", task_type=TaskType.IMPLEMENTATION, summary="DB Implementation", start_turn=0, end_turn=5),
                TaskSegment(id="task-debug-1", session_id="session-past-debug", task_type=TaskType.DEBUGGING, summary="Debugging", start_turn=0, end_turn=3),
                TaskSegment(id="task-explore-1", session_id="session-past-explore", task_type=TaskType.EXPLORATION, summary="Exploration", start_turn=0, end_turn=2),
                TaskSegment(id="task-cache-1", session_id="session-past-cache", task_type=TaskType.IMPLEMENTATION, summary="Caching", start_turn=0, end_turn=4),
            ]
            for seg in segments:
                try:
                    memory.add_task_segment(seg)
                except:
                    pass
            
            # Add memories
            for mem in mock_memories:
                try:
                    memory.add_memory(mem)
                except:
                    pass
                    
            results["steps"]["2_create_mock_data"]["memories_added"] = len(mock_memories)
            results["steps"]["2_create_mock_data"]["status"] = "complete"
        else:
            # Vector only mode
            for mem in mock_memories:
                try:
                    vector_only.add(mem)
                except:
                    pass
            results["steps"]["2_create_mock_data"]["memories_added"] = len(mock_memories)
            results["steps"]["2_create_mock_data"]["status"] = "complete (vector_only)"
        
        # Step 3: Test relevance filtering
        results["steps"]["3_relevance_filter"] = {"status": "starting"}
        
        if memory:
            retrieval = memory.retrieve_with_relevance(
                query=request.user_message,
                session_id=request.session_id,
                codebase=request.codebase_name,
                relevance_threshold=request.relevance_threshold,
                top_k=10,
            )
            
            results["steps"]["3_relevance_filter"]["threshold"] = request.relevance_threshold
            results["steps"]["3_relevance_filter"]["included"] = [
                {
                    "id": m["id"],
                    "similarity": round(m["relevance_score"], 4),
                    "task_type": m.get("metadata", {}).get("task_type", "unknown"),
                    "content_preview": m["content"][:100] + "...",
                }
                for m in retrieval["included"]
            ]
            results["steps"]["3_relevance_filter"]["filtered"] = [
                {
                    "id": m["id"],
                    "similarity": round(m["relevance_score"], 4),
                    "task_type": m.get("metadata", {}).get("task_type", "unknown"),
                    "content_preview": m["content"][:100] + "...",
                }
                for m in retrieval["filtered"]
            ]
            results["steps"]["3_relevance_filter"]["status"] = "complete"
        else:
            # Vector only
            results_vec = vector_only.search(
                query=request.user_message,
                top_k=10,
                exclude_session=request.session_id,
            )
            
            included = [r for r in results_vec if r["similarity"] >= request.relevance_threshold]
            filtered = [r for r in results_vec if r["similarity"] < request.relevance_threshold]
            
            results["steps"]["3_relevance_filter"]["threshold"] = request.relevance_threshold
            results["steps"]["3_relevance_filter"]["included"] = [
                {
                    "id": m["id"],
                    "similarity": round(m["similarity"], 4),
                    "task_type": m.get("metadata", {}).get("task_type", "unknown"),
                    "content_preview": m["content"][:100] + "...",
                }
                for m in included
            ]
            results["steps"]["3_relevance_filter"]["filtered"] = [
                {
                    "id": m["id"],
                    "similarity": round(m["similarity"], 4),
                    "task_type": m.get("metadata", {}).get("task_type", "unknown"),
                    "content_preview": m["content"][:100] + "...",
                }
                for m in filtered
            ]
            results["steps"]["3_relevance_filter"]["status"] = "complete (vector_only)"
        
        # Step 4: Data persistence info
        results["data_persisted"] = {
            "chromadb": {
                "persist_dir": persist_dir,
                "memories_count": memory._vector.count() if memory else vector_only.count(),
            },
        }
        
        if memory:
            try:
                graph_stats = memory._graph.stats()
                results["data_persisted"]["neo4j"] = {
                    "uri": settings.neo4j_uri,
                    "sessions": graph_stats.get("sessions", 0),
                    "tasks": graph_stats.get("tasks", 0),
                    "memories": graph_stats.get("memories", 0),
                }
            except:
                pass
            
            memory.close()
        
        results["status"] = "complete"
        results["total_time"] = round(time.time() - total_start, 3)
        
    except Exception as e:
        import traceback
        results["status"] = "error"
        results["error"] = str(e)
        results["traceback"] = traceback.format_exc()
        results["total_time"] = round(time.time() - total_start, 3)
    
    return results


@app.get("/test/cross-session/memories")
async def get_cross_session_context(
    query: str = Query(description="Query to find related context"),
    session_id: str = Query(default="current-session", description="Current session to exclude"),
    threshold: float = Query(default=0.4, description="Relevance threshold"),
    limit: int = Query(default=10, le=50),
):
    """
    Get cross-session context with relevance filtering.
    
    Shows what memories would be included/filtered for a given query.
    """
    settings = get_settings()
    
    try:
        from supernova.memory.memory import SemanticMemory
        
        memory = SemanticMemory(
            chroma_persist_dir=settings.chroma_persist_dir,
            neo4j_uri=settings.neo4j_uri,
            neo4j_user=settings.neo4j_user,
            neo4j_password=settings.neo4j_password,
        )
        
        try:
            result = memory.retrieve_with_relevance(
                query=query,
                session_id=session_id,
                codebase="supernova",
                relevance_threshold=threshold,
                top_k=limit,
            )
            
            return {
                "query": query,
                "session_excluded": session_id,
                "threshold": threshold,
                "included_count": len(result["included"]),
                "filtered_count": len(result["filtered"]),
                "included": [
                    {
                        "id": m["id"],
                        "similarity": round(m["relevance_score"], 4),
                        "task_type": m.get("metadata", {}).get("task_type"),
                        "content": m["content"][:200],
                        "graph_context": m.get("graph_context"),
                    }
                    for m in result["included"]
                ],
                "filtered": [
                    {
                        "id": m["id"],
                        "similarity": round(m["relevance_score"], 4),
                        "task_type": m.get("metadata", {}).get("task_type"),
                        "content": m["content"][:200],
                    }
                    for m in result["filtered"]
                ],
            }
        finally:
            memory.close()
            
    except Exception as e:
        import traceback
        raise HTTPException(
            status_code=500,
            detail=f"Error: {e}\n{traceback.format_exc()}"
        )


def create_app():
    """Factory function for the app."""
    return app
