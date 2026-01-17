"""S3 storage backend."""

import logging
from datetime import datetime
from uuid import uuid4
from typing import Optional

from supernova.backends.base import StorageBackend
from supernova.models import LogEntry

logger = logging.getLogger(__name__)


class S3Backend(StorageBackend):
    """
    S3 storage backend.
    
    Writes batched logs as JSONL files to S3.
    Supports MinIO/LocalStack via endpoint_url.
    """
    
    def __init__(
        self,
        bucket: str,
        prefix: str = "supernova",
        region: Optional[str] = None,
        endpoint_url: Optional[str] = None,
        access_key_id: Optional[str] = None,
        secret_access_key: Optional[str] = None,
    ):
        self._bucket = bucket
        self._prefix = prefix
        self._region = region
        self._endpoint_url = endpoint_url
        self._access_key_id = access_key_id
        self._secret_access_key = secret_access_key
        self._client = None
    
    @classmethod
    def from_settings(cls, settings) -> "S3Backend":
        """Create S3Backend from Settings object."""
        return cls(
            bucket=settings.s3_bucket,
            prefix=settings.s3_prefix,
            region=settings.s3_region,
            endpoint_url=settings.aws_endpoint_url,
            access_key_id=settings.aws_access_key_id,
            secret_access_key=settings.aws_secret_access_key,
        )
    
    def _get_client(self):
        """Lazy-load boto3 client."""
        if self._client is None:
            try:
                import boto3
                
                # Build client kwargs
                kwargs = {}
                if self._region:
                    kwargs["region_name"] = self._region
                if self._endpoint_url:
                    kwargs["endpoint_url"] = self._endpoint_url
                if self._access_key_id and self._secret_access_key:
                    kwargs["aws_access_key_id"] = self._access_key_id
                    kwargs["aws_secret_access_key"] = self._secret_access_key
                
                self._client = boto3.client("s3", **kwargs)
            except ImportError:
                raise ImportError(
                    "boto3 is required for S3 backend. "
                    "Install with: pip install supernova-logger[s3]"
                )
        return self._client
    
    def write(self, entries: list[LogEntry]) -> None:
        """Write batch to S3 as JSONL."""
        if not entries:
            return
        
        client = self._get_client()
        
        # Generate key with timestamp partitioning
        now = datetime.utcnow()
        key = f"{self._prefix}/{now:%Y/%m/%d}/{now:%H-%M-%S}-{uuid4().hex[:8]}.jsonl"
        
        # Serialize to JSONL
        body = "\n".join(entry.model_dump_json() for entry in entries)
        
        client.put_object(
            Bucket=self._bucket,
            Key=key,
            Body=body.encode("utf-8"),
            ContentType="application/x-ndjson",
        )
        
        logger.debug(f"Wrote {len(entries)} entries to s3://{self._bucket}/{key}")
    
    def is_available(self) -> bool:
        """Check if S3 is configured and accessible."""
        if not self._bucket:
            return False
        try:
            client = self._get_client()
            client.head_bucket(Bucket=self._bucket)
            return True
        except Exception:
            return False
