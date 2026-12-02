"""Synthetic evaluation data generation pipeline with validation, deduplication, and human-review sampling (S23-P2)."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from app.config import Settings, get_settings
from app.llm.client import get_structured_model
from app.llm.repair import invoke_structured_with_repair
from app.prompts.trust import assemble_trusted_messages
from evals.metrics.hf_eval_metrics import compute_constraint_adherence
from evals.stub_models import STUB_REPORT_HEADER, DeterministicStubJudge

DATASETS_DIR = Path(__file__).resolve().parent / "datasets"

SYNTHETIC_SYSTEM_PROMPT = """You generate realistic tweet-generation evaluation examples and rubric labels.
Return strictly valid JSON conforming to the SyntheticExample schema. Every generated tweet must obey max_char_limit <= 280."""


class SyntheticLabel(BaseModel):
    """Auto-generated rubric label attached to a synthetic example."""

    correctness: int = Field(ge=1, le=5)
    relevance: int = Field(ge=1, le=5)
    format: int = Field(ge=1, le=5)
    overall_pass: bool
    label_source: str


class SyntheticExample(BaseModel):
    """Schema for a synthetic evaluation example."""

    id: str
    category: str
    task_type: str
    query: str
    candidate_tweet: str
    ground_truth_reference: str
    must_include: list[str] = Field(default_factory=list)
    forbidden_words: list[str] = Field(default_factory=list)
    required_hashtags: list[str] = Field(default_factory=list)
    max_char_limit: int = Field(default=280, ge=20, le=280)
    synthetic_label: SyntheticLabel


_STUB_SEEDS: list[dict[str, Any]] = [
    ("tech_announcement", "generative_tweet", "Announce 'AsyncQueue', a Redis-backed Python worker queue handling 25k jobs/sec.", ["AsyncQueue", "25k"], [], [], 280, "AsyncQueue brings Redis-backed task processing to Python at 25k jobs/sec with typed retries."),
    ("tech_announcement", "generative_tweet", "Announce 'GraphDiff', a CLI visualizer for LangGraph state deltas.", ["GraphDiff", "LangGraph"], [], [], 280, "Shipped GraphDiff: inspect every LangGraph state delta across multi-step runs from your terminal."),
    ("tech_announcement", "generative_tweet", "Announce 'TokenTrim', a prompt compressor cutting input tokens by 35%.", ["TokenTrim", "35%"], [], [], 280, "TokenTrim compresses repetitive prompt boilerplate by 35% without altering schema outputs."),
    ("product_launch", "generative_tweet", "Launch 'CanaryGate', automated shadow-traffic regression checks for LLM prompts.", ["CanaryGate", "shadow"], [], [], 280, "CanaryGate runs shadow-traffic prompt regressions before any model upgrade hits production."),
    ("product_launch", "generative_tweet", "Launch 'VaultProxy', a zero-trust API key scrubber for AI agent logs.", ["VaultProxy", "API key"], [], [], 280, "Keep credentials out of telemetry. VaultProxy scrubs API keys and bearer tokens before logs leave memory."),
    ("product_launch", "generative_tweet", "Announce 'EvalPulse', CI badges for prompt pass rate and latency.", ["EvalPulse", "CI"], [], [], 280, "Track prompt quality like test coverage. EvalPulse adds pass-rate and latency gates to every PR."),
    ("educational_explainer", "generative_tweet", "Explain why KS tests complement PSI for continuous feature drift.", ["KS test", "PSI"], [], [], 280, "PSI tracks binned shifts while the Kolmogorov-Smirnov test catches continuous distribution drift without bin artifacts."),
    ("educational_explainer", "generative_tweet", "Explain why structured output repair loops need a max-attempt cap.", ["repair", "cap"], [], [], 280, "A schema repair loop fixes transient JSON glitches, but a strict max-attempt cap prevents infinite retry bills."),
    ("educational_explainer", "generative_tweet", "Explain why A/B judge prompts should swap candidate order.", ["A/B", "order"], [], [], 280, "LLM judges often exhibit position bias. Swapping A/B order during evals keeps pairwise scores honest."),
    ("constraint_adherence", "structured_review", "Announce 'MetricHub' under 150 chars with #Observability and no exclamation marks.", ["MetricHub"], ["!"], ["#Observability"], 150, "MetricHub unifies traces, token costs, and latency percentiles in one lightweight collector. #Observability"),
    ("constraint_adherence", "structured_review", "Pitch 'FastIndex' without saying 'revolutionary' or 'magic' under 160 chars.", ["FastIndex"], ["revolutionary", "magic"], [], 160, "FastIndex builds deterministic inverted indexes in 12ms per 10k docs with predictable memory usage."),
    ("constraint_adherence", "structured_review", "Share a Docker image slimming tip with #DevOps under 180 chars.", ["Docker"], [], ["#DevOps"], 180, "Multi-stage Docker builds strip compilers from runtime images, shrinking Python containers by 70%. #DevOps"),
    ("realtime_search_grounding", "search_grounded_tweet", "Highlight how OpenTelemetry spans trace multi-turn LangGraph nodes.", ["OpenTelemetry", "LangGraph"], [], [], 280, "OpenTelemetry spans map each LangGraph node transition and tool call into one unified trace tree."),
    ("realtime_search_grounding", "search_grounded_tweet", "Explain how DuckDuckGo acts as a zero-key search fallback after Tavily.", ["DuckDuckGo", "Tavily"], [], [], 280, "Using Tavily as primary search with DuckDuckGo fallback keeps agent grounding active without single-vendor lock-in."),
    ("agent_tool_decision", "generative_tweet", "Share a tip on keeping tool whitelists minimal for autonomous agents.", ["whitelist", "tool"], [], [], 280, "Restrict autonomous agents to an explicit tool whitelist and validate every argument schema before execution."),
]


def _norm_query(text: str) -> str:
    return re.sub(r"\s+", " ", text.lower().strip())


def generate_synthetic_dataset(
    *,
    count: int = 15,
    use_stub: bool = True,
    gold_path: Path = DATASETS_DIR / "gold_dataset.json",
    settings: Settings | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Generate synthetic examples + labels, deduplicated against gold, plus a 5-item human-review sample."""
    gold_items = json.loads(gold_path.read_text(encoding="utf-8")) if gold_path.exists() else []
    existing_queries = {_norm_query(item["query"]) for item in gold_items}

    generated: list[dict[str, Any]] = []
    stub_judge = DeterministicStubJudge()

    if use_stub:
        for i, seed in enumerate(_STUB_SEEDS[:count], start=1):
            cat, task_type, query, must_inc, forbidden, hashtags, limit, tweet = seed
            if _norm_query(query) in existing_queries:
                continue
            existing_queries.add(_norm_query(query))
            raw_ex: dict[str, Any] = {
                "id": f"synth_{i:02d}",
                "category": cat,
                "task_type": task_type,
                "query": query,
                "candidate_tweet": tweet,
                "ground_truth_reference": tweet,
                "must_include": must_inc,
                "forbidden_words": forbidden,
                "required_hashtags": hashtags,
                "max_char_limit": limit,
            }
            compliance = compute_constraint_adherence(
                prediction=tweet,
                must_include=must_inc,
                forbidden_words=forbidden,
                required_hashtags=hashtags,
                max_char_limit=limit,
            )
            scored = stub_judge.score_example(raw_ex, tweet)
            label = SyntheticLabel(
                correctness=max(1, min(5, round(scored["correctness"] * 5))),
                relevance=max(1, min(5, round(scored["relevance"] * 5))),
                format=5 if compliance["score"] == 1.0 else max(1, round(scored["format"] * 5)),
                overall_pass=bool(scored["passed"]),
                label_source="deterministic_stub_generator",
            )
            validated = SyntheticExample(**raw_ex, synthetic_label=label)
            record = validated.model_dump()
            record["provenance_notice"] = STUB_REPORT_HEADER
            generated.append(record)
    else:
        cfg = settings or get_settings()
        model = get_structured_model(
            schema=SyntheticExample,
            model_name=cfg.writer_model,
            temperature=0.4,
            settings=cfg,
        )
        categories = [
            "tech_announcement",
            "product_launch",
            "educational_explainer",
            "constraint_adherence",
            "agent_tool_decision",
        ]
        for i in range(1, count + 1):
            cat = categories[(i - 1) % len(categories)]
            messages = assemble_trusted_messages(
                system_prompt=SYNTHETIC_SYSTEM_PROMPT,
                user_parts=[("synthetic_seed", f"Generate 1 unique synthetic example id='synth_{i:02d}' in category='{cat}'.")],
            )
            ex = invoke_structured_with_repair(
                model=model,
                messages=messages,
                schema=SyntheticExample,
                caller="synthetic_data_generator",
                settings=cfg,
            )
            if _norm_query(ex.query) in existing_queries:
                continue
            existing_queries.add(_norm_query(ex.query))
            rec = ex.model_dump()
            rec["provenance_notice"] = f"Generated with model {cfg.writer_model}"
            generated.append(rec)

    # Stratified sample (1 per distinct category up to 5 items) for human review
    review_sample: list[dict[str, Any]] = []
    seen_cats: set[str] = set()
    for item in generated:
        if item["category"] not in seen_cats:
            seen_cats.add(item["category"])
            review_sample.append({
                **item,
                "human_review_status": "PENDING_REVIEW",
                "human_reviewer": None,
                "human_override_pass": None,
                "human_notes": "",
            })
        if len(review_sample) >= 5:
            break

    return generated, review_sample
