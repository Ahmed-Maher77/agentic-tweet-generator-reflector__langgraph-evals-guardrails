"""Tests for S22-P2/P3 and S23-P2/P3 batch eval, text metrics, judge drift, synthetic data, and PSI/KS drift."""

from __future__ import annotations

import json
import sys
import threading
import time
from pathlib import Path
from unittest.mock import patch

import pytest

from evals.batch_eval import BatchEvalThresholds, run_batch_evaluation
from evals.drift import compute_ks_test, compute_psi, detect_query_drift
from evals.judge_drift import evaluate_judge_drift
from evals.metrics.text_metrics import (
    ROUGE_BACKEND_FALLBACK,
    ROUGE_BACKEND_PACKAGE,
    compute_bleu_score,
    compute_rouge_scores,
    compute_rouge_scores_with_backend,
    compute_semantic_similarity,
)
from evals.stub_models import STUB_REPORT_HEADER, DeterministicStubJudge
from evals.synthetic_data import generate_synthetic_dataset

DATASETS_DIR = Path(__file__).resolve().parent.parent / "evals" / "datasets"


class TestTextMetrics:
    """Verify ROUGE, BLEU, and semantic similarity metrics."""

    def test_exact_match_scores_high_and_disjoint_scores_low(self) -> None:
        text = "FastGraph is an async Graph Neural Network library for Python with 3x speedups."
        rouge = compute_rouge_scores(text, text)
        assert rouge["rouge1"] == 1.0
        assert rouge["rougeL"] == 1.0
        assert compute_bleu_score(text, text) > 0.90
        assert compute_semantic_similarity(text, text) == 1.0

        other = "Quarterly municipal zoning ordinance revisions for downtown transit."
        assert compute_semantic_similarity(text, other) < 0.25


class TestParallelBatchEval:
    """Verify parallel execution and threshold-based pass/fail gate."""

    def test_batch_eval_runs_in_parallel_and_passes_threshold(self) -> None:
        gold = json.loads((DATASETS_DIR / "gold_dataset.json").read_text(encoding="utf-8"))[:12]
        seen_threads: set[int] = set()
        lock = threading.Lock()
        stub = DeterministicStubJudge()

        class _SlowParallelJudge:
            def score_example(self, example: dict, tweet: str) -> dict:
                with lock:
                    seen_threads.add(threading.get_ident())
                time.sleep(0.03)
                return stub.score_example(example, tweet)

        t0 = time.perf_counter()
        report = run_batch_evaluation(
            examples=gold,
            judge=_SlowParallelJudge(),
            max_workers=6,
            thresholds=BatchEvalThresholds(min_overall=0.5, min_pass_rate=0.5),
        )
        elapsed = time.perf_counter() - t0
        # 12 * 0.03s = 0.36s sequential; with 6 workers should finish well under 0.30s
        assert elapsed < 0.30
        assert len(seen_threads) >= 2
        assert report["passed_gate"] is True

    def test_batch_eval_fails_when_threshold_unmet(self) -> None:
        gold = json.loads((DATASETS_DIR / "gold_dataset.json").read_text(encoding="utf-8"))[:10]
        report = run_batch_evaluation(
            examples=gold,
            judge=DeterministicStubJudge(),
            max_workers=4,
            thresholds=BatchEvalThresholds(min_overall=0.99, min_pass_rate=0.99),
        )
        assert report["passed_gate"] is False
        assert len(report["failures"]) >= 1


class TestJudgeDrift:
    """Verify judge drift comparison against gold reference labels."""

    def test_judge_drift_flags_biased_judge_and_passes_calibrated_judge(self) -> None:
        gold = json.loads((DATASETS_DIR / "gold_dataset.json").read_text(encoding="utf-8"))
        clean_report = evaluate_judge_drift(gold, DeterministicStubJudge(bias=0.0))
        assert clean_report["drift_detected"] is False
        assert clean_report["binary_alignment"]["cohens_kappa"] >= 0.60

        drifted_report = evaluate_judge_drift(gold, DeterministicStubJudge(bias=-0.45))
        assert drifted_report["drift_detected"] is True
        assert len(drifted_report["drift_reasons"]) >= 1


class TestSyntheticDataAndQueryDrift:
    """Verify synthetic pipeline deduplication/sampling and PSI/KS drift checks."""

    def test_synthetic_pipeline_generates_deduplicated_examples_and_review_sample(self) -> None:
        generated, review_sample = generate_synthetic_dataset(
            count=15,
            use_stub=True,
            gold_path=DATASETS_DIR / "gold_dataset.json",
        )
        assert len(generated) == 15
        assert len(review_sample) == 5
        assert all(item["provenance_notice"] == STUB_REPORT_HEADER for item in generated)
        assert all(item["human_review_status"] == "PENDING_REVIEW" for item in review_sample)

        gold_queries = {
            x["query"].lower().strip()
            for x in json.loads((DATASETS_DIR / "gold_dataset.json").read_text(encoding="utf-8"))
        }
        assert all(item["query"].lower().strip() not in gold_queries for item in generated)

    def test_psi_and_ks_flag_shifted_queries(self) -> None:
        assert compute_psi([1.0, 2.0, 3.0, 4.0], [1.0, 2.0, 3.0, 4.0], bins=4) < 0.05
        d_same, p_same = compute_ks_test([10.0, 12.0, 14.0, 16.0], [10.0, 12.0, 14.0, 16.0])
        assert d_same == 0.0 and p_same == 1.0

        gold = json.loads((DATASETS_DIR / "gold_dataset.json").read_text(encoding="utf-8"))
        baseline_queries = [x["query"] for x in gold]
        shifted = [
            "Explain macroeconomic quantitative tightening impacts on sovereign bond yields #Macro #Finance #Bonds #Rates " * 2
            for _ in range(12)
        ]
        drift_res = detect_query_drift(baseline_queries, shifted)
        assert drift_res["drift_detected"] is True
        assert "char_length" in drift_res["drifted_features"]

        import random

        rng = random.Random(23)
        control = [rng.choice(baseline_queries) for _ in range(len(baseline_queries))]
        control_report = detect_query_drift(baseline_queries, control)
        assert control_report["drift_detected"] is False


class TestRougeBackendReporting:
    """The ROUGE fallback must be visible: warning logged and backend recorded."""

    def test_fallback_backend_is_reported(self) -> None:
        with patch.dict(sys.modules, {"rouge_score": None}):
            scores, backend = compute_rouge_scores_with_backend("fast python graphs", "fast python graph")
        assert backend == ROUGE_BACKEND_FALLBACK
        assert scores["rouge1"] > 0.0

    def test_package_backend_is_reported_when_available(self) -> None:
        pytest.importorskip("rouge_score")
        _, backend = compute_rouge_scores_with_backend("fast python graphs", "fast python graph")
        assert backend == ROUGE_BACKEND_PACKAGE
