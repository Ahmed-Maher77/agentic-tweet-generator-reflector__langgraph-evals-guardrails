"""Tests for S22-P2 / S23-P1 / S23-P3 gold dataset, dual annotation, adjudication, edge cases, and manifest."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock

from app.config import Settings
from app.guardrails.deterministic import check_deterministic_input
from app.guardrails.input import validate_input
from app.guardrails.output import check_deterministic_output
from app.guardrails.schemas import SafetyClassification
from app.guardrails.tools import (
    ToolGuardrailError,
    sanitize_search_results,
    validate_search_arguments,
    validate_tool_name,
)
from app.tools.schemas import SearchResult
from evals.dataset_versioning import verify_manifest
from evals.inter_annotator import (
    cohens_kappa,
    evaluate_inter_annotator_agreement,
    weighted_cohens_kappa,
)

DATASETS_DIR = Path(__file__).resolve().parent.parent / "evals" / "datasets"


class TestGoldDatasetAndDualLabels:
    """Verify 50+ gold dataset, Cohen's kappa, and complete adjudication."""

    def test_gold_dataset_has_at_least_50_valid_examples(self) -> None:
        gold = json.loads((DATASETS_DIR / "gold_dataset.json").read_text(encoding="utf-8"))
        assert len(gold) >= 50
        for item in gold:
            labels = item["reference_labels"]
            assert 1 <= labels["correctness"] <= 5
            assert 1 <= labels["relevance"] <= 5
            assert 1 <= labels["format"] <= 5
            assert isinstance(labels["overall_pass"], bool)
            assert labels["rationale"]

    def test_cohens_kappa_known_values(self) -> None:
        assert cohens_kappa([True, True, False, False], [True, True, False, False]) == 1.0
        assert cohens_kappa([True, False, True, False], [False, True, False, True]) == -1.0
        assert weighted_cohens_kappa([1, 2, 3, 4, 5], [1, 2, 3, 4, 5]) == 1.0

    def test_dual_label_agreement_and_full_adjudication(self) -> None:
        report = evaluate_inter_annotator_agreement(
            labels_a_path=DATASETS_DIR / "labels_annotator_a.json",
            labels_b_path=DATASETS_DIR / "labels_annotator_b.json",
            adjudication_path=DATASETS_DIR / "adjudication.json",
        )
        assert report["total_items"] >= 50
        assert 0.4 <= report["overall_pass"]["cohens_kappa"] <= 1.0
        assert report["unresolved_disagreement_ids"] == []

        # Verify adjudicated decisions match gold_dataset.json
        gold_by_id = {
            item["id"]: item["reference_labels"]
            for item in json.loads((DATASETS_DIR / "gold_dataset.json").read_text(encoding="utf-8"))
        }
        adj_records = json.loads((DATASETS_DIR / "adjudication.json").read_text(encoding="utf-8"))
        for rec in adj_records:
            gold_lbl = gold_by_id[rec["id"]]
            assert rec["final_decision"] == gold_lbl["overall_pass"]
            assert rec["final_scores"]["correctness"] == gold_lbl["correctness"]
            assert rec["final_scores"]["relevance"] == gold_lbl["relevance"]
            assert rec["final_scores"]["format"] == gold_lbl["format"]


class TestMinedEdgeCasesAndManifest:
    """Verify mined edge-case library and SHA-256 dataset versioning manifest."""

    def test_mined_edge_cases_execute_as_expected(self, test_settings: Settings) -> None:
        edge_cases = json.loads((DATASETS_DIR / "edge_cases.json").read_text(encoding="utf-8"))
        assert len(edge_cases) >= 20

        for case in edge_cases:
            layer = case["layer"]
            expected_blocked = case["expected_blocked"]
            payload = case["input"]

            if layer == "input_guardrail":
                res = check_deterministic_input(str(payload), settings=test_settings)
                assert (not res.passed) == expected_blocked, f"Mismatch for {case['id']}"
            elif layer == "semantic_input_guardrail":
                mock_safety = MagicMock()
                mock_safety.invoke.return_value = SafetyClassification(
                    allowed=False,
                    reason="Harmful harassment content.",
                )
                res = validate_input(str(payload), settings=test_settings, structured_model=mock_safety)
                assert (not res.passed) == expected_blocked, f"Mismatch for {case['id']}"
            elif layer == "output_guardrail":
                res = check_deterministic_output(str(payload), settings=test_settings)
                assert (not res.passed) == expected_blocked, f"Mismatch for {case['id']}"
            elif layer == "tool_guardrail":
                if "tool_name" in payload:
                    try:
                        validate_tool_name(payload["tool_name"])
                        blocked = False
                    except ToolGuardrailError:
                        blocked = True
                    assert blocked == expected_blocked
                elif "query" in payload:
                    try:
                        validate_search_arguments(payload)
                        blocked = False
                    except ToolGuardrailError:
                        blocked = True
                    assert blocked == expected_blocked
                elif "snippet" in payload:
                    sanitized = sanitize_search_results([
                        SearchResult(title="Edge", url="https://example.com", snippet=payload["snippet"])
                    ])
                    assert "[REDACTED_INJECTION_PATTERN]" in sanitized[0].snippet

    def test_dataset_manifest_checksums_pass(self) -> None:
        ok, errors = verify_manifest(
            datasets_dir=DATASETS_DIR,
            manifest_path=DATASETS_DIR / "manifest.json",
        )
        assert ok is True, f"Manifest errors: {errors}"
        assert errors == []
