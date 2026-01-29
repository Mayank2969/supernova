#!/usr/bin/env python3
"""
E2E test for cross-session retrieval with realistic Redis database project scenario.

Scenario: A developer is building a Redis-like database on GitHub across multiple sessions.

Session 1: Core data structures (hash tables, linked lists)
Session 2: Persistence layer (RDB/AOF snapshots)
Session 3: Networking (TCP server, protocol parsing)
Session 4: Cluster mode & replication
Session 5: UNRELATED - "How do I update my npm packages?" (should NOT match Redis queries)

Run with:
    cd /Users/mayankmittal/Documents/open_source_repos/inifitite_memory_repos/supernova
    source .venv/bin/activate
    python scripts/test_e2e_redis_scenario.py
"""

import sys
import asyncio
from datetime import datetime
from uuid import uuid4

sys.path.insert(0, "src")

# Realistic prompts someone would write when building a Redis clone
REDIS_SESSIONS = {
    "redis-session-1": {
        "title": "Redis Core Data Structures",
        "codebase": "github-redis-clone",
        "prompts": [
            "Implement a hash table with separate chaining for collision resolution. Need O(1) average lookup time.",
            "Create a doubly linked list for the LRU cache eviction policy. Need to move nodes to head on access.",
            "Design the string encoding - should support raw strings, integers, and embstr for small strings under 44 bytes.",
            "Implement the skip list data structure for sorted sets. Need to support range queries efficiently.",
        ],
        "task_type": "implementation"
    },
    "redis-session-2": {
        "title": "Redis Persistence Layer",
        "codebase": "github-redis-clone",
        "prompts": [
            "Implement RDB snapshot persistence - need to fork process and write entire dataset to disk atomically.",
            "Create AOF (Append Only File) logging for write operations. Need to handle fsync options: always, everysec, no.",
            "Design background rewrite for AOF to compact the file without blocking the main thread.",
            "Add RDB loading on startup - parse the binary format and reconstruct the in-memory data structures.",
        ],
        "task_type": "implementation"
    },
    "redis-session-3": {
        "title": "Redis Networking",
        "codebase": "github-redis-clone",
        "prompts": [
            "Create a TCP server using epoll for handling thousands of concurrent connections efficiently.",
            "Implement RESP3 protocol parser - need to handle bulk strings, arrays, simple strings, errors, integers.",
            "Design the command router - parse incoming commands and dispatch to appropriate handlers.",
            "Add pipelining support - clients should be able to send multiple commands without waiting for responses.",
        ],
        "task_type": "implementation"
    },
    "redis-session-4": {
        "title": "Redis Cluster Mode",
        "codebase": "github-redis-clone",
        "prompts": [
            "Implement hash slot allocation - 16384 slots distributed across nodes using CRC16.",
            "Create the cluster gossip protocol for node discovery and failure detection.",
            "Design master-replica replication with asynchronous writes and partial resync support.",
            "Add MOVED and ASK redirections for client-side cluster routing.",
        ],
        "task_type": "implementation"
    },
    "unrelated-session-5": {
        "title": "NPM Package Updates",
        "codebase": "my-react-app",
        "prompts": [
            "How do I update my npm packages to the latest versions?",
            "What's the difference between npm update and npm install?",
            "My React app is showing deprecation warnings, how do I fix them?",
            "Should I use yarn or npm for my frontend project?",
        ],
        "task_type": "exploration"
    }
}

async def populate_all_databases():
    """Populate S3, Neo4j, ChromaDB with test data."""
    print("\n" + "="*70)
    print("E2E Test: Cross-Session Retrieval with Redis Project Scenario")
    print("="*70)
    
    from supernova.memory.memory import SemanticMemory
    from supernova.memory.models import Session, TaskSegment, MemoryUnit, TaskType
    
    memory = SemanticMemory()
    
    print("\n--- Step 1: Populating All Databases ---")
    
    for session_id, session_data in REDIS_SESSIONS.items():
        print(f"\n  Session: {session_data['title']}")
        
        # Create session
        session = Session(
            id=session_id,
            title=session_data['title'],
            codebase_name=session_data['codebase'],
            started_at=datetime.now(),
        )
        
        # Create task segment
        task_type = TaskType(session_data['task_type'])
        task = TaskSegment(
            id=f"task-{session_id}",
            session_id=session_id,
            task_type=task_type,
            summary=session_data['title'],
            codebase_name=session_data['codebase'],
        )
        
        # Store session and task in graph
        memory._graph.store_session(session)
        memory._graph.store_task_segment(task)
        
        # Store each prompt as a memory unit
        for i, prompt in enumerate(session_data['prompts']):
            mem = MemoryUnit(
                id=f"mem-{session_id}-{i}",
                task_segment_id=task.id,
                content=prompt,  # Store raw prompt, no metadata noise!
                importance_score=0.9,
                task_type=task_type,
                codebase_name=session_data['codebase'],
                session_id=session_id,
            )
            
            # Store in vector DB
            memory._vector.add(mem)
            
            # Store in graph DB
            memory._graph.store_memory(mem)
            
            print(f"    [{i+1}] Stored: {prompt[:60]}...")
    
    print(f"\n  ✓ Populated {len(REDIS_SESSIONS)} sessions with {sum(len(s['prompts']) for s in REDIS_SESSIONS.values())} memories")
    
    return memory

