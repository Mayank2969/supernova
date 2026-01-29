"""
Task segmenter for automatic task type detection.

Provides:
- Automatic classification of prompts into task types
- Session segmentation into coherent task chunks
- LLM-based detection with fallback heuristics
"""

import logging
import re
from typing import Optional, List
from uuid import uuid4

from supernova.memory.models import TaskType, TaskSegment

logger = logging.getLogger(__name__)


# Keywords for heuristic fallback detection
TASK_KEYWORDS = {
    TaskType.DEBUGGING: [
        "bug", "error", "fix", "issue", "problem", "broken", "crash",
        "fail", "exception", "traceback", "debug", "doesn't work",
        "not working", "wrong", "incorrect", "unexpected",
    ],
    TaskType.IMPLEMENTATION: [
        "add", "create", "implement", "build", "make", "new feature",
        "develop", "write", "generate", "setup", "configure",
    ],
    TaskType.REFACTORING: [
        "refactor", "clean up", "cleanup", "improve", "optimize",
        "reorganize", "restructure", "simplify", "rename", "extract",
    ],
    TaskType.CODE_REVIEW: [
        "review", "check", "analyze", "analyse", "look at", "examine",
        "evaluate", "assess", "audit",
    ],
    TaskType.DOCUMENTATION: [
        "document", "docs", "readme", "comment", "explain", "describe",
        "docstring", "jsdoc", "annotation",
    ],
    TaskType.TESTING: [
        "test", "tests", "testing", "unit test", "integration test",
        "pytest", "jest", "spec", "coverage", "assert",
    ],
    TaskType.EXPLORATION: [
        "what is", "how does", "understand", "find", "search", "locate",
        "where", "show me", "explain", "why",
    ],
}


