#!/usr/bin/env python3
"""
Test script to debug the async pipeline.
Run this to verify each component works.

Usage:
    source .venv/bin/activate && python scripts/test_pipeline.py
"""

import asyncio
import logging
import sys
import os

# Add src to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

# Enable verbose logging
logging.basicConfig(
    level=logging.DEBUG,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


async def test_postgres():
    """Test PostgreSQL connection."""
    print("\n" + "="*60)
    print("1. TESTING POSTGRESQL")
    print("="*60)
    
    from supernova.config import get_settings
    settings = get_settings()
    
    if not settings.postgres_url:
        print("❌ SUPERNOVA_POSTGRES_URL not set")
        return False
    
    print(f"   URL: {settings.postgres_url}")
    
    try:
        from supernova.integrations.postgres import PostgresClient, PostgresConfig, ConversationMetrics
        from datetime import datetime, timezone
        
        config = PostgresConfig.from_url(settings.postgres_url)
        print(f"   Connecting to {config.host}:{config.port}...")
        
        async with PostgresClient(config) as pg:
            await pg.ensure_schema()
            print("   ✅ Schema created/verified")
            
            # Insert test record
            test_metrics = ConversationMetrics(
                session_id="test_session_debug",
                timestamp=datetime.now(timezone.utc),
                raw_s3_key="test/debug.jsonl",
                request_char_count=100,
                response_char_count=200,
            )
            record_id = await pg.insert_metrics(test_metrics)
            print(f"   ✅ Test record inserted: {record_id}")
            
            # Query it back
            results = await pg.query_by_session("test_session_debug")
            print(f"   ✅ Query returned {len(results)} records")
            
        print("   ✅ PostgreSQL: WORKING")
        return True
        
    except Exception as e:
        print(f"   ❌ PostgreSQL error: {e}")
        import traceback
        traceback.print_exc()
        return False


async def test_opensearch():
    """Test OpenSearch connection."""
    print("\n" + "="*60)
    print("2. TESTING OPENSEARCH")
    print("="*60)
    
    from supernova.config import get_settings
    settings = get_settings()
    
    if not settings.opensearch_url:
        print("❌ SUPERNOVA_OPENSEARCH_URL not set")
        return False
    
    print(f"   URL: {settings.opensearch_url}")
    
    try:
        from supernova.integrations.opensearch import OpenSearchClient, OpenSearchConfig, EvaluationDocument
        from datetime import datetime, timezone
        
        config = OpenSearchConfig.from_url(settings.opensearch_url)
        print(f"   Connecting to {config.hosts}...")
        
        async with OpenSearchClient(config) as os_client:
            await os_client.ensure_indices()
            print("   ✅ Indices created/verified")
            
            # Insert test document
            test_doc = EvaluationDocument(
                session_id="test_session_debug",
                prompt_id="test_prompt_debug",
                original_prompt="Test prompt for debugging",
                enhanced_prompt="Enhanced test prompt for debugging",
                score_original=0.65,
                score_enhanced=0.85,
                improvement_delta=0.20,
                verdict="improved",
            )
            doc_id = await os_client.index_evaluation(test_doc)
            print(f"   ✅ Test document indexed: {doc_id}")
            
            # Query it back
            results = await os_client.search_evaluations(session_id="test_session_debug")
            print(f"   ✅ Search returned {len(results)} documents")
            
        print("   ✅ OpenSearch: WORKING")
        return True
        
    except Exception as e:
        print(f"   ❌ OpenSearch error: {e}")
        import traceback
        traceback.print_exc()
        return False


async def test_mcp_pipeline():
    """Test the MCP async pipeline."""
    print("\n" + "="*60)
    print("3. TESTING MCP ASYNC PIPELINE")
    print("="*60)
    
    try:
        from supernova.mcp_server import queue_for_processing, _process_all_async
        from datetime import datetime, timezone
        
        # Create test data
        test_data = {
            "type": "interaction",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "conversation_id": "test_pipeline_debug",
            "user_message": "This is a test user prompt for debugging the pipeline flow",
            "assistant_response": "This is a test assistant response",
            "source": "test_script",
            "metadata": {}
        }
        
        print("   Queuing test data...")
        key = queue_for_processing(test_data)
        print(f"   ✅ Queued with key: {key}")
        
        print("   Running _process_all_async directly...")
        test_data['_s3_key'] = key
        await _process_all_async(test_data)
        print("   ✅ _process_all_async completed")
        
        print("   ✅ MCP Pipeline: WORKING")
        return True
        
    except Exception as e:
        print(f"   ❌ MCP Pipeline error: {e}")
        import traceback
        traceback.print_exc()
        return False


async def main():
    print("\n" + "🔍 SUPERNOVA PIPELINE DEBUG TEST")
    print("="*60)
    
    results = {}
    
    # Test PostgreSQL
    results['postgres'] = await test_postgres()
    
    # Test OpenSearch
    results['opensearch'] = await test_opensearch()
    
    # Test MCP Pipeline
    results['mcp'] = await test_mcp_pipeline()
    
    # Summary
    print("\n" + "="*60)
    print("SUMMARY")
    print("="*60)
    for component, success in results.items():
        status = "✅ PASS" if success else "❌ FAIL"
        print(f"   {component}: {status}")
    
    if all(results.values()):
        print("\n🎉 All tests passed!")
    else:
        print("\n⚠️  Some tests failed - check logs above")


if __name__ == "__main__":
    asyncio.run(main())
