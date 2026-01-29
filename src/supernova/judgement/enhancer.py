"""Prompt enhancement with RAG and best practices."""

import logging
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from supernova.integrations.baml import (
    BAMLPromptProcessor,
    PromptAnalysis,
    EnhancedPrompt,
    BestPractice,
)

logger = logging.getLogger(__name__)


# Comprehensive best practices from 12-Factor Agents
# Source: https://github.com/humanlayer/12-factor-agents
DEFAULT_BEST_PRACTICES: list[BestPractice] = [
    # Factor 1: Natural Language → Tool Calls
    BestPractice(
        id="define-actions",
        title="Define Available Actions",
        description="Be explicit about what actions/tools are available. Structure tasks as natural language → structured output.",
        example="Available actions: search_database, create_record, send_email. Respond with JSON: {'action': 'action_name', 'params': {...}}",
        source="12-factor-agents/factor-1",
    ),
    # Factor 2: Own Your Prompts
    BestPractice(
        id="explicit-prompts",
        title="Make Prompts Explicit",
        description="Make prompts explicit and readable. Avoid hidden prompt manipulation. Document structure and rationale.",
        example="# Task Definition\nYour goal is to...\n# Constraints\nDo not...\n# Output Format\nReturn JSON with...",
        source="12-factor-agents/factor-2",
    ),
    # Factor 3: Own Your Context Window
    BestPractice(
        id="context-engineering",
        title="Context Engineering",
        description="Include all necessary context upfront. Remove redundant info. Structure hierarchically (most important first).",
        example="## Context\n- Project: E-commerce platform\n- Language: Python 3.11\n- Framework: FastAPI\n\n## Your Task\n...",
        source="12-factor-agents/factor-3",
    ),
    # Factor 4: Tools Are Structured Output
    BestPractice(
        id="output-schema",
        title="Define Output Schema",
        description="Specify explicit output schemas in prompts. Include JSON/schema examples with required fields and types.",
        example="Respond with this exact JSON structure:\n```json\n{\"result\": string, \"confidence\": float, \"sources\": [string]}\n```",
        source="12-factor-agents/factor-4",
    ),
    # Factor 5: Unify State
    BestPractice(
        id="explicit-state",
        title="Make State Explicit",
        description="Include current state clearly in prompts. Avoid ambiguity about what the model knows.",
        example="Current state: User has selected 3 items, total: $150. Previous step: Added discount code 'SAVE10'.",
        source="12-factor-agents/factor-5",
    ),
    # Factor 6: Launch-Pause-Resume
    BestPractice(
        id="discrete-steps",
        title="Define Discrete Steps",
        description="Structure tasks as discrete, completable steps. Define clear completion criteria for each.",
        example="Step 1: Analyze requirements (complete when you list all requirements)\nStep 2: Design solution (complete when you have architecture diagram)",
        source="12-factor-agents/factor-6",
    ),
    # Factor 10: Small, Focused Agents
    BestPractice(
        id="focused-scope",
        title="Keep Scope Focused",
        description="Focus prompts on specific tasks. Avoid overloading with multiple responsibilities.",
        example="Your ONLY task is to validate the user input. Do not process it, transform it, or store it.",
        source="12-factor-agents/factor-10",
    ),
    # Core Prompt Engineering
    BestPractice(
        id="clear-goal",
        title="Clear Goal Definition",
        description="Every prompt should have a clearly stated goal or objective at the beginning.",
        example="Your task is to analyze the following code and identify potential security vulnerabilities.",
        source="prompt-engineering",
    ),
    BestPractice(
        id="output-format",
        title="Explicit Output Format",
        description="Specify the exact format you want the response in (JSON, markdown, numbered list, etc.).",
        example="Respond with a JSON object containing 'vulnerabilities' (array) and 'severity' (string).",
        source="prompt-engineering",
    ),
    BestPractice(
        id="constraints",
        title="Define Constraints",
        description="List any constraints, limitations, or boundaries for the response.",
        example="Keep your response under 500 words. Focus only on security issues, not style.",
        source="prompt-engineering",
    ),
    BestPractice(
        id="examples",
        title="Provide Examples",
        description="Include one or more examples of desired input/output pairs when helpful.",
        example="Example: Input: 'eval(user_input)' → Output: {'vulnerability': 'code injection', 'severity': 'critical'}",
        source="few-shot-prompting",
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


def load_practices_from_knowledge_file(filepath: Path) -> list[BestPractice]:
    """
    Load additional best practices from a knowledge markdown file.
    
    Parses the 12-factor agents knowledge file and extracts
    practices from the "Prompt Enhancement Tips" sections.
    """
    if not filepath.exists():
        logger.warning(f"Knowledge file not found: {filepath}")
        return []
    
    content = filepath.read_text()
    practices = []
    
    # Find all "Prompt Enhancement Tips:" sections
    tips_pattern = r'\*\*Prompt Enhancement Tips:\*\*\n((?:- .+\n)+)'
    matches = re.findall(tips_pattern, content)
    
    for i, tips_block in enumerate(matches):
        tips = [line.strip('- \n') for line in tips_block.strip().split('\n') if line.strip()]
        for j, tip in enumerate(tips):
            if tip:
                practices.append(BestPractice(
                    id=f"rag-tip-{i}-{j}",
                    title=tip[:50] + "..." if len(tip) > 50 else tip,
                    description=tip,
                    example="",
                    source="12-factor-agents-rag",
                ))
    
    logger.info(f"Loaded {len(practices)} practices from {filepath}")
    return practices


class RAGRetriever:
    """Simple file-based RAG retriever for best practices."""
    
    def __init__(self, knowledge_dir: Optional[Path] = None):
        if knowledge_dir is None:
            # Default to package knowledge directory
            knowledge_dir = Path(__file__).parent.parent / "knowledge"
        self._knowledge_dir = knowledge_dir
        self._practices: list[BestPractice] = []
        self._loaded = False
    
    def _load(self):
        """Load all knowledge files."""
        if self._loaded:
            return
        
        # Load 12-factor agents knowledge
        twelve_factor_path = self._knowledge_dir / "12_factor_agents.md"
        self._practices.extend(load_practices_from_knowledge_file(twelve_factor_path))
        
        # Load any other .md files in knowledge dir
        if self._knowledge_dir.exists():
            for md_file in self._knowledge_dir.glob("*.md"):
                if md_file.name != "12_factor_agents.md":
                    self._practices.extend(load_practices_from_knowledge_file(md_file))
        
        self._loaded = True
    
    def retrieve(self, prompt: str, top_k: int = 5) -> list[BestPractice]:
        """
        Retrieve relevant practices for a prompt.
        
        Currently uses simple keyword matching.
        TODO: Implement vector similarity with embeddings.
        """
        self._load()
        
        if not self._practices:
            return []
        
        # Simple keyword scoring
        prompt_lower = prompt.lower()
        scored = []
        
        for practice in self._practices:
            score = 0
            text = f"{practice.title} {practice.description}".lower()
            
            # Count word overlaps
            for word in prompt_lower.split():
                if len(word) > 3 and word in text:
                    score += 1
            
            if score > 0:
                scored.append((score, practice))
        
        # Return top_k by score
        scored.sort(key=lambda x: x[0], reverse=True)
        return [p for _, p in scored[:top_k]]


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
    2. Retrieve relevant best practices (default + RAG from 12-factor-agents)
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
        self._rag_retriever = RAGRetriever() if self._config.use_rag else None
    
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
        import time
        
        logger.info(f"[ENHANCER] Starting enhance() for prompt ({len(prompt)} chars)")
        
        # Step 1: Analyze the prompt
        step_start = time.time()
        logger.info(f"[ENHANCER] Step 1: Calling _baml.analyze()...")
        try:
            analysis = await self._baml.analyze(prompt)
            logger.info(f"[ENHANCER] Step 1: ✓ Analysis complete in {time.time() - step_start:.2f}s, score={analysis.overall_score}")
        except Exception as e:
            logger.error(f"[ENHANCER] Step 1: ✗ Analysis FAILED: {type(e).__name__}: {e}")
            raise
        
        # Delegate to enhance_with_analysis
        return await self.enhance_with_analysis(prompt, analysis, additional_practices)
    
    async def enhance_with_analysis(
        self,
        prompt: str,
        analysis: PromptAnalysis,
        additional_practices: Optional[list[BestPractice]] = None,
    ) -> EnhancedPrompt:
        """
        Enhance a prompt using a pre-computed analysis.
        
        This avoids redundant BAML calls when analysis was already done.
        
        Args:
            prompt: Original prompt to enhance.
            analysis: Pre-computed analysis of the prompt.
            additional_practices: Extra best practices to apply.
            
        Returns:
            EnhancedPrompt with improved version.
        """
        import time
        
        logger.info(f"[ENHANCER] enhance_with_analysis() for prompt ({len(prompt)} chars)")
        
        # Step 1: Gather best practices
        step_start = time.time()
        logger.info(f"[ENHANCER] Gathering best practices...")
        try:
            best_practices = self._get_practices(prompt, additional_practices)
            logger.info(f"[ENHANCER] ✓ Got {len(best_practices)} practices in {time.time() - step_start:.2f}s")
        except Exception as e:
            logger.error(f"[ENHANCER] ✗ Getting practices FAILED: {type(e).__name__}: {e}")
            raise
        
        # Step 2: Enhance using BAML
        step_start = time.time()
        logger.info(f"[ENHANCER] Calling _baml.enhance() with {len(best_practices)} practices...")
        try:
            enhanced = await self._baml.enhance(prompt, analysis, best_practices)
            logger.info(f"[ENHANCER] ✓ Enhanced in {time.time() - step_start:.2f}s, result={len(enhanced.enhanced)} chars")
        except Exception as e:
            logger.error(f"[ENHANCER] ✗ Enhancement FAILED: {type(e).__name__}: {e}")
            import traceback
            logger.error(f"[ENHANCER] Traceback:\n{traceback.format_exc()}")
            raise
        
        logger.info(f"[ENHANCER] enhance_with_analysis() complete!")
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
        """Get relevant best practices for the prompt using RAG."""
        practices: list[BestPractice] = []
        
        # Add default practices (14 from 12-factor agents)
        if self._config.include_default_practices:
            practices.extend(DEFAULT_BEST_PRACTICES)
        
        # Add RAG-retrieved practices from knowledge files
        if self._config.use_rag and self._rag_retriever:
            rag_practices = self._rag_retriever.retrieve(
                prompt, 
                top_k=self._config.rag_top_k
            )
            practices.extend(rag_practices)
            if rag_practices:
                logger.debug(f"RAG retrieved {len(rag_practices)} additional practices")
        
        # Add user-provided practices
        if additional:
            practices.extend(additional)
        
        return practices
    
    # ==================== Cross-Session Memory Integration ====================
    
    async def enhance_with_memory(
        self,
        prompt: str,
        session_id: str,
        codebase_name: str,
        memory: "SemanticMemory",
    ) -> EnhancedPrompt:
        """
        Enhance prompt using cross-session memory.
        
        Retrieves relevant past patterns based on:
        - Detected task type (implementation, debugging, etc.)
        - Same codebase
        - Excluding current session (to get cross-session context)
        
        Args:
            prompt: Original prompt to enhance.
            session_id: Current session ID (will be excluded from memory search).
            codebase_name: Codebase name for filtering.
            memory: SemanticMemory instance.
            
        Returns:
            EnhancedPrompt with cross-session context applied.
        """
        from supernova.memory.segmenter import TaskSegmenter
        from supernova.memory.models import TaskType
        
        logger.info(f"[ENHANCER] enhance_with_memory() for session {session_id}")
        
        # Step 1: Detect task type for this prompt
        segmenter = TaskSegmenter()
        task_type = segmenter.detect_task_type(prompt)
        logger.info(f"[ENHANCER] Detected task type: {task_type.value}")
        
        # Step 2: Retrieve relevant memories from past sessions
        memories = memory.retrieve(
            query=prompt,
            task_type=task_type,
            codebase=codebase_name,
            exclude_session=session_id,
            top_k=5,
        )
        logger.info(f"[ENHANCER] Retrieved {len(memories)} memories from past sessions")
        
        # Step 3: Format memories as additional context
        memory_context = self._format_memories_as_context(memories)
        
        # Step 4: Create practices from memories
        memory_practices = self._memories_to_practices(memories)
        
        # Step 5: Enhance with both practices and memory context
        if memory_context:
            # Prepend memory context to prompt
            augmented_prompt = f"{memory_context}\n\n---\n\n{prompt}"
            logger.debug(f"[ENHANCER] Augmented prompt with {len(memory_context)} chars of context")
        else:
            augmented_prompt = prompt
        
        # Use standard enhance with memory-derived practices
        return await self.enhance(augmented_prompt, additional_practices=memory_practices)
    
    def _format_memories_as_context(self, memories: list[dict]) -> str:
        """Format retrieved memories as context for enhancement."""
        if not memories:
            return ""
        
        lines = ["## Relevant Patterns from Past Sessions:\n"]
        for i, mem in enumerate(memories[:5], 1):
            content = mem.get("content", "")[:200]
            similarity = mem.get("similarity", 0)
            task_type = mem.get("metadata", {}).get("task_type", "unknown")
            lines.append(f"{i}. [{task_type}] {content} (relevance: {similarity:.0%})")
        
        return "\n".join(lines)
    
    def _memories_to_practices(self, memories: list[dict]) -> list[BestPractice]:
        """Convert memories to BestPractice objects for enhancement."""
        practices = []
        for mem in memories[:3]:  # Top 3 most relevant
            content = mem.get("content", "")
            task_type = mem.get("metadata", {}).get("task_type", "unknown")
            practices.append(BestPractice(
                id=f"memory-{mem.get('id', 'unknown')[:8]}",
                title=f"Past {task_type} pattern",
                description=content[:300],
                example="",
                source="cross-session-memory",
            ))
        return practices


# Import for type hints (avoid circular import)
from supernova.integrations.baml import PromptStructure

# Type hint import for SemanticMemory (avoid circular import)
from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from supernova.memory import SemanticMemory
