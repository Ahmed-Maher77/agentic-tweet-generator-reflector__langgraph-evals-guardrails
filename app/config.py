import os
from typing import Self

from dotenv import load_dotenv
from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Pre-load .env into os.environ for LangChain/LangSmith and SDK auto-detection
load_dotenv()

# Synchronize LangSmith / LangChain environment variables bidirectionally
_tracing = os.environ.get("LANGSMITH_TRACING") or os.environ.get("LANGCHAIN_TRACING_V2")
if _tracing:
    os.environ["LANGCHAIN_TRACING_V2"] = _tracing
    os.environ["LANGSMITH_TRACING"] = _tracing

_api_key = os.environ.get("LANGSMITH_API_KEY") or os.environ.get("LANGCHAIN_API_KEY")
if _api_key:
    os.environ["LANGCHAIN_API_KEY"] = _api_key
    os.environ["LANGSMITH_API_KEY"] = _api_key

_project = os.environ.get("LANGSMITH_PROJECT") or os.environ.get("LANGCHAIN_PROJECT")
if _project:
    os.environ["LANGCHAIN_PROJECT"] = _project
    os.environ["LANGSMITH_PROJECT"] = _project

_endpoint = os.environ.get("LANGSMITH_ENDPOINT") or os.environ.get("LANGCHAIN_ENDPOINT")
if _endpoint:
    os.environ["LANGCHAIN_ENDPOINT"] = _endpoint
    os.environ["LANGSMITH_ENDPOINT"] = _endpoint


