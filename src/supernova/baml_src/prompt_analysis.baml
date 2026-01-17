// Prompt Analysis Types and Functions
// Analyzes prompt structure, identifies issues, and provides scores

// A component of a prompt (instruction, context, etc.)
class PromptComponent {
  type "instruction" | "context" | "constraint" | "example" | "output_format" | "persona"
  content string
  line_start int?
  line_end int?
}

// Overall structure of a prompt
class PromptStructure {
  components PromptComponent[]
  has_clear_goal bool
  has_constraints bool
  has_examples bool
  has_output_format bool
  has_persona bool
  estimated_complexity "simple" | "moderate" | "complex"
}

// An issue identified in a prompt
class PromptIssue {
  severity "low" | "medium" | "high" | "critical"
  category "clarity" | "specificity" | "context" | "format" | "constraint" | "ambiguity" | "missing_info"
  description string
  suggestion string
  affected_text string?
}

// Complete analysis result
class PromptAnalysis {
  structure PromptStructure
  issues PromptIssue[]
  overall_score float @description("Quality score from 0.0 to 1.0")
  strengths string[]
  summary string
}

// Analyze a user prompt for structure and issues
function AnalyzePrompt(prompt: string) -> PromptAnalysis {
  client DefaultLLM
  prompt #"
    You are an expert prompt engineer analyzing prompts for AI assistants.
    
    Analyze the following prompt thoroughly:
    1. Break it down into structural components (instructions, context, constraints, examples, output format, persona)
    2. Identify any issues with clarity, specificity, missing context, or format
    3. Note the prompt's strengths
    4. Score the overall quality from 0.0 to 1.0
    
    {{ ctx.output_format }}
    
    PROMPT TO ANALYZE:
    ---
    {{ prompt }}
    ---
    
    Provide a comprehensive analysis.
  "#
}
