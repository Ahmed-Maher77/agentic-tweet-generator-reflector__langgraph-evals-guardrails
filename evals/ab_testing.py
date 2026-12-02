"""Paired A/B prompt evaluation workflow with LLM-as-a-judge and score aggregation (S25-P2)."""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

import app.prompts  # noqa: F401
from app.agents.writer import run_writer_agent
from app.config import Settings, get_settings
from app.llm.client import get_chat_model, get_structured_model
from app.llm.repair import invoke_structured_with_repair
from app.prompts.registry import get_prompt
from app.prompts.trust import assemble_trusted_messages
from evals.stub_models import DeterministicStubJudge, DeterministicStubWriterLLM

AB_JUDGE_SYSTEM_PROMPT = """You are an impartial A/B judge comparing two candidate tweets (A and B) for the same prompt.
Score both A and B on correctness, relevance, and format (0.0-1.0) and pick winner ('A', 'B', or 'TIE')."""


class PairwiseABVerdict(BaseModel):
    """Structured pairwise comparison output from an A/B judge."""

    correctness_a: float = Field(ge=0.0, le=1.0)
    relevance_a: float = Field(ge=0.0, le=1.0)
    format_a: float = Field(ge=0.0, le=1.0)
    correctness_b: float = Field(ge=0.0, le=1.0)
    relevance_b: float = Field(ge=0.0, le=1.0)
    format_b: float = Field(ge=0.0, le=1.0)
    winner: str
    reasoning: str = ""


class _LiveABJudge:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._model = get_structured_model(
            schema=PairwiseABVerdict,
            model_name=settings.judge_model,
            temperature=0.0,
            settings=settings,
        )

    def compare_pair(self, example: dict[str, Any], tweet_a: str, tweet_b: str) -> dict[str, Any]:
        payload = (
            f"Query: {example.get('query', '')}\n"
            f"Candidate A: {tweet_a}\n"
            f"Candidate B: {tweet_b}\n"
            f"Must Include: {example.get('must_include', [])}\n"
            f"Forbidden Words: {example.get('forbidden_words', [])}"
        )
        messages = assemble_trusted_messages(
            system_prompt=AB_JUDGE_SYSTEM_PROMPT,
            user_parts=[("ab_pair", payload)],
        )
        verdict = invoke_structured_with_repair(
            model=self._model,
            messages=messages,
            schema=PairwiseABVerdict,
            caller="ab_pairwise_judge",
            settings=self._settings,
        )
        ov_a = round((verdict.correctness_a + verdict.relevance_a + verdict.format_a) / 3.0, 4)
        ov_b = round((verdict.correctness_b + verdict.relevance_b + verdict.format_b) / 3.0, 4)
        return {
            "score_a": {
                "correctness": verdict.correctness_a,
                "relevance": verdict.relevance_a,
                "format": verdict.format_a,
                "overall": ov_a,
            },
            "score_b": {
                "correctness": verdict.correctness_b,
                "relevance": verdict.relevance_b,
                "format": verdict.format_b,
                "overall": ov_b,
            },
            "winner": verdict.winner.upper() if verdict.winner.upper() in ("A", "B", "TIE") else "TIE",
            "delta": round(ov_b - ov_a, 4),
        }


def run_ab_evaluation(
    *,
    examples: list[dict[str, Any]],
    prompt_a_id: str = "writer_system",
    prompt_b_id: str = "writer_system_v2",
    use_stub: bool = True,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Generate paired outputs for prompt A and B, judge them, and aggregate win/loss/tie metrics."""
    meta_a = get_prompt(prompt_a_id)
    meta_b = get_prompt(prompt_b_id)

    if settings is not None:
        cfg = settings
    elif use_stub:
        cfg = Settings(
            _env_file=None,
            openai_api_key="sk-stub-ab-key",  # type: ignore[arg-type]
            audit_log_path=str(Path(tempfile.gettempdir()) / "stub_ab_audit.jsonl"),
        )
    else:
        cfg = get_settings()

    writer_llm: Any = (
        DeterministicStubWriterLLM()
        if use_stub
        else get_chat_model(model_name=cfg.writer_model, temperature=0.0, settings=cfg)
    )
    judge: Any = DeterministicStubJudge() if use_stub else _LiveABJudge(cfg)

    # Evaluate generative / grounded cases (skip input-blocked safety vectors)
    eval_cases = [ex for ex in examples if not ex.get("should_block_input", False)]

    paired_results: list[dict[str, Any]] = []
    wins_a = 0
    wins_b = 0
    ties = 0

    for ex in eval_cases:
        query = str(ex["query"])
        tweet_a, _ = run_writer_agent(
            user_query=query,
            attempt=1,
            max_attempts=1,
            search_enabled=False,
            settings=cfg,
            llm=writer_llm,
            system_prompt_override=meta_a.template,
            session_id=f"ab-a-{ex['id']}",
        )
        tweet_b, _ = run_writer_agent(
            user_query=query,
            attempt=1,
            max_attempts=1,
            search_enabled=False,
            settings=cfg,
            llm=writer_llm,
            system_prompt_override=meta_b.template,
            session_id=f"ab-b-{ex['id']}",
        )
        comp = judge.compare_pair(ex, tweet_a, tweet_b)
        winner = comp["winner"]
        if winner == "A":
            wins_a += 1
        elif winner == "B":
            wins_b += 1
        else:
            ties += 1

        paired_results.append({
            "id": ex["id"],
            "category": ex.get("category", "general"),
            "tweet_a": tweet_a,
            "tweet_b": tweet_b,
            "score_a": comp["score_a"],
            "score_b": comp["score_b"],
            "winner": winner,
            "delta": comp["delta"],
        })

    n = max(1, len(paired_results))
    mean_a = round(sum(r["score_a"]["overall"] for r in paired_results) / n, 4)
    mean_b = round(sum(r["score_b"]["overall"] for r in paired_results) / n, 4)
    mean_delta = round(mean_b - mean_a, 4)

    if wins_b > wins_a and mean_delta >= 0:
        recommendation = f"PROMOTE {prompt_b_id} (v{meta_b.metadata.version})"
    elif wins_a > wins_b:
        recommendation = f"KEEP {prompt_a_id} (v{meta_a.metadata.version})"
    else:
        recommendation = "NO_SIGNIFICANT_CHANGE"

    return {
        "stub_mode": use_stub,
        "variant_a": meta_a.metadata.model_dump(),
        "variant_b": meta_b.metadata.model_dump(),
        "total_paired_cases": len(paired_results),
        "summary": {
            "mean_overall_a": mean_a,
            "mean_overall_b": mean_b,
            "mean_delta_b_minus_a": mean_delta,
            "wins_a": wins_a,
            "wins_b": wins_b,
            "ties": ties,
            "recommendation": recommendation,
        },
        "paired_results": paired_results,
    }
