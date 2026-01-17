#!/usr/bin/env python3
"""
Script to hydrate PostgreSQL and OpenSearch from S3 logs.

Usage:
    python scripts/hydrate_data.py
"""

import asyncio
import json
import os
import sys
from datetime import datetime

# Add src to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

from supernova.config import get_settings
from supernova.backends.s3 import S3Backend
from supernova.integrations.postgres import PostgresClient, PostgresConfig, ConversationMetrics


async def get_s3_logs():
    """Fetch all logs from S3."""
    settings = get_settings()
    
    import boto3
    client = boto3.client(
        's3',
        endpoint_url=settings.aws_endpoint_url,
        aws_access_key_id=settings.aws_access_key_id,
        aws_secret_access_key=settings.aws_secret_access_key,
    )
    
    # List all objects
    paginator = client.get_paginator('list_objects_v2')
    all_objects = []
    
    for page in paginator.paginate(Bucket=settings.s3_bucket, Prefix=settings.s3_prefix):
        all_objects.extend(page.get('Contents', []))
    
    print(f"Found {len(all_objects)} files in S3")
    
    logs = []
    for obj in all_objects:
        try:
            response = client.get_object(Bucket=settings.s3_bucket, Key=obj['Key'])
            content = response['Body'].read().decode('utf-8')
            
            for line in content.strip().split('\n'):
                if line:
                    try:
                        entry = json.loads(line)
                        entry['_s3_key'] = obj['Key']
                        logs.append(entry)
                    except json.JSONDecodeError:
                        continue
        except Exception as e:
            print(f"Error reading {obj['Key']}: {e}")
    
    print(f"Parsed {len(logs)} log entries")
    return logs


def extract_metrics(entry: dict, s3_key: str) -> ConversationMetrics:
    """Extract metrics from a log entry."""
    raw_data = entry.get('raw_data', {})
    metadata = raw_data.get('metadata', {})
    
    # Parse timestamp
    timestamp_str = entry.get('timestamp') or raw_data.get('timestamp')
    if timestamp_str:
        try:
            timestamp = datetime.fromisoformat(timestamp_str.replace('Z', '+00:00'))
        except:
            timestamp = datetime.utcnow()
    else:
        timestamp = datetime.utcnow()
    
    return ConversationMetrics(
        session_id=entry.get('conversation_id') or raw_data.get('conversation_id', ''),
        timestamp=timestamp,
        raw_s3_key=s3_key,
        
        # Request metrics
        request_char_count=metadata.get('request_char_count', 0),
        request_has_code_blocks=metadata.get('request_has_code_blocks', False),
        request_duration_ms=metadata.get('request_duration_ms'),
        
        # Response metrics
        response_char_count=metadata.get('response_char_count', 0),
        tools_invoked=metadata.get('tools_invoked', []) if isinstance(metadata.get('tools_invoked'), list) else [],
        files_read=metadata.get('files_read', 0) if isinstance(metadata.get('files_read'), int) else 0,
        files_modified=metadata.get('files_modified', 0),
        error_occurred=metadata.get('error_occurred', False),
        turn_number=metadata.get('turn_number'),
        
        # Context metrics
        active_file_path=metadata.get('active_file_path', ''),
        active_file_language=metadata.get('active_file_language', ''),
        open_files_count=metadata.get('open_files_count', 0),
        
        # Codebase metrics
        git_branch=metadata.get('git_branch', ''),
        has_dirty_working_tree=metadata.get('has_dirty_working_tree', False),
        project_type=metadata.get('project_type', ''),
        has_uncommitted_changes=metadata.get('has_uncommitted_changes', False),
        workspace_root=metadata.get('workspace_root', ''),
        
        # Flow metrics
        is_follow_up=metadata.get('is_follow_up', False),
        previous_request_id=metadata.get('previous_request_id'),
        time_since_last_request=metadata.get('time_since_last_request'),
        conversation_turn_count=metadata.get('conversation_turn_count', 0),
    )


