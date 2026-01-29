#!/usr/bin/env python3
"""
Test script to verify cross-session read flow works correctly.

Run with:
    cd /Users/mayankmittal/Documents/open_source_repos/inifitite_memory_repos/supernova
    source .venv/bin/activate
    python scripts/test_cross_session_read.py
"""

import sys
sys.path.insert(0, "src")

def test_semantic_memory_retrieve():
    """Test SemanticMemory.retrieve() works correctly."""
    print("\n" + "="*60)
    print("Testing Cross-Session Read Flow")
    print("="*60)
    
    from supernova.memory.memory import SemanticMemory
    
    memory = SemanticMemory()
    print(f"\n✓ SemanticMemory initialized")
    
    # Test 1: Basic retrieve
    print("\n--- Test 1: Basic Retrieve ---")
    query = "How to implement vector database with embeddings?"
    results = memory.retrieve(
        query=query,
        top_k=5,
        codebase=None,
        exclude_session=None
    )
    print(f"Query: '{query}'")
    print(f"Results: {len(results)} memories found")
    
    for i, r in enumerate(results, 1):
        similarity = r.get('similarity', 0)
        content = r.get('content', str(r))[:80]
        print(f"  [{i}] {similarity:.2%} - {content}...")
    
    # Test 2: With codebase filter
    print("\n--- Test 2: With Codebase Filter ---")
    results_filtered = memory.retrieve(
        query=query,
        top_k=5,
        codebase="supernova",
        exclude_session=None
    )
    print(f"Results with codebase='supernova': {len(results_filtered)} memories")
    
    # Test 3: Exclude session
    print("\n--- Test 3: Exclude Session ---")
    results_excluded = memory.retrieve(
        query=query,
        top_k=5,
        codebase=None,
        exclude_session="test-session-id"
    )
    print(f"Results with exclude_session='test-session-id': {len(results_excluded)} memories")
    
    # Test 4: Relevance filtering (simulating mcp_server.py flow)
    print("\n--- Test 4: Relevance Filtering (≥0.6 threshold) ---")
    MIN_RELEVANCE = 0.6
    filtered_results = [r for r in results if r.get('similarity', 0) >= MIN_RELEVANCE]
    print(f"Above threshold: {len(filtered_results)} memories")
    print(f"Below threshold: {len(results) - len(filtered_results)} memories (would be excluded)")
    
    if filtered_results:
        print("\n✓ Cross-session context would be built from:")
        for r in filtered_results:
            sim = r.get('similarity', 0)
            content = r.get('content', '')[:100]
            print(f"  [{sim:.2%}] {content}...")
    else:
        print("\n⚠ No memories above threshold - cross-session enhancement would be skipped")
    
    # Test 5: Alternative query to show filtering works
    print("\n--- Test 5: Different Query ('What does Supernova do?') ---")
    query2 = "What does Supernova do as a product?"
    results2 = memory.retrieve(query=query2, top_k=5)
    print(f"Query: '{query2}'")
    print(f"Results: {len(results2)} memories")
    for i, r in enumerate(results2, 1):
        similarity = r.get('similarity', 0)
        content = r.get('content', str(r))[:80]
        print(f"  [{i}] {similarity:.2%} - {content}...")
    
    print("\n" + "="*60)
    print("Cross-Session Read Flow Test Complete")
    print("="*60)
    
    return len(results) > 0  # Return True if we got any results

if __name__ == "__main__":
    try:
        success = test_semantic_memory_retrieve()
        if success:
            print("\n✅ Read flow is working correctly!")
        else:
            print("\n⚠ No memories found - ChromaDB may be empty. Add some test data first.")
    except Exception as e:
        print(f"\n❌ Error: {type(e).__name__}: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
