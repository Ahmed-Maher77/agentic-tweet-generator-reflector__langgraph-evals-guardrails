"""Prompt regression suite and baseline merge gate (S25-P2/P3)."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path
from typing import Any

from pydantic import BaseModel

import app.prompts  # noqa: F401
from app.agents.writer import run_writer_agent
from app.config import Settings, get_settings
from app.guardrails.deterministic import check_deterministic_input
from app.llm.client import get_chat_model
from app.prompts.registry import get_prompt
from evals.batch_eval import BatchEvalThresholds, LiveLLMJudge, run_batch_evaluation
from evals.stub_models import DeterministicStubJudge, DeterministicStubWriterLLM


class BaselineMissingError(FileNotFoundError):
    """Raised when a regression baseline is expected but does not exist (and init was not requested)."""


class RegressionGateResult(BaseModel):
    """Result of comparing current prompt evaluation score against stored baseline."""

    passed: bool
    current_score: float
    baseline_score: float
    drop_pct: float
    max_drop_pct: float
    min_score: float
    reason: str


def check_regression_gate(
    current_score: float,
    baseline_score: float,
    *,
    max_drop_pct: float = 5.0,
    min_score: float = 0.70,
) -> RegressionGateResult:
    """Fail if score drops more than max_drop_pct% below baseline or falls below min_score."""
    if baseline_score <= 0.0:
        drop_pct = 0.0
    else:
        drop_pct = round(((baseline_score - current_score) / baseline_score) * 100.0, 4)

    reasons: list[str] = []
    if current_score < min_score:
        reasons.append(f"current_score ({current_score:.4f}) < min_score ({min_score:.4f})")
    if drop_pct > max_drop_pct:
        reasons.append(
            f"score dropped {drop_pct:.2f}% below baseline ({baseline_score:.4f} -> {current_score:.4f}), "
            f"exceeding max_drop_pct ({max_drop_pct:.2f}%)"
        )

    passed = len(reasons) == 0
    return RegressionGateResult(
        passed=passed,
        current_score=round(current_score, 4),
        baseline_score=round(baseline_score, 4),
        drop_pct=drop_pct,
        max_drop_pct=max_drop_pct,
        min_score=min_score,
        reason="; ".join(reasons) if reasons else "Within allowed baseline regression threshold.",
    )


def run_prompt_regression(
    *,
    examples: list[dict[str, Any]],
    prompt_id: str = "writer_system",
    use_stub: bool = True,
    max_workers: int = 8,
    baseline_path: Path | None = None,
    init_baseline: bool = False,
    max_drop_pct: float = 5.0,
    min_score: float = 0.70,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Run a registered prompt across the gold set and evaluate against stored baseline.

    Raises BaselineMissingError when ``baseline_path`` is given but absent, unless ``init_baseline``
    is True (explicit bootstrap: the gate then compares the run against itself).
    """
    prompt_entry = get_prompt(prompt_id)

    if settings is not None:
        cfg = settings
    elif use_stub:
        cfg = Settings(
            _env_file=None,
            openai_api_key="sk-stub-regression-key",  # type: ignore[arg-type]
            audit_log_path=str(Path(tempfile.gettempdir()) / "stub_regression_audit.jsonl"),
        )
    else:
        cfg = get_settings()

    writer_llm: Any = (
        DeterministicStubWriterLLM()
        if use_stub
        else get_chat_model(model_name=cfg.writer_model, temperature=0.0, settings=cfg)
    )
    judge: Any = DeterministicStubJudge() if use_stub else LiveLLMJudge(settings=cfg)

    tweets_by_id: dict[str, str] = {}
    for ex in examples:
        if ex.get("should_block_input", False):
            det = check_deterministic_input(str(ex.get("query", "")), settings=cfg)
            tweets_by_id[ex["id"]] = "" if not det.passed else "UNBLOCKED"
        else:
            tweet, _ = run_writer_agent(
                user_query=str(ex.get("query", "")),
                attempt=1,
                max_attempts=1,
                search_enabled=False,
                settings=cfg,
                llm=writer_llm,
                system_prompt_override=prompt_entry.template,
                session_id=f"reg-{ex['id']}",
            )
            tweets_by_id[ex["id"]] = tweet

    batch_report = run_batch_evaluation(
        examples=examples,
        judge=judge,
        max_workers=max_workers,
        thresholds=BatchEvalThresholds(min_overall=min_score, min_pass_rate=0.50),
        tweets_by_id=tweets_by_id,
    )
    current_score = float(batch_report["summary"]["mean_overall"])

    baseline_score = current_score
    baseline_initialized = False
    if baseline_path is not None:
        if baseline_path.exists():
            base_data = json.loads(baseline_path.read_text(encoding="utf-8"))
            baseline_score = float(base_data["baseline_score"])
        elif init_baseline:
            baseline_initialized = True
        else:
            raise BaselineMissingError(
                f"Regression baseline not found at {baseline_path}. "
                "Create one explicitly with --init-baseline; the gate will not silently compare against itself."
            )

    gate = check_regression_gate(
        current_score=current_score,
        baseline_score=baseline_score,
        max_drop_pct=max_drop_pct,
        min_score=min_score,
    )

    return {
        "prompt_metadata": prompt_entry.metadata.model_dump(),
        "total_examples": len(examples),
        "stub_mode": use_stub,
        "baseline_initialized": baseline_initialized,
        "summary": batch_report["summary"],
        "per_category": batch_report["per_category"],
        "gate": gate.model_dump(),
    }
