"""BAML integration for structured prompt processing."""

import logging
from dataclasses import dataclass
from typing import Optional, Any

logger = logging.getLogger(__name__)


@dataclass
class BAMLConfig:
    """Configuration for BAML integration."""
    
    default_client: str = "DefaultLLM"
    timeout_seconds: int = 60
    retry_enabled: bool = True


# Type stubs for when BAML client is not generated yet
# These will be replaced by actual imports after running `baml-cli generate`

@dataclass
class PromptComponent:
    """Component of a prompt."""
    type: str  # instruction, context, constraint, example, output_format, persona
    content: str
    line_start: Optional[int] = None
    line_end: Optional[int] = None


@dataclass
class PromptStructure:
    """Overall structure of a prompt."""
    components: list[PromptComponent]
    has_clear_goal: bool = False
    has_constraints: bool = False
    has_examples: bool = False
    has_output_format: bool = False
    has_persona: bool = False
    estimated_complexity: str = "moderate"


@dataclass
class PromptIssue:
    """An issue identified in a prompt."""
    severity: str  # low, medium, high, critical
    category: str  # clarity, specificity, context, format, constraint
    description: str
    suggestion: str
    affected_text: Optional[str] = None


@dataclass
class PromptAnalysis:
    """Complete analysis result."""
    structure: PromptStructure
    issues: list[PromptIssue]
    overall_score: float
    strengths: list[str]
    summary: str


@dataclass
class BestPractice:
    """A best practice for prompt engineering."""
    id: str
    title: str
    description: str
    example: Optional[str] = None
    source: Optional[str] = None


@dataclass
class EnhancedPrompt:
    """Result of prompt enhancement."""
    original: str
    enhanced: str
    changes_made: list[str]
    reasoning: str
    practices_applied: list[str]
    estimated_improvement: float = 0.0


@dataclass
class CategoryScore:
    """Score for a specific evaluation category."""
    category: str
    score: float
    reasoning: str
    original_evidence: Optional[str] = None
    enhanced_evidence: Optional[str] = None


@dataclass
class EvaluationReport:
    """Complete evaluation report."""
    original_score: float
    enhanced_score: float
    improvement_delta: float
    categories: list[CategoryScore]
    key_improvements: list[str]
    potential_issues: list[str]
    recommendations: list[str]
    verdict: str  # significantly_improved, improved, unchanged, degraded
    summary: str


