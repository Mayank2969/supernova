"""LLM Judge for comparing original vs enhanced prompts."""

import logging
from dataclasses import dataclass
from typing import Optional

from supernova.integrations.baml import (
    BAMLPromptProcessor,
    EvaluationReport,
)
from supernova.integrations.opensearch import OpenSearchClient, EvaluationDocument

logger = logging.getLogger(__name__)


@dataclass 
class JudgeConfig:
    """Configuration for LLM Judge."""
    
    persist_evaluations: bool = True
    min_improvement_threshold: float = 0.05  # 5% improvement
    evaluation_categories: list[str] = None
    
    def __post_init__(self):
        if self.evaluation_categories is None:
            self.evaluation_categories = [
                "clarity",
                "specificity", 
                "actionability",
                "context_completeness",
                "constraint_definition",
            ]


class LLMJudge:
    """
    Compares original vs enhanced prompts using LLM evaluation.
    
    Responsibilities:
    - Evaluate prompts on multiple categories
    - Score and compare versions
    - Determine verdict (improved, unchanged, degraded)
    - Persist evaluation reports to OpenSearch
    """
    
    def __init__(
        self,
        baml_processor: Optional[BAMLPromptProcessor] = None,
        opensearch_client: Optional[OpenSearchClient] = None,
        config: Optional[JudgeConfig] = None,
    ):
        self._baml = baml_processor or BAMLPromptProcessor()
        self._opensearch = opensearch_client
        self._config = config or JudgeConfig()
    
    async def evaluate(
        self,
        original: str,
        enhanced: str,
        session_id: Optional[str] = None,
        prompt_id: Optional[str] = None,
    ) -> EvaluationReport:
        """
        Evaluate original vs enhanced prompt.
        
        Args:
            original: Original prompt.
            enhanced: Enhanced prompt.
            session_id: Optional session identifier.
            prompt_id: Optional prompt identifier.
            
        Returns:
            EvaluationReport with scores, categories, and verdict.
        """
        # Use BAML to run the evaluation
        report = await self._baml.judge(original, enhanced)
        
        logger.info(
            f"Evaluation: {report.original_score:.2f} → {report.enhanced_score:.2f} "
            f"(Δ{report.improvement_delta:+.2f}) [{report.verdict}]"
        )
        
        # Persist if configured
        if self._config.persist_evaluations and self._opensearch:
            await self._persist_evaluation(
                report=report,
                original=original,
                enhanced=enhanced,
                session_id=session_id,
                prompt_id=prompt_id,
            )
        
        return report
    
    async def batch_evaluate(
        self,
        prompt_pairs: list[tuple[str, str]],
        session_id: Optional[str] = None,
    ) -> list[EvaluationReport]:
        """
        Evaluate multiple prompt pairs.
        
        Args:
            prompt_pairs: List of (original, enhanced) tuples.
            session_id: Optional session identifier.
            
        Returns:
            List of EvaluationReports.
        """
        reports = []
        
        for i, (original, enhanced) in enumerate(prompt_pairs):
            report = await self.evaluate(
                original=original,
                enhanced=enhanced,
                session_id=session_id,
                prompt_id=f"prompt_{i}",
            )
            reports.append(report)
        
        return reports
    
    def summarize_reports(
        self,
        reports: list[EvaluationReport],
    ) -> dict:
        """
        Summarize multiple evaluation reports.
        
        Args:
            reports: List of evaluation reports.
            
        Returns:
            Summary dict with averages and counts.
        """
        if not reports:
            return {"count": 0}
        
        avg_original = sum(r.original_score for r in reports) / len(reports)
        avg_enhanced = sum(r.enhanced_score for r in reports) / len(reports)
        avg_improvement = sum(r.improvement_delta for r in reports) / len(reports)
        
        verdicts = {}
        for r in reports:
            verdicts[r.verdict] = verdicts.get(r.verdict, 0) + 1
        
        return {
            "count": len(reports),
            "avg_original_score": round(avg_original, 3),
            "avg_enhanced_score": round(avg_enhanced, 3),
            "avg_improvement": round(avg_improvement, 3),
            "verdict_counts": verdicts,
            "improved_count": verdicts.get("improved", 0) + verdicts.get("significantly_improved", 0),
            "success_rate": (
                (verdicts.get("improved", 0) + verdicts.get("significantly_improved", 0) + verdicts.get("slightly_improved", 0))
                / len(reports)
            ),
        }
    
    async def _persist_evaluation(
        self,
        report: EvaluationReport,
        original: str,
        enhanced: str,
        session_id: Optional[str],
        prompt_id: Optional[str],
    ) -> None:
        """Persist evaluation to OpenSearch."""
        doc = EvaluationDocument(
            session_id=session_id or "",
            prompt_id=prompt_id or "",
            original_prompt=original,
            enhanced_prompt=enhanced,
            score_original=report.original_score,
            score_enhanced=report.enhanced_score,
            improvement_delta=report.improvement_delta,
            categories={cs.category: cs.score for cs in report.categories},
            recommendations=report.recommendations,
            verdict=report.verdict,
        )
        
        try:
            doc_id = await self._opensearch.index_evaluation(doc)
            logger.debug(f"Persisted evaluation: {doc_id}")
        except Exception as e:
            logger.error(f"Failed to persist evaluation: {e}")


class JudgeWithFeedback:
    """
    Extended judge that provides actionable feedback.
    
    In addition to scoring, provides specific suggestions
    for further improvement.
    """
    
    def __init__(self, judge: LLMJudge):
        self._judge = judge
    
    async def evaluate_with_feedback(
        self,
        original: str,
        enhanced: str,
    ) -> tuple[EvaluationReport, list[str]]:
        """
        Evaluate and provide additional feedback.
        
        Returns:
            Tuple of (report, actionable_feedback).
        """
        report = await self._judge.evaluate(original, enhanced)
        
        # Generate actionable feedback from report
        feedback = self._generate_feedback(report)
        
        return report, feedback
    
    def _generate_feedback(self, report: EvaluationReport) -> list[str]:
        """Generate actionable feedback from evaluation."""
        feedback = []
        
        # Check for low-scoring categories
        for cat in report.categories:
            if cat.score < 0.6:
                feedback.append(
                    f"Category '{cat.category}' scored low ({cat.score:.2f}). "
                    f"Reason: {cat.reasoning}"
                )
        
        # Add recommendations
        feedback.extend(report.recommendations)
        
        # Add warnings for potential issues
        if report.potential_issues:
            feedback.append("⚠️ Potential issues introduced:")
            feedback.extend(f"  - {issue}" for issue in report.potential_issues)
        
        return feedback
