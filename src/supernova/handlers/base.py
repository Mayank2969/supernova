"""Handler base classes for AI assistant integrations."""

from abc import ABC, abstractmethod
from typing import AsyncIterator, Optional
from dataclasses import dataclass

from supernova.models import LogEntry


@dataclass
class HandlerConfig:
    """Configuration for handler instances."""
    
    name: str
    enabled: bool = True
    batch_size: int = 100
    flush_interval: float = 5.0
    metadata: dict = None
    
    def __post_init__(self):
        if self.metadata is None:
            self.metadata = {}


class Handler(ABC):
    """
    Abstract base class for AI assistant handlers.
    
    Handlers are responsible for capturing interaction data from
    different AI assistants and converting them to LogEntry objects.
    
    Supported handlers:
    - MCPHandler: For MCP-compatible assistants (Antigravity)
    - InterceptorHandler: For file-based interception (Claude Code)
    """
    
    def __init__(self, config: Optional[HandlerConfig] = None):
        self._config = config or HandlerConfig(name=self.__class__.__name__)
        self._connected = False
    
    @property
    def name(self) -> str:
        """Handler name identifier."""
        return self._config.name
    
    @property
    def is_connected(self) -> bool:
        """Whether handler is currently connected."""
        return self._connected
    
    @abstractmethod
    async def connect(self) -> None:
        """
        Establish connection to AI assistant.
        
        Raises:
            ConnectionError: If connection cannot be established.
        """
        pass
    
    @abstractmethod
    async def disconnect(self) -> None:
        """
        Clean up connection and release resources.
        """
        pass
    
    @abstractmethod
    async def stream_events(self) -> AsyncIterator[LogEntry]:
        """
        Stream captured events as LogEntry objects.
        
        Yields:
            LogEntry: Captured interaction data.
        """
        pass
    
    async def __aenter__(self) -> "Handler":
        """Async context manager entry."""
        await self.connect()
        return self
    
    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
        """Async context manager exit."""
        await self.disconnect()


class SyncHandler(ABC):
    """
    Synchronous handler base for simpler integrations.
    
    Used when async streaming is not required (e.g., MCP tool calls).
    """
    
    def __init__(self, config: Optional[HandlerConfig] = None):
        self._config = config or HandlerConfig(name=self.__class__.__name__)
    
    @property
    def name(self) -> str:
        """Handler name identifier."""
        return self._config.name
    
    @abstractmethod
    def handle(self, data: dict) -> LogEntry:
        """
        Handle incoming data and convert to LogEntry.
        
        Args:
            data: Raw interaction data from AI assistant.
            
        Returns:
            LogEntry: Structured log entry.
        """
        pass
    
    @abstractmethod
    def validate(self, data: dict) -> bool:
        """
        Validate incoming data before processing.
        
        Args:
            data: Raw data to validate.
            
        Returns:
            bool: True if data is valid.
        """
        pass
