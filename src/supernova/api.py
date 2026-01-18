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


def create_app():
    """Factory function for the app."""
    return app
