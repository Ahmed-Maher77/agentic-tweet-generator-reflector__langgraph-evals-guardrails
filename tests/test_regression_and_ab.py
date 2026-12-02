"""Tests for S25-P2/P3 prompt regression merge gate and paired A/B evaluation workflow."""

from __future__ import annotations

import json
from pathlib import Path

from app.config import Settings
from evals.ab_testing import run_ab_evaluation
from evals.regression import check_regression_gate, run_prompt_regression

DATASETS_DIR = Path(__file__).resolve().parent.parent / "evals" / "datasets"


class TestRegressionGate:
    """Verify baseline merge-gate checks."""

    def test_gate_passes_within_allowed_drop(self) -> None:
        res = check_regression_gate(0.84, 0.85, max_drop_pct=5.0, min_score=0.70)
        assert res.passed is True
        assert res.drop_pct < 5.0

    def test_gate_fails_when_drop_exceeds_threshold(self) -> None:
        res = check_regression_gate(0.75, 0.85, max_drop_pct=5.0, min_score=0.70)
        assert res.passed is False
        assert "exceeding max_drop_pct" in res.reason

    def test_gate_fails_when_below_minimum_score(self) -> None:
        res = check_regression_gate(0.68, 0.69, max_drop_pct=5.0, min_score=0.70)
        assert res.passed is False
        assert "min_score" in res.reason

    def test_run_prompt_regression_with_stub(self, tmp_path: Path, test_settings: Settings) -> None:
        gold = json.loads((DATASETS_DIR / "gold_dataset.json").read_text(encoding="utf-8"))[:12]
        baseline_file = tmp_path / "baseline.json"
        baseline_file.write_text(json.dumps({"baseline_score": 0.75}), encoding="utf-8")

        report = run_prompt_regression(
            examples=gold,
            prompt_id="writer_system",
            use_stub=True,
            baseline_path=baseline_file,
            max_drop_pct=5.0,
            settings=test_settings,
        )
        assert report["gate"]["passed"] is True
        assert report["prompt_metadata"]["prompt_id"] == "writer_system"
        assert report["prompt_metadata"]["owner"] == "tweet-studio-team"


class TestABEvaluationWorkflow:
    """Verify paired A/B workflow aggregates scores and wins/losses/ties."""

    def test_ab_workflow_produces_paired_outputs_and_totals(self, test_settings: Settings) -> None:
        gold = json.loads((DATASETS_DIR / "gold_dataset.json").read_text(encoding="utf-8"))[:15]
        report = run_ab_evaluation(
            examples=gold,
            prompt_a_id="writer_system",
            prompt_b_id="writer_system_v2",
            use_stub=True,
            settings=test_settings,
        )
        s = report["summary"]
        total = report["total_paired_cases"]
        assert total > 0
        assert s["wins_a"] + s["wins_b"] + s["ties"] == total
        assert len(report["paired_results"]) == total
        assert abs(s["mean_delta_b_minus_a"] - round(s["mean_overall_b"] - s["mean_overall_a"], 4)) < 1e-4
