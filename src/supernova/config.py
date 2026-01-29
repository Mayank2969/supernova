"""Configuration management for Supernova."""

from pathlib import Path
from typing import Optional
from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


# Calculate project root from this file's location
# config.py is at: src/supernova/config.py
# project root is: ../../.. from this file
_CONFIG_FILE = Path(__file__).resolve()
_PACKAGE_DIR = _CONFIG_FILE.parent  # src/supernova/
_PROJECT_ROOT = _PACKAGE_DIR.parent.parent  # supernova/
_ENV_FILE = _PROJECT_ROOT / ".env"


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
    
    # Neo4j settings (for cross-session memory graph)
    neo4j_uri: str = Field(default="bolt://localhost:7687", validation_alias="SUPERNOVA_NEO4J_URI")
    neo4j_user: str = Field(default="neo4j", validation_alias="SUPERNOVA_NEO4J_USER")
    neo4j_password: str = Field(default="supernova123", validation_alias="SUPERNOVA_NEO4J_PASSWORD")
    
    # ChromaDB settings (for cross-session memory vectors)
    # Uses ~/.supernova/chromadb by default (absolute path to avoid permission issues)
    chroma_persist_dir: str = Field(
        default=str(Path.home() / ".supernova" / "chromadb"), 
        validation_alias="SUPERNOVA_CHROMA_DIR"
    )
    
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
    
    model_config = SettingsConfigDict(
        env_file=str(_ENV_FILE) if _ENV_FILE.exists() else ".env",
        extra="ignore",
    )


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
