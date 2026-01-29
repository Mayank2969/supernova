import re
import logging
from typing import Any, Union

logger = logging.getLogger(__name__)

# Common patterns for secrets and PII
PATTERNS = {
    "api_key": r"(?:api[_-]key|auth[_-]token|secret|password|passwd|private[_-]key)(?:\s*:|\s*=)\s*['\"]?([a-zA-Z0-9_\-]{16,})['\"]?",
    "email": r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+",
    "aws_key": r"(?<![A-Z0-9])AKIA[0-9A-Z]{16}(?![A-Z0-9])",
    # AWS Secret: 40 chars, allows / and +. We exclude strings that are pure hex (likely Git SHAs)
    # This negative lookahead (?![a-f0-9]{40}) prevents matching git commits
    "aws_secret": r"(?<![a-zA-Z0-9/+=])(?![a-f0-9]{40}$)[a-zA-Z0-9/+=]{40}(?![a-zA-Z0-9/+=])",
    "github_token": r"(?<![a-zA-Z0-9])gh[p|o|u|s|r]_[a-zA-Z0-9]{36,255}",
    "generic_token": r"bearer\s+[a-zA-Z0-9_\-\.]{16,}",
}

class Scrubber:
    """Utility to redact sensitive information from text and objects."""

    def __init__(self, mask: str = "[REDACTED]"):
        self.mask = mask
        self._regexes = {name: re.compile(pattern, re.IGNORECASE) for name, pattern in PATTERNS.items()}

    def scrub_text(self, text: str) -> str:
        """Redact secrets and PII from a string."""
        if not text or not isinstance(text, str):
            return text
        
        scrubbed = text
        for name, regex in self._regexes.items():
            # For complex patterns with groups, we want to keep the label but mask the value
            if name == "api_key":
                def replace_key(match):
                    # match.group(0) is the whole thing (e.g., api_key: "value")
                    # We want to replace the value part
                    full = match.group(0)
                    val = match.group(1)
                    return full.replace(val, self.mask)
                scrubbed = regex.sub(replace_key, scrubbed)
            else:
                scrubbed = regex.sub(self.mask, scrubbed)
        
        return scrubbed

    def scrub_object(self, obj: Any, _depth: int = 0) -> Any:
        """Recursively scrub sensitive info from dicts, lists, etc."""
        # Safety: recursion depth limit
        if _depth > 50:
            return self.mask
            
        if isinstance(obj, dict):
            # Check for simple cycle (reuse of same dict ID not supported in simple JSON, 
            # but we protect against infinite recursion depth)
            return {k: self.scrub_object(v, _depth + 1) for k, v in obj.items()}
        elif isinstance(obj, list):
            return [self.scrub_object(item, _depth + 1) for item in obj]
        elif isinstance(obj, str):
            return self.scrub_text(obj)
        else:
            return obj

# Singleton instance
_scrubber = Scrubber()

def scrub(data: Any) -> Any:
    """Redact sensitive info from any data structure."""
    return _scrubber.scrub_object(data)
