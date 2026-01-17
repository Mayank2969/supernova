// Evaluation Types and Functions
// LLM Judge for comparing original vs enhanced prompts

// Score for a specific evaluation category
class CategoryScore {
  category "clarity" | "specificity" | "actionability" | "context_completeness" | "constraint_definition"
  score float @description("Score from 0.0 to 1.0")
  reasoning string
  original_evidence string? @description("Quote from original prompt")
  enhanced_evidence string? @description("Quote from enhanced prompt")
}

// Complete evaluation report
class EvaluationReport {
  original_score float @description("Overall score for original prompt (0.0 to 1.0)")
  enhanced_score float @description("Overall score for enhanced prompt (0.0 to 1.0)")
  improvement_delta float @description("Difference: enhanced_score - original_score")
  
  categories CategoryScore[]
  
  key_improvements string[] @description("Most significant improvements made")
  potential_issues string[] @description("Any issues introduced by enhancement")
  recommendations string[] @description("Further improvements that could be made")
  
  verdict "significantly_improved" | "improved" | "slightly_improved" | "unchanged" | "degraded"
  summary string
}

// Judge and compare original vs enhanced prompts
function JudgePrompts(
  original: string,
  enhanced: string
) -> EvaluationReport {
  client DefaultLLM
  prompt #"
    You are an impartial and expert LLM prompt judge. Your task is to objectively
    compare and evaluate two versions of the same prompt.
    
    {{ ctx.output_format }}
    
    ORIGINAL PROMPT:
    ---
    {{ original }}
    ---
    
    ENHANCED PROMPT:
    ---
    {{ enhanced }}
    ---
    
    Evaluate both prompts on these categories (score each from 0.0 to 1.0):
    
    1. CLARITY: How clear and unambiguous is the prompt?
       - Are instructions easy to understand?
       - Is there potential for misinterpretation?
    
    2. SPECIFICITY: How specific are the instructions?
       - Are requirements well-defined?
       - Are edge cases addressed?
    
    3. ACTIONABILITY: How actionable is the prompt?
       - Can an AI immediately understand what to do?
       - Is there a clear task or goal?
    
    4. CONTEXT_COMPLETENESS: Is sufficient context provided?
       - Is background information adequate?
       - Are relevant constraints mentioned?
    
    5. CONSTRAINT_DEFINITION: Are constraints well-defined?
       - Are limitations clearly stated?
       - Is output format specified?
    
    For each category:
    - Score both prompts
    - Provide reasoning with evidence
    
    Then determine:
    - Overall scores for each prompt
    - The improvement delta
    - Key improvements and any potential issues
    - Final verdict on the enhancement quality
    
    Be thorough and objective in your evaluation.
  "#
}

// Session-level evaluation for multiple prompts
class SessionEvaluationReport {
  session_id string
  prompt_count int
  
  average_original_score float
  average_enhanced_score float
  average_improvement float
  
  best_improvement EvaluationReport?
  worst_result EvaluationReport?
  
  patterns_identified string[]
  session_recommendations string[]
  overall_verdict string
}

// Evaluate all prompts in a session
function EvaluateSession(
  session_id: string,
  evaluations: EvaluationReport[]
) -> SessionEvaluationReport {
  client DefaultLLM
  prompt #"
    You are analyzing a collection of prompt evaluations from a single session.
    
    {{ ctx.output_format }}
    
    SESSION ID: {{ session_id }}
    NUMBER OF EVALUATIONS: {{ evaluations | length }}
    
    INDIVIDUAL EVALUATIONS:
    {% for eval in evaluations %}
    ---
    Evaluation {{ loop.index }}:
    - Original Score: {{ eval.original_score }}
    - Enhanced Score: {{ eval.enhanced_score }}
    - Improvement: {{ eval.improvement_delta }}
    - Verdict: {{ eval.verdict }}
    - Summary: {{ eval.summary }}
    {% endfor %}
    ---
    
    Analyze the session:
    1. Calculate average scores and improvements
    2. Identify the best and worst results
    3. Look for patterns across prompts
    4. Provide session-level recommendations
    5. Give an overall verdict on prompt quality trends
  "#
}