async def test_cross_session_retrieval(memory):
    """Test cross-session retrieval with various queries."""
    print("\n--- Step 2: Testing Cross-Session Retrieval ---")
    
    # Test queries - should match Redis sessions
    redis_queries = [
        "How do I implement a hash table for key-value storage?",
        "Best way to persist data to disk atomically?",
        "Implement TCP server with epoll for high concurrency",
        "How to distribute data across multiple nodes with consistent hashing?",
    ]
    
    # Query that should NOT match Redis sessions
    unrelated_queries = [
        "How do I update npm packages?",
        "What's the best React state management library?",
    ]
    
    print("\n  📊 Redis-related queries (should match Redis sessions):")
    for query in redis_queries:
        results = memory.retrieve(
            query=query,
            top_k=3,
            exclude_session=None,
        )
        
        print(f"\n  Query: '{query[:50]}...'")
        for r in results:
            sim = r.get('similarity', 0)
            content = r.get('content', '')[:50]
            session = r.get('metadata', {}).get('session_id', 'unknown')
            threshold_mark = "✅" if sim >= 0.6 else "❌" if sim < 0.4 else "⚠️"
            print(f"    {threshold_mark} [{sim:.1%}] {session}: {content}...")
    
    print("\n  📊 Unrelated queries (should NOT match Redis sessions at high threshold):")
    for query in unrelated_queries:
        results = memory.retrieve(
            query=query,
            top_k=3,
            exclude_session="unrelated-session-5",  # Exclude npm session
        )
        
        print(f"\n  Query: '{query}'")
        for r in results:
            sim = r.get('similarity', 0)
            content = r.get('content', '')[:50]
            session = r.get('metadata', {}).get('session_id', 'unknown')
            threshold_mark = "✅" if sim < 0.4 else "❌" if sim >= 0.6 else "⚠️"
            print(f"    {threshold_mark} [{sim:.1%}] {session}: {content}...")
    
    # Test cross-session with high threshold
    print("\n--- Step 3: Testing with 0.6 Threshold ---")
    
    test_query = "Implement data persistence with snapshot files"
    results = memory.retrieve(query=test_query, top_k=5)
    
    MIN_THRESHOLD = 0.6
    above = [r for r in results if r.get('similarity', 0) >= MIN_THRESHOLD]
    below = [r for r in results if r.get('similarity', 0) < MIN_THRESHOLD]
    
    print(f"\n  Query: '{test_query}'")
    print(f"  Results above 60% threshold: {len(above)}")
    print(f"  Results below 60% threshold: {len(below)}")
    
    if above:
        print("\n  ✅ Would include in cross-session context:")
        for r in above:
            print(f"    [{r.get('similarity', 0):.1%}] {r.get('content', '')[:60]}...")
    
    if below:
        print("\n  ❌ Would filter out (below threshold):")
        for r in below[:3]:
            print(f"    [{r.get('similarity', 0):.1%}] {r.get('content', '')[:60]}...")

async def verify_database_state():
    """Verify data is stored in all databases."""
    print("\n--- Step 4: Verifying Database State ---")
    
    from supernova.memory.memory import SemanticMemory
    
    memory = SemanticMemory()
    memory._graph._ensure_connected()
    memory._vector._ensure_initialized()
    
    # Check Neo4j
    with memory._graph._driver.session() as neo_session:
        result = neo_session.run("""
            MATCH (s:Session)-[:CONTAINS]->(t:TaskSegment)-[:CONTAINS]->(m:Memory)
            WHERE s.id STARTS WITH 'redis-' OR s.id = 'unrelated-session-5'
            RETURN s.id as session, count(m) as memories
        """)
        neo4j_data = list(result)
    
    print(f"\n  Neo4j:")
    for row in neo4j_data:
        print(f"    {row['session']}: {row['memories']} memories")
    
    # Check ChromaDB
    collection = memory._vector._collection
    all_docs = collection.get(
        where={"codebase_name": {"$in": ["github-redis-clone", "my-react-app"]}},
        include=["metadatas"]
    )
    
    print(f"\n  ChromaDB:")
    print(f"    Total Redis scenario memories: {len(all_docs['ids'])}")
    
    # Show session distribution
    session_counts = {}
    for meta in all_docs['metadatas']:
        sid = meta.get('session_id', 'unknown')
        session_counts[sid] = session_counts.get(sid, 0) + 1
    
    for sid, count in sorted(session_counts.items()):
        print(f"    {sid}: {count} memories")
    
    print("\n" + "="*70)
    print("E2E Test Complete")
    print("="*70)

async def main():
    # Step 1: Populate databases
    memory = await populate_all_databases()
    
    # Step 2-3: Test retrieval
    await test_cross_session_retrieval(memory)
    
    # Step 4: Verify state
    await verify_database_state()
    
    print("\n✅ E2E test completed successfully!")
    print("\n📌 Key finding: With properly stored raw prompts (no metadata noise),")
    print("   semantically related Redis queries should achieve 60%+ similarity.")

if __name__ == "__main__":
    asyncio.run(main())
