"""Configuration management for Supernova."""

from pathlib import Path
from typing import Optional
from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """
    Supernova configuration.
    
    Environment variables:
    - AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY, AWS_ENDPOINT_URL (standard AWS)
    - SUPERNOVA_S3_BUCKET, SUPERNOVA_S3_PREFIX, etc. (supernova-specific)
    - SUPERNOVA_POSTGRES_URL, SUPERNOVA_OPENSEARCH_URL (storage)
    - GOOGLE_API_KEY, OPENAI_API_KEY (LLM providers)
    """
    
    # AWS credentials (standard AWS env var names)
    aws_access_key_id: Optional[str] = Field(default=None)
    aws_secret_access_key: Optional[str] = Field(default=None)
    aws_endpoint_url: Optional[str] = Field(default=None)
    
    # S3 settings (SUPERNOVA_ prefix)
    s3_bucket: Optional[str] = Field(default=None, validation_alias="SUPERNOVA_S3_BUCKET")
    s3_prefix: str = Field(default="supernova", validation_alias="SUPERNOVA_S3_PREFIX")
    s3_region: Optional[str] = Field(default=None, validation_alias="SUPERNOVA_S3_REGION")
    
    # PostgreSQL settings
    postgres_url: Optional[str] = Field(default=None, validation_alias="SUPERNOVA_POSTGRES_URL")
    postgres_min_connections: int = Field(default=1, validation_alias="SUPERNOVA_POSTGRES_MIN_CONN")
    postgres_max_connections: int = Field(default=10, validation_alias="SUPERNOVA_POSTGRES_MAX_CONN")
    
    # OpenSearch settings
    opensearch_url: Optional[str] = Field(default=None, validation_alias="SUPERNOVA_OPENSEARCH_URL")
    opensearch_username: Optional[str] = Field(default=None, validation_alias="SUPERNOVA_OPENSEARCH_USER")
    opensearch_password: Optional[str] = Field(default=None, validation_alias="SUPERNOVA_OPENSEARCH_PASS")
    opensearch_use_ssl: bool = Field(default=False, validation_alias="SUPERNOVA_OPENSEARCH_SSL")
    
    # LLM Provider settings
    llm_provider: str = Field(default="gemini", validation_alias="SUPERNOVA_LLM_PROVIDER")
    gemini_api_key: Optional[str] = Field(default=None, validation_alias="GEMINI_API_KEY")
    openai_api_key: Optional[str] = Field(default=None, validation_alias="OPENAI_API_KEY")
    
    # Daemon settings
    pid_file: Path = Field(
        default=Path.home() / ".supernova" / "supernova.pid",
    )
    log_file: Path = Field(
        default=Path.home() / ".supernova" / "supernova.log",
    )
    
    # Queue settings
    batch_size: int = Field(default=100, validation_alias="SUPERNOVA_BATCH_SIZE")
    flush_interval: float = Field(default=5.0, validation_alias="SUPERNOVA_FLUSH_INTERVAL")
    max_queue_size: int = Field(default=10000, validation_alias="SUPERNOVA_MAX_QUEUE_SIZE")
    
    # Worker settings
    extractor_poll_interval: int = Field(default=60, validation_alias="SUPERNOVA_EXTRACTOR_POLL_INTERVAL")
    
    # Local fallback
    local_log_dir: Path = Field(
        default=Path.home() / ".supernova" / "logs",
    )
    
    model_config = {
        "env_file": ".env",
        "extra": "ignore",
    }


@lru_cache()
def get_settings() -> Settings:
    """Get cached settings instance."""
    return Settings()


# IDE paths for auto-detection
IDE_PATHS = {
    "antigravity": Path.home() / ".gemini" / "antigravity" / "conversations",
    "claude_code": Path.home() / ".claude" / "projects",
    "cursor": Path.home() / "Library" / "Application Support" / "Cursor" / "User" / "workspaceStorage",
}
