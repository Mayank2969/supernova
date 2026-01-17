// Supernova LLM Client Definitions
// These define which LLM providers to use for prompt analysis and judgement

client<llm> GeminiFlash {
  provider google-ai
  options {
    model "gemini-2.0-flash"
    api_key env.GEMINI_API_KEY
  }
}

client<llm> GPT4oMini {
  provider openai
  options {
    model "gpt-4o-mini"
    api_key env.OPENAI_API_KEY
  }
}

// Fallback strategy: try Gemini first, then GPT-4o-mini
client<llm> DefaultLLM {
  provider fallback
  options {
    strategy [GeminiFlash, GPT4oMini]
  }
}

// Retry policy for resilience
retry_policy DefaultRetry {
  max_retries 3
  strategy {
    type exponential_backoff
    delay_ms 1000
    multiplier 2
  }
}
