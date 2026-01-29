"""Cross-session prompt enhancement with relevance filtering.

Provides:
- CrossSessionConfig: Configuration for enhancement
- CrossSessionEnhancer: Relevance-filtered enhancement
- CrossSessionComparison: Comparison results
- CrossSessionComparisonPipeline: Full comparison workflow
"""

import logging
from dataclasses import dataclass, field
from typing import Optional, List, TYPE_CHECKING

from supernova.integrations.baml import (
    BAMLPromptProcessor,
    PromptAnalysis,
    EnhancedPrompt,
    BestPractice,
    EvaluationReport,
)

if TYPE_CHECKING:
    from supernova.memory import SemanticMemory

logger = logging.getLogger(__name__)


@dataclass
class CrossSessionConfig:
    """Configuration for cross-session enhancement."""
    
    relevance_threshold: float = 0.6      # Min similarity to include
    max_context_items: int = 5            # Max memories to include
    include_graph_context: bool = True    # Use Neo4j relationships
    include_task_type_filter: bool = True # Filter by detected task type
    context_format: str = "structured"    # How to format context: structured, inline


@dataclass
class CrossSessionComparison:
    """Comparison results for original vs cross-session enhanced."""
    
    original_prompt: str
    enhanced_prompt: str
    cross_session_enhanced_prompt: str
    
    original_score: float
    enhanced_score: float
    cross_session_score: float
    
    context_used: List[dict] = field(default_factory=list)      # What was included
    context_filtered: List[dict] = field(default_factory=list)  # What was excluded
    
    @property
    def improvement_basic(self) -> float:
        """Improvement from basic enhancement."""
        return self.enhanced_score - self.original_score
    
    @property
    def improvement_cross_session(self) -> float:
        """Improvement from cross-session enhancement."""
        return self.cross_session_score - self.original_score
    
    @property
    def cross_session_vs_basic(self) -> float:
        """Difference between cross-session and basic enhancement."""
        return self.cross_session_score - self.enhanced_score


class CrossSessionEnhancer:
    """
    Enhances prompts using relevance-filtered cross-session context.
    
    Unlike basic enhance_with_memory(), this:
    1. Applies relevance threshold filtering
    2. Uses graph relationships for context discovery
    3. Produces focused context (removes unrelated info)
    4. Returns transparency about what was included/filtered
    """
    
    def __init__(
        self,
        baml_processor: Optional[BAMLPromptProcessor] = None,
        config: Optional[CrossSessionConfig] = None,
    ):
        self._baml = baml_processor or BAMLPromptProcessor()
        self._config = config or CrossSessionConfig()
    
    async def enhance(
        self,
        prompt: str,
        session_id: str,
        codebase_name: str,
        memory: "SemanticMemory",
        config: Optional[CrossSessionConfig] = None,
    ) -> tuple[EnhancedPrompt, dict]:
        """
        Enhance prompt with relevance-filtered cross-session context.
        
        Args:
            prompt: Original prompt to enhance
            session_id: Current session ID (excluded from retrieval)
            codebase_name: Codebase name for filtering
            memory: SemanticMemory instance
            config: Override default config
            
        Returns:
            Tuple of (EnhancedPrompt, context_info)
            context_info has 'included' and 'filtered' lists
        """
        cfg = config or self._config
        
        logger.info(f"[CROSS_SESSION] Starting enhancement for session {session_id}")
        
        # Step 1: Retrieve memories with relevance filtering
        retrieval_result = memory.retrieve_with_relevance(
            query=prompt,
            session_id=session_id,
            codebase=codebase_name,
            relevance_threshold=cfg.relevance_threshold,
            top_k=cfg.max_context_items,
            include_graph_context=cfg.include_graph_context,
        )
        
        included = retrieval_result["included"]
        filtered = retrieval_result["filtered"]
        
        logger.info(
            f"[CROSS_SESSION] Retrieval: {len(included)} included, "
            f"{len(filtered)} filtered"
        )
        
        # Step 2: Format context for enhancement
        context_text = self._format_context(included, cfg)
        
        # Step 3: Create practices from high-relevance memories
        memory_practices = self._memories_to_practices(included)
        
        # Step 4: Augment prompt with context
        if context_text:
            augmented_prompt = (
                f"## Relevant Context from Past Sessions\n\n"
                f"{context_text}\n\n"
                f"---\n\n"
                f"## Current Request\n\n"
                f"{prompt}"
            )
        else:
            augmented_prompt = prompt
            logger.info("[CROSS_SESSION] No relevant context found above threshold")
        
        # Step 5: Analyze and enhance
        analysis = await self._baml.analyze(augmented_prompt)
        enhanced = await self._baml.enhance(
            augmented_prompt, 
            analysis, 
            memory_practices
        )
        
        context_info = {
            "included": included,
            "filtered": filtered,
            "threshold": cfg.relevance_threshold,
            "context_length": len(context_text),
        }
        
        logger.info(
            f"[CROSS_SESSION] Enhancement complete, "
            f"context: {len(context_text)} chars"
        )
        
        return enhanced, context_info
    
    def _format_context(
        self, 
        memories: List[dict], 
        config: CrossSessionConfig
    ) -> str:
        """Format retrieved memories as context text."""
        if not memories:
            return ""
        
        if config.context_format == "structured":
            lines = []
            for i, mem in enumerate(memories[:config.max_context_items], 1):
                content = mem.get("content", "")[:300]
                relevance = mem.get("relevance_score", 0)
                task_type = mem.get("metadata", {}).get("task_type", "unknown")
                
                lines.append(
                    f"### Pattern {i} (relevance: {relevance:.0%}, type: {task_type})\n"
                    f"{content}"
                )
            return "\n\n".join(lines)
        else:
            # Inline format
            items = []
            for mem in memories[:config.max_context_items]:
                content = mem.get("content", "")[:200]
                items.append(f"- {content}")
            return "\n".join(items)
    
    def _memories_to_practices(self, memories: List[dict]) -> List[BestPractice]:
        """Convert high-relevance memories to BestPractice objects."""
        practices = []
        for mem in memories[:3]:  # Top 3 most relevant
            content = mem.get("content", "")
            task_type = mem.get("metadata", {}).get("task_type", "unknown")
            relevance = mem.get("relevance_score", 0)
            
            practices.append(BestPractice(
                id=f"cross-session-{mem.get('id', 'unknown')[:8]}",
                title=f"Pattern from {task_type} (relevance: {relevance:.0%})",
                description=content[:300],
                example="",
                source="cross-session-memory",
            ))
        return practices


