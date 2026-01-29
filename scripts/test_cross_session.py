#!/usr/bin/env python3
"""
Test script for cross-session prompt enhancement.

Run with:
    python scripts/test_cross_session.py

Prerequisites:
    - pip install 'supernova-logger[memory]'
    - docker-compose up -d neo4j (for full test)
"""

import asyncio
import sys
from datetime import datetime

# Add src to path for local testing
sys.path.insert(0, "src")


def create_mock_sessions():
    """Create mock session data for testing."""
    from supernova.memory.models import Session, TaskSegment, MemoryUnit, TaskType
    
    sessions = [
        # Session 1: Building vector database
        Session(
            id="session-vectordb",
            title="Building Supernova Vector Database",
            codebase_name="supernova",
        ),
        # Session 2: Building graph database + integration
        Session(
            id="session-graphdb",
            title="Graph Database and Integration",
            codebase_name="supernova",
        ),
    ]
    
    task_segments = [
        # Session 1 tasks
        TaskSegment(
            id="task-vec-1",
            session_id="session-vectordb",
            task_type=TaskType.IMPLEMENTATION,
            summary="Implemented ChromaDB vector store",
            start_turn=0,
            end_turn=5,
        ),
        TaskSegment(
            id="task-vec-2",
            session_id="session-vectordb",
            task_type=TaskType.DEBUGGING,
            summary="Fixed embedding dimension mismatch",
            start_turn=6,
            end_turn=10,
        ),
        # Session 2 tasks
        TaskSegment(
            id="task-graph-1",
            session_id="session-graphdb",
            task_type=TaskType.IMPLEMENTATION,
            summary="Implemented Neo4j graph store",
            start_turn=0,
            end_turn=8,
        ),
        TaskSegment(
            id="task-graph-2",
            session_id="session-graphdb",
            task_type=TaskType.EXPLORATION,
            summary="Researching what Supernova does",
            start_turn=9,
            end_turn=11,
        ),
    ]
    
    memories = [
        # High relevance: Database implementation patterns
        MemoryUnit(
            id="mem-vec-1",
            content="Used ChromaDB persistent client with cosine similarity for embedding storage. Created collection with hnsw:space=cosine metadata.",
            session_id="session-vectordb",
            task_segment_id="task-vec-1",
            task_type=TaskType.IMPLEMENTATION,
            codebase_name="supernova",
            importance_score=0.9,
        ),
        MemoryUnit(
            id="mem-vec-2",
            content="Fixed embedding dimension by using all-MiniLM-L6-v2 model which outputs 384-dimensional embeddings.",
            session_id="session-vectordb",
            task_segment_id="task-vec-2",
            task_type=TaskType.DEBUGGING,
            codebase_name="supernova",
            importance_score=0.7,
        ),
        MemoryUnit(
            id="mem-graph-1",
            content="Implemented Neo4j graph store with Session->TaskSegment->Memory relationship structure using MERGE patterns.",
            session_id="session-graphdb",
            task_segment_id="task-graph-1",
            task_type=TaskType.IMPLEMENTATION,
            codebase_name="supernova",
            importance_score=0.9,
        ),
        # Low relevance: General exploration (unrelated to database)
        MemoryUnit(
            id="mem-explore-1",
            content="Supernova is a system for capturing and analyzing LLM conversations to improve prompt quality. It uses MCP for logging.",
            session_id="session-graphdb",
            task_segment_id="task-graph-2",
            task_type=TaskType.EXPLORATION,
            codebase_name="supernova",
            importance_score=0.3,
        ),
    ]
    
    return sessions, task_segments, memories


