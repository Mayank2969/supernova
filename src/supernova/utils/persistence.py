import sqlite3
import json
import logging
from pathlib import Path
from typing import Optional, Any, Dict, List
from datetime import datetime

logger = logging.getLogger(__name__)

class DiskQueue:
    """SQLite-backed persistent queue for reliable logging."""

    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _init_db(self):
        """Initialize the database schema."""
        with sqlite3.connect(self.db_path, timeout=10.0) as conn:
            # Enable WAL mode for concurrency
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=NORMAL")
            
            conn.execute("""
                CREATE TABLE IF NOT EXISTS pending_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    payload TEXT NOT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    attempts INTEGER DEFAULT 0,
                    status TEXT DEFAULT 'pending'
                )
            """)
            conn.execute("CREATE INDEX IF NOT EXISTS idx_status ON pending_logs(status)")

    def push(self, payload: Dict[str, Any]):
        """Push a new log entry to the disk queue."""
        try:
            with sqlite3.connect(self.db_path, timeout=10.0) as conn:
                conn.execute(
                    "INSERT INTO pending_logs (payload) VALUES (?)",
                    (json.dumps(payload),)
                )
        except Exception as e:
            logger.error(f"Failed to push to DiskQueue: {e}")
            # Fallback is tricky here, but we've at least tried to persist

    def pop(self, limit: int = 1, max_retries: int = 5) -> List[Dict[str, Any]]:
        """Get the next batch of pending logs and mark them as 'processing'."""
        try:
            with sqlite3.connect(self.db_path, timeout=10.0) as conn:
                # Use a transaction to ensure atomicity
                # DEAD LETTER QUEUE LOGIC: Ignore attempts > max_retries
                cursor = conn.execute(
                    f"SELECT id, payload FROM pending_logs WHERE status = 'pending' AND attempts < ? ORDER BY attempts ASC, id ASC LIMIT ?",
                    (max_retries, limit)
                )
                rows = cursor.fetchall()
                
                if not rows:
                    return []
                
                ids = [row[0] for row in rows]
                conn.execute(
                    f"UPDATE pending_logs SET status = 'processing', attempts = attempts + 1 WHERE id IN ({','.join('?'*len(ids))})",
                    ids
                )
                
                return [{"id": row[0], "data": json.loads(row[1])} for row in rows]
        except Exception as e:
            logger.error(f"Failed to pop from DiskQueue: {e}")
            return []

    def complete(self, entry_id: int):
        """Mark an entry as successfully processed (delete it)."""
        try:
            with sqlite3.connect(self.db_path, timeout=10.0) as conn:
                conn.execute("DELETE FROM pending_logs WHERE id = ?", (entry_id,))
        except Exception as e:
            logger.error(f"Failed to complete entry {entry_id} in DiskQueue: {e}")

    def fail(self, entry_id: int):
        """Mark an entry as failed so it can be retried later."""
        try:
            with sqlite3.connect(self.db_path, timeout=10.0) as conn:
                conn.execute(
                    "UPDATE pending_logs SET status = 'pending' WHERE id = ?",
                    (entry_id,)
                )
        except Exception as e:
            logger.error(f"Failed to reset entry {entry_id} in DiskQueue: {e}")

    def get_stats(self) -> Dict[str, int]:
        """Get queue statistics."""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.execute("SELECT status, COUNT(*) FROM pending_logs GROUP BY status")
                return dict(cursor.fetchall())
        except Exception:
            return {}
