// Cost Savings Estimation
// LLM-based calculation of iterations saved and cost savings based on research

// Research context for the LLM
class ResearchContext {
  output_relevance_improvement float @description("Research shows specific prompts can outperform vague queries by up to 53%")
  iteration_automation_potential float @description("ML-driven optimization can automate up to 60% of prompt iterations")
  cot_performance_improvement float @description("Chain-of-Thought prompting shows 14.8% avg improvement")
  few_shot_learning_impact string @description("Few-shot prompting significantly improves first-try task completion")
}

// Session metrics for cost calculation
class SessionMetrics {
  prompt_count int @description("Number of prompts in the session")
  average_original_score float @description("Average quality score of original prompts (0.0-1.0)")
  average_enhanced_score float @description("Average quality score of enhanced prompts (0.0-1.0)")
  improvement_delta float @description("Score improvement: enhanced_score - original_score")
  average_prompt_length int @description("Average character count of prompts")
}

// Cost estimation result
class CostSavingsEstimate {
  estimated_iterations_saved int @description("Number of follow-up iterations likely avoided with better prompts")
  estimated_tokens_saved int @description("Approximate tokens saved across avoided iterations")
  estimated_cost_savings_usd float @description("Estimated $ saved (based on GPT-4 pricing ~$0.03/1K input, $0.06/1K output)")
  
  reasoning string @description("Explanation of how estimates were calculated")
  confidence string @description("low | medium | high - confidence in the estimate")
  
  iteration_breakdown IterationBreakdown
}

class IterationBreakdown {
  typical_iterations_poor_prompt int @description("How many iterations a poor prompt (score 0.3) typically needs")
  typical_iterations_good_prompt int @description("How many iterations a good prompt (score 0.9) typically needs")
  iterations_per_prompt_saved float @description("Avg iterations saved per prompt")
}

// LLM calculates cost savings based on research and session metrics
function EstimateCostSavings(
  metrics: SessionMetrics
) -> CostSavingsEstimate {
  client DefaultLLM
  prompt #"
    You are an expert in LLM economics and prompt engineering ROI.
    
    {{ ctx.output_format }}
    
    RESEARCH CONTEXT:
    Based on published research on prompt engineering effectiveness:
    
    1. ITERATION REDUCTION:
       - Specific prompts outperform vague queries in output relevance by up to 53%
       - ML-driven prompt optimization can automate up to 60% of iteration processes
       - Poor prompts (score 0.3) typically require 3-5 iterations to get desired output
       - Good prompts (score 0.9) typically succeed in 1-2 iterations
       - Chain-of-Thought prompting shows 14.8% average performance improvement
    
    2. COST FACTORS:
       - Average LLM interaction: ~1000 tokens input + ~500 tokens output
       - GPT-4 pricing: ~$0.03 per 1K input tokens, ~$0.06 per 1K output tokens
       - Average interaction cost: ~$0.06 per iteration
       - Time cost: ~2-5 minutes saved per avoided iteration
    
    SESSION METRICS:
    - Number of prompts: {{ metrics.prompt_count }}
    - Average original score: {{ metrics.average_original_score }}
    - Average enhanced score: {{ metrics.average_enhanced_score }}
    - Score improvement: {{ metrics.improvement_delta }}
    - Average prompt length: {{ metrics.average_prompt_length }} characters
    
    CALCULATE:
    1. How many iterations would poor prompts (original) typically need?
    2. How many iterations would good prompts (enhanced) typically need?
    3. Iterations saved per prompt = difference
    4. Total iterations saved = iterations_per_prompt * prompt_count
    5. Tokens saved = iterations_saved * avg_tokens_per_iteration (1500)
    6. Cost saved = tokens_saved * token_cost
    
    Be realistic and conservative in your estimates.
    Explain your reasoning clearly.
    Rate your confidence based on data quality.
  "#
}