class CrossSessionComparisonPipeline:
    """
    Pipeline to compare original vs enhanced vs cross-session enhanced prompts.
    
    Provides a complete workflow for evaluating the effectiveness
    of cross-session context in prompt enhancement.
    """
    
    def __init__(
        self,
        baml_processor: Optional[BAMLPromptProcessor] = None,
        config: Optional[CrossSessionConfig] = None,
    ):
        self._baml = baml_processor or BAMLPromptProcessor()
        self._config = config or CrossSessionConfig()
        self._cross_enhancer = CrossSessionEnhancer(
            baml_processor=self._baml,
            config=self._config,
        )
    
    async def compare(
        self,
        prompt: str,
        session_id: str,
        codebase_name: str,
        memory: "SemanticMemory",
    ) -> CrossSessionComparison:
        """
        Run full comparison pipeline.
        
        Steps:
        1. Analyze original prompt
        2. Enhance with basic enhancer (no cross-session)
        3. Enhance with cross-session context
        4. Judge all three versions
        5. Return comparison results
        
        Args:
            prompt: Original prompt to compare
            session_id: Current session ID
            codebase_name: Codebase name
            memory: SemanticMemory instance
            
        Returns:
            CrossSessionComparison with all scores and context
        """
        logger.info(f"[COMPARE] Starting comparison pipeline for session {session_id}")
        
        # Step 1: Analyze original
        original_analysis = await self._baml.analyze(prompt)
        original_score = original_analysis.overall_score
        logger.info(f"[COMPARE] Original score: {original_score:.2f}")
        
        # Step 2: Basic enhancement (no cross-session context)
        basic_enhanced = await self._baml.enhance(prompt, original_analysis, [])
        basic_analysis = await self._baml.analyze(basic_enhanced.enhanced)
        basic_score = basic_analysis.overall_score
        logger.info(f"[COMPARE] Basic enhanced score: {basic_score:.2f}")
        
        # Step 3: Cross-session enhancement
        cross_enhanced, context_info = await self._cross_enhancer.enhance(
            prompt=prompt,
            session_id=session_id,
            codebase_name=codebase_name,
            memory=memory,
        )
        cross_analysis = await self._baml.analyze(cross_enhanced.enhanced)
        cross_score = cross_analysis.overall_score
        logger.info(f"[COMPARE] Cross-session enhanced score: {cross_score:.2f}")
        
        # Step 4: Build comparison result
        comparison = CrossSessionComparison(
            original_prompt=prompt,
            enhanced_prompt=basic_enhanced.enhanced,
            cross_session_enhanced_prompt=cross_enhanced.enhanced,
            original_score=original_score,
            enhanced_score=basic_score,
            cross_session_score=cross_score,
            context_used=context_info.get("included", []),
            context_filtered=context_info.get("filtered", []),
        )
        
        logger.info(
            f"[COMPARE] Complete: "
            f"original={original_score:.2f} → "
            f"basic={basic_score:.2f} (+{comparison.improvement_basic:+.2f}) → "
            f"cross={cross_score:.2f} (+{comparison.improvement_cross_session:+.2f})"
        )
        
        return comparison
