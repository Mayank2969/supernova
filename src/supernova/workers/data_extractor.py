"""Data extractor worker: S3 → PostgreSQL."""

import asyncio
import json
import logging
from typing import Optional
from datetime import datetime
from dataclasses import dataclass

from supernova.backends.s3 import S3Backend
from supernova.integrations.postgres import PostgresClient, PostgresConfig, ConversationMetrics

logger = logging.getLogger(__name__)


@dataclass
class ExtractorConfig:
    """Configuration for data extractor worker."""
    
    poll_interval: int = 60  # seconds
    batch_size: int = 100
    max_retries: int = 3
    retry_delay: int = 5  # seconds


class DataExtractor:
    """
    Worker that extracts metrics from S3 logs to PostgreSQL.
    
    Polls S3 for new JSONL files, parses log entries, extracts
    structured metrics, and persists to PostgreSQL.
    """
    
    def __init__(
        self,
        s3_backend: S3Backend,
        pg_client: PostgresClient,
        config: Optional[ExtractorConfig] = None,
    ):
        self._s3 = s3_backend
        self._pg = pg_client
        self._config = config or ExtractorConfig()
        self._last_processed_key: Optional[str] = None
        self._running = False
    
    async def run(self) -> None:
        """
        Main worker loop.
        
        Continuously polls for new files and processes them.
        """
        self._running = True
        logger.info("Data extractor started")
        
        # Ensure PostgreSQL schema exists
        await self._pg.ensure_schema()
        
        while self._running:
            try:
                processed = await self._process_new_files()
                if processed > 0:
                    logger.info(f"Processed {processed} new log entries")
            except Exception as e:
                logger.error(f"Error processing files: {e}")
            
            await asyncio.sleep(self._config.poll_interval)
    
    async def stop(self) -> None:
        """Stop the worker loop."""
        self._running = False
        logger.info("Data extractor stopped")
    
    async def _process_new_files(self) -> int:
        """
        Fetch and process new S3 objects.
        
        Returns:
            int: Number of entries processed.
        """
        # List objects from S3
        files = await self._list_new_files()
        
        if not files:
            return 0
        
        total_processed = 0
        
        for file_key in files:
            try:
                entries = await self._read_jsonl(file_key)
                metrics = [self._extract_metrics(e, file_key) for e in entries]
                
                # Filter out None values (failed extractions)
                valid_metrics = [m for m in metrics if m is not None]
                
                if valid_metrics:
                    await self._pg.insert_batch(valid_metrics)
                    total_processed += len(valid_metrics)
                
                self._last_processed_key = file_key
                
            except Exception as e:
                logger.error(f"Error processing {file_key}: {e}")
                continue
        
        return total_processed
    
    async def _list_new_files(self) -> list[str]:
        """List S3 files newer than last processed."""
        import boto3
        
        client = self._s3._get_client()
        
        paginator = client.get_paginator('list_objects_v2')
        all_objects = []
        
        for page in paginator.paginate(
            Bucket=self._s3._bucket,
            Prefix=self._s3._prefix,
        ):
            all_objects.extend(page.get('Contents', []))
        
        # Sort by LastModified
        all_objects.sort(key=lambda x: x['LastModified'])
        
        # Filter to only new files
        file_keys = [obj['Key'] for obj in all_objects]
        
        if self._last_processed_key:
            try:
                idx = file_keys.index(self._last_processed_key)
                file_keys = file_keys[idx + 1:]
            except ValueError:
                pass
        
        return file_keys[:self._config.batch_size]
    
    async def _read_jsonl(self, key: str) -> list[dict]:
        """Read and parse JSONL file from S3."""
        client = self._s3._get_client()
        
        response = client.get_object(Bucket=self._s3._bucket, Key=key)
        content = response['Body'].read().decode('utf-8')
        
        entries = []
        for line in content.strip().split('\n'):
            if line:
                try:
                    entries.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
        
        return entries
    
    def _extract_metrics(
        self,
        entry: dict,
        s3_key: str,
    ) -> Optional[ConversationMetrics]:
        """
        Extract structured metrics from raw log entry.
        
        Args:
            entry: Raw log entry dict.
            s3_key: Source S3 key.
            
        Returns:
            ConversationMetrics or None if extraction fails.
        """
        try:
            raw_data = entry.get("raw_data", {})
            metadata = raw_data.get("metadata", {})
            
            # Skip non-MCP logs (e.g., file watcher data)
            log_type = raw_data.get("type", "")
            if log_type not in ("conversation", "interaction", "code_change"):
                return None
            
            # Parse timestamp
            timestamp_str = entry.get("timestamp") or raw_data.get("timestamp")
            if timestamp_str:
                try:
                    timestamp = datetime.fromisoformat(timestamp_str.replace("Z", "+00:00"))
                except (ValueError, AttributeError):
                    timestamp = datetime.utcnow()
            else:
                timestamp = datetime.utcnow()
            
            return ConversationMetrics(
                session_id=entry.get("conversation_id", raw_data.get("conversation_id", "")),
                timestamp=timestamp,
                raw_s3_key=s3_key,
                
                # Request metrics
                request_char_count=metadata.get("request_char_count", 0),
                request_has_code_blocks=metadata.get("request_has_code_blocks", False),
                request_duration_ms=metadata.get("request_duration_ms"),
                
                # Response metrics
                response_char_count=metadata.get("response_char_count", 0),
                tools_invoked=metadata.get("tools_invoked", []),
                files_read=metadata.get("files_read", 0) if isinstance(metadata.get("files_read"), int) else len(metadata.get("files_read", [])),
                files_modified=metadata.get("files_modified", 0),
                error_occurred=metadata.get("error_occurred", False),
                turn_number=metadata.get("turn_number"),
                
                # Context metrics
                active_file_path=metadata.get("active_file_path", ""),
                active_file_language=metadata.get("active_file_language", ""),
                open_files_count=metadata.get("open_files_count", 0),
                
                # Codebase metrics
                git_branch=metadata.get("git_branch", ""),
                has_dirty_working_tree=metadata.get("has_dirty_working_tree", False),
                project_type=metadata.get("project_type", ""),
                has_uncommitted_changes=metadata.get("has_uncommitted_changes", False),
                workspace_root=metadata.get("workspace_root", ""),
                
                # Flow metrics
                is_follow_up=metadata.get("is_follow_up", False),
                previous_request_id=metadata.get("previous_request_id"),
                time_since_last_request=metadata.get("time_since_last_request"),
                conversation_turn_count=metadata.get("conversation_turn_count", 0),
            )
            
        except Exception as e:
            logger.warning(f"Failed to extract metrics: {e}")
            return None
    
    async def process_single_file(self, key: str) -> int:
        """
        Process a single S3 file (for manual/testing use).
        
        Args:
            key: S3 object key.
            
        Returns:
            int: Number of entries processed.
        """
        entries = await self._read_jsonl(key)
        metrics = [self._extract_metrics(e, key) for e in entries]
        valid_metrics = [m for m in metrics if m is not None]
        
        if valid_metrics:
            await self._pg.insert_batch(valid_metrics)
        
        return len(valid_metrics)
