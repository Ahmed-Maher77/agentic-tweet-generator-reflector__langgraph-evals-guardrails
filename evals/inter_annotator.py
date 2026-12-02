"""Inter-annotator agreement (Cohen's kappa, quadratic weighted kappa, adjudication checks) (S23-P1)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def cohens_kappa(labels_a: list[bool | int | str], labels_b: list[bool | int | str]) -> float:
    """Compute unweighted Cohen's kappa between two aligned categorical label sequences."""
    if len(labels_a) != len(labels_b):
        raise ValueError("Label lists must have identical length.")
    n = len(labels_a)
    if n == 0:
        return 0.0

    categories = sorted(set(labels_a) | set(labels_b), key=str)
    if len(categories) == 1:
        return 1.0

    observed = sum(1 for a, b in zip(labels_a, labels_b, strict=True) if a == b) / n
    expected = 0.0
    for cat in categories:
        pa = sum(1 for a in labels_a if a == cat) / n
        pb = sum(1 for b in labels_b if b == cat) / n
        expected += pa * pb

    if abs(1.0 - expected) < 1e-12:
        return 1.0 if abs(observed - 1.0) < 1e-12 else 0.0
    return round((observed - expected) / (1.0 - expected), 4)


def weighted_cohens_kappa(
    scores_a: list[int],
    scores_b: list[int],
    *,
    min_score: int = 1,
    max_score: int = 5,
) -> float:
    """Compute quadratic weighted Cohen's kappa for ordinal 1..5 rubric scores."""
    if len(scores_a) != len(scores_b):
        raise ValueError("Score lists must have identical length.")
    n = len(scores_a)
    if n == 0:
        return 0.0

    levels = list(range(min_score, max_score + 1))
    k = len(levels)
    idx = {val: i for i, val in enumerate(levels)}

    obs_mat = [[0.0] * k for _ in range(k)]
    hist_a = [0.0] * k
    hist_b = [0.0] * k
    for a, b in zip(scores_a, scores_b, strict=True):
        ia = idx[a]
        ib = idx[b]
        obs_mat[ia][ib] += 1.0
        hist_a[ia] += 1.0
        hist_b[ib] += 1.0

    denom_span = float((k - 1) ** 2) if k > 1 else 1.0
    obs_weighted = 0.0
    exp_weighted = 0.0
    for i in range(k):
        for j in range(k):
            w = ((i - j) ** 2) / denom_span
            obs_weighted += w * (obs_mat[i][j] / n)
            exp_weighted += w * ((hist_a[i] * hist_b[j]) / (n * n))

    if abs(exp_weighted) < 1e-12:
        return 1.0 if abs(obs_weighted) < 1e-12 else 0.0
    return round(1.0 - (obs_weighted / exp_weighted), 4)


def percent_agreement(labels_a: list[Any], labels_b: list[Any]) -> float:
    """Compute exact agreement rate in [0.0, 1.0]."""
    if not labels_a:
        return 0.0
    matches = sum(1 for a, b in zip(labels_a, labels_b, strict=True) if a == b)
    return round(matches / len(labels_a), 4)


def confusion_matrix_binary(labels_a: list[bool], labels_b: list[bool]) -> dict[str, int]:
    """Return TP/FP/FN/TN counts treating labels_a as reference and labels_b as comparison."""
    tp = sum(1 for a, b in zip(labels_a, labels_b, strict=True) if a and b)
    fn = sum(1 for a, b in zip(labels_a, labels_b, strict=True) if a and not b)
    fp = sum(1 for a, b in zip(labels_a, labels_b, strict=True) if not a and b)
    tn = sum(1 for a, b in zip(labels_a, labels_b, strict=True) if not a and not b)
    return {"both_pass": tp, "a_pass_b_fail": fn, "a_fail_b_pass": fp, "both_fail": tn}


def find_disagreements(
    set_a: list[dict[str, Any]],
    set_b: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Return every item ID where Annotator A and Annotator B differ on pass/fail or any rubric score."""
    map_b = {item["id"]: item for item in set_b}
    disagreements: list[dict[str, Any]] = []
    for item_a in set_a:
        item_id = item_a["id"]
        if item_id not in map_b:
            raise KeyError(f"Item '{item_id}' missing from Annotator B labels.")
        item_b = map_b[item_id]
        diff_fields = [
            field
            for field in ("correctness", "relevance", "format", "overall_pass")
            if item_a[field] != item_b[field]
        ]
        if diff_fields:
            disagreements.append({
                "id": item_id,
                "disagreement_fields": diff_fields,
                "annotator_a": item_a,
                "annotator_b": item_b,
            })
    return disagreements


def evaluate_inter_annotator_agreement(
    labels_a_path: Path,
    labels_b_path: Path,
    adjudication_path: Path | None = None,
) -> dict[str, Any]:
    """Compute complete inter-annotator agreement statistics and verify adjudication coverage."""
    set_a: list[dict[str, Any]] = json.loads(labels_a_path.read_text(encoding="utf-8"))
    set_b_raw: list[dict[str, Any]] = json.loads(labels_b_path.read_text(encoding="utf-8"))
    map_b = {item["id"]: item for item in set_b_raw}
    set_b = [map_b[item["id"]] for item in set_a]

    pass_a = [bool(x["overall_pass"]) for x in set_a]
    pass_b = [bool(x["overall_pass"]) for x in set_b]

    criteria_stats: dict[str, dict[str, float]] = {}
    for criterion in ("correctness", "relevance", "format"):
        scores_a = [int(x[criterion]) for x in set_a]
        scores_b = [int(x[criterion]) for x in set_b]
        criteria_stats[criterion] = {
            "exact_agreement": percent_agreement(scores_a, scores_b),
            "quadratic_weighted_kappa": weighted_cohens_kappa(scores_a, scores_b),
            "unweighted_kappa": cohens_kappa(scores_a, scores_b),
        }

    disagreements = find_disagreements(set_a, set_b)
    overall_disagreements = [d for d in disagreements if "overall_pass" in d["disagreement_fields"]]

    adjudication_resolved_ids: set[str] = set()
    if adjudication_path and adjudication_path.exists():
        adj_records = json.loads(adjudication_path.read_text(encoding="utf-8"))
        adjudication_resolved_ids = {rec["id"] for rec in adj_records}

    unresolved = [
        d["id"] for d in disagreements if d["id"] not in adjudication_resolved_ids
    ]

    return {
        "total_items": len(set_a),
        "overall_pass": {
            "percent_agreement": percent_agreement(pass_a, pass_b),
            "cohens_kappa": cohens_kappa(pass_a, pass_b),
            "confusion_matrix": confusion_matrix_binary(pass_a, pass_b),
            "disagreement_count": len(overall_disagreements),
        },
        "criteria": criteria_stats,
        "all_disagreements_count": len(disagreements),
        "disagreement_ids": [d["id"] for d in disagreements],
        "adjudicated_count": len(adjudication_resolved_ids),
        "unresolved_disagreement_ids": unresolved,
    }
