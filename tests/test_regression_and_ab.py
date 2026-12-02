"""Tests for S25-P2/P3 prompt regression merge gate and paired A/B evaluation workflow."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.config import Settings
from evals.ab_testing import run_ab_evaluation
from evals.regression import BaselineMissingError, check_regression_gate, run_prompt_regression
from scripts.run_regression import main as regression_main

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


class TestBaselineEnforcement:
    """A missing baseline must be an explicit error, never a silent self-comparison."""

    @staticmethod
    def _dataset(tmp_path: Path) -> Path:
        gold = json.loads((DATASETS_DIR / "gold_dataset.json").read_text(encoding="utf-8"))[:12]
        path = tmp_path / "gold_subset.json"
        path.write_text(json.dumps(gold), encoding="utf-8")
        return path

    def _argv(self, tmp_path: Path, baseline: Path, *extra: str) -> list[str]:
        return [
            "--stub",
            "--dataset",
            str(self._dataset(tmp_path)),
            "--baseline-path",
            str(baseline),
            "--output-dir",
            str(tmp_path / "out"),
            *extra,
        ]

    def test_missing_baseline_raises(self, tmp_path: Path, test_settings: Settings) -> None:
        gold = json.loads((DATASETS_DIR / "gold_dataset.json").read_text(encoding="utf-8"))[:6]
        with pytest.raises(BaselineMissingError):
            run_prompt_regression(
                examples=gold,
                use_stub=True,
                baseline_path=tmp_path / "absent.json",
                settings=test_settings,
            )

    def test_cli_exits_nonzero_when_baseline_missing(self, tmp_path: Path) -> None:
        baseline = tmp_path / "absent.json"
        assert regression_main(self._argv(tmp_path, baseline)) == 2
        assert not baseline.exists()

    def test_init_baseline_creates_baseline_then_gate_uses_it(self, tmp_path: Path) -> None:
        baseline = tmp_path / "new_baseline.json"
        assert regression_main(self._argv(tmp_path, baseline, "--init-baseline")) == 0
        assert baseline.exists()
        assert regression_main(self._argv(tmp_path, baseline)) == 0

    def test_update_baseline_refused_when_gate_failed(self, tmp_path: Path) -> None:
        baseline = tmp_path / "high_baseline.json"
        baseline.write_text(json.dumps({"baseline_score": 0.9999}), encoding="utf-8")
        assert regression_main(self._argv(tmp_path, baseline, "--update-baseline", "--min-score", "0.99")) == 1
        assert json.loads(baseline.read_text(encoding="utf-8")) == {"baseline_score": 0.9999}

    def test_update_baseline_with_force_overwrites_after_failed_gate(self, tmp_path: Path) -> None:
        baseline = tmp_path / "high_baseline.json"
        baseline.write_text(json.dumps({"baseline_score": 0.9999}), encoding="utf-8")
        assert regression_main(self._argv(tmp_path, baseline, "--update-baseline", "--force", "--min-score", "0.99")) == 1
        assert json.loads(baseline.read_text(encoding="utf-8"))["baseline_score"] < 0.9999

    def test_update_baseline_allowed_when_gate_passed(self, tmp_path: Path) -> None:
        baseline = tmp_path / "low_baseline.json"
        baseline.write_text(json.dumps({"baseline_score": 0.10}), encoding="utf-8")
        assert regression_main(self._argv(tmp_path, baseline, "--update-baseline")) == 0
        assert json.loads(baseline.read_text(encoding="utf-8"))["baseline_score"] > 0.10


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
