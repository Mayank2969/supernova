#!/usr/bin/env python3
"""
Script to investigate data persistence across all databases.

Checks:
- S3: Raw JSONL logs
- OpenSearch: Evaluation reports
- Neo4j: Session/Task/Memory graph
- ChromaDB: Memory embeddings

Run with:
    python scripts/check_all_databases.py
"""

import asyncio
import sys
import json
from datetime import datetime

sys.path.insert(0, "src")


def print_header(title):
    print(f"\n{'='*60}")
    print(f" {title}")
    print('='*60)


def print_section(title):
    print(f"\n--- {title} ---")


async def check_s3():
    """Check S3 for raw logs."""
    print_header("S3 - Raw JSONL Logs")
    
    try:
        from supernova.config import get_settings
        from supernova.backends.s3 import S3Backend
        
        settings = get_settings()
        
        if not settings.s3_bucket:
            print("⚠ S3 not configured (SUPERNOVA_S3_BUCKET)")
            return {}
        
        backend = S3Backend.from_settings(settings)
        client = backend._get_client()
        
        # List recent objects
        response = client.list_objects_v2(
            Bucket=settings.s3_bucket,
            Prefix=settings.s3_prefix,
            MaxKeys=5,
        )
        
        objects = response.get("Contents", [])
        print(f"✓ Connected to S3: {settings.s3_bucket}/{settings.s3_prefix}")
        print(f"  Found {len(objects)} recent log files")
        
        s3_data = []
        
        for obj in objects[-3:]:  # Last 3 files
            key = obj["Key"]
            print_section(f"File: {key.split('/')[-1]}")
            
            # Get file content
            response = client.get_object(Bucket=settings.s3_bucket, Key=key)
            content = response["Body"].read().decode("utf-8")
            
            entries = []
            for line in content.strip().split("\n"):
                if line:
                    entry = json.loads(line)
                    entries.append(entry)
            
            print(f"  Entries: {len(entries)}")
            
            for entry in entries[:2]:  # Show first 2 entries
                raw = entry.get("raw_data", {})
                print(f"    • ID: {entry.get('id', 'N/A')[:16]}...")
                print(f"      Type: {raw.get('type', 'unknown')}")
                print(f"      Conversation: {raw.get('conversation_id', 'N/A')[:20]}...")
                
                # Extract key fields for relationship mapping
                s3_data.append({
                    "id": entry.get("id"),
                    "conversation_id": raw.get("conversation_id"),
                    "type": raw.get("type"),
                })
        
        return {"entries": s3_data}
        
    except Exception as e:
        print(f"✗ S3 Error: {e}")
        return {}


async def check_opensearch():
    """Check OpenSearch for evaluation reports."""
    print_header("OpenSearch - Evaluation Reports")
    
    try:
        from supernova.config import get_settings
        from supernova.integrations.opensearch import OpenSearchClient, OpenSearchConfig
        
        settings = get_settings()
        
        if not settings.opensearch_url:
            print("⚠ OpenSearch not configured (SUPERNOVA_OPENSEARCH_URL)")
            return {}
        
        config = OpenSearchConfig.from_url(settings.opensearch_url)
        
        async with OpenSearchClient(config) as client:
            results = await client.search_evaluations(limit=10)
            
            print(f"✓ Connected to OpenSearch: {settings.opensearch_url}")
            print(f"  Found {len(results)} evaluation reports")
            
            os_data = []
            
            for eval_doc in results[:5]:  # Show first 5
                print_section(f"Evaluation: {eval_doc.get('prompt_id', 'N/A')[:20]}")
                print(f"  Session ID: {eval_doc.get('session_id', 'N/A')}")
                print(f"  Score: {eval_doc.get('score_original', 0):.2f} → {eval_doc.get('score_enhanced', 0):.2f}")
                print(f"  Verdict: {eval_doc.get('verdict', 'N/A')}")
                print(f"  Type: {eval_doc.get('judgement_type', 'standalone')}")
                print(f"  Prompt preview: {eval_doc.get('original_prompt', '')[:60]}...")
                
                os_data.append({
                    "prompt_id": eval_doc.get("prompt_id"),
                    "session_id": eval_doc.get("session_id"),
                    "judgement_type": eval_doc.get("judgement_type"),
                })
            
            return {"entries": os_data}
            
    except Exception as e:
        print(f"✗ OpenSearch Error: {e}")
        return {}


