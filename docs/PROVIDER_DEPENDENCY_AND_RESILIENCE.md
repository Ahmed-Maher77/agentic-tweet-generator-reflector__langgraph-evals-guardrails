# Provider Dependency Risks & Resilience Configuration

## 1. Risks of Depending on a Single LLM Provider

Relying on a single LLM provider introduces four operational risks:
1. **Availability & Regional Outages**: A single provider outage or 5xx incident halts tweet generation, reflection review, and LLM-based safety/judge guardrails simultaneously.
2. **Rate Limits & Quota Exhaustion (HTTP 429)**: Burst traffic or batch evaluation runs can exhaust tokens-per-minute limits, causing cascading request failures unless retries, backoff, and secondary providers are configured.
3. **Silent Behavior & Schema Drift**: Provider-side model updates or quantization changes can alter JSON adherence or tone without code changes, breaking structured schemas (`ReviewResult`, `SafetyClassification`, `OutputJudgeEvaluation`, `ClarificationAnalysisResult`).
4. **Pricing & Deprecation Lock-In**: Model deprecation or pricing changes require immediate portability across OpenAI-compatible endpoints (`openai`, `groq`, `cohere`).

---

## 2. Current Retry, Backoff, Timeout & Fallback Settings (From Real Config)

The values below were read directly from `app/config.py` and `app/llm/client.py` via `uv run python scripts/dump_resilience_config.py` (when no live `.env` keys are set, `Settings` defaults to `openai` / `gpt-4o-mini`):

```json
{
  "primary_provider": "openai",
  "primary_base_url": "https://api.openai.com/v1",
  "models": {
    "writer": "gpt-4o-mini",
    "reviewer": "gpt-4o-mini",
    "safety": "gpt-4o-mini",
    "judge": "gpt-4o-mini"
  },
  "llm_client_resilience": {
    "sdk_max_retries": 2,
    "timeout_sec": 30.0,
    "fallback_provider": null,
    "fallback_model": null,
    "fallback_configured_in_code": true,
    "fallback_active_for_current_env": false
  },
  "structured_output_repair": {
    "max_attempts": 3,
    "backoff_strategy": "exponential",
    "backoff_base_sec": 0.5,
    "backoff_max_sec": 8.0,
    "violation_log_path": "logs/schema_violations.jsonl"
  },
  "workflow_and_guardrail_fallbacks": {
    "max_writer_attempts": 3,
    "max_output_guardrail_retries": 1,
    "max_agent_tool_iterations": 5,
    "fail_open_semantic_safety": true,
    "fail_open_output_judge": true
  },
  "search_grounding_fallback": {
    "primary": "none (no TAVILY_API_KEY)",
    "fallback": "duckduckgo",
    "max_search_results": 3
  },
  "env_has_live_key": false
}
```

### Key Takeaways & Active Mitigations
- **LLM Fallback (`app/llm/client.py`)**: `get_chat_model()` and `get_structured_model()` automatically attach Cohere (`command-r-08-2024` via `https://api.cohere.com/compatibility/v1`) using LangChain `.with_fallbacks([...])` whenever `COHERE_API_KEY` is configured and `llm_provider != "cohere"`. In the current environment (`env_has_live_key: false`), fallback is configured in code (`fallback_configured_in_code: true`) but inactive until `COHERE_API_KEY` is provided.
- **Structured Output Repair (`app/llm/repair.py`)**: All 4 structured-output call sites retry schema/parsing violations up to `structured_output_max_retries = 3` attempts with exponential backoff (`0.5s`, `1.0s`, capped at `8.0s`) and log every violation to `logs/schema_violations.jsonl`.
- **Search Fallback (`app/tools/search.py`)**: `execute_web_search()` tries Tavily first when `TAVILY_API_KEY` is set and falls back automatically to DuckDuckGo (`DDGS`).
- **Guardrail Fail-Open Defaults**: Both `fail_open_semantic_safety` and `fail_open_output_judge` default to `true` on transient transport failures, while deterministic input/output checks remain enforced offline.
