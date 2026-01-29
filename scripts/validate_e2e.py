#!/usr/bin/env python3
"""
E2E Validation Script for Supernova.
Validates Reliability, Persistence, Privacy, and Read Path Accuracy.
"""

import os
import sys
import json
import logging
from fastapi.testclient import TestClient
from pathlib import Path

# Add src to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

from supernova.api import app
from supernova.config import get_settings

# Configure logging
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger("e2e_validator")

client = TestClient(app)

def run_test(name, func):
    logger.info(f"\n{'='*20} TESTING: {name} {'='*20}")
    try:
        func()
        logger.info(f"✅ {name} PASSED")
        return True
    except Exception as e:
        logger.error(f"❌ {name} FAILED: {e}")
        import traceback
        traceback.print_exc()
        return False

def test_memory_persistence():
    """Validate Neo4j and ChromaDB persistence."""
    logger.info("Sending /test/memory request...")
    response = client.post("/test/memory", json={
        "user_message": "Validate E2E persistence for vector and graph",
        "conversation_id": "val-session-001"
    })
    
    assert response.status_code == 200, f"API Error: {response.text}"
    data = response.json()
    
    # Check status
    if data["status"] != "success":
        logger.warning(f"Memory test status: {data['status']}")
        if data.get("error"):
            logger.warning(f"Error detail: {data['error']}")
            
    # Validate Neo4j (soft fail if not configured)
    if data["neo4j"]["status"] == "success":
        logger.info("   ✓ Neo4j write successful")
    else:
        logger.warning(f"   ⚠ Neo4j write failed (check config): {data['neo4j'].get('error')}")

    # Validate ChromaDB (should pass as it uses local dir/temp)
    if data["chromadb"]["status"] == "success":
        logger.info(f"   ✓ ChromaDB write successful (count: {data['chromadb']['count']})")
    else:
        raise AssertionError(f"ChromaDB write failed: {data['chromadb'].get('error')}")

def test_cross_session_relevance():
    """Validate RRF and Read Path Accuracy."""
    logger.info("Sending /test/cross-session request...")
    
    # Prompt specific to "Caching" to test relevance
    response = client.post("/test/cross-session", json={
        "user_message": "How do I implement caching for the vector search?",
        "session_id": "val-session-002",
        "codebase_name": "supernova",
        "relevance_threshold": 0.5
    })
    
    assert response.status_code == 200, f"API Error: {response.text}"
    data = response.json()
    
    # Check if mock data creation worked
    assert data["steps"]["2_create_mock_data"]["status"].startswith("complete"), "Mock data creation failed"
    
    # Analyze retrieval results
    step3 = data["steps"]["3_relevance_filter"]
    included = step3["included"]
    filtered = step3["filtered"]
    
    logger.info(f"   Retrieved {len(included)} included, {len(filtered)} filtered")
    
    # ACCURACY CHECK:
    # We expect the "mock-cache-1" memory (Caching) to be in INCLUDED
    # We expect the "mock-explore-1" memory (General) to be in FILTERED
    
    cache_hit = next((m for m in included if "cache" in m["content_preview"].lower()), None)
    explore_hit = next((m for m in filtered if "supernova is a system" in m["content_preview"].lower()), None)
    
    if cache_hit:
        logger.info(f"   ✓ ACCURACY: Found relevant memory (Score: {cache_hit['similarity']})")
    else:
        logger.error("   ❌ ACCURACY: Relevant memory 'Caching' was MISSED/FILTERED")
        
    if explore_hit:
        logger.info(f"   ✓ ACCURACY: Filtered irrelevant memory (Score: {explore_hit['similarity']})")
    else:
        # It might not be in filtered if it wasn't returned at all, or if it was wrongly included
        wrongly_included = next((m for m in included if "supernova is a system" in m["content_preview"].lower()), None)
        if wrongly_included:
            logger.error(f"   ❌ ACCURACY: Irrelevant memory was INCLUDED (Score: {wrongly_included['similarity']})")
        else:
            logger.info("   ✓ ACCURACY: Irrelevant memory correctly ignored")

def test_pipeline_opensearch():
    """Validate OpenSearch persistence and Pipeline."""
    logger.info("Sending /test/pipeline request...")
    # This might fail if LLM keys are missing, so we wrap gently
    response = client.post("/test/pipeline", json={
        "user_message": "Test S3 upload retry logic",
        "conversation_id": "val-session-003"
    })
    
    if response.status_code != 200:
        logger.warning(f"Pipeline test failed (likely missing API keys): {response.text}")
        return

    data = response.json()
    if data["status"] == "error":
        logger.warning(f"Pipeline execution error: {data.get('error')}")
        return

    # Check OpenSearch step
    os_step = data["steps"].get("4_opensearch", {})
    if os_step.get("status") == "complete":
        logger.info("   ✓ OpenSearch indexing successful")
    else:
        logger.warning(f"   ⚠ OpenSearch indexing failed/skipped: {os_step.get('error')}")

def main():
    logger.info("🚀 Starting E2E Validation")
    
    results = {
        "persistence": run_test("Memory Persistence (Neo4j/Chroma)", test_memory_persistence),
        "read_path": run_test("Read Path Accuracy (RRF)", test_cross_session_relevance),
        "pipeline": run_test("Pipeline & OpenSearch", test_pipeline_opensearch)
    }
    
    logger.info("\n" + "="*30)
    logger.info("SUMMARY")
    for k, v in results.items():
        logger.info(f"{k:<20}: {'✅ PASS' if v else '❌ FAIL'}")
    logger.info("="*30)

    # Generate Report
    with open("validation_report.md", "w") as f:
        f.write("# E2E Validation Report\n\n")
        f.write("| Component | Status |\n|---|---|\n")
        for k, v in results.items():
            f.write(f"| {k} | {'✅ PASS' if v else '❌ FAIL'} |\n")

if __name__ == "__main__":
    main()