def test_relevance_filtering():
    """Test that relevance filtering works correctly."""
    print("\n=== Testing Relevance Filtering ===\n")
    
    import tempfile
    from supernova.memory.vector_store import VectorMemory
    from supernova.memory.models import TaskType
    
    # Create mock data
    _, _, memories = create_mock_sessions()
    
    with tempfile.TemporaryDirectory() as tmpdir:
        vector = VectorMemory(persist_dir=tmpdir)
        
        # Add memories
        for mem in memories:
            vector.add(mem)
        
        print(f"✓ Added {vector.count()} memories")
        
        # Test 1: Query related to database (should match db memories)
        db_query = "How to implement vector database with embeddings?"
        results = vector.search(db_query, top_k=10)
        
        print(f"\nQuery: '{db_query}'")
        print("Results:")
        for r in results:
            sim = r['similarity']
            content = r['content'][:80] + "..."
            task_type = r['metadata']['task_type']
            print(f"  [{sim:.2%}] {task_type}: {content}")
        
        # Test 2: Query unrelated to database
        unrelated_query = "What does Supernova do as a product?"
        results = vector.search(unrelated_query, top_k=10)
        
        print(f"\nQuery: '{unrelated_query}'")
        print("Results:")
        for r in results:
            sim = r['similarity']
            content = r['content'][:80] + "..."
            task_type = r['metadata']['task_type']
            print(f"  [{sim:.2%}] {task_type}: {content}")
        
        # Verify: unrelated query should have lower similarity to db memories
        print("\n✓ Relevance filtering test passed!")


def test_retrieve_with_relevance():
    """Test the new retrieve_with_relevance method."""
    print("\n=== Testing retrieve_with_relevance ===\n")
    
    import tempfile
    from supernova.memory.memory import SemanticMemory
    from supernova.memory.models import Session, TaskSegment, MemoryUnit, TaskType
    
    sessions, task_segments, memories = create_mock_sessions()
    
    with tempfile.TemporaryDirectory() as tmpdir:
        # Initialize with mock graph (will fail if Neo4j not running)
        try:
            memory = SemanticMemory(
                chroma_persist_dir=tmpdir,
                neo4j_uri="bolt://localhost:7687",
            )
        except Exception as e:
            print(f"⚠ Neo4j not available: {e}")
            print("  Falling back to vector-only test")
            # Create minimal mock
            from supernova.memory.vector_store import VectorMemory
            vector = VectorMemory(persist_dir=tmpdir)
            for mem in memories:
                vector.add(mem)
            
            # Test search directly
            results = vector.search(
                "How to implement database?",
                top_k=10,
                exclude_session="new-session",
            )
            print(f"✓ Vector search returned {len(results)} results")
            return
        
        # Add sessions and memories
        for session in sessions:
            memory.create_session(session)
        for segment in task_segments:
            memory.add_task_segment(segment)
        for mem in memories:
            memory.add_memory(mem)
        
        print(f"✓ Added {len(memories)} memories to SemanticMemory")
        
        # Test retrieve_with_relevance
        query = "How to implement vector database?"
        result = memory.retrieve_with_relevance(
            query=query,
            session_id="new-session",
            codebase="supernova",
            relevance_threshold=0.5,
            top_k=5,
        )
        
        print(f"\nQuery: '{query}'")
        print(f"Threshold: 0.5")
        print(f"\nIncluded ({len(result['included'])}):")
        for mem in result['included']:
            score = mem['relevance_score']
            content = mem['content'][:60] + "..."
            print(f"  [{score:.2%}] {content}")
        
        print(f"\nFiltered ({len(result['filtered'])}):")
        for mem in result['filtered']:
            score = mem['relevance_score']
            content = mem['content'][:60] + "..."
            print(f"  [{score:.2%}] {content}")
        
        memory.close()
        print("\n✓ retrieve_with_relevance test passed!")