class TaskSegmenter:
    """
    Detects task boundaries and types within sessions.
    
    Uses heuristic keyword matching by default, with optional LLM-based
    detection for more accurate classification.
    
    Usage:
        segmenter = TaskSegmenter()
        task_type = segmenter.detect_task_type("Fix the login bug")
        # Returns: TaskType.DEBUGGING
        
        segments = segmenter.segment_session("session-1", prompts)
        # Returns: [TaskSegment(task_type=IMPLEMENTATION, ...), ...]
    """
    
    def __init__(self, use_llm: bool = False, llm_client=None):
        """
        Initialize segmenter.
        
        Args:
            use_llm: Whether to use LLM for task detection (slower but more accurate)
            llm_client: Optional LLM client for LLM-based detection
        """
        self._use_llm = use_llm
        self._llm = llm_client
    
    def detect_task_type(self, prompt: str) -> TaskType:
        """
        Classify a single prompt into a task type.
        
        Args:
            prompt: User prompt to classify
            
        Returns:
            Detected TaskType
        """
        if self._use_llm and self._llm:
            return self._detect_with_llm(prompt)
        return self._detect_with_heuristics(prompt)
    
    def _detect_with_heuristics(self, prompt: str) -> TaskType:
        """Detect task type using keyword matching."""
        prompt_lower = prompt.lower()
        
        # Score each task type by keyword matches
        scores = {}
        for task_type, keywords in TASK_KEYWORDS.items():
            score = sum(1 for kw in keywords if kw in prompt_lower)
            if score > 0:
                scores[task_type] = score
        
        if not scores:
            return TaskType.EXPLORATION  # Default fallback
        
        # Return highest scoring task type
        best_type = max(scores, key=scores.get)
        logger.debug(f"Detected task type: {best_type.value} (score: {scores[best_type]})")
        return best_type
    
    def _detect_with_llm(self, prompt: str) -> TaskType:
        """Detect task type using LLM (slower but more accurate)."""
        detection_prompt = f"""
Analyze this user prompt and classify the PRIMARY task type:

PROMPT:
{prompt}

TASK TYPES:
- IMPLEMENTATION: Writing new code, adding features, creating APIs
- DEBUGGING: Fixing bugs, investigating errors, troubleshooting
- REFACTORING: Improving code structure, cleanup, optimization
- CODE_REVIEW: Reviewing, analyzing, understanding existing code
- DOCUMENTATION: Writing docs, comments, README
- TESTING: Writing or running tests
- EXPLORATION: Reading code, exploring codebase, research

Respond with ONLY the task type (e.g., "IMPLEMENTATION").
"""
        try:
            # Assuming sync LLM call for simplicity
            response = self._llm.generate(detection_prompt)
            task_str = response.strip().upper().replace("-", "_")
            return TaskType(task_str.lower())
        except Exception as e:
            logger.warning(f"LLM detection failed: {e}, falling back to heuristics")
            return self._detect_with_heuristics(prompt)
    
    def segment_session(
        self,
        session_id: str,
        prompts: List[dict],
        min_segment_turns: int = 1,
    ) -> List[TaskSegment]:
        """
        Segment a session into coherent task chunks.
        
        Groups consecutive prompts with the same task type into segments.
        
        Args:
            session_id: Session identifier
            prompts: List of {"prompt": str, "turn": int, ...}
            min_segment_turns: Minimum turns for a segment (merge small segments)
            
        Returns:
            List of TaskSegment objects
        """
        if not prompts:
            return []
        
        segments = []
        current_segment = None
        current_prompts = []
        
        for prompt_data in prompts:
            prompt = prompt_data.get("prompt", prompt_data.get("content", ""))
            turn = prompt_data.get("turn", len(segments))
            
            task_type = self.detect_task_type(prompt)
            
            # Start new segment if task type changes
            if current_segment is None or current_segment.task_type != task_type:
                # Save previous segment
                if current_segment and current_prompts:
                    current_segment.summary = self._generate_summary(current_prompts)
                    segments.append(current_segment)
                
                # Start new segment
                current_segment = TaskSegment(
                    id=str(uuid4()),
                    session_id=session_id,
                    task_type=task_type,
                    summary="",
                    start_turn=turn,
                    end_turn=turn,
                )
                current_prompts = [prompt]
            else:
                # Continue current segment
                current_segment.end_turn = turn
                current_prompts.append(prompt)
        
        # Finalize last segment
        if current_segment and current_prompts:
            current_segment.summary = self._generate_summary(current_prompts)
            segments.append(current_segment)
        
        logger.info(f"Session {session_id}: {len(segments)} task segments detected")
        return segments
    
    def _generate_summary(self, prompts: List[str], max_length: int = 200) -> str:
        """Generate a brief summary of prompts in a segment."""
        if not prompts:
            return ""
        
        if len(prompts) == 1:
            summary = prompts[0]
        else:
            # Combine first and last prompts for context
            summary = f"{prompts[0][:100]}... ({len(prompts)} prompts)"
        
        # Truncate if too long
        if len(summary) > max_length:
            summary = summary[:max_length-3] + "..."
        
        return summary
    
    def extract_memories(
        self,
        segment: TaskSegment,
        prompts: List[dict],
        codebase_name: str,
    ) -> List[dict]:
        """
        Extract memorable patterns from a task segment.
        
        This identifies key learnings that should be persisted.
        
        Args:
            segment: TaskSegment to extract from
            prompts: Raw prompts in this segment
            codebase_name: Codebase name for context
            
        Returns:
            List of dicts with content and importance_score
        """
        memories = []
        
        for prompt_data in prompts:
            prompt = prompt_data.get("prompt", prompt_data.get("content", ""))
            
            # Simple heuristic: longer prompts with code are often more valuable
            importance = 0.5
            
            # Boost importance for code blocks
            if "```" in prompt:
                importance += 0.2
            
            # Boost for specific patterns
            if any(word in prompt.lower() for word in ["solution", "fixed", "works", "pattern"]):
                importance += 0.1
            
            memories.append({
                "content": prompt[:500],  # Truncate long prompts
                "importance_score": min(importance, 1.0),
                "task_type": segment.task_type,
                "session_id": segment.session_id,
                "task_segment_id": segment.id,
                "codebase_name": codebase_name,
            })
        
        return memories
