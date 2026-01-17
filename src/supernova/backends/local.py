"""Local file storage backend (fallback)."""

import logging
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from supernova.backends.base import StorageBackend
from supernova.models import LogEntry

logger = logging.getLogger(__name__)


class LocalBackend(StorageBackend):
    """
    Local file storage backend.
    
    Used as fallback when S3 is not configured or unavailable.
    """
    
    def __init__(self, log_dir: Path):
        self._log_dir = Path(log_dir)
    
    def write(self, entries: list[LogEntry]) -> None:
        """Write batch to local JSONL file."""
        if not entries:
            return
        
        # Create directory structure
        now = datetime.utcnow()
        day_dir = self._log_dir / f"{now:%Y/%m/%d}"
        day_dir.mkdir(parents=True, exist_ok=True)
        
        # Write to file
        filename = f"{now:%H-%M-%S}-{uuid4().hex[:8]}.jsonl"
        filepath = day_dir / filename
        
        body = "\n".join(entry.model_dump_json() for entry in entries)
        filepath.write_text(body, encoding="utf-8")
        
        logger.debug(f"Wrote {len(entries)} entries to {filepath}")
    
    def is_available(self) -> bool:
        """Local storage is always available."""
        return True