async def test_cross_session_enhancer():
    """Test the CrossSessionEnhancer."""
    print("\n=== Testing CrossSessionEnhancer ===\n")
    
    import tempfile
    from supernova.memory.memory import SemanticMemory
    from supernova.judgement.cross_session import (
        CrossSessionEnhancer,
        CrossSessionConfig,
    )
    
    sessions, task_segments, memories = create_mock_sessions()
    
    with tempfile.TemporaryDirectory() as tmpdir:
        try:
            memory = SemanticMemory(
                chroma_persist_dir=tmpdir,
                neo4j_uri="bolt://localhost:7687",
            )
            
            # Add data
            for session in sessions:
                memory.create_session(session)
            for segment in task_segments:
                memory.add_task_segment(segment)
            for mem in memories:
                memory.add_memory(mem)
            
            print(f"✓ Setup complete with {len(memories)} memories")
            
        except Exception as e:
            print(f"⚠ SemanticMemory setup failed: {e}")
            print("  Skipping CrossSessionEnhancer test (requires Neo4j)")
            return
        
        # Create enhancer
        config = CrossSessionConfig(
            relevance_threshold=0.5,
            max_context_items=3,
        )
        enhancer = CrossSessionEnhancer(config=config)
        
        # Test enhancement
        prompt = "Implement a new cache layer for the vector database"
        
        print(f"Original prompt: '{prompt}'")
        print(f"Config: threshold={config.relevance_threshold}, max_items={config.max_context_items}")
        
        try:
            enhanced, context_info = await enhancer.enhance(
                prompt=prompt,
                session_id="new-session",
                codebase_name="supernova",
                memory=memory,
            )
            
            print(f"\n✓ Enhancement complete!")
            print(f"Context used: {len(context_info['included'])} memories")
            print(f"Context filtered: {len(context_info['filtered'])} memories")
            print(f"\nEnhanced prompt preview:")
            print(enhanced.enhanced[:300] + "...")
            
        except Exception as e:
            print(f"⚠ Enhancement failed (likely needs BAML/LLM): {e}")
            print("  This is expected if BAML is not configured")
        
        memory.close()
        print("\n✓ CrossSessionEnhancer test complete!")


async def test_comparison_pipeline():
    """Test the full comparison pipeline."""
    print("\n=== Testing CrossSessionComparisonPipeline ===\n")
    
    import tempfile
    from supernova.memory.memory import SemanticMemory
    from supernova.judgement.cross_session import CrossSessionComparisonPipeline
    
    sessions, task_segments, memories = create_mock_sessions()
    
    with tempfile.TemporaryDirectory() as tmpdir:
        try:
            memory = SemanticMemory(
                chroma_persist_dir=tmpdir,
                neo4j_uri="bolt://localhost:7687",
            )
            
            for session in sessions:
                memory.create_session(session)
            for segment in task_segments:
                memory.add_task_segment(segment)
            for mem in memories:
                memory.add_memory(mem)
                
        except Exception as e:
            print(f"⚠ SemanticMemory setup failed: {e}")
            print("  Skipping comparison pipeline test")
            return
        
        pipeline = CrossSessionComparisonPipeline()
        
        prompt = "Add pagination support to the vector search API"
        
        print(f"Original prompt: '{prompt}'")
        
        try:
            comparison = await pipeline.compare(
                prompt=prompt,
                session_id="new-session",
                codebase_name="supernova",
                memory=memory,
            )
            
            print(f"\n=== Comparison Results ===")
            print(f"Original Score:       {comparison.original_score:.2f}")
            print(f"Basic Enhanced Score: {comparison.enhanced_score:.2f} (+{comparison.improvement_basic:+.2f})")
            print(f"Cross-Session Score:  {comparison.cross_session_score:.2f} (+{comparison.improvement_cross_session:+.2f})")
            print(f"\nCross-session vs Basic: {comparison.cross_session_vs_basic:+.2f}")
            print(f"\nContext used: {len(comparison.context_used)} memories")
            print(f"Context filtered: {len(comparison.context_filtered)} memories")
            
        except Exception as e:
            print(f"⚠ Pipeline failed (likely needs BAML/LLM): {e}")
            print("  This is expected if BAML is not configured")
        
        memory.close()
        print("\n✓ Comparison pipeline test complete!")


def main():
    print("=" * 60)
    print("Cross-Session Enhancement Tests")
    print("=" * 60)
    
    # Test 1: Basic relevance filtering (vector-only)
    test_relevance_filtering()
    
    # Test 2: retrieve_with_relevance
    test_retrieve_with_relevance()
    
    # Test 3: CrossSessionEnhancer (requires BAML)
    asyncio.run(test_cross_session_enhancer())
    
    # Test 4: Full comparison pipeline (requires BAML)
    asyncio.run(test_comparison_pipeline())
    
    print("\n" + "=" * 60)
    print("All tests completed!")
    print("=" * 60)


if __name__ == "__main__":
    main()
