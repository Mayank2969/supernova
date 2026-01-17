"""Prompt enhancement with RAG and best practices."""

import logging
from dataclasses import dataclass
from typing import Optional

from supernova.integrations.baml import (
    BAMLPromptProcessor,
    PromptAnalysis,
    EnhancedPrompt,
    BestPractice,
)

logger = logging.getLogger(__name__)


# Default best practices from 12-factor agents and prompt engineering guides
DEFAULT_BEST_PRACTICES: list[BestPractice] = [
    BestPractice(
        id="clear-goal",
        title="Clear Goal Definition",
        description="Every prompt should have a clearly stated goal or objective at the beginning.",
        example="Your task is to analyze the following code and identify potential security vulnerabilities.",
        source="12-factor-agents",
    ),
    BestPractice(
        id="output-format",
        title="Explicit Output Format",
        description="Specify the exact format you want the response in (JSON, markdown, numbered list, etc.).",
        example="Respond with a JSON object containing 'vulnerabilities' (array) and 'severity' (string).",
        source="openai-guide",
    ),
    BestPractice(
        id="constraints",
        title="Define Constraints",
        description="List any constraints, limitations, or boundaries for the response.",
        example="Keep your response under 500 words. Focus only on security issues, not style.",
        source="12-factor-agents",
    ),
    BestPractice(
        id="examples",
        title="Provide Examples",
        description="Include one or more examples of desired input/output pairs when helpful.",
        example="Example: Input: 'eval(user_input)' → Output: {'vulnerability': 'code injection', 'severity': 'critical'}",
        source="few-shot-prompting",
    ),
    BestPractice(
        id="context",
        title="Sufficient Context",
        description="Provide all necessary background information the model needs to complete the task.",
        example="This code is part of a Python web application using Flask. The user_input comes from a form.",
        source="prompt-engineering",
    ),
    BestPractice(
        id="persona",
        title="Appropriate Persona",
        description="Define who the model should act as when relevant to the task.",
        example="You are a senior security engineer with 10 years of experience in web application security.",
        source="role-prompting",
    ),
    BestPractice(
        id="step-by-step",
        title="Step-by-Step Instructions",
        description="Break complex tasks into numbered steps for better execution.",
        example="1. Read the code. 2. Identify vulnerabilities. 3. Rate severity. 4. Suggest fixes.",
        source="chain-of-thought",
    ),
    BestPractice(
        id="negative-examples",
        title="What NOT to Do",
        description="Explicitly state what the model should avoid or not include.",
        example="Do NOT include general coding style suggestions. Focus ONLY on security.",
        source="prompt-engineering",
    ),
]


@dataclass
class EnhancerConfig:
    """Configuration for prompt enhancer."""
    
    use_rag: bool = True
    rag_top_k: int = 5
    include_default_practices: bool = True


class PromptEnhancer:
    """
    Enhances prompts using RAG and best practices.
    
    Flow:
    1. Analyze prompt structure and issues
    2. Retrieve relevant best practices (default + RAG)
    3. Apply LLM reasoning to enhance
    4. Return enhanced prompt with reasoning
    """
    
    def __init__(
        self,
        baml_processor: Optional[BAMLPromptProcessor] = None,
        config: Optional[EnhancerConfig] = None,
    ):
        self._baml = baml_processor or BAMLPromptProcessor()
        self._config = config or EnhancerConfig()
        self._rag_retriever = None  # TODO: Implement RAG retriever
    
    async def enhance(
        self,
        prompt: str,
        additional_practices: Optional[list[BestPractice]] = None,
    ) -> EnhancedPrompt:
        """
        Enhance a prompt.
        
        Args:
            prompt: Original prompt to enhance.
            additional_practices: Extra best practices to apply.
            
        Returns:
            EnhancedPrompt with improved version.
        """
        # Step 1: Analyze the prompt
        analysis = await self._baml.analyze(prompt)
        logger.debug(f"Prompt analysis score: {analysis.overall_score}")
        
        # Step 2: Gather best practices
        best_practices = self._get_practices(prompt, additional_practices)
        logger.debug(f"Applying {len(best_practices)} best practices")
        
        # Step 3: Enhance using BAML
        enhanced = await self._baml.enhance(prompt, analysis, best_practices)
        
        return enhanced
    
    async def analyze_only(self, prompt: str) -> PromptAnalysis:
        """
        Analyze a prompt without enhancing.
        
        Args:
            prompt: Prompt to analyze.
            
        Returns:
            PromptAnalysis with structure, issues, and score.
        """
        return await self._baml.analyze(prompt)
    
    async def quick_enhance(self, prompt: str) -> EnhancedPrompt:
        """
        Quick enhancement without full analysis.
        
        Uses a streamlined prompt for faster processing.
        
        Args:
            prompt: Prompt to enhance.
            
        Returns:
            EnhancedPrompt.
        """
        # For quick enhancement, use minimal practices
        practices = [
            p for p in DEFAULT_BEST_PRACTICES
            if p.id in ("clear-goal", "output-format", "constraints")
        ]
        
        analysis = PromptAnalysis(
            structure=PromptStructure(components=[], has_clear_goal=True),
            issues=[],
            overall_score=0.5,
            strengths=[],
            summary="Quick analysis",
        )
        
        return await self._baml.enhance(prompt, analysis, practices)
    
    def _get_practices(
        self,
        prompt: str,
        additional: Optional[list[BestPractice]] = None,
    ) -> list[BestPractice]:
        """Get relevant best practices for the prompt."""
        practices: list[BestPractice] = []
        
        # Add default practices
        if self._config.include_default_practices:
            practices.extend(DEFAULT_BEST_PRACTICES)
        
        # Add RAG-retrieved practices
        if self._config.use_rag and self._rag_retriever:
            # TODO: Implement RAG retrieval
            # rag_practices = await self._rag_retriever.retrieve(prompt, top_k=self._config.rag_top_k)
            # practices.extend(rag_practices)
            pass
        
        # Add user-provided practices
        if additional:
            practices.extend(additional)
        
        return practices


# Import for type hints (avoid circular import)
from supernova.integrations.baml import PromptStructure
