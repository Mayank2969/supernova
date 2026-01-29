#!/usr/bin/env python3
"""
Test MCP flow with dummy data to verify data persistence across all databases.

This simulates what happens when an AI agent calls MCP tools:
1. log_interaction -> S3 + Neo4j + ChromaDB + PostgreSQL + OpenSearch

Run with:
    python scripts/test_mcp_flow.py
"""

import asyncio
import sys
import time
import json
from datetime import datetime

sys.path.insert(0, "src")


def print_header(title):
    print(f"\n{'='*60}")
    print(f" {title}")
    print('='*60)


def print_step(step, msg):
    print(f"\n[STEP {step}] {msg}")


async def test_mcp_data_flow():
    """Test the complete MCP data flow with dummy data."""
    
    print_header("MCP DATA FLOW TEST")
    print("Simulating MCP tool calls and tracking data through all databases")
    
    # Unique identifier for this test run
    test_id = f"mcp-test-{int(time.time())}"
    test_conv_id = f"conv-{test_id}"
    
    print(f"\n📋 Test ID: {test_id}")
    print(f"📋 Conversation ID: {test_conv_id}")
    
    # ========== STEP 1: Create dummy interaction data ==========
    print_step(1, "Creating dummy interaction data")
    
    dummy_interaction = {
        "type": "interaction",
        "conversation_id": test_conv_id,
        "timestamp": datetime.now().isoformat(),
        "user_message": f"[TEST-{test_id}] Implement cross-session caching for vector embeddings",
        "assistant_response": f"[TEST-{test_id}] I'll implement LRU caching for embeddings to avoid recomputation...",
        "metadata": {
            "session_id": test_conv_id,
            "active_file_path": "/test/api.py",
            "active_file_language": "python",
            "tools_invoked": ["view_file", "replace_file_content"],
            "files_modified": ["api.py", "cache.py"],
            "request_char_count": 80,
            "response_char_count": 150,
            "turn_number": 1,
            "inferred_intent": "implementation",
            "prompt_type": "instruction",
            "requires_code_generation": True,
            "codebase_name": "supernova",
        }
    }
    
    print(f"  ✓ Created interaction for: {dummy_interaction['user_message'][:50]}...")
    
    # ========== STEP 2: Call MCP queue_for_processing ==========
    print_step(2, "Calling MCP queue_for_processing (simulates MCP tool call)")
    
    from supernova.mcp_server import queue_for_processing, _start_background_worker
    
    # Start background worker
    _start_background_worker()
    
    # Queue the data
    queue_for_processing(dummy_interaction)
    print("  ✓ Data queued for background processing")
    
    # Give background worker time to process
    print("\n  ⏳ Waiting for background processing (15 seconds)...")
    await asyncio.sleep(15)
    
    # ========== STEP 3: Check S3 ==========
    print_step(3, "Checking S3 for persisted data")
    
    from supernova.config import get_settings
    settings = get_settings()
    
    s3_found = False
    s3_key = None
    
    if settings.s3_bucket:
        try:
            from supernova.backends.s3 import S3Backend
            backend = S3Backend.from_settings(settings)
            client = backend._get_client()
            
            # List recent objects
            response = client.list_objects_v2(
                Bucket=settings.s3_bucket,
                Prefix=settings.s3_prefix,
                MaxKeys=10,
            )
            
            for obj in reversed(response.get("Contents", [])):
                key = obj["Key"]
                # Check if this is a recent file (within last minute)
                if (datetime.now(obj["LastModified"].tzinfo) - obj["LastModified"]).seconds < 60:
                    # Check content
                    resp = client.get_object(Bucket=settings.s3_bucket, Key=key)
                    content = resp["Body"].read().decode("utf-8")
                    
                    if test_conv_id in content:
                        s3_found = True
                        s3_key = key
                        print(f"  ✓ S3: Found test data in {key}")
                        break
            
            if not s3_found:
                print(f"  ⚠ S3: Test data not found (may need more time)")
                
        except Exception as e:
            print(f"  ✗ S3 Error: {e}")
    else:
        print("  ⚠ S3 not configured")
    
    # ========== STEP 4: Check Neo4j ==========
    print_step(4, "Checking Neo4j for persisted data")
    
    neo4j_found = False
    
    try:
        from supernova.memory.graph_store import GraphMemory
        
        graph = GraphMemory(
            uri=settings.neo4j_uri,
            user=settings.neo4j_user,
            password=settings.neo4j_password,
        )
        
        try:
            # Query for our test session
            with graph._driver.session() as session:
                result = session.run(
                    """
                    MATCH (s:Session)
                    WHERE s.id CONTAINS $test_id
                    RETURN s.id as id, s.title as title
                    """,
                    test_id=test_id,
                )
                
                for record in result:
                    neo4j_found = True
                    print(f"  ✓ Neo4j: Found session {record['id'][:30]}...")
                
                if not neo4j_found:
                    # Check recent sessions
                    result = session.run(
                        """
                        MATCH (s:Session)
                        RETURN s.id as id, s.title as title
                        ORDER BY s.created_at DESC
                        LIMIT 3
                        """
                    )
                    print("  ⚠ Test session not found. Recent sessions:")
                    for record in result:
                        print(f"      - {record['id'][:30]}...")
                        
        finally:
            graph.close()
            
    except Exception as e:
        print(f"  ✗ Neo4j Error: {e}")
    
    # ========== STEP 5: Check ChromaDB ==========
    print_step(5, "Checking ChromaDB for persisted data")
    
    chroma_found = False
    
    try:
        from supernova.memory.vector_store import VectorMemory
        
        vector = VectorMemory(persist_dir=settings.chroma_persist_dir)
        
        # Search for our test message
        results = vector.search(
            query=f"caching vector embeddings {test_id}",
            top_k=5,
        )
        
        for r in results:
            if test_id in r.get("content", ""):
                chroma_found = True
                print(f"  ✓ ChromaDB: Found memory {r['id'][:20]}...")
                print(f"      Content: \"{r['content'][:50]}...\"")
                break
        
        if not chroma_found:
            count = vector.count()
            print(f"  ⚠ Test memory not found. Total memories: {count}")
            
    except Exception as e:
        print(f"  ✗ ChromaDB Error: {e}")
    
    # ========== STEP 6: Check PostgreSQL ==========
    print_step(6, "Checking PostgreSQL for persisted data")
    
    postgres_found = False
    
    if settings.postgres_url:
        try:
            from supernova.integrations.postgres import PostgresClient, PostgresConfig
            
            config = PostgresConfig.from_url(settings.postgres_url)
            
            async with PostgresClient(config) as pg:
                results = await pg.query_recent(limit=5)
                
                for row in results:
                    if test_conv_id in str(row.get("session_id", "")):
                        postgres_found = True
                        print(f"  ✓ PostgreSQL: Found metrics for session {row['session_id'][:20]}...")
                        break
                
                if not postgres_found:
                    print(f"  ⚠ Test metrics not found. Recent: {len(results)} rows")
                    
        except Exception as e:
            print(f"  ✗ PostgreSQL Error: {e}")
    else:
        print("  ⚠ PostgreSQL not configured")
    
    # ========== STEP 7: Check OpenSearch ==========
    print_step(7, "Checking OpenSearch for persisted data")
    
    opensearch_found = False
    
    if settings.opensearch_url:
        try:
            from supernova.integrations.opensearch import OpenSearchClient, OpenSearchConfig
            
            config = OpenSearchConfig.from_url(settings.opensearch_url)
            
            async with OpenSearchClient(config) as client:
                results = await client.search_evaluations(session_id=test_conv_id, limit=5)
                
                if results:
                    opensearch_found = True
                    for r in results:
                        print(f"  ✓ OpenSearch: Found evaluation {r.get('prompt_id', 'N/A')[:20]}...")
                else:
                    print("  ⚠ Test evaluation not found (BAML/LLM may not be configured)")
                    
        except Exception as e:
            print(f"  ✗ OpenSearch Error: {e}")
    else:
        print("  ⚠ OpenSearch not configured")
    
    # ========== SUMMARY ==========
    print_header("TEST SUMMARY")
    
    results = {
        "S3": "✓" if s3_found else "⚠",
        "Neo4j": "✓" if neo4j_found else "⚠",
        "ChromaDB": "✓" if chroma_found else "⚠",
        "PostgreSQL": "✓" if postgres_found else "⚠",
        "OpenSearch": "✓" if opensearch_found else "⚠",
    }
    
    print(f"""
    Test ID: {test_id}
    Conversation ID: {test_conv_id}
    
    Database Results:
    ┌─────────────────┬────────┐
    │ Database        │ Status │
    ├─────────────────┼────────┤
    │ S3              │   {results['S3']}   │
    │ Neo4j           │   {results['Neo4j']}   │
    │ ChromaDB        │   {results['ChromaDB']}   │
    │ PostgreSQL      │   {results['PostgreSQL']}   │
    │ OpenSearch      │   {results['OpenSearch']}   │
    └─────────────────┴────────┘
    
    Legend: ✓ = Found, ⚠ = Not found/Not configured
    """)
    
    if s3_key:
        print(f"    S3 Key: {s3_key}")
    
    return results


if __name__ == "__main__":
    asyncio.run(test_mcp_data_flow())