async def hydrate_postgres(logs: list[dict]):
    """Hydrate PostgreSQL with metrics from logs."""
    settings = get_settings()
    
    if not settings.postgres_url:
        print("⚠️ SUPERNOVA_POSTGRES_URL not set, using default")
        postgres_url = "postgresql://supernova:supernova@localhost:5432/supernova"
    else:
        postgres_url = settings.postgres_url
    
    config = PostgresConfig.from_url(postgres_url)
    
    try:
        import asyncpg
    except ImportError:
        print("❌ asyncpg not installed. Run: pip install asyncpg")
        return
    
    print(f"\n📊 Connecting to PostgreSQL: {config.host}:{config.port}/{config.database}")
    
    async with PostgresClient(config) as pg:
        # Create schema
        await pg.ensure_schema()
        print("✅ Schema ensured")
        
        # Extract and insert metrics
        metrics_list = []
        for entry in logs:
            try:
                metrics = extract_metrics(entry, entry.get('_s3_key', ''))
                if metrics.session_id:  # Only insert if we have a session
                    metrics_list.append(metrics)
            except Exception as e:
                print(f"  ⚠️ Failed to extract: {e}")
        
        if metrics_list:
            count = await pg.insert_batch(metrics_list)
            print(f"✅ Inserted {count} records into PostgreSQL")
        else:
            print("⚠️ No valid metrics to insert")


async def hydrate_opensearch(logs: list[dict]):
    """Hydrate OpenSearch with sample evaluation documents."""
    settings = get_settings()
    
    try:
        from supernova.integrations.opensearch import OpenSearchClient, OpenSearchConfig, EvaluationDocument
    except ImportError as e:
        print(f"❌ Import error: {e}")
        return
    
    try:
        from opensearchpy import AsyncOpenSearch
    except ImportError:
        print("❌ opensearch-py not installed. Run: pip install opensearch-py")
        return
    
    opensearch_url = settings.opensearch_url or "http://localhost:9200"
    config = OpenSearchConfig.from_url(opensearch_url)
    
    print(f"\n🔍 Connecting to OpenSearch: {config.hosts}")
    
    async with OpenSearchClient(config) as os_client:
        # Create indices
        await os_client.ensure_indices()
        print("✅ Indices ensured")
        
        # Create sample evaluation documents from logs
        docs = []
        for entry in logs:
            raw_data = entry.get('raw_data', {})
            log_type = raw_data.get('type', '')
            
            # Only process interaction logs (have user prompts)
            if log_type == 'interaction':
                user_message = raw_data.get('user_message', '')
                if user_message:
                    doc = EvaluationDocument(
                        session_id=entry.get('conversation_id', ''),
                        prompt_id=entry.get('id', ''),
                        original_prompt=user_message,
                        enhanced_prompt=user_message,  # Placeholder - would be enhanced by BAML
                        score_original=0.0,  # Would be set by judge
                        score_enhanced=0.0,
                        improvement_delta=0.0,
                        verdict="pending",  # Not yet evaluated
                    )
                    docs.append(doc)
        
        if docs:
            count = await os_client.index_batch(docs)
            print(f"✅ Indexed {count} documents into OpenSearch")
        else:
            print("⚠️ No interaction logs found to index")


async def main():
    print("=" * 60)
    print("🚀 Supernova Data Hydration Script")
    print("=" * 60)
    
    # Get logs from S3
    print("\n📦 Fetching logs from S3...")
    logs = await get_s3_logs()
    
    if not logs:
        print("❌ No logs found in S3")
        return
    
    # Hydrate PostgreSQL
    await hydrate_postgres(logs)
    
    # Hydrate OpenSearch
    await hydrate_opensearch(logs)
    
    print("\n" + "=" * 60)
    print("✅ Hydration complete!")
    print("=" * 60)


if __name__ == "__main__":
    asyncio.run(main())