def check_neo4j():
    """Check Neo4j for graph data."""
    print_header("Neo4j - Session/Task/Memory Graph")
    
    try:
        from supernova.config import get_settings
        from supernova.memory.graph_store import GraphMemory
        
        settings = get_settings()
        
        graph = GraphMemory(
            uri=settings.neo4j_uri,
            user=settings.neo4j_user,
            password=settings.neo4j_password,
        )
        
        try:
            stats = graph.stats()
            print(f"✓ Connected to Neo4j: {settings.neo4j_uri}")
            print(f"  Sessions: {stats.get('sessions', 0)}")
            print(f"  Tasks: {stats.get('tasks', 0)}")
            print(f"  Memories: {stats.get('memories', 0)}")
            
            neo4j_data = {
                "stats": stats,
                "sessions": [],
                "relationships": [],
            }
            
            # Get sample sessions with their tasks
            with graph._driver.session() as session:
                # Query sessions
                result = session.run("""
                    MATCH (s:Session)
                    RETURN s.id as id, s.title as title, s.codebase_name as codebase
                    ORDER BY s.created_at DESC
                    LIMIT 5
                """)
                
                print_section("Recent Sessions")
                for record in result:
                    print(f"  • {record['id'][:20]}... - {record['title']}")
                    neo4j_data["sessions"].append(dict(record))
                
                # Query relationships
                result = session.run("""
                    MATCH (s:Session)-[:CONTAINS]->(t:TaskSegment)-[:CONTAINS]->(m:Memory)
                    RETURN s.id as session_id, t.id as task_id, t.task_type as task_type,
                           m.id as memory_id, m.content_preview as content
                    LIMIT 10
                """)
                
                print_section("Session → Task → Memory Relationships")
                for record in result:
                    session_id = record['session_id'][:12] if record['session_id'] else 'N/A'
                    task_id = record['task_id'][:12] if record['task_id'] else 'N/A'
                    memory_id = record['memory_id'][:12] if record['memory_id'] else 'N/A'
                    task_type = record['task_type'] or 'N/A'
                    content = (record['content'] or '')[:40]
                    
                    print(f"  {session_id}... → {task_id}... ({task_type}) → {memory_id}...")
                    print(f"    Content: \"{content}...\"")
                    
                    neo4j_data["relationships"].append({
                        "session_id": record['session_id'],
                        "task_id": record['task_id'],
                        "task_type": record['task_type'],
                        "memory_id": record['memory_id'],
                    })
            
            return neo4j_data
            
        finally:
            graph.close()
            
    except Exception as e:
        print(f"✗ Neo4j Error: {e}")
        import traceback
        traceback.print_exc()
        return {}


def check_chromadb():
    """Check ChromaDB for memory embeddings."""
    print_header("ChromaDB - Memory Embeddings")
    
    try:
        from supernova.config import get_settings
        from supernova.memory.vector_store import VectorMemory
        
        settings = get_settings()
        
        vector = VectorMemory(persist_dir=settings.chroma_persist_dir)
        
        count = vector.count()
        print(f"✓ Connected to ChromaDB: {settings.chroma_persist_dir}")
        print(f"  Total memories: {count}")
        
        chroma_data = {
            "count": count,
            "memories": [],
        }
        
        # Get all memories
        vector._ensure_initialized()
        result = vector._collection.get(
            limit=10,
            include=["documents", "metadatas"],
        )
        
        print_section("Sample Memories")
        
        if result["documents"]:
            for i, doc in enumerate(result["documents"][:5]):
                memory_id = result["ids"][i]
                metadata = result["metadatas"][i] if result["metadatas"] else {}
                
                print(f"  • ID: {memory_id[:20]}...")
                print(f"    Session: {metadata.get('session_id', 'N/A')[:20]}...")
                print(f"    Task Segment: {metadata.get('task_segment_id', 'N/A')[:20]}...")
                print(f"    Task Type: {metadata.get('task_type', 'N/A')}")
                print(f"    Codebase: {metadata.get('codebase_name', 'N/A')}")
                print(f"    Content: \"{doc[:50]}...\"")
                
                chroma_data["memories"].append({
                    "id": memory_id,
                    "session_id": metadata.get("session_id"),
                    "task_segment_id": metadata.get("task_segment_id"),
                    "task_type": metadata.get("task_type"),
                })
        
        return chroma_data
        
    except Exception as e:
        print(f"✗ ChromaDB Error: {e}")
        import traceback
        traceback.print_exc()
        return {}


