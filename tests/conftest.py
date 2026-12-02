"""Shared pytest fixtures for the AI Tweet Generator test suite.

All LLM calls are mocked by default. Tests requiring real LLM calls
must be marked with @pytest.mark.llm and are excluded from default runs.
"""


from pathlib import Path

import pytest

from app.config import Settings


@pytest.fixture(autouse=True)
def _set_test_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Ensure tests never use real API keys by setting dummy keys and isolate log paths."""
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-fake-key-for-testing-only")
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("COHERE_API_KEY", raising=False)
    monkeypatch.setenv("TAVILY_API_KEY", "tvly-fake-key-for-testing-only")
    monkeypatch.setenv("DEEPEVAL_TELEMETRY_OPT_OUT", "YES")
    monkeypatch.setenv("SCHEMA_VIOLATION_LOG_PATH", str(tmp_path / "schema_violations.jsonl"))
    monkeypatch.setenv("AUDIT_LOG_PATH", str(tmp_path / "agent_audit.jsonl"))


@pytest.fixture()
def test_settings(tmp_path: Path) -> Settings:
    """Create a Settings instance with test-safe defaults.

    Uses the dummy API key set by _set_test_env.
    """
    return Settings(
        _env_file=None,
        openai_api_key="sk-test-fake-key-for-testing-only",  # type: ignore[arg-type]
        writer_model="gpt-4o-mini",
        reviewer_model="gpt-4o-mini",
        safety_model="gpt-4o-mini",
        judge_model="gpt-4o-mini",
        writer_temperature=0.7,
        reviewer_temperature=0.3,
        max_attempts=3,
        max_tweet_length=280,
        reflection_enabled=True,
        relevance_threshold=0.80,
        clarity_threshold=0.80,
        professionalism_threshold=0.80,
        engagement_threshold=0.70,
        requirement_threshold=0.85,
        max_input_length=2000,
        structured_output_max_retries=3,
        structured_output_backoff_base_sec=0.0,
        structured_output_backoff_max_sec=0.0,
        schema_violation_log_path=str(tmp_path / "schema_violations.jsonl"),
        audit_log_path=str(tmp_path / "agent_audit.jsonl"),
        log_level="DEBUG",
    )
