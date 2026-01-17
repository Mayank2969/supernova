"""Storage backend base class."""

from abc import ABC, abstractmethod

from supernova.models import LogEntry


class StorageBackend(ABC):
    """Abstract base class for storage backends."""
    
    @abstractmethod
    def write(self, entries: list[LogEntry]) -> None:
        """Write batch of log entries to storage."""
        pass
    
    @abstractmethod
    def is_available(self) -> bool:
        """Check if backend is available/configured."""
        pass