class BAMLPromptProcessor:
    """
    Processes prompts using BAML for structured analysis and enhancement.
    
    Uses baml-py library for type-safe LLM interactions with
    schema-aligned parsing (SAP) for reliable structured outputs.
    
    Note: After installing baml-py and running `baml-cli generate`,
    replace the stub types with actual BAML-generated types.
    """
    
    def __init__(self, config: Optional[BAMLConfig] = None):
        self._config = config or BAMLConfig()
        self._client = None
        self._initialized = False
    
    def _ensure_client(self) -> None:
        """Lazy-load BAML client."""
        if self._initialized:
            return
        
        try:
            # Try to import generated BAML client
            from baml_client import b
            self._client = b
            self._initialized = True
            logger.info("BAML client initialized")
        except ImportError:
            logger.warning(
                "BAML client not found. Run 'baml-cli generate' to create it. "
                "Using stub implementations."
            )
            self._initialized = True
    
    async def analyze(self, prompt: str) -> PromptAnalysis:
        """
        Analyze prompt structure and identify issues.
        
        Args:
            prompt: User prompt to analyze.
            
        Returns:
            PromptAnalysis with structure, issues, and score.
        """
        self._ensure_client()
        
        if self._client:
            result = await self._client.AnalyzePrompt(prompt)
            return self._convert_analysis(result)
        else:
            # Stub implementation
            return self._stub_analyze(prompt)
    
    async def enhance(
        self,
        prompt: str,
        analysis: PromptAnalysis,
        best_practices: list[BestPractice],
    ) -> EnhancedPrompt:
        """
        Enhance prompt using analysis and best practices.
        
        Args:
            prompt: Original prompt.
            analysis: Analysis results.
            best_practices: Best practices to apply.
            
        Returns:
            EnhancedPrompt with improved version.
        """
        self._ensure_client()
        
        if self._client:
            result = await self._client.EnhancePrompt(
                prompt=prompt,
                analysis=analysis,
                best_practices=best_practices,
            )
            return self._convert_enhanced(result)
        else:
            return self._stub_enhance(prompt)
    
    async def judge(
        self,
        original: str,
        enhanced: str,
    ) -> EvaluationReport:
        """
        Compare original vs enhanced prompts.
        
        Args:
            original: Original prompt.
            enhanced: Enhanced prompt.
            
        Returns:
            EvaluationReport with scores and verdict.
        """
        self._ensure_client()
        
        if self._client:
            result = await self._client.JudgePrompts(
                original=original,
                enhanced=enhanced,
            )
            return self._convert_report(result)
        else:
            return self._stub_judge(original, enhanced)
    
    async def full_pipeline(
        self,
        prompt: str,
        best_practices: list[BestPractice],
    ) -> tuple[PromptAnalysis, EnhancedPrompt, EvaluationReport]:
        """
        Full pipeline: analyze → enhance → judge.
        
        Args:
            prompt: Original prompt.
            best_practices: Best practices to apply.
            
        Returns:
            Tuple of (analysis, enhanced, report).
        """
        # Step 1: Analyze
        analysis = await self.analyze(prompt)
        
        # Step 2: Enhance
        enhanced = await self.enhance(prompt, analysis, best_practices)
        
        # Step 3: Judge
        report = await self.judge(prompt, enhanced.enhanced)
        
        return analysis, enhanced, report
    
    # Conversion methods (for BAML-generated types to our types)
    def _convert_analysis(self, result: Any) -> PromptAnalysis:
        """Convert BAML analysis result to our type."""
        # When using real BAML client, convert the generated types
        return result  # BAML types are compatible
    
    def _convert_enhanced(self, result: Any) -> EnhancedPrompt:
        """Convert BAML enhanced result to our type."""
        return result
    
    def _convert_report(self, result: Any) -> EvaluationReport:
        """Convert BAML report result to our type."""
        return result
    
    # Stub implementations (used when BAML client not available)
    def _stub_analyze(self, prompt: str) -> PromptAnalysis:
        """Stub analysis for testing without BAML."""
        return PromptAnalysis(
            structure=PromptStructure(
                components=[PromptComponent(type="instruction", content=prompt)],
                has_clear_goal=True,
                estimated_complexity="moderate",
            ),
            issues=[],
            overall_score=0.7,
            strengths=["Contains clear instructions"],
            summary="Stub analysis - run baml-cli generate for real analysis",
        )
    
    def _stub_enhance(self, prompt: str) -> EnhancedPrompt:
        """Stub enhancement for testing without BAML."""
        return EnhancedPrompt(
            original=prompt,
            enhanced=prompt,  # No actual enhancement in stub
            changes_made=["Stub - no changes made"],
            reasoning="BAML client not available",
            practices_applied=[],
            estimated_improvement=0.0,
        )
    
    def _stub_judge(
        self,
        original: str,
        enhanced: str,
    ) -> EvaluationReport:
        """Stub judgement for testing without BAML."""
        return EvaluationReport(
            original_score=0.7,
            enhanced_score=0.7,
            improvement_delta=0.0,
            categories=[],
            key_improvements=[],
            potential_issues=[],
            recommendations=["Run baml-cli generate for real evaluation"],
            verdict="unchanged",
            summary="Stub evaluation - BAML client not available",
        )


class BAMLStreamingProcessor:
    """Streaming processor for partial results during long operations."""
    
    def __init__(self, config: Optional[BAMLConfig] = None):
        self._config = config or BAMLConfig()
        self._client = None
    
    def _ensure_client(self) -> None:
        """Lazy-load BAML client."""
        try:
            from baml_client import b
            self._client = b
        except ImportError:
            logger.warning("BAML client not found for streaming")
    
    async def analyze_streaming(self, prompt: str):
        """
        Stream partial analysis results.
        
        Yields partial PromptAnalysis objects as they're generated.
        """
        self._ensure_client()
        
        if self._client:
            stream = self._client.stream.AnalyzePrompt(prompt)
            async for partial in stream:
                yield partial
            # Final response available via stream.get_final_response() after iteration
        else:
            # Stub: just yield empty
            yield None
    
    async def enhance_streaming(
        self,
        prompt: str,
        analysis: PromptAnalysis,
        best_practices: list[BestPractice],
    ):
        """
        Stream partial enhancement results.
        
        Yields partial EnhancedPrompt objects as they're generated.
        """
        self._ensure_client()
        
        if self._client:
            stream = self._client.stream.EnhancePrompt(
                prompt=prompt,
                analysis=analysis,
                best_practices=best_practices,
            )
            async for partial in stream:
                yield partial
            # Final response available via stream.get_final_response() after iteration
        else:
            yield None
