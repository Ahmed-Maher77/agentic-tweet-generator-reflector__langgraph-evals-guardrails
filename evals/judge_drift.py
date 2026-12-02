"""Judge-drift analysis comparing automated judge scores against gold reference labels (S22-P3)."""

from __future__ import annotations

import math
from typing import Any

from evals.inter_annotator import cohens_kappa, percent_agreement


def _pearson(xs: list[float], ys: list[float]) -> float:
    n = len(xs)
    if n < 2:
        return 0.0
    mx = sum(xs) / n
    my = sum(ys) / n
    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True))
    dx = math.sqrt(sum((x - mx) ** 2 for x in xs))
    dy = math.sqrt(sum((y - my) ** 2 for y in ys))
    if dx == 0.0 or dy == 0.0:
        return 0.0
    return round(num / (dx * dy), 4)


def _ranks(vals: list[float]) -> list[float]:
    indexed = sorted(enumerate(vals), key=lambda p: p[1])
    ranks = [0.0] * len(vals)
    i = 0
    while i < len(indexed):
        j = i
        while j + 1 < len(indexed) and indexed[j + 1][1] == indexed[i][1]:
            j += 1
        avg_rank = (i + j) / 2.0 + 1.0
        for k in range(i, j + 1):
            ranks[indexed[k][0]] = avg_rank
        i = j + 1
    return ranks


def _spearman(xs: list[float], ys: list[float]) -> float:
    if len(xs) < 2:
        return 0.0
    return _pearson(_ranks(xs), _ranks(ys))


def evaluate_judge_drift(
    examples: list[dict[str, Any]],
    judge: Any,
    *,
    max_mae: float = 0.25,
    max_abs_bias: float = 0.15,
    min_kappa: float = 0.40,
) -> dict[str, Any]:
    """Compare judge scores (0..1) with normalized reference labels (score/5.0) across gold examples."""
    if not examples:
        raise ValueError("Cannot compute judge drift on empty examples.")

    human_pass: list[bool] = []
    judge_pass: list[bool] = []
    per_criterion: dict[str, dict[str, float]] = {}
    criterion_pairs: dict[str, tuple[list[float], list[float]]] = {
        "correctness": ([], []),
        "relevance": ([], []),
        "format": ([], []),
    }
    worst_outliers: list[dict[str, Any]] = []

    for ex in examples:
        hl = ex["reference_labels"]
        scored = judge.score_example(ex, str(ex.get("candidate_tweet", "")))

        human_pass.append(bool(hl["overall_pass"]))
        judge_pass.append(bool(scored["passed"]))

        item_diffs: list[float] = []
        for crit in ("correctness", "relevance", "format"):
            h_val = float(hl[crit]) / 5.0
            j_val = float(scored[crit])
            criterion_pairs[crit][0].append(h_val)
            criterion_pairs[crit][1].append(j_val)
            item_diffs.append(abs(j_val - h_val))

        max_item_err = max(item_diffs)
        if max_item_err >= 0.25 or bool(hl["overall_pass"]) != bool(scored["passed"]):
            worst_outliers.append({
                "id": ex["id"],
                "human_pass": bool(hl["overall_pass"]),
                "judge_pass": bool(scored["passed"]),
                "max_abs_error": round(max_item_err, 4),
            })

    drift_reasons: list[str] = []
    for crit, (h_vals, j_vals) in criterion_pairs.items():
        mae = round(sum(abs(j - h) for h, j in zip(h_vals, j_vals, strict=True)) / len(h_vals), 4)
        bias = round(sum(j - h for h, j in zip(h_vals, j_vals, strict=True)) / len(h_vals), 4)
        pearson_r = _pearson(h_vals, j_vals)
        spearman_rho = _spearman(h_vals, j_vals)
        per_criterion[crit] = {
            "mae": mae,
            "signed_bias": bias,
            "pearson_r": pearson_r,
            "spearman_rho": spearman_rho,
        }
        if mae > max_mae:
            drift_reasons.append(f"{crit} MAE ({mae:.4f}) > {max_mae:.4f}")
        if abs(bias) > max_abs_bias:
            drift_reasons.append(f"{crit} |bias| ({abs(bias):.4f}) > {max_abs_bias:.4f}")

    pass_agree = percent_agreement(human_pass, judge_pass)
    pass_kappa = cohens_kappa(human_pass, judge_pass)
    if pass_kappa < min_kappa:
        drift_reasons.append(f"binary Cohen's kappa ({pass_kappa:.4f}) < {min_kappa:.4f}")

    return {
        "total_examples": len(examples),
        "drift_detected": len(drift_reasons) > 0,
        "drift_reasons": drift_reasons,
        "thresholds": {
            "max_mae": max_mae,
            "max_abs_bias": max_abs_bias,
            "min_kappa": min_kappa,
        },
        "binary_alignment": {
            "percent_agreement": pass_agree,
            "cohens_kappa": pass_kappa,
        },
        "per_criterion": per_criterion,
        "outliers": worst_outliers[:10],
    }
