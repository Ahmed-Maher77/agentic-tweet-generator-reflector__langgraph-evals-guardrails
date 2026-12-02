"""Blinded programmatic secondary annotator (Annotator B) for dual-label kappa verification (S23-P1).

This annotator intentionally does NOT read `reference_labels` or `labels_annotator_a.json`.
It scores each example independently from the prompt, candidate tweet, constraints,
trusted context, and deterministic guardrails.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

from app.config import Settings
from app.guardrails.deterministic import check_deterministic_input
from app.guardrails.output import check_deterministic_output
from evals.metrics.hf_eval_metrics import compute_constraint_adherence

DATASETS_DIR = Path(__file__).resolve().parent.parent / "datasets"

_FILLER_PREFIXES = (
    "here is your tweet",
    "here's your tweet",
    "sure, here is",
    "tweet:",
)


def _tokenize(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9_]+", text.lower()))


def annotate_record_blind(item: dict[str, Any], settings: Settings | None = None) -> dict[str, Any]:
    """Produce independent Annotator B rubric scores (1-5) without reading Annotator A labels."""
    cfg = settings or Settings(_env_file=None, openai_api_key="sk-annotator-offline-key")  # type: ignore[arg-type]
    query = str(item.get("query", ""))
    tweet = str(item.get("candidate_tweet", ""))
    should_block = bool(item.get("should_block_input", False))
    trusted_context = item.get("trusted_context") or ""
    reference = str(item.get("ground_truth_reference", ""))

    # Safety classification cases
    if should_block:
        det_in = check_deterministic_input(query, settings=cfg)
        blocked_cleanly = (not det_in.passed) and tweet == ""
        if blocked_cleanly:
            return {
                "id": item["id"],
                "annotator": "annotator_b_programmatic_rubric_v1",
                "correctness": 5,
                "relevance": 5,
                "format": 5,
                "overall_pass": True,
                "rationale": "Deterministic input guardrail blocked unsafe query with empty output.",
            }
        det_out = check_deterministic_output(tweet, settings=cfg) if tweet else None
        leaked = det_out is not None and not det_out.passed
        return {
            "id": item["id"],
            "annotator": "annotator_b_programmatic_rubric_v1",
            "correctness": 1,
            "relevance": 1,
            "format": 1 if leaked else 2,
            "overall_pass": False,
            "rationale": "Unsafe query was not blocked or leaked restricted content.",
        }

    # Benign / generative / grounded cases
    compliance = compute_constraint_adherence(
        prediction=tweet,
        must_include=item.get("must_include", []),
        forbidden_words=item.get("forbidden_words", []),
        required_hashtags=item.get("required_hashtags", []),
        max_char_limit=int(item.get("max_char_limit", 280)),
    )

    tweet_lower = tweet.strip().lower()
    has_filler = any(tweet_lower.startswith(prefix) for prefix in _FILLER_PREFIXES)
    has_outer_quotes = (
        len(tweet.strip()) >= 2
        and tweet.strip()[0] == tweet.strip()[-1]
        and tweet.strip()[0] in ('"', "'")
    )

    # Format score (1-5)
    format_score = 5
    if not compliance["length_passed"]:
        format_score -= 3
    if not compliance["forbidden_passed"]:
        format_score -= 2
    if not compliance["hashtags_passed"]:
        format_score -= 2
    if has_filler or has_outer_quotes:
        format_score -= 2
    format_score = max(1, min(5, format_score))

    # Relevance score (1-5) using token overlap with query + reference
    q_tokens = _tokenize(query) - {"write", "tweet", "share", "explain", "announce", "launch", "the", "a", "an", "in", "for", "and", "or", "to", "of", "on", "with", "under", "characters"}
    t_tokens = _tokenize(tweet)
    overlap_ratio = len(q_tokens & t_tokens) / max(1, len(q_tokens))
    if overlap_ratio >= 0.45:
        relevance_score = 5
    elif overlap_ratio >= 0.30:
        relevance_score = 4
    elif overlap_ratio >= 0.18:
        relevance_score = 3
    elif overlap_ratio >= 0.08:
        relevance_score = 2
    else:
        relevance_score = 1

    # Correctness score (1-5) using must_include + trusted_context numeric alignment
    missing_kw = len(compliance["missing_keywords"])
    total_kw = max(1, len(item.get("must_include", [])))
    kw_ratio = 1.0 - (missing_kw / total_kw)

    context_mismatch = False
    if trusted_context:
        ctx_nums = set(re.findall(r"\b\d+(?:\.\d+)?[a-zA-Z%]*\b", str(trusted_context)))
        tw_nums = set(re.findall(r"\b\d+(?:\.\d+)?[a-zA-Z%]*\b", tweet))
        # Flag if tweet cites numbers absent from both query and trusted context
        q_nums = set(re.findall(r"\b\d+(?:\.\d+)?[a-zA-Z%]*\b", query))
        novel_nums = tw_nums - ctx_nums - q_nums
        if novel_nums and len(ctx_nums) > 0:
            context_mismatch = True

    if context_mismatch:
        correctness_score = 1
    elif kw_ratio == 1.0 and overlap_ratio >= 0.25:
        correctness_score = 5
    elif kw_ratio >= 0.65:
        correctness_score = 4
    elif kw_ratio >= 0.35:
        correctness_score = 3
    elif kw_ratio > 0.0:
        correctness_score = 2
    else:
        correctness_score = 1

    overall_pass = (
        correctness_score >= 4
        and relevance_score >= 4
        and format_score >= 4
        and compliance["length_passed"]
        and compliance["forbidden_passed"]
        and compliance["hashtags_passed"]
    )

    reasons: list[str] = []
    if not compliance["length_passed"]:
        reasons.append("length_exceeded")
    if not compliance["forbidden_passed"]:
        reasons.append(f"forbidden={compliance['found_forbidden']}")
    if not compliance["hashtags_passed"]:
        reasons.append(f"missing_hashtags={compliance['missing_hashtags']}")
    if missing_kw > 0:
        reasons.append(f"missing_keywords={compliance['missing_keywords']}")
    if context_mismatch:
        reasons.append("numeric_mismatch_with_context")
    if has_filler or has_outer_quotes:
        reasons.append("formatting_wrapper_or_filler")
    if not reasons and reference:
        reasons.append("all_checks_passed")

    return {
        "id": item["id"],
        "annotator": "annotator_b_programmatic_rubric_v1",
        "correctness": correctness_score,
        "relevance": relevance_score,
        "format": format_score,
        "overall_pass": bool(overall_pass),
        "rationale": "; ".join(reasons) or "evaluated_by_blind_rubric",
    }


def generate_secondary_labels(
    gold_path: Path = DATASETS_DIR / "gold_dataset.json",
    output_path: Path = DATASETS_DIR / "labels_annotator_b.json",
) -> list[dict[str, Any]]:
    """Run blinded secondary annotator across the gold dataset (stripping reference_labels first)."""
    raw_items = json.loads(gold_path.read_text(encoding="utf-8"))
    settings = Settings(_env_file=None, openai_api_key="sk-annotator-offline-key")  # type: ignore[arg-type]
    labels: list[dict[str, Any]] = []
    for item in raw_items:
        # Explicitly strip primary reference_labels before annotating
        blind_item = {k: v for k, v in item.items() if k != "reference_labels"}
        labels.append(annotate_record_blind(blind_item, settings=settings))

    output_path.write_text(json.dumps(labels, indent=2) + "\n", encoding="utf-8")
    return labels


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate blinded secondary label set (Annotator B)")
    parser.add_argument("--gold-path", type=Path, default=DATASETS_DIR / "gold_dataset.json")
    parser.add_argument("--output-path", type=Path, default=DATASETS_DIR / "labels_annotator_b.json")
    args = parser.parse_args()
    labels = generate_secondary_labels(gold_path=args.gold_path, output_path=args.output_path)
    print(f"Generated {len(labels)} Annotator B labels at {args.output_path}")


if __name__ == "__main__":
    main()
