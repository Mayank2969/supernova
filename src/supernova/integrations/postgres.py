"""PostgreSQL integration for structured metrics storage."""

import logging
from typing import Optional, Any
from dataclasses import dataclass, field
from datetime import datetime

logger = logging.getLogger(__name__)


@dataclass
class PostgresConfig:
    """PostgreSQL connection configuration."""
    
    host: str = "localhost"
    port: int = 5432
    database: str = "supernova"
    user: str = "supernova"
    password: str = ""
    
    # Connection pool settings
    min_connections: int = 1
    max_connections: int = 10
    
    @property
    def dsn(self) -> str:
        """Get connection DSN string."""
        return f"postgresql://{self.user}:{self.password}@{self.host}:{self.port}/{self.database}"
    
    @classmethod
    def from_url(cls, url: str) -> "PostgresConfig":
        """Parse PostgreSQL URL into config."""
        # postgresql://user:password@host:port/database
        from urllib.parse import urlparse
        parsed = urlparse(url)
        return cls(
            host=parsed.hostname or "localhost",
            port=parsed.port or 5432,
            database=parsed.path.lstrip("/") or "supernova",
            user=parsed.username or "supernova",
            password=parsed.password or "",
        )


@dataclass
class ConversationMetrics:
    """Structured metrics extracted from conversation logs."""
    
    # Identifiers
    id: Optional[str] = None
    session_id: str = ""
    timestamp: datetime = field(default_factory=datetime.utcnow)
    raw_s3_key: str = ""
    
    # Request metrics
    request_char_count: int = 0
    request_has_code_blocks: bool = False
    request_duration_ms: Optional[int] = None
    
    # Response metrics
    response_char_count: int = 0
    tools_invoked: list[str] = field(default_factory=list)
    files_read: int = 0
    files_modified: int = 0
    error_occurred: bool = False
    turn_number: Optional[int] = None
    
    # Context metrics
    active_file_path: str = ""
    active_file_language: str = ""
    open_files_count: int = 0
    
    # Codebase metrics
    git_branch: str = ""
    has_dirty_working_tree: bool = False
    project_type: str = ""
    has_uncommitted_changes: bool = False
    workspace_root: str = ""
    
    # Flow metrics
    is_follow_up: bool = False
    previous_request_id: Optional[str] = None
    time_since_last_request: Optional[int] = None
    conversation_turn_count: int = 0
    
    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary for database insertion."""
        return {
            "session_id": self.session_id,
            "timestamp": self.timestamp,
            "raw_s3_key": self.raw_s3_key,
            "request_char_count": self.request_char_count,
            "request_has_code_blocks": self.request_has_code_blocks,
            "request_duration_ms": self.request_duration_ms,
            "response_char_count": self.response_char_count,
            "tools_invoked": self.tools_invoked,
            "files_read": self.files_read,
            "files_modified": self.files_modified,
            "error_occurred": self.error_occurred,
            "turn_number": self.turn_number,
            "active_file_path": self.active_file_path,
            "active_file_language": self.active_file_language,
            "open_files_count": self.open_files_count,
            "git_branch": self.git_branch,
            "has_dirty_working_tree": self.has_dirty_working_tree,
            "project_type": self.project_type,
            "has_uncommitted_changes": self.has_uncommitted_changes,
            "workspace_root": self.workspace_root,
            "is_follow_up": self.is_follow_up,
            "previous_request_id": self.previous_request_id,
            "time_since_last_request": self.time_since_last_request,
            "conversation_turn_count": self.conversation_turn_count,
        }


class PostgresClient:
    """
    PostgreSQL client for storing structured conversation metrics.
    
    Uses asyncpg for async operations.
    """
    
    def __init__(self, config: PostgresConfig):
        self._config = config
        self._pool = None
    
    async def connect(self) -> None:
        """Initialize connection pool."""
        try:
            import asyncpg
            
            self._pool = await asyncpg.create_pool(
                dsn=self._config.dsn,
                min_size=self._config.min_connections,
                max_size=self._config.max_connections,
            )
            logger.info(f"Connected to PostgreSQL at {self._config.host}:{self._config.port}")
        except ImportError:
            raise ImportError(
                "asyncpg is required for PostgreSQL integration. "
                "Install with: pip install asyncpg"
            )
    
    async def disconnect(self) -> None:
        """Close connection pool."""
        if self._pool:
            await self._pool.close()
            self._pool = None
            logger.info("Disconnected from PostgreSQL")
    
    async def ensure_schema(self) -> None:
        """Create required tables if they don't exist."""
        schema_sql = """
        CREATE TABLE IF NOT EXISTS conversation_metrics (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            session_id VARCHAR(255) NOT NULL,
            timestamp TIMESTAMPTZ NOT NULL,
            raw_s3_key TEXT,
            
            -- Request metrics
            request_char_count INT,
            request_has_code_blocks BOOLEAN DEFAULT FALSE,
            request_duration_ms INT,
            
            -- Response metrics
            response_char_count INT,
            tools_invoked TEXT[],
            files_read INT,
            files_modified INT,
            error_occurred BOOLEAN DEFAULT FALSE,
            turn_number INT,
            
            -- Context metrics
            active_file_path TEXT,
            active_file_language VARCHAR(50),
            open_files_count INT,
            
            -- Codebase metrics
            git_branch VARCHAR(255),
            has_dirty_working_tree BOOLEAN DEFAULT FALSE,
            project_type VARCHAR(100),
            has_uncommitted_changes BOOLEAN DEFAULT FALSE,
            workspace_root TEXT,
            
            -- Flow metrics
            is_follow_up BOOLEAN DEFAULT FALSE,
            previous_request_id UUID,
            time_since_last_request INT,
            conversation_turn_count INT,
            
            -- Indexing
            created_at TIMESTAMPTZ DEFAULT NOW()
        );
        
        CREATE INDEX IF NOT EXISTS idx_metrics_session ON conversation_metrics(session_id);
        CREATE INDEX IF NOT EXISTS idx_metrics_timestamp ON conversation_metrics(timestamp);
        CREATE INDEX IF NOT EXISTS idx_metrics_project_type ON conversation_metrics(project_type);
        """
        
        async with self._pool.acquire() as conn:
            await conn.execute(schema_sql)
            logger.info("PostgreSQL schema ensured")
    
    async def insert_metrics(self, metrics: ConversationMetrics) -> str:
        """
        Insert a single metrics record.
        
        Returns:
            str: ID of inserted record.
        """
        sql = """
        INSERT INTO conversation_metrics (
            session_id, timestamp, raw_s3_key,
            request_char_count, request_has_code_blocks, request_duration_ms,
            response_char_count, tools_invoked, files_read, files_modified,
            error_occurred, turn_number,
            active_file_path, active_file_language, open_files_count,
            git_branch, has_dirty_working_tree, project_type,
            has_uncommitted_changes, workspace_root,
            is_follow_up, previous_request_id, time_since_last_request,
            conversation_turn_count
        ) VALUES (
            $1, $2, $3, $4, $5, $6, $7, $8, $9, $10,
            $11, $12, $13, $14, $15, $16, $17, $18, $19, $20,
            $21, $22, $23, $24
        ) RETURNING id
        """
        
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(
                sql,
                metrics.session_id,
                metrics.timestamp,
                metrics.raw_s3_key,
                metrics.request_char_count,
                metrics.request_has_code_blocks,
                metrics.request_duration_ms,
                metrics.response_char_count,
                metrics.tools_invoked,
                metrics.files_read,
                metrics.files_modified,
                metrics.error_occurred,
                metrics.turn_number,
                metrics.active_file_path,
                metrics.active_file_language,
                metrics.open_files_count,
                metrics.git_branch,
                metrics.has_dirty_working_tree,
                metrics.project_type,
                metrics.has_uncommitted_changes,
                metrics.workspace_root,
                metrics.is_follow_up,
                metrics.previous_request_id,
                metrics.time_since_last_request,
                metrics.conversation_turn_count,
            )
            return str(row["id"])
    
    async def insert_batch(self, metrics_list: list[ConversationMetrics]) -> int:
        """
        Insert multiple metrics records in a batch.
        
        Returns:
            int: Number of records inserted.
        """
        if not metrics_list:
            return 0
        
        async with self._pool.acquire() as conn:
            # Use COPY for efficient batch insert
            records = [
                (
                    m.session_id, m.timestamp, m.raw_s3_key,
                    m.request_char_count, m.request_has_code_blocks, m.request_duration_ms,
                    m.response_char_count, m.tools_invoked, m.files_read, m.files_modified,
                    m.error_occurred, m.turn_number,
                    m.active_file_path, m.active_file_language, m.open_files_count,
                    m.git_branch, m.has_dirty_working_tree, m.project_type,
                    m.has_uncommitted_changes, m.workspace_root,
                    m.is_follow_up, m.previous_request_id, m.time_since_last_request,
                    m.conversation_turn_count,
                )
                for m in metrics_list
            ]
            
            await conn.executemany(
                """
                INSERT INTO conversation_metrics (
                    session_id, timestamp, raw_s3_key,
                    request_char_count, request_has_code_blocks, request_duration_ms,
                    response_char_count, tools_invoked, files_read, files_modified,
                    error_occurred, turn_number,
                    active_file_path, active_file_language, open_files_count,
                    git_branch, has_dirty_working_tree, project_type,
                    has_uncommitted_changes, workspace_root,
                    is_follow_up, previous_request_id, time_since_last_request,
                    conversation_turn_count
                ) VALUES (
                    $1, $2, $3, $4, $5, $6, $7, $8, $9, $10,
                    $11, $12, $13, $14, $15, $16, $17, $18, $19, $20,
                    $21, $22, $23, $24
                )
                """,
                records,
            )
            
            logger.debug(f"Inserted {len(records)} metrics records")
            return len(records)
    
    async def query_by_session(self, session_id: str) -> list[dict]:
        """Query metrics for a specific session."""
        async with self._pool.acquire() as conn:
            rows = await conn.fetch(
                "SELECT * FROM conversation_metrics WHERE session_id = $1 ORDER BY timestamp",
                session_id,
            )
            return [dict(row) for row in rows]
    
    async def query_recent(self, limit: int = 100) -> list[dict]:
        """Query most recent metrics."""
        async with self._pool.acquire() as conn:
            rows = await conn.fetch(
                "SELECT * FROM conversation_metrics ORDER BY timestamp DESC LIMIT $1",
                limit,
            )
            return [dict(row) for row in rows]
    
    async def __aenter__(self) -> "PostgresClient":
        await self.connect()
        return self
    
    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
        await self.disconnect()
