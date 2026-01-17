"""Data models for Supernova."""

from datetime import datetime
from typing import Optional, Any
from uuid import uuid4

from pydantic import BaseModel, Field


class Interaction(BaseModel):
    """Single LLM interaction extracted from IDE conversation."""
    
    id: str = Field(default_factory=lambda: str(uuid4()))
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    
    # Source
    ide: str  # antigravity, claude_code, cursor
    conversation_id: str
    file_path: str
    
    # Content
    role: str  # user, assistant, system
    content: str
    
    # Metadata
    model: Optional[str] = None
    tokens: Optional[int] = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class LogEntry(BaseModel):
    """Batch of interactions to persist."""
    
    id: str = Field(default_factory=lambda: str(uuid4()))
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    
    ide: str
    conversation_id: str
    file_path: str
    
    # Raw data for maximum flexibility
    raw_data: dict[str, Any]
    
    # Extracted interactions (optional)
    interactions: list[Interaction] = Field(default_factory=list)
