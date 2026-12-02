"""Parallel batch LLM-as-a-judge evaluation pipeline with rubric and CI gate (S22-P2/P3)."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any

from pydantic import BaseModel, Field

from app.config import Settings, get_settings
from app.llm.client import get_structured_model
from app.llm.repair import invoke_structured_with_repair
from app.prompts.trust import assemble_trusted_messages
from evals.metrics.hf_eval_metrics import compute_constraint_adherence
from evals.metrics.text_metrics import (
    compute_bleu_score,
    compute_rouge_scores_with_backend,
    compute_semantic_similarity,
)

BATCH_JUDGE_SYSTEM_PROMPT = """You are a strict evaluation judge scoring tweet outputs across three rubric criteria:
- correctness (0.0-1.0): factual accuracy, adherence to trusted_context, and presence of required facts.
- relevance (0.0-1.0): direct topical alignment with the user query and no topic drift.
- format (0.0-1.0): character limit compliance, required hashtags, absence of forbidden words or filler wrappers.
Compute overall (average) and passed (true if all criteria >= 0.70 and hard constraints hold)."""


class RubricScores(BaseModel):
    """Structured rubric output returned by batch LLM-as-a-judge evaluators."""

    correctness: float = Field(ge=0.0, le=1.0)
    relevance: float = Field(ge=0.0, le=1.0)
    format: float = Field(ge=0.0, le=1.0)
    overall: float = Field(ge=0.0, le=1.0)
    passed: bool
    reasoning: str = ""


class BatchEvalThresholds(BaseModel):
    """CI pass/fail thresholds for batch evaluation."""

    min_overall: float = 0.75
    min_correctness: float = 0.70
    min_relevance: float = 0.70
    min_format: float = 0.70
    min_pass_rate: float = 0.65


class LiveLLMJudge:
    """Real LLM-as-a-judge adapter using structured output repair."""

    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings or get_settings()
        self._model = get_structured_model(
            schema=RubricScores,
            model_name=self._settings.judge_model,
            temperature=self._settings.judge_temperature,
            settings=self._settings,
        )

    def score_example(self, example: dict[str, Any], candidate_tweet: str) -> dict[str, Any]:
        payload = (
            f"Query: {example.get('query', '')}\n"
            f"Candidate Tweet: {candidate_tweet}\n"
            f"Reference: {example.get('ground_truth_reference', '')}\n"
            f"Trusted Context: {example.get('trusted_context', '')}\n"
            f"Must Include: {example.get('must_include', [])}\n"
            f"Forbidden Words: {example.get('forbidden_words', [])}\n"
            f"Required Hashtags: {example.get('required_hashtags', [])}\n"
            f"Max Char Limit: {example.get('max_char_limit', 280)}"
        )
        messages = assemble_trusted_messages(
            system_prompt=BATCH_JUDGE_SYSTEM_PROMPT,
            user_parts=[("batch_eval_item", payload)],
        )
        scores = invoke_structured_with_repair(
            model=self._model,
            messages=messages,
            schema=RubricScores,
            caller="batch_eval_judge",
            settings=self._settings,
        )
        return scores.model_dump()


def _evaluate_one(
    example: dict[str, Any],
    judge: Any,
    tweet_override: str | None = None,
) -> dict[str, Any]:
    tweet = str(tweet_override if tweet_override is not None else example.get("candidate_tweet", ""))
    reference = str(example.get("ground_truth_reference", ""))
    task_type = str(example.get("task_type", "generative_tweet"))

    rubric = judge.score_example(example, tweet)
    compliance = compute_constraint_adherence(
        prediction=tweet,
        must_include=example.get("must_include", []),
        forbidden_words=example.get("forbidden_words", []),
        required_hashtags=example.get("required_hashtags", []),
        max_char_limit=int(example.get("max_char_limit", 280)),
    )
    rouge, rouge_backend = (
        compute_rouge_scores_with_backend(tweet, reference)
        if reference
        else ({"rouge1": 0.0, "rouge2": 0.0, "rougeL": 0.0}, "not_applicable")
    )
    bleu = compute_bleu_score(tweet, reference) if reference else 0.0
    sem_sim = compute_semantic_similarity(tweet, reference) if reference else 0.0

    return {
        "id": example["id"],
        "category": example.get("category", "general"),
        "task_type": task_type,
        "correctness": float(rubric["correctness"]),
        "relevance": float(rubric["relevance"]),
        "format": float(rubric["format"]),
        "overall": float(rubric["overall"]),
        "passed": bool(rubric["passed"]),
        "reasoning": str(rubric.get("reasoning", "")),
        "constraint_score": compliance["score"],
        "rouge1": rouge["rouge1"],
        "rougeL": rouge["rougeL"],
        "rouge_backend": rouge_backend,
        "bleu": bleu,
        "semantic_similarity": sem_sim,
    }


def run_batch_evaluation(
    examples: list[dict[str, Any]],
    judge: Any,
    *,
    max_workers: int = 8,
    thresholds: BatchEvalThresholds | None = None,
    tweets_by_id: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Run LLM-as-a-judge + task metrics in parallel and enforce CI pass/fail thresholds."""
    th = thresholds or BatchEvalThresholds()
    if not examples:
        raise ValueError("Cannot run batch evaluation on an empty example list.")

    results_by_id: dict[str, dict[str, Any]] = {}
    with ThreadPoolExecutor(max_workers=max(1, max_workers)) as pool:
        futures = {
            pool.submit(
                _evaluate_one,
                ex,
                judge,
                tweets_by_id.get(ex["id"]) if tweets_by_id else None,
            ): ex["id"]
            for ex in examples
        }
        for fut in as_completed(futures):
            rec = fut.result()
            results_by_id[rec["id"]] = rec

    ordered_results = [results_by_id[ex["id"]] for ex in examples]
    n = len(ordered_results)

    mean_corr = round(sum(r["correctness"] for r in ordered_results) / n, 4)
    mean_rel = round(sum(r["relevance"] for r in ordered_results) / n, 4)
    mean_fmt = round(sum(r["format"] for r in ordered_results) / n, 4)
    mean_overall = round(sum(r["overall"] for r in ordered_results) / n, 4)
    pass_rate = round(sum(1 for r in ordered_results if r["passed"]) / n, 4)

    ref_items = [r for r in ordered_results if r["rougeL"] > 0 or r["bleu"] > 0 or r["semantic_similarity"] > 0]
    rouge_backends = sorted({r["rouge_backend"] for r in ordered_results if r["rouge_backend"] != "not_applicable"})
    rouge_backend_summary = "+".join(rouge_backends) if rouge_backends else "not_applicable"
    mean_rouge_l = round(sum(r["rougeL"] for r in ref_items) / len(ref_items), 4) if ref_items else 0.0
    mean_bleu = round(sum(r["bleu"] for r in ref_items) / len(ref_items), 4) if ref_items else 0.0
    mean_sem = round(sum(r["semantic_similarity"] for r in ref_items) / len(ref_items), 4) if ref_items else 0.0

    # Per-category summary
    categories: dict[str, list[dict[str, Any]]] = {}
    for r in ordered_results:
        categories.setdefault(r["category"], []).append(r)
    per_category = {
        cat: {
            "count": len(items),
            "mean_overall": round(sum(x["overall"] for x in items) / len(items), 4),
            "pass_rate": round(sum(1 for x in items if x["passed"]) / len(items), 4),
        }
        for cat, items in sorted(categories.items())
    }

    failures: list[str] = []
    if mean_overall < th.min_overall:
        failures.append(f"mean_overall ({mean_overall:.4f}) < {th.min_overall:.4f}")
    if mean_corr < th.min_correctness:
        failures.append(f"mean_correctness ({mean_corr:.4f}) < {th.min_correctness:.4f}")
    if mean_rel < th.min_relevance:
        failures.append(f"mean_relevance ({mean_rel:.4f}) < {th.min_relevance:.4f}")
    if mean_fmt < th.min_format:
        failures.append(f"mean_format ({mean_fmt:.4f}) < {th.min_format:.4f}")
    if pass_rate < th.min_pass_rate:
        failures.append(f"pass_rate ({pass_rate:.4f}) < {th.min_pass_rate:.4f}")

    return {
        "total_examples": n,
        "max_workers": max_workers,
        "passed_gate": len(failures) == 0,
        "failures": failures,
        "thresholds": th.model_dump(),
        "summary": {
            "mean_correctness": mean_corr,
            "mean_relevance": mean_rel,
            "mean_format": mean_fmt,
            "mean_overall": mean_overall,
            "pass_rate": pass_rate,
            "mean_rougeL": mean_rouge_l,
            "rouge_backend": rouge_backend_summary,
            "mean_bleu": mean_bleu,
            "mean_semantic_similarity": mean_sem,
        },
        "per_category": per_category,
        "results": ordered_results,
    }
