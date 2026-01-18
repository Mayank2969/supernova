# 12-Factor Agents Best Practices for RAG

This file contains the core principles from the 12-Factor Agents framework
for use in prompt enhancement and RAG-based recommendations.

Source: https://github.com/humanlayer/12-factor-agents

---

## Factor 1: Natural Language → Tool (API) Calls

**Core Principle:** The primary pattern for agent building is converting natural language into structured tool calls.

**Best Practices:**
- Structure agent tasks as natural language → structured output (JSON/function calls)
- Define clear interfaces for what actions the agent can take
- Example: Converting "create a payment link for $750 to Terri" into a structured Stripe API call
- Allow agents to reason about tasks before executing through defined interfaces
- Use schemas to validate tool call outputs

**Prompt Enhancement Tips:**
- Be explicit about what actions/tools are available
- Define expected output format for each action
- Include examples of natural language → tool call mappings

---

## Factor 2: Own Your Prompts

**Core Principle:** Avoid "black-box" frameworks that hide prompts. You should have direct control over the prompts being sent to the LLM.

**Best Practices:**
- Never use frameworks that abstract away prompt construction
- Maintain full visibility into what's being sent to the LLM
- Version control your prompts
- Iterate and optimize prompts based on real-world feedback
- Log all prompts for debugging and analysis

**Prompt Enhancement Tips:**
- Make prompts explicit and readable
- Avoid hidden prompt manipulation
- Document prompt structure and rationale
- Test prompts systematically

---

## Factor 3: Own Your Context Window

**Core Principle:** "Everything is context engineering." LLMs are stateless; their performance depends entirely on the input provided (prompts, RAG results, tool outputs, and history).

**Best Practices:**
- Actively manage what goes into the context window
- Prioritize relevant information
- Trim irrelevant history to avoid context pollution
- Use RAG strategically to inject relevant knowledge
- Consider context window limits when designing agents

**Prompt Enhancement Tips:**
- Include all necessary context upfront
- Remove redundant or irrelevant information
- Structure context hierarchically (most important first)
- Use summaries for long conversations
- Be explicit about what context the LLM should consider

---

## Factor 4: Tools Are Just Structured Output

**Core Principle:** Tool use is essentially an LLM generating structured output (like JSON) that maps to a function. You don't necessarily need complex "tool" APIs if you can simply prompt the model to return the correct structure.

**Best Practices:**
- Think of tools as structured output schemas
- Define clear JSON schemas for tool responses
- Validate tool outputs before execution
- Keep tool interfaces simple and predictable
- Use type hints and validation

**Prompt Enhancement Tips:**
- Define explicit output schemas in prompts
- Include JSON/schema examples in prompts
- Specify required fields and their types
- Add validation rules to prompts

---

## Factor 5: Unify Execution State and Memory

**Core Principle:** Simplify agent architecture by avoiding separate abstractions for "execution state" (status, next step) and "business state" (message history). Treat them as a single unified state.

**Best Practices:**
- Keep state simple and unified
- Avoid complex state machines when possible
- Message history IS state
- Persist state in a single, queryable format
- Design for state recovery and replay

**Prompt Enhancement Tips:**
- Include current state clearly in prompts
- Avoid ambiguity about what the agent knows
- Structure prompts to build on previous context naturally
- Make state transitions explicit

---

## Factor 6: Launch-Pause-Resume

**Core Principle:** Agents are programs that should be easy to launch via simple APIs and capable of being paused for long-running operations.

**Best Practices:**
- Design agents to be stateless/resumable
- Support async operations gracefully
- Handle long-running tasks with checkpoints
- Allow human-in-the-loop interventions
- Build for interruption and continuation

**Prompt Enhancement Tips:**
- Structure tasks as discrete, completable steps
- Define clear completion criteria for each step
- Allow for pause points in complex workflows
- Include context recovery instructions

---

## Factor 7: Contact Humans with Tool Calls

**Core Principle:** When agents need human input, they should request it through structured tool calls, not vague requests.

**Best Practices:**
- Define explicit "ask_human" or "request_approval" tools
- Structure human requests with clear questions
- Provide context for human decisions
- Handle human responses as tool results

---

## Factor 8: Compact Error Messages

**Core Principle:** Error messages should be concise and actionable, not stack traces or verbose logs.

**Best Practices:**
- Summarize errors for the LLM
- Include actionable recovery suggestions
- Don't pollute context with full stack traces
- Categorize errors by severity and recoverability

---

## Factor 9: Own Your Response Filter

**Core Principle:** Control how agent responses are filtered and presented to users.

**Best Practices:**
- Don't rely on LLM providers for content filtering
- Apply appropriate filters for your use case
- Log filtered content for review
- Balance safety with functionality

---

## Factor 10: Small, Focused Agents

**Core Principle:** Build small, focused agents rather than one large agent that does everything.

**Best Practices:**
- Single responsibility principle for agents
- Compose agents for complex tasks
- Keep agent prompts focused
- Define clear agent boundaries

**Prompt Enhancement Tips:**
- Focus prompts on specific tasks
- Avoid overloading prompts with multiple responsibilities
- Define clear scope for each prompt

---

## Factor 11: Trigger from Anywhere

**Core Principle:** Agents should be triggerable from any interface (API, webhook, CLI, etc.).

**Best Practices:**
- Design agents with clean interfaces
- Support multiple trigger mechanisms
- Standardize input/output formats
- Enable integration with various systems

---

## Factor 12: Make Stateful by Default

**Core Principle:** Build agents to maintain state across interactions for better context and personalization.

**Best Practices:**
- Persist conversation history
- Track user preferences and context
- Enable agents to learn from past interactions
- Design for long-running relationships

---

## Summary: Key Prompt Engineering Principles

Based on the 12-factor agents philosophy, here are the core prompt enhancement rules:

1. **Be Specific**: Define exactly what you want, with examples
2. **Own Your Context**: Include all necessary information upfront
3. **Structure Output**: Specify expected response format (JSON, etc.)
4. **Define Constraints**: List what the LLM should and shouldn't do
5. **Include Examples**: Show input → output mappings
6. **Provide Persona**: Define the role the LLM should take
7. **Chunk Complexity**: Break complex tasks into steps
8. **State Explicitly**: Make all implicit assumptions explicit
9. **Format Clearly**: Use markdown, headers, bullet points
10. **Test Iteratively**: Refine prompts based on results
