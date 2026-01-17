// Prompt Enhancement Types and Functions
// Enhances prompts using best practices and analysis

// A best practice for prompt engineering
class BestPractice {
  id string
  title string
  description string
  example string?
  source string? @description("e.g., '12-factor-agents', 'openai-guide'")
}

// Result of prompt enhancement
class EnhancedPrompt {
  original string
  enhanced string
  changes_made string[]
  reasoning string
  practices_applied string[]
  estimated_improvement float @description("Estimated improvement from 0.0 to 1.0")
}

// Enhance a prompt using analysis and best practices
function EnhancePrompt(
  prompt: string,
  analysis: PromptAnalysis,
  best_practices: BestPractice[]
) -> EnhancedPrompt {
  client DefaultLLM
  prompt #"
    You are an expert prompt engineer. Your task is to enhance the following prompt
    using the provided analysis and best practices.
    
    {{ ctx.output_format }}
    
    ORIGINAL PROMPT:
    ---
    {{ prompt }}
    ---
    
    ANALYSIS RESULTS:
    - Overall Score: {{ analysis.overall_score }}
    - Complexity: {{ analysis.structure.estimated_complexity }}
    - Issues Found:
    {% for issue in analysis.issues %}
      - [{{ issue.severity | upper }}] {{ issue.category }}: {{ issue.description }}
        Suggestion: {{ issue.suggestion }}
    {% endfor %}
    
    BEST PRACTICES TO APPLY:
    {% for practice in best_practices %}
      - {{ practice.title }}: {{ practice.description }}
        {% if practice.example %}Example: {{ practice.example }}{% endif %}
    {% endfor %}
    
    Create an enhanced version that:
    1. Addresses all identified issues
    2. Applies relevant best practices
    3. Maintains the original intent completely
    4. Is clearer, more specific, and more actionable
    5. Includes any missing components (constraints, examples, output format)
    
    Document each change you make and explain your reasoning.
  "#
}

// Quick enhancement without full analysis (for real-time use)
function QuickEnhance(prompt: string) -> EnhancedPrompt {
  client DefaultLLM
  prompt #"
    You are an expert prompt engineer. Quickly improve this prompt while
    maintaining its original intent.
    
    {{ ctx.output_format }}
    
    PROMPT:
    {{ prompt }}
    
    Apply these principles:
    - Be specific and clear
    - Add constraints if missing
    - Specify output format if unclear
    - Remove ambiguity
  "#
}