def analyze_relationships(s3_data, os_data, neo4j_data, chroma_data):
    """Analyze relationships between database entries."""
    print_header("DATABASE RELATIONSHIP ANALYSIS")
    
    print("""
┌─────────────────────────────────────────────────────────────────────────────┐
│                        SUPERNOVA DATA FLOW MAP                              │
└─────────────────────────────────────────────────────────────────────────────┘

    ┌──────────────────────────────────────────────────────────────────────┐
    │                          MCP SERVER                                  │
    │  (log_interaction, log_conversation, log_code_change)                │
    └────────────────────────────┬─────────────────────────────────────────┘
                                 │
                                 ▼
    ┌──────────────────────────────────────────────────────────────────────┐
    │                             S3                                       │
    │  Raw JSONL logs with conversation_id, user_message, metadata         │
    │  Key: supernova/YYYY/MM/DD/HH-MM-SS-uuid.jsonl                       │
    └────────────────────────────┬─────────────────────────────────────────┘
                                 │
         ┌───────────────────────┼───────────────────────┐
         │                       │                       │
         ▼                       ▼                       ▼
    ┌─────────────┐    ┌─────────────────┐    ┌──────────────────┐
    │   Neo4j     │    │    ChromaDB     │    │   OpenSearch     │
    │  (Graph)    │    │   (Vector)      │    │ (Evaluations)    │
    └──────┬──────┘    └────────┬────────┘    └────────┬─────────┘
           │                    │                      │
           │                    │                      │
           ▼                    ▼                      │
    ┌──────────────────────────────────────┐          │
    │  Session → TaskSegment → Memory      │          │
    │  (Relationships & Structure)         │          │
    └──────────────────────────────────────┘          │
                                                      ▼
                                            ┌─────────────────┐
                                            │ prompt_id       │
                                            │ session_id      │
                                            │ score_original  │
                                            │ score_enhanced  │
                                            │ verdict         │
                                            └─────────────────┘
    """)
    
    print_section("RELATIONSHIP KEY")
    print("""
    ┌─────────────────────────────────────────────────────────────────────────┐
    │  KEY LINKING FIELDS                                                     │
    ├─────────────────────────────────────────────────────────────────────────┤
    │                                                                         │
    │  session_id (or conversation_id)                                        │
    │    └── Links: S3 logs ↔ Neo4j Sessions ↔ ChromaDB memories ↔ OpenSearch│
    │                                                                         │
    │  task_segment_id                                                        │
    │    └── Links: Neo4j TaskSegments ↔ ChromaDB memories                    │
    │                                                                         │
    │  memory_id                                                              │
    │    └── Links: Neo4j Memory nodes ↔ ChromaDB memory documents            │
    │                                                                         │
    │  prompt_id                                                              │
    │    └── Links: OpenSearch evaluations (unique per prompt)                │
    │                                                                         │
    └─────────────────────────────────────────────────────────────────────────┘
    """)
    
    # Find common session_ids across databases
    print_section("CROSS-DATABASE SESSION MATCHES")
    
    neo4j_sessions = set()
    chroma_sessions = set()
    
    for session in neo4j_data.get("sessions", []):
        if session.get("id"):
            neo4j_sessions.add(session["id"])
    
    for mem in chroma_data.get("memories", []):
        if mem.get("session_id"):
            chroma_sessions.add(mem["session_id"])
    
    common_sessions = neo4j_sessions & chroma_sessions
    
    print(f"  Neo4j sessions: {len(neo4j_sessions)}")
    print(f"  ChromaDB sessions: {len(chroma_sessions)}")
    print(f"  Common sessions: {len(common_sessions)}")
    
    if common_sessions:
        print(f"\n  Matched sessions (sample):")
        for sess in list(common_sessions)[:3]:
            print(f"    • {sess[:30]}...")
    
    # Find memory_id links
    print_section("MEMORY ID LINKS (Neo4j ↔ ChromaDB)")
    
    neo4j_memory_ids = set()
    chroma_memory_ids = set()
    
    for rel in neo4j_data.get("relationships", []):
        if rel.get("memory_id"):
            neo4j_memory_ids.add(rel["memory_id"])
    
    for mem in chroma_data.get("memories", []):
        if mem.get("id"):
            chroma_memory_ids.add(mem["id"])
    
    common_memories = neo4j_memory_ids & chroma_memory_ids
    
    print(f"  Neo4j memory IDs: {len(neo4j_memory_ids)}")
    print(f"  ChromaDB memory IDs: {len(chroma_memory_ids)}")
    print(f"  Matching IDs: {len(common_memories)}")
    
    if common_memories:
        print(f"\n  Matched memories (sample):")
        for mem_id in list(common_memories)[:3]:
            print(f"    • {mem_id[:30]}...")


async def main():
    print("\n" + "="*60)
    print("      SUPERNOVA DATABASE INVESTIGATION")
    print("      Checking all data stores and relationships")
    print("="*60)
    
    # Check each database
    s3_data = await check_s3()
    os_data = await check_opensearch()
    neo4j_data = check_neo4j()
    chroma_data = check_chromadb()
    
    # Analyze relationships
    analyze_relationships(s3_data, os_data, neo4j_data, chroma_data)
    
    print("\n" + "="*60)
    print("      INVESTIGATION COMPLETE")
    print("="*60 + "\n")


if __name__ == "__main__":
    asyncio.run(main())
