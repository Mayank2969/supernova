"""MCP-based handler for AI assistants using MCP protocol."""

import logging
from datetime import datetime
from typing import Any, Optional
from uuid import uuid4

from supernova.handlers.base import SyncHandler, HandlerConfig
from supernova.models import LogEntry, Interaction

logger = logging.getLogger(__name__)


class MCPHandler(SyncHandler):
    """
    Handler for MCP-compatible AI assistants.
    
    Processes tool calls from MCP server and converts them to LogEntry objects.
    Used by Antigravity and other MCP-compatible assistants.
    """
    
    SUPPORTED_TYPES = {"conversation", "interaction", "code_change"}
    
    def __init__(self, config: Optional[HandlerConfig] = None):
        super().__init__(config or HandlerConfig(name="mcp"))
    
    def validate(self, data: dict) -> bool:
        """
        Validate MCP tool call data.
        
        Args:
            data: Raw tool call arguments.
            
        Returns:
            bool: True if data contains required fields.
        """
        log_type = data.get("type", "")
        
        if log_type == "conversation":
            return bool(data.get("content"))
        elif log_type == "interaction":
            return bool(data.get("user_message") and data.get("assistant_response"))
        elif log_type == "code_change":
            return bool(data.get("file_path") and data.get("change_description"))
        
        return False
    
    def handle(self, data: dict) -> LogEntry:
        """
        Convert MCP tool call data to LogEntry.
        
        Args:
            data: Raw tool call arguments containing:
                - type: conversation | interaction | code_change
                - content / user_message / file_path
                - metadata (optional)
                
        Returns:
            LogEntry: Structured log entry with extracted interactions.
        """
        log_type = data.get("type", "unknown")
        timestamp = datetime.utcnow()
        conversation_id = data.get("conversation_id", str(uuid4()))
        metadata = data.get("metadata", {})
        
        # Extract interactions based on type
        interactions = self._extract_interactions(data, log_type, conversation_id)
        
        return LogEntry(
            id=str(uuid4()),
            timestamp=timestamp,
            ide="antigravity",  # Default for MCP handler
            conversation_id=conversation_id,
            file_path=data.get("file_path", ""),
            raw_data={
                "type": log_type,
                "timestamp": timestamp.isoformat(),
                **data,
            },
            interactions=interactions,
        )
    
    def _extract_interactions(
        self,
        data: dict,
        log_type: str,
        conversation_id: str,
    ) -> list[Interaction]:
        """Extract structured interactions from raw data."""
        interactions = []
        timestamp = datetime.utcnow()
        metadata = data.get("metadata", {})
        
        if log_type == "conversation":
            interactions.append(Interaction(
                timestamp=timestamp,
                ide="antigravity",
                conversation_id=conversation_id,
                file_path=data.get("file_path", ""),
                role="conversation",
                content=data.get("content", ""),
                metadata=metadata,
            ))
            
        elif log_type == "interaction":
            # User message
            interactions.append(Interaction(
                timestamp=timestamp,
                ide="antigravity",
                conversation_id=conversation_id,
                file_path=metadata.get("active_file_path", ""),
                role="user",
                content=data.get("user_message", ""),
                metadata=metadata,
            ))
            # Assistant response
            interactions.append(Interaction(
                timestamp=timestamp,
                ide="antigravity",
                conversation_id=conversation_id,
                file_path=metadata.get("active_file_path", ""),
                role="assistant",
                content=data.get("assistant_response", ""),
                metadata=metadata,
            ))
            
        elif log_type == "code_change":
            interactions.append(Interaction(
                timestamp=timestamp,
                ide="antigravity",
                conversation_id=conversation_id,
                file_path=data.get("file_path", ""),
                role="code_change",
                content=f"{data.get('change_description', '')}\n\nReason: {data.get('reason', 'N/A')}\n\nDiff:\n{data.get('diff', 'N/A')}",
                metadata=metadata,
            ))
        
        return interactions
    
    def handle_conversation(
        self,
        content: str,
        conversation_id: Optional[str] = None,
        metadata: Optional[dict] = None,
    ) -> LogEntry:
        """
        Handle log_conversation tool call.
        
        Args:
            content: Conversation content to log.
            conversation_id: Optional conversation identifier.
            metadata: Optional metadata dict.
            
        Returns:
            LogEntry: Structured log entry.
        """
        return self.handle({
            "type": "conversation",
            "content": content,
            "conversation_id": conversation_id or str(uuid4()),
            "metadata": metadata or {},
        })
    
    def handle_interaction(
        self,
        user_message: str,
        assistant_response: str,
        conversation_id: Optional[str] = None,
        metadata: Optional[dict] = None,
    ) -> LogEntry:
        """
        Handle log_interaction tool call.
        
        Args:
            user_message: User's message/prompt.
            assistant_response: Assistant's response.
            conversation_id: Optional conversation identifier.
            metadata: Optional metadata dict.
            
        Returns:
            LogEntry: Structured log entry.
        """
        return self.handle({
            "type": "interaction",
            "user_message": user_message,
            "assistant_response": assistant_response,
            "conversation_id": conversation_id or str(uuid4()),
            "metadata": metadata or {},
        })
    
    def handle_code_change(
        self,
        file_path: str,
        change_description: str,
        reason: Optional[str] = None,
        diff: Optional[str] = None,
    ) -> LogEntry:
        """
        Handle log_code_change tool call.
        
        Args:
            file_path: Path to modified file.
            change_description: Description of change.
            reason: Optional reason for change.
            diff: Optional diff content.
            
        Returns:
            LogEntry: Structured log entry.
        """
        return self.handle({
            "type": "code_change",
            "file_path": file_path,
            "change_description": change_description,
            "reason": reason or "",
            "diff": diff or "",
        })
