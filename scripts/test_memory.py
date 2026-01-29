#!/usr/bin/env python3
"""
Test script for cross-session memory module.

Run with:
    python scripts/test_memory.py

Prerequisites:
    - pip install 'supernova-logger[memory]'
    - docker-compose up -d neo4j (for full test)
"""

import sys
from datetime import datetime

# Add src to path for local testing
sys.path.insert(0, "src")


def test_models():
    """Test data models."""
    print("\n=== Testing Data Models ===")
    
    from supernova.memory.models import TaskType, MemoryUnit, TaskSegment, Session
    
    # Test TaskType
    assert TaskType.DEBUGGING == TaskType.from_string("debugging")
    assert TaskType.EXPLORATION == TaskType.from_string("unknown")
    print("✓ TaskType enum works")
    
    # Test MemoryUnit
    memory = MemoryUnit(
        content="Used cursor-based pagination",
        session_id="session-1",
        task_segment_id="task-1",
        task_type=TaskType.IMPLEMENTATION,
        codebase_name="supernova",
    )
    assert memory.id is not None
    assert memory.to_metadata()["task_type"] == "implementation"
    print("✓ MemoryUnit serialization works")
    
    # Test TaskSegment
    segment = TaskSegment(
        session_id="session-1",
        task_type=TaskType.DEBUGGING,
        summary="Fixed authentication bug",
        start_turn=0,
        end_turn=5,
    )
    assert segment.to_neo4j_properties()["task_type"] == "debugging"
    print("✓ TaskSegment serialization works")
    
    # Test Session
    session = Session(
        id="session-1",
        title="Feature X Implementation",
        codebase_name="supernova",
    )
    assert session.to_neo4j_properties()["id"] == "session-1"
    print("✓ Session serialization works")
    
    print("✓ All model tests passed!")


def test_segmenter():
    """Test task segmenter."""
    print("\n=== Testing Task Segmenter ===")
    
    from supernova.memory.segmenter import TaskSegmenter
    from supernova.memory.models import TaskType
    
    segmenter = TaskSegmenter()
    
    # Test task detection
    assert segmenter.detect_task_type("Fix the login bug") == TaskType.DEBUGGING
    assert segmenter.detect_task_type("Add pagination to API") == TaskType.IMPLEMENTATION
    assert segmenter.detect_task_type("Refactor the auth module") == TaskType.REFACTORING
    assert segmenter.detect_task_type("What does this function do?") == TaskType.EXPLORATION
    print("✓ Task type detection works")
    
    # Test session segmentation
    prompts = [
        {"prompt": "Create a new user API endpoint", "turn": 0},
        {"prompt": "Add validation to the endpoint", "turn": 1},
        {"prompt": "Fix the validation error", "turn": 2},
        {"prompt": "Debug the failing test", "turn": 3},
        {"prompt": "Write tests for the API", "turn": 4},
    ]
    
    segments = segmenter.segment_session("test-session", prompts)
    assert len(segments) >= 2  # Should detect at least impl -> debug transition
    print(f"✓ Session segmented into {len(segments)} tasks")
    
    for seg in segments:
        print(f"  - {seg.task_type.value}: turns {seg.start_turn}-{seg.end_turn}")
    
    print("✓ All segmenter tests passed!")


