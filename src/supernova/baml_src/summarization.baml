// Solution Pattern Extraction for Agentic Memory
// Extracts high-signal technical details, avoiding generic summaries.

class SolutionContext {
  goal string @description("The specific technical goal (1 sentence)")
  
  approach string @description("The architectural pattern or specific library method used")
  
  implementation_details string[] @description("Specific function names, config flags, or critical logic handling details")
  
  negative_results string[] @description("Approaches that were tried and failed, or rejected (Anti-patterns)")
  
  outcome "success" | "partial_success" | "failure"
  
  relevant_files string[]
}

function ExtractSolutionPatterns(interaction: string) -> SolutionContext {
  client DefaultLLM
  prompt #"
    You are a Senior Staff Engineer extracting technical knowledge from a pair programming session.
    
    Do NOT summarize the conversation generically (e.g., "User asked for X, AI provided Y").
    Instead, EXTRACT the specific technical solution patterns and lessons learned.
    
    Focus on:
    1. The exact approach taken (e.g., "Used ThreadPoolExecutor with max_workers=5").
    2. Specific implementation details (e.g., "Handled TimeoutError by retrying once").
    3. What NOT to do (e.g., "Avoided ProcessPool due to pickling error").
    
    {{ ctx.output_format }}
    
    INTERACTION LOG:
    ---
    {{ interaction }}
    ---
    
    Extract high-signal technical details only.
  "#
}
