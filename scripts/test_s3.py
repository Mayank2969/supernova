#!/usr/bin/env python3
"""Quick test script to verify S3 logging works."""

import os
import sys

# Set MinIO environment
os.environ["AWS_ACCESS_KEY_ID"] = "minioadmin"
os.environ["AWS_SECRET_ACCESS_KEY"] = "minioadmin"
os.environ["AWS_ENDPOINT_URL"] = "http://localhost:9000"
os.environ["SUPERNOVA_S3_BUCKET"] = "supernova-logs"

from supernova.models import LogEntry
from supernova.queue import LogQueue
from supernova.worker import BackgroundWorker
from supernova.backends.s3 import S3Backend
from supernova.config import get_settings
import time

def main():
    settings = get_settings()
    print(f"Testing S3 at {os.environ['AWS_ENDPOINT_URL']}")
    print(f"Bucket: {settings.s3_bucket}")
    
    # Create backend
    backend = S3Backend(
        bucket=settings.s3_bucket,
        prefix=settings.s3_prefix,
    )
    
    if not backend.is_available():
        print("❌ S3 bucket not accessible!")
        return 1
    
    print("✓ S3 bucket accessible")
    
    # Create test log entry
    entry = LogEntry(
        ide="test",
        conversation_id="test-123",
        file_path="/test/path",
        raw_data={
            "message": "Hello from supernova test!",
            "timestamp": "2026-01-08T23:00:00Z",
        }
    )
    
    # Write directly
    print("Writing test log entry...")
    backend.write([entry])
    print("✓ Log written to S3!")
    
    # List to verify
    import boto3
    client = boto3.client("s3", endpoint_url=os.environ["AWS_ENDPOINT_URL"])
    response = client.list_objects_v2(Bucket=settings.s3_bucket, Prefix=settings.s3_prefix)
    
    print(f"\nLogs in bucket:")
    for obj in response.get("Contents", []):
        print(f"  - {obj['Key']} ({obj['Size']} bytes)")
    
    print("\n✅ Test passed!")
    return 0

if __name__ == "__main__":
    sys.exit(main())
