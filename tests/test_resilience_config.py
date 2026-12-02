"""Tests for S38-P1 resilience config summary reading from real Settings."""

from app.config import Settings
from app.llm.client import get_resilience_config_summary


def test_resilience_summary_reads_real_settings(test_settings: Settings) -> None:
    summary = get_resilience_config_summary(test_settings)
    assert summary["primary_provider"] == "openai"
    assert summary["llm_client_resilience"]["sdk_max_retries"] == test_settings.llm_max_retries
    assert summary["llm_client_resilience"]["timeout_sec"] == test_settings.llm_timeout_sec
    assert summary["structured_output_repair"]["max_attempts"] == test_settings.structured_output_max_retries
    assert (
        summary["structured_output_repair"]["backoff_base_sec"]
        == test_settings.structured_output_backoff_base_sec
    )
    assert (
        summary["structured_output_repair"]["backoff_max_sec"]
        == test_settings.structured_output_backoff_max_sec
    )
    assert (
        summary["workflow_and_guardrail_fallbacks"]["max_output_guardrail_retries"]
        == test_settings.max_output_guardrail_retries
    )
    assert summary["search_grounding_fallback"]["fallback"] == "duckduckgo"


def test_resilience_summary_reflects_cohere_fallback(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    cfg = Settings(
        _env_file=None,
        groq_api_key="gsk-test-key",  # type: ignore[arg-type]
        cohere_api_key="cohere-test-key",  # type: ignore[arg-type]
    )
    summary = get_resilience_config_summary(cfg)
    assert summary["primary_provider"] == "groq"
    assert summary["llm_client_resilience"]["fallback_provider"] == "cohere"
    assert summary["llm_client_resilience"]["fallback_model"] == "command-r-08-2024"
    assert summary["llm_client_resilience"]["fallback_active_for_current_env"] is True
