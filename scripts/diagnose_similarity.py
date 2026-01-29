#!/usr/bin/env python3
"""
Diagnostic script to analyze why similarity scores are low.

Investigates:
1. Embedding model being used
2. Content quality in ChromaDB
3. How similarity is computed
4. Data characteristics
"""

import sys
sys.path.insert(0, "src")

def diagnose_similarity():
    print("\n" + "="*70)
    print("Diagnosing Cross-Session Similarity Scores")
    print("="*70)
    
    # 1. Check what embedding model is used
    print("\n--- 1. Embedding Model ---")
    from supernova.memory.vector_store import VectorMemory
    
    vm = VectorMemory()
    vm._ensure_initialized()  # Initialize ChromaDB connection
    
    print(f"Embedding model: {vm._embedding_model_name}")
    
    # 2. Get sample content from ChromaDB
    print("\n--- 2. Stored Content Analysis ---")
    collection = vm._collection
    
    # Get all documents
    all_docs = collection.get(include=["documents", "metadatas"])
    doc_count = len(all_docs['ids'])
    print(f"Total documents in ChromaDB: {doc_count}")
    
    if doc_count > 0:
        print("\nContent samples (first 5):")
        for i, (doc_id, content, meta) in enumerate(zip(
            all_docs['ids'][:5],
            all_docs['documents'][:5],
            all_docs['metadatas'][:5]
        )):
            content_preview = content[:100] if content else "None"
            print(f"\n  [{i+1}] ID: {doc_id[:30]}...")
            print(f"      Content length: {len(content) if content else 0} chars")
            print(f"      Preview: {content_preview}...")
            print(f"      Metadata: {meta}")
        
        # 3. Analyze content characteristics
        print("\n--- 3. Content Characteristics ---")
        lengths = [len(d) if d else 0 for d in all_docs['documents']]
        avg_len = sum(lengths) / len(lengths) if lengths else 0
        print(f"Average content length: {avg_len:.0f} chars")
        print(f"Min length: {min(lengths)} chars")
        print(f"Max length: {max(lengths)} chars")
        
        # Check for short/low-quality content
        short_docs = [l for l in lengths if l < 50]
        print(f"Documents < 50 chars: {len(short_docs)} ({100*len(short_docs)/doc_count:.1f}%)")
        
        # 4. Test embedding similarity directly
        print("\n--- 4. Direct Embedding Similarity Test ---")
        
        # Create test queries with varying semantic similarity
        test_pairs = [
            ("How to implement vector database?", "Implement ChromaDB vector store"),  # Should be HIGH
            ("How to implement vector database?", "What does Supernova do?"),  # Should be LOW
            ("Fix embedding dimension mismatch bug", "Debug embedding size error"),  # Should be HIGH
            ("Fix embedding dimension mismatch bug", "Create a beautiful UI dashboard"),  # Should be LOW
        ]
        
        from sentence_transformers import SentenceTransformer, util
        model = SentenceTransformer('all-MiniLM-L6-v2')
        
        print("\nQuery-to-query similarity tests:")
        for q1, q2 in test_pairs:
            emb1 = model.encode(q1)
            emb2 = model.encode(q2)
            sim = util.cos_sim(emb1, emb2).item()
            print(f"\n  '{q1[:40]}...'")
            print(f"  vs '{q2[:40]}...'")
            print(f"  → Similarity: {sim:.2%}")
        
        # 5. Test against actual stored content
        print("\n--- 5. Query vs Stored Content ---")
        test_query = "How to implement vector database with embeddings?"
        query_emb = model.encode(test_query)
        
        print(f"Query: '{test_query}'")
        print("\nSimilarity to stored documents:")
        
        # Get embeddings for stored docs
        for i, content in enumerate(all_docs['documents'][:5]):
            if content:
                doc_emb = model.encode(content)
                sim = util.cos_sim(query_emb, doc_emb).item()
                print(f"  [{sim:.2%}] {content[:60]}...")
        
        # 6. Key diagnostic conclusions
        print("\n--- 6. Diagnostic Conclusions ---")
        
        # Check if content is too generic
        generic_phrases = ["original:", "score:", "key improvements:"]
        generic_count = sum(1 for d in all_docs['documents'] if d and any(p in d.lower() for p in generic_phrases))
        
        if generic_count > doc_count * 0.3:
            print("⚠️  ISSUE: Many documents contain evaluation metadata (Original:, Score:, etc.)")
            print("    This dilutes semantic meaning and lowers similarity scores.")
            print("    RECOMMENDATION: Store raw prompts, not enhanced prompt reports.")
        
        if avg_len < 100:
            print("⚠️  ISSUE: Average content length is short (<100 chars)")
            print("    Short text has less semantic signal for embedding models.")
            print("    RECOMMENDATION: Include more context in stored memories.")
        
        # Check embedding model suitability
        print("\n📊 Note: all-MiniLM-L6-v2 typically produces scores in 0.3-0.7 range")
        print("   for semantically related but differently-worded content.")
        print("   Scores above 0.8 usually indicate near-identical text.")
    
    print("\n" + "="*70)
    print("Diagnosis Complete")
    print("="*70)

if __name__ == "__main__":
    diagnose_similarity()