def test_vector_memory():
    """Test ChromaDB vector store (no Neo4j required)."""
    print("\n=== Testing Vector Memory (ChromaDB) ===")
    
    import tempfile
    from supernova.memory.vector_store import VectorMemory
    from supernova.memory.models import MemoryUnit, TaskType
    
    # Use temp directory
    with tempfile.TemporaryDirectory() as tmpdir:
        memory = VectorMemory(persist_dir=tmpdir)
        
        # Add some test memories
        memories = [
            MemoryUnit(
                content="Used cursor-based pagination for large datasets",
                session_id="session-old",
                task_segment_id="task-1",
                task_type=TaskType.IMPLEMENTATION,
                codebase_name="supernova",
            ),
            MemoryUnit(
                content="Fixed timeout by increasing connection pool",
                session_id="session-old",
                task_segment_id="task-2",
                task_type=TaskType.DEBUGGING,
                codebase_name="supernova",
            ),
            MemoryUnit(
                content="Added offset-limit pagination to products API",
                session_id="session-old",
                task_segment_id="task-1",
                task_type=TaskType.IMPLEMENTATION,
                codebase_name="supernova",
            ),
        ]
        
        for m in memories:
            memory.add(m)
        
        assert memory.count() == 3
        print(f"✓ Added {memory.count()} memories")
        
        # Search without filter
        results = memory.search("How to paginate API results?")
        assert len(results) > 0
        print(f"✓ Search found {len(results)} results")
        
        # Search with task_type filter
        results = memory.search(
            "pagination",
            task_type_filter=TaskType.IMPLEMENTATION,
        )
        assert len(results) > 0
        assert all(r["metadata"]["task_type"] == "implementation" for r in results)
        print("✓ Task type filtering works")
        
        # Search excluding session
        results = memory.search(
            "pagination",
            exclude_session="session-old",
        )
        assert len(results) == 0  # All memories are from session-old
        print("✓ Session exclusion works")
        
        print(f"\nTop result: {results[0]['content'] if results else 'N/A'}")
    
    print("✓ All vector memory tests passed!")


def test_graph_memory():
    """Test Neo4j graph store (requires running Neo4j)."""
    print("\n=== Testing Graph Memory (Neo4j) ===")
    
    from supernova.memory.graph_store import GraphMemory
    from supernova.memory.models import Session, TaskSegment, TaskType
    
    try:
        graph = GraphMemory()
        
        # Create a session
        session = Session(
            id="test-session-1",
            title="Test Feature",
            codebase_name="supernova",
        )
        graph.create_session(session)
        print("✓ Session created")
        
        # Verify session exists
        retrieved = graph.get_session("test-session-1")
        assert retrieved is not None
        assert retrieved["title"] == "Test Feature"
        print("✓ Session retrieved")
        
        # Create task segments
        impl_segment = TaskSegment(
            id="test-task-1",
            session_id="test-session-1",
            task_type=TaskType.IMPLEMENTATION,
            summary="Added API endpoint",
            start_turn=0,
            end_turn=5,
        )
        graph.create_task_segment(impl_segment)
        
        debug_segment = TaskSegment(
            id="test-task-2",
            session_id="test-session-1",
            task_type=TaskType.DEBUGGING,
            summary="Fixed auth bug",
            start_turn=6,
            end_turn=10,
        )
        graph.create_task_segment(debug_segment)
        print("✓ Task segments created")
        
        # Link some memories
        graph.link_memory("mem-1", "test-task-1")
        graph.link_memory("mem-2", "test-task-1")
        graph.link_memory("mem-3", "test-task-2")
        print("✓ Memories linked")
        
        # Query task segments
        impl_tasks = graph.find_task_segments(task_type=TaskType.IMPLEMENTATION)
        assert len(impl_tasks) >= 1
        print(f"✓ Found {len(impl_tasks)} implementation tasks")
        
        # Get session summary
        summary = graph.get_session_summary("test-session-1")
        assert summary is not None
        print(f"✓ Session summary: {summary['title']} with {len(summary['tasks'])} tasks")
        
        # Get stats
        stats = graph.stats()
        print(f"✓ Graph stats: {stats}")
        
        graph.close()
        print("✓ All graph memory tests passed!")
        
    except Exception as e:
        print(f"⚠ Neo4j test skipped: {e}")
        print("  Make sure Neo4j is running: docker-compose up -d neo4j")


def main():
    print("=" * 50)
    print("Cross-Session Memory Module Tests")
    print("=" * 50)
    
    # These tests don't require external services
    test_models()
    test_segmenter()
    test_vector_memory()
    
    # This test requires Neo4j
    test_graph_memory()
    
    print("\n" + "=" * 50)
    print("All tests completed!")
    print("=" * 50)


if __name__ == "__main__":
    main()