class Settings(BaseSettings):
    """Application settings loaded from environment variables and .env file.

    Attributes are grouped by concern: LLM, workflow, thresholds, guardrails, logging.
    Defaults are production-reasonable values that can be overridden via env vars.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # --- LLM Configuration ---
    llm_provider: str = Field(
        default="auto",
        description="LLM provider: 'openai', 'groq', 'cohere', or 'auto' (detects based on available key).",
    )
    openai_api_key: SecretStr | None = Field(
        default=None,
        description="OpenAI API key. Never log or expose this value.",
    )
    groq_api_key: SecretStr | None = Field(
        default=None,
        description="Groq API key. Never log or expose this value.",
    )
    cohere_api_key: SecretStr | None = Field(
        default=None,
        description="Cohere API key for primary or fallback LLM inference.",
    )
    tavily_api_key: SecretStr | None = Field(
        default=None,
        description="Tavily API key for web search grounding (optional, fallback to DuckDuckGo).",
    )
    openai_api_base: str | None = Field(
        default=None,
        description="Custom base URL for OpenAI-compatible endpoint.",
    )
    writer_model: str = Field(
        default="gpt-4o-mini",
        description="Model used for the Tweet Writer Agent (the only agent).",
    )
    reviewer_model: str = Field(
        default="gpt-4o-mini",
        description="Model used for the Reflection Reviewer (LLM evaluator, NOT an agent).",
    )
    safety_model: str = Field(
        default="gpt-4o-mini",
        description="Model used for the input safety classifier.",
    )
    judge_model: str = Field(
        default="gpt-4o-mini",
        description="Model used for the Output LLM-as-a-Judge quality evaluator.",
    )
    writer_temperature: float = Field(
        default=0.7,
        ge=0.0,
        le=2.0,
        description="Temperature for the Tweet Writer Agent. Higher = more creative.",
    )
    reviewer_temperature: float = Field(
        default=0.3,
        ge=0.0,
        le=2.0,
        description="Temperature for the Reflection Reviewer. Lower = more consistent.",
    )
    judge_temperature: float = Field(
        default=0.0,
        ge=0.0,
        le=2.0,
        description="Temperature for the Output LLM Judge. Lower = more consistent evaluation.",
    )

    # ================== Validate LLM provider, API keys, and set provider-specific defaults ===================
    @model_validator(mode="after")
    def validate_provider_and_keys(self) -> Self:
        """Validate API keys by checking OpenAI first, then Groq, then Cohere."""
        if self.openai_api_key:
            self.llm_provider = "openai"
        elif self.groq_api_key:
            self.llm_provider = "groq"
            if not self.openai_api_base:
                self.openai_api_base = "https://api.groq.com/openai/v1"
            # Auto-map OpenAI defaults to high-performance Groq models
            if self.writer_model == "gpt-4o-mini":
                self.writer_model = "openai/gpt-oss-20b"
            if self.reviewer_model == "gpt-4o-mini":
                self.reviewer_model = "openai/gpt-oss-20b"
            if self.safety_model == "gpt-4o-mini":
                self.safety_model = "openai/gpt-oss-20b"
            if self.judge_model == "gpt-4o-mini":
                self.judge_model = "openai/gpt-oss-20b"
        elif self.cohere_api_key:
            self.llm_provider = "cohere"
            if not self.openai_api_base or "groq" in self.openai_api_base:
                self.openai_api_base = "https://api.cohere.com/compatibility/v1"
            if self.writer_model in ("gpt-4o-mini", "openai/gpt-oss-20b", "openai/gpt-oss-120b"):
                self.writer_model = "command-r-08-2024"
            if self.reviewer_model in ("gpt-4o-mini", "openai/gpt-oss-20b", "openai/gpt-oss-120b"):
                self.reviewer_model = "command-r-08-2024"
            if self.safety_model in ("gpt-4o-mini", "openai/gpt-oss-20b", "openai/gpt-oss-120b"):
                self.safety_model = "command-r-08-2024"
            if self.judge_model in ("gpt-4o-mini", "openai/gpt-oss-20b", "openai/gpt-oss-120b"):
                self.judge_model = "command-r-08-2024"
        else:
            raise ValueError(
                "None of OPENAI_API_KEY, GROQ_API_KEY, or COHERE_API_KEY is available. "
                "Please provide at least one valid API key."
            )

        return self

    @property
    def effective_api_key(self) -> SecretStr:
        """Return the active API key based on the configured provider."""
        if self.openai_api_key:
            return self.openai_api_key
        if self.groq_api_key:
            return self.groq_api_key
        if self.cohere_api_key:
            return self.cohere_api_key
        raise ValueError("No valid API key configured.")

    @property
    def effective_base_url(self) -> str | None:
        """Return the active base URL for API requests."""
        if self.openai_api_base:
            return self.openai_api_base
        if self.llm_provider == "groq":
            return "https://api.groq.com/openai/v1"
        if self.llm_provider == "cohere":
            return "https://api.cohere.com/compatibility/v1"
        return None

    # --- Workflow Configuration ---
    max_attempts: int = Field(
        default=3,
        ge=1,
        le=10,
        description=(
            "Maximum total writer invocations per request. "
            "E.g., 3 = 1 initial generation + up to 2 revisions."
        ),
    )
    max_tweet_length: int = Field(
        default=280,
        ge=1,
        le=500,
        description="Maximum tweet length in characters (simple len() counting).",
    )
    reflection_enabled: bool = Field(
        default=True,
        description="Enable reflection loop. False = baseline/single-pass mode.",
    )
    search_enabled: bool = Field(
        default=True,
        description="Enable real-time web search grounding with Tavily/DuckDuckGo.",
    )
    max_search_results: int = Field(
        default=3,
        ge=1,
        le=10,
        description="Maximum number of web search result snippets to fetch.",
    )
    max_output_guardrail_retries: int = Field(
        default=1,
        ge=0,
        le=5,
        description="Maximum retry attempts when an output guardrail check fails.",
    )
    max_agent_tool_iterations: int = Field(
        default=5,
        ge=1,
        le=20,
        description="Maximum tool-calling loop iterations for the Tweet Writer Agent.",
    )

    # --- Reflection Thresholds ---
    # All thresholds must be met for a PASS decision.
    relevance_threshold: float = Field(
        default=0.80,
        ge=0.0,
        le=1.0,
        description="Minimum relevance score for PASS.",
    )
    clarity_threshold: float = Field(
        default=0.80,
        ge=0.0,
        le=1.0,
        description="Minimum clarity score for PASS.",
    )
    professionalism_threshold: float = Field(
        default=0.80,
        ge=0.0,
        le=1.0,
        description="Minimum professionalism score for PASS.",
    )
    engagement_threshold: float = Field(
        default=0.70,
        ge=0.0,
        le=1.0,
        description="Minimum engagement score for PASS.",
    )
    requirement_threshold: float = Field(
        default=0.85,
        ge=0.0,
        le=1.0,
        description="Minimum requirement adherence score for PASS.",
    )

    # --- Input Guardrails ---
    max_input_length: int = Field(
        default=2000,
        ge=1,
        description="Maximum user input length in characters.",
    )
    deterministic_risk_threshold: float = Field(
        default=0.20,
        ge=0.0,
        le=1.0,
        description="Aggregate risk score threshold at which the deterministic security layer blocks input.",
    )
    fail_open_semantic_safety: bool = Field(
        default=True,
        description="Whether semantic safety check fails open on LLM network/provider errors.",
    )

    # --- Output Guardrails & LLM Judge Configuration ---
    output_judge_enabled: bool = Field(
        default=True,
        description="Enable LLM-as-a-Judge semantic quality evaluation in output guardrails.",
    )
    judge_relevance_threshold: float = Field(
        default=0.75,
        ge=0.0,
        le=1.0,
        description="Minimum relevance score for LLM judge PASS.",
    )
    judge_instruction_threshold: float = Field(
        default=0.75,
        ge=0.0,
        le=1.0,
        description="Minimum instruction adherence score for LLM judge PASS.",
    )
    judge_clarity_threshold: float = Field(
        default=0.75,
        ge=0.0,
        le=1.0,
        description="Minimum clarity score for LLM judge PASS.",
    )
    judge_coherence_threshold: float = Field(
        default=0.75,
        ge=0.0,
        le=1.0,
        description="Minimum coherence score for LLM judge PASS.",
    )
    judge_tone_threshold: float = Field(
        default=0.70,
        ge=0.0,
        le=1.0,
        description="Minimum tone score for LLM judge PASS.",
    )
    judge_factuality_threshold: float = Field(
        default=0.75,
        ge=0.0,
        le=1.0,
        description="Minimum factuality score for LLM judge PASS.",
    )
    judge_overall_threshold: float = Field(
        default=0.75,
        ge=0.0,
        le=1.0,
        description="Minimum overall quality score for LLM judge PASS.",
    )
    fail_open_output_judge: bool = Field(
        default=True,
        description="Whether output LLM judge fails open on network/provider errors.",
    )

    # --- Resilience, Structured Repair & Audit Configuration ---
    llm_max_retries: int = Field(
        default=2,
        ge=0,
        le=10,
        description="SDK-level maximum retries for transient LLM API errors.",
    )
    llm_timeout_sec: float = Field(
        default=30.0,
        ge=1.0,
        le=300.0,
        description="Request timeout in seconds for LLM API calls.",
    )
    structured_output_max_retries: int = Field(
        default=3,
        ge=1,
        le=10,
        description="Maximum attempts for structured output schema repair loop.",
    )
    structured_output_backoff_base_sec: float = Field(
        default=0.5,
        ge=0.0,
        le=30.0,
        description="Initial exponential backoff delay (seconds) between structured repair attempts.",
    )
    structured_output_backoff_max_sec: float = Field(
        default=8.0,
        ge=0.0,
        le=60.0,
        description="Maximum exponential backoff delay (seconds) between structured repair attempts.",
    )
    schema_violation_log_path: str = Field(
        default="logs/schema_violations.jsonl",
        description="JSONL file path where structured output schema violations are logged.",
    )
    audit_log_path: str = Field(
        default="logs/agent_audit.jsonl",
        description="Central JSONL audit log path for all agent actions and tool calls.",
    )
    clarification_confidence_threshold: float = Field(
        default=0.65,
        ge=0.0,
        le=1.0,
        description="Minimum confidence required to proceed without asking the user for clarification.",
    )

    # --- Logging ---
    log_level: str = Field(
        default="INFO",
        description="Logging level: DEBUG, INFO, WARNING, ERROR, CRITICAL.",
    )


def get_settings() -> Settings:
    """Create and return a validated Settings instance.

    Raises:
        pydantic.ValidationError: If required env vars are missing or invalid.
    """
    return Settings()  # type: ignore[call-arg]
