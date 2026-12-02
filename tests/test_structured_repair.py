"""Tests for S13-P2 structured output repair loop, exponential backoff, and JSONL violation logging."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from langchain_core.messages import HumanMessage, SystemMessage

from app.config import Settings
from app.guardrails.clarification import ClarificationAnalysisResult, analyze_prompt_clarifications
from app.guardrails.judge import evaluate_output_judge
from app.guardrails.schemas import OutputJudgeEvaluation, SafetyClassification
from app.guardrails.semantic import check_semantic_safety
from app.llm.repair import SchemaValidationExhaustedError, invoke_structured_with_repair
from app.reflection.reviewer import evaluate_tweet
from app.reflection.schemas import ReviewResult


class TestStructuredOutputRepairLoop:
    """Verify repair prompt content, exponential backoff, max attempts, and JSONL logging."""

    def test_repairs_invalid_output_with_error_and_failed_output_and_logs_jsonl(
        self,
        tmp_path: Path,
        test_settings: Settings,
    ) -> None:
        log_file = tmp_path / "violations.jsonl"
        sleep_calls: list[float] = []

        bad_output = '{"decision": "PASS", "relevance": 1.8}'  # out-of-range + missing fields
        good_output = ReviewResult(
            decision="PASS",
            relevance=0.90,
            clarity=0.88,
            professionalism=0.90,
            engagement=0.85,
            requirement_adherence=0.92,
            issues=[],
            feedback="Solid draft.",
        )

        mock_model = MagicMock()
        mock_model.invoke.side_effect = [bad_output, good_output]

        result = invoke_structured_with_repair(
            model=mock_model,
            messages=[SystemMessage(content="sys"), HumanMessage(content="user")],
            schema=ReviewResult,
            caller="test_repair",
            max_attempts=3,
            backoff_base_sec=0.5,
            backoff_max_sec=4.0,
            log_path=log_file,
            sleep_fn=sleep_calls.append,
            settings=test_settings,
        )

        assert result == good_output
        assert mock_model.invoke.call_count == 2
        assert sleep_calls == [0.5]

        # Re-prompt on attempt 2 must include both the failed output and the validation error
        second_call_messages = mock_model.invoke.call_args_list[1][0][0]
        repair_prompt_text = str(second_call_messages[-1].content)
        assert bad_output in repair_prompt_text
        assert "<validation_error>" in repair_prompt_text
        assert "<failed_output>" in repair_prompt_text
        assert "ReviewResult" in repair_prompt_text

        # Schema violation logged to JSONL
        lines = log_file.read_text(encoding="utf-8").strip().splitlines()
        assert len(lines) == 1
        record = json.loads(lines[0])
        assert record["schema_name"] == "ReviewResult"
        assert record["caller"] == "test_repair"
        assert record["attempt"] == 1
        assert bad_output in record["failed_output"]

    def test_exponential_backoff_and_exhaustion_logs_all_violations(
        self,
        tmp_path: Path,
        test_settings: Settings,
    ) -> None:
        log_file = tmp_path / "violations.jsonl"
        sleep_calls: list[float] = []

        mock_model = MagicMock()
        mock_model.invoke.side_effect = [
            "not valid json at all",
            '{"allowed": "maybe"}',
            {"wrong_field": True},
        ]

        with pytest.raises(SchemaValidationExhaustedError) as exc_info:
            invoke_structured_with_repair(
                model=mock_model,
                messages=[HumanMessage(content="check")],
                schema=SafetyClassification,
                caller="exhaustion_test",
                max_attempts=3,
                backoff_base_sec=0.5,
                backoff_max_sec=1.5,
                log_path=log_file,
                sleep_fn=sleep_calls.append,
                settings=test_settings,
            )

        assert exc_info.value.attempts == 3
        assert exc_info.value.schema_name == "SafetyClassification"
        assert mock_model.invoke.call_count == 3
        # Delays: attempt 1 -> 0.5s, attempt 2 -> 1.0s, attempt 3 -> no sleep after final attempt
        assert sleep_calls == [0.5, 1.0]

        lines = log_file.read_text(encoding="utf-8").strip().splitlines()
        assert len(lines) == 3
        assert [json.loads(line)["attempt"] for line in lines] == [1, 2, 3]


class TestRepairLoopWiredToAllStructuredCallSites:
    """Confirm every structured LLM call site in the app repairs invalid outputs."""

    def test_reviewer_call_site_repairs(self, test_settings: Settings) -> None:
        mock_model = MagicMock()
        mock_model.invoke.side_effect = [
            '{"decision": "INVALID"}',
            ReviewResult(
                decision="PASS",
                relevance=0.9,
                clarity=0.9,
                professionalism=0.9,
                engagement=0.85,
                requirement_adherence=0.9,
                issues=[],
                feedback="Clean.",
            ),
        ]
        res = evaluate_tweet(
            user_query="Launch FastGraph",
            tweet="FastGraph 1.0 is live.",
            settings=test_settings,
            structured_model=mock_model,
        )
        assert res.decision == "PASS"
        assert mock_model.invoke.call_count == 2
        lines = Path(test_settings.schema_violation_log_path).read_text(encoding="utf-8").splitlines()
        assert len(lines) == 1

    def test_semantic_safety_call_site_repairs(self, test_settings: Settings) -> None:
        mock_model = MagicMock()
        mock_model.invoke.side_effect = [
            "{bad json",
            SafetyClassification(allowed=True, reason="Benign announcement."),
        ]
        res = check_semantic_safety(
            "Announce our open-source Python CLI tool.",
            settings=test_settings,
            structured_model=mock_model,
        )
        assert res.passed is True
        assert mock_model.invoke.call_count == 2

    def test_output_judge_call_site_repairs(self, test_settings: Settings) -> None:
        mock_model = MagicMock()
        mock_model.invoke.side_effect = [
            {"relevance": 2.5},  # violates le=1.0 and missing fields
            OutputJudgeEvaluation(
                relevance=0.92,
                instruction_adherence=0.90,
                clarity=0.90,
                coherence=0.90,
                tone=0.88,
                factuality=0.92,
                overall_quality=0.90,
                reasoning="All checks satisfied.",
                passed=True,
            ),
        ]
        res = evaluate_output_judge(
            tweet="FastGraph 1.0 is now open-source for Python.",
            user_query="Announce FastGraph 1.0",
            settings=test_settings,
            structured_model=mock_model,
        )
        assert res.passed is True
        assert mock_model.invoke.call_count == 2

    def test_clarification_call_site_repairs(self, test_settings: Settings) -> None:
        mock_model = MagicMock()
        mock_model.invoke.side_effect = [
            '{"needs_clarification": "not_a_bool_object_missing"}',
            ClarificationAnalysisResult(
                needs_clarification=False,
                confidence=0.95,
                reason="Sufficient context.",
                questions=[],
            ),
        ]
        res = analyze_prompt_clarifications(
            "Announce FastGraph Python library with 3x speedup.",
            settings=test_settings,
            structured_model=mock_model,
        )
        assert res.needs_clarification is False
        assert mock_model.invoke.call_count == 2


class TestSchemaErrorNarrowing:
    """Provider/config errors must propagate immediately instead of being retried as schema violations."""

    @pytest.mark.parametrize("exc", [ValueError("bad provider config"), TypeError("bad arg")])
    def test_provider_value_and_type_errors_propagate_without_retry(
        self, tmp_path: Path, test_settings: Settings, exc: Exception
    ) -> None:
        log_file = tmp_path / "violations.jsonl"
        mock_model = MagicMock()
        mock_model.invoke.side_effect = exc
        sleeps: list[float] = []

        with pytest.raises(type(exc)):
            invoke_structured_with_repair(
                model=mock_model,
                messages=[HumanMessage(content="x")],
                schema=ReviewResult,
                caller="t",
                max_attempts=3,
                log_path=log_file,
                sleep_fn=sleeps.append,
                settings=test_settings,
            )
        assert mock_model.invoke.call_count == 1
        assert sleeps == []
        assert not log_file.exists()

    def test_none_output_is_still_a_retried_schema_error(self, tmp_path: Path, test_settings: Settings) -> None:
        mock_model = MagicMock()
        mock_model.invoke.return_value = None
        with pytest.raises(SchemaValidationExhaustedError):
            invoke_structured_with_repair(
                model=mock_model,
                messages=[HumanMessage(content="x")],
                schema=ReviewResult,
                caller="t",
                max_attempts=2,
                log_path=tmp_path / "v.jsonl",
                sleep_fn=lambda _s: None,
                settings=test_settings,
            )
        assert mock_model.invoke.call_count == 2
