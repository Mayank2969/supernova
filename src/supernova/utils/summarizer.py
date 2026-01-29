import logging
from typing import Optional
from supernova.baml_client import b as baml
from supernova.baml_client.types import SolutionContext

logger = logging.getLogger(__name__)

class Summarizer:
    """Utility to generate high-signal solution patterns for memory units."""

    async def summarize_interaction(self, user_msg: str, assistant_resp: str) -> Optional[SolutionContext]:
        """Extract solution patterns from an interaction."""
        interaction_text = f"USER: {user_msg}\n\nASSISTANT: {assistant_resp}"
        
        try:
            # Call BAML extraction
            summary = await baml.ExtractSolutionPatterns(interaction_text)
            return summary
        except Exception as e:
            logger.error(f"Failed to extract solution patterns: {e}")
            return None

    def format_summary_for_context(self, summary: SolutionContext) -> str:
        """Format the solution context into a high-density string."""
        if not summary:
            return ""
            
        parts = [f"GOAL: {summary.goal}"]
        
        if summary.approach:
            parts.append(f"APPROACH: {summary.approach}")
            
        if summary.implementation_details:
            details = "; ".join(summary.implementation_details)
            parts.append(f"DETAILS: {details}")
            
        if summary.negative_results:
            anti_patterns = "; ".join(summary.negative_results)
            parts.append(f"AVOIDED/FAILED: {anti_patterns}")
            
        if summary.relevant_files:
            files = ", ".join(summary.relevant_files)
            parts.append(f"FILES: {files}")
            
        return " | ".join(parts)
