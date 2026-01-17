"""Core judgement engine orchestrating the full pipeline."""

import logging
from dataclasses import dataclass
from typing import Optional
from uuid import uuid4

from supernova.integrations.baml import (
    BAMLPromptProcessor,
    BestPractice,
    PromptAnalysis,
    EnhancedPrompt,
    EvaluationReport,
)
from supernova.judgement.enhancer import PromptEnhancer, EnhancerConfig
from supernova.judgement.judge import LLMJudge, JudgeConfig
from supernova.integrations.opensearch import OpenSearchClient
from supernova.backends.s3 import S3Backend

logger = logging.getLogger(__name__)


@dataclass
class EngineConfig:
    """Configuration for judgement engine."""
    
    enhancer_config: EnhancerConfig = None
    judge_config: JudgeConfig = None
    auto_persist: bool = True
    
    def __post_init__(self):
        if self.enhancer_config is None:
            self.enhancer_config = EnhancerConfig()
        if self.judge_config is None:
            self.judge_config = JudgeConfig()


@dataclass
class JudgementResult:
    """Complete result of the judgement pipeline."""
    
    id: str
    session_id: Optional[str]
    
    # Original prompt
    original_prompt: str
    
    # Analysis phase
    analysis: PromptAnalysis
    
    # Enhancement phase
    enhanced: EnhancedPrompt
    
    # Evaluation phase
    evaluation: EvaluationReport
    
    # Summary
    improved: bool
    improvement_percentage: float
    
    def to_dict(self) -> dict:
        """Convert to dictionary."""
        return {
            "id": self.id,
            "session_id": self.session_id,
            "original_prompt": self.original_prompt,
            "enhanced_prompt": self.enhanced.enhanced,
            "original_score": self.evaluation.original_score,
            "enhanced_score": self.evaluation.enhanced_score,
            "improvement_delta": self.evaluation.improvement_delta,
            "improvement_percentage": self.improvement_percentage,
            "verdict": self.evaluation.verdict,
            "improved": self.improved,
            "issues_found": len(self.analysis.issues),
            "changes_made": self.enhanced.changes_made,
            "recommendations": self.evaluation.recommendations,
        }


class JudgementEngine:
    """
    Core engine orchestrating the full prompt judgement pipeline.
    
    Pipeline:
    1. Analyze prompt structure and issues
    2. Enhance using best practices + RAG
    3. Judge original vs enhanced
    4. Persist results
    
    Supports both standalone prompt evaluation (Track A)
    and session-level evaluation (Track B).
    """
    
    def __init__(
        self,
        baml_processor: Optional[BAMLPromptProcessor] = None,
        opensearch_client: Optional[OpenSearchClient] = None,
        s3_backend: Optional[S3Backend] = None,
        config: Optional[EngineConfig] = None,
    ):
        self._config = config or EngineConfig()
        
        # Initialize components
        self._baml = baml_processor or BAMLPromptProcessor()
        self._opensearch = opensearch_client
        self._s3 = s3_backend
        
        # Initialize sub-components
        self._enhancer = PromptEnhancer(
            baml_processor=self._baml,
            config=self._config.enhancer_config,
        )
        self._judge = LLMJudge(
            baml_processor=self._baml,
            opensearch_client=self._opensearch,
            config=self._config.judge_config,
        )
    
    async def judge_prompt(
        self,
        prompt: str,
        session_id: Optional[str] = None,
        additional_practices: Optional[list[BestPractice]] = None,
    ) -> JudgementResult:
        """
        Run full judgement pipeline on a single prompt (Track A).
        
        Args:
            prompt: User prompt to evaluate.
            session_id: Optional session identifier.
            additional_practices: Extra best practices to apply.
            
        Returns:
            JudgementResult with analysis, enhancement, and evaluation.
        """
        result_id = str(uuid4())
        
        logger.info(f"Starting prompt judgement [{result_id[:8]}]")
        
        # Step 1: Analyze
        logger.debug("Step 1: Analyzing prompt")
        analysis = await self._enhancer.analyze_only(prompt)
        logger.info(f"Analysis complete: score={analysis.overall_score:.2f}, issues={len(analysis.issues)}")
        
        # Step 2: Enhance
        logger.debug("Step 2: Enhancing prompt")
        enhanced = await self._enhancer.enhance(prompt, additional_practices)
        logger.info(f"Enhancement complete: {len(enhanced.changes_made)} changes made")
        
        # Step 3: Judge
        logger.debug("Step 3: Evaluating enhancement")
        evaluation = await self._judge.evaluate(
            original=prompt,
            enhanced=enhanced.enhanced,
            session_id=session_id,
            prompt_id=result_id,
        )
        
        # Calculate improvement
        improvement_pct = (
            (evaluation.improvement_delta / evaluation.original_score * 100)
            if evaluation.original_score > 0 else 0
        )
        improved = evaluation.improvement_delta > 0
        
        result = JudgementResult(
            id=result_id,
            session_id=session_id,
            original_prompt=prompt,
            analysis=analysis,
            enhanced=enhanced,
            evaluation=evaluation,
            improved=improved,
            improvement_percentage=round(improvement_pct, 1),
        )
        
        logger.info(
            f"Judgement complete [{result_id[:8]}]: "
            f"{evaluation.original_score:.2f} → {evaluation.enhanced_score:.2f} "
            f"({improvement_pct:+.1f}%) [{evaluation.verdict}]"
        )
        
        return result
    
    async def judge_session(
        self,
        session_id: str,
    ) -> list[JudgementResult]:
        """
        Evaluate all prompts in a session (Track B).
        
        Fetches prompts from S3, processes each, and returns results.
        
        Args:
            session_id: Session identifier to evaluate.
            
        Returns:
            List of JudgementResults for all prompts in session.
        """
        if not self._s3:
            raise ValueError("S3 backend required for session evaluation")
        
        # Fetch session prompts from S3
        prompts = await self._fetch_session_prompts(session_id)
        
        if not prompts:
            logger.warning(f"No prompts found for session {session_id}")
            return []
        
        logger.info(f"Evaluating {len(prompts)} prompts from session {session_id}")
        
        results = []
        for prompt in prompts:
            result = await self.judge_prompt(prompt, session_id=session_id)
            results.append(result)
        
        # Generate session summary
        summary = self._judge.summarize_reports([r.evaluation for r in results])
        logger.info(f"Session evaluation complete: {summary}")
        
        return results
    
    async def _fetch_session_prompts(self, session_id: str) -> list[str]:
        """Fetch prompts for a session from S3."""
        # TODO: Implement S3 session prompt retrieval
        # This would search for log entries with the given session_id
        # and extract the user prompts from them
        logger.warning("Session prompt fetching not yet implemented")
        return []
    
    async def quick_judge(self, prompt: str) -> dict:
        """
        Quick judgement with minimal processing.
        
        Useful for real-time feedback during prompt writing.
        
        Args:
            prompt: Prompt to evaluate.
            
        Returns:
            Simple dict with score and quick recommendations.
        """
        analysis = await self._enhancer.analyze_only(prompt)
        
        return {
            "score": analysis.overall_score,
            "complexity": analysis.structure.estimated_complexity,
            "issues_count": len(analysis.issues),
            "top_issues": [
                {"category": i.category, "description": i.description}
                for i in analysis.issues[:3]
            ],
            "strengths": analysis.strengths[:3],
            "has_clear_goal": analysis.structure.has_clear_goal,
            "has_output_format": analysis.structure.has_output_format,
            "has_constraints": analysis.structure.has_constraints,
        }
