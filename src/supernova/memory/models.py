"""
Data models for cross-session memory.

Defines:
- TaskType: Classification of prompt intent (implementation, debugging, etc.)
- MemoryUnit: Atomic unit of persistent memory
- TaskSegment: A coherent task within a session
"""

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Optional, List
from uuid import uuid4


class TaskType(str, Enum):
    """Classification of prompt/task intent."""
    
    IMPLEMENTATION = "implementation"
    DEBUGGING = "debugging"
    REFACTORING = "refactoring"
    CODE_REVIEW = "code_review"
    DOCUMENTATION = "documentation"
    TESTING = "testing"
    EXPLORATION = "exploration"  # Reading/understanding code
    
    @classmethod
    def from_string(cls, value: str) -> "TaskType":
        """Parse task type from string, with fallback to EXPLORATION."""
        try:
            return cls(value.lower().strip())
        except ValueError:
            return cls.EXPLORATION


@dataclass
class MemoryUnit:
    """
    Atomic unit of persistent memory.
    
    Stored in ChromaDB with embedding for similarity search.
    Linked to TaskSegment in Neo4j for relationship queries.
    """
    
    # Core content
    content: str
    
    # Segmentation keys (critical for filtering)
    session_id: str
    task_segment_id: str
    task_type: TaskType
    codebase_name: str
    
    # Optional context
    id: str = field(default_factory=lambda: str(uuid4()))
    project_type: Optional[str] = None
    files_involved: List[str] = field(default_factory=list)
    
    # Tracking
    importance_score: float = 0.5
    created_at: datetime = field(default_factory=datetime.utcnow)
    
    def to_metadata(self) -> dict:
        """Convert to ChromaDB metadata format."""
        return {
            "session_id": self.session_id,
            "task_segment_id": self.task_segment_id,
            "task_type": self.task_type.value,
            "codebase_name": self.codebase_name,
            "project_type": self.project_type or "",
            "importance_score": self.importance_score,
            "created_at": self.created_at.isoformat(),
        }
    
    @classmethod
    def from_dict(cls, data: dict) -> "MemoryUnit":
        """Create from dictionary."""
        return cls(
            id=data.get("id", str(uuid4())),
            content=data["content"],
            session_id=data["session_id"],
            task_segment_id=data["task_segment_id"],
            task_type=TaskType.from_string(data["task_type"]),
            codebase_name=data["codebase_name"],
            project_type=data.get("project_type"),
            files_involved=data.get("files_involved", []),
            importance_score=data.get("importance_score", 0.5),
        )


@dataclass
class TaskSegment:
    """
    A coherent task within a session.
    
    Represents a contiguous set of prompts with the same intent
    (e.g., all debugging prompts in a row = one TaskSegment).
    
    Stored in Neo4j as: (Session)-[:CONTAINS]->(TaskSegment)-[:CONTAINS]->(Memory)
    """
    
    session_id: str
    task_type: TaskType
    summary: str
    
    # Turn boundaries within session
    start_turn: int
    end_turn: int
    
    # Optional
    id: str = field(default_factory=lambda: str(uuid4()))
    key_decisions: List[str] = field(default_factory=list)
    files_modified: List[str] = field(default_factory=list)
    outcome: str = "unknown"  # success, partial, abandoned
    created_at: datetime = field(default_factory=datetime.utcnow)
    
    def to_neo4j_properties(self) -> dict:
        """Convert to Neo4j node properties."""
        return {
            "id": self.id,
            "task_type": self.task_type.value,
            "summary": self.summary,
            "start_turn": self.start_turn,
            "end_turn": self.end_turn,
            "outcome": self.outcome,
            "created_at": self.created_at.isoformat(),
        }
    
    @classmethod
    def from_dict(cls, data: dict) -> "TaskSegment":
        """Create from dictionary."""
        return cls(
            id=data.get("id", str(uuid4())),
            session_id=data["session_id"],
            task_type=TaskType.from_string(data["task_type"]),
            summary=data.get("summary", ""),
            start_turn=data.get("start_turn", 0),
            end_turn=data.get("end_turn", 0),
            key_decisions=data.get("key_decisions", []),
            files_modified=data.get("files_modified", []),
            outcome=data.get("outcome", "unknown"),
        )


@dataclass
class Session:
    """
    Top-level session container.
    
    Stored in Neo4j as: (Session) node with CONTAINS relationships to TaskSegments.
    """
    
    id: str
    title: str
    codebase_name: str
    created_at: datetime = field(default_factory=datetime.utcnow)
    
    def to_neo4j_properties(self) -> dict:
        """Convert to Neo4j node properties."""
        return {
            "id": self.id,
            "title": self.title,
            "codebase_name": self.codebase_name,
            "created_at": self.created_at.isoformat(),
        }
