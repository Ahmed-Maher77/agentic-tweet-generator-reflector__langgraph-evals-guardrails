"""CLI script to execute behavioral suite checks and emit Markdown/JSON report artifacts (S24)."""

from __future__ import annotations

import argparse
import json
import statistics
import tempfile
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

from langchain_core.messages import AIMessage

from app.agents.writer import run_writer_agent
from app.config import Settings
from app.graph.workflow import create_tweet_graph
from app.guardrails.clarification import ClarificationAnalysisResult, analyze_prompt_clarifications
from app.reflection.schemas import ReviewResult
from app.tools.schemas import SearchResult
from evals.behavioral.session_harness import MultiTurnSessionHarness
from evals.metrics.text_metrics import compute_semantic_similarity
from evals.stub_models import STUB_REPORT_HEADER, DeterministicStubWriterLLM

REPORTS_DIR = Path(__file__).resolve().parent.parent / "evals" / "result_reports"


def run_behavioral_checks(tmp_dir: Path) -> dict[str, Any]:
    """Run all 5 behavioral checks using deterministic stub models and return telemetry."""
    cfg = Settings(
        _env_file=None,
        openai_api_key="sk-behavioral-stub-key",  # type: ignore[arg-type]
        audit_log_path=str(tmp_dir / "behavioral_audit.jsonl"),
        schema_violation_log_path=str(tmp_dir / "behavioral_violations.jsonl"),
        structured_output_backoff_base_sec=0.0,
    )

    # 1. Consistency 5x
    cons_prompt = "Announce 'FastGraph', an async Python GNN library giving 3x speedups."
    cons_outputs = [
        run_writer_agent(
            user_query=cons_prompt,
            attempt=1,
            max_attempts=1,
            search_enabled=False,
            settings=cfg,
            llm=DeterministicStubWriterLLM(),
            session_id=f"beh-cons-{i}",
        )[0]
        for i in range(5)
    ]
    sims = [
        compute_semantic_similarity(cons_outputs[i], cons_outputs[j])
        for i in range(5)
        for j in range(i + 1, 5)
    ]
    cons_len_stdev = round(statistics.pstdev([len(x) for x in cons_outputs]), 4)
    cons_mean_sim = round(sum(sims) / len(sims), 4)
    cons_var = round(statistics.pvariance(sims), 6)
    cons_passed = cons_len_stdev <= 10.0 and cons_mean_sim >= 0.85

    # 2. Multi-turn intermediate state trace
    mock_rev = MagicMock()
    mock_rev.invoke.side_effect = [
        ReviewResult(
            decision="REVISE",
            relevance=0.85,
            clarity=0.65,
            professionalism=0.80,
            engagement=0.60,
            requirement_adherence=0.80,
            issues=["Needs sharper hook."],
            feedback="Add concrete speedup details.",
        ),
        ReviewResult(
            decision="PASS",
            relevance=0.95,
            clarity=0.92,
            professionalism=0.92,
            engagement=0.88,
            requirement_adherence=0.95,
            issues=[],
            feedback="Clean.",
        ),
    ]
    graph = create_tweet_graph(
        settings=cfg,
        writer_llm=DeterministicStubWriterLLM(),
        reviewer_model=mock_rev,
    )
    harness = MultiTurnSessionHarness(graph, max_attempts=3, reflection_enabled=True)
    turn1 = harness.run_turn("Announce 'FastGraph' async Python GNN library with 3x speedups.")
    multiturn_passed = (
        turn1.node_sequence == ["input_guardrails", "writer", "reflection", "writer", "reflection", "output_guardrails"]
        and turn1.status == "SUCCESS"
    )

    # 3. Tool-call order and arguments
    mock_tool_llm = MagicMock()
    mock_bound = MagicMock()
    mock_tool_llm.bind_tools.return_value = mock_bound
    mock_bound.invoke.side_effect = [
        AIMessage(content="", tool_calls=[{"name": "search_web", "args": {"query": "Python 3.13 release"}, "id": "c1"}]),
        AIMessage(content="", tool_calls=[{"name": "search_web", "args": {"query": "Python 3.13 PEP 703"}, "id": "c2"}]),
        AIMessage(content="Python 3.13 brings PEP 703 free-threaded mode and a JIT compiler."),
    ]
    observed_queries: list[str] = []

    def fake_search(query: str, settings: Settings | None = None) -> tuple[list[SearchResult], str]:
        observed_queries.append(query)
        return [SearchResult(title="Docs", url="https://docs.python.org", snippet="PEP 703 info")], "tavily"

    with patch("app.agents.writer.execute_web_search", side_effect=fake_search):
        _, used = run_writer_agent(
            user_query="Python 3.13 updates",
            search_enabled=True,
            settings=cfg,
            llm=mock_tool_llm,
            session_id="beh-tool-order",
        )
    tool_order_passed = used and observed_queries == ["Python 3.13 release", "Python 3.13 PEP 703"]

    # 4. Context retention (planted fact)
    mock_pass_rev = MagicMock()
    mock_pass_rev.invoke.return_value = ReviewResult(
        decision="PASS",
        relevance=0.95,
        clarity=0.92,
        professionalism=0.92,
        engagement=0.88,
        requirement_adherence=0.95,
        issues=[],
        feedback="OK.",
    )
    ret_graph = create_tweet_graph(settings=cfg, writer_llm=DeterministicStubWriterLLM(), reviewer_model=mock_pass_rev)
    ret_harness = MultiTurnSessionHarness(ret_graph, max_attempts=2, reflection_enabled=True)
    ret_harness.plant_context_fact("Codename HeliosGrid-742 with 18ms p99 latency.")
    ret_harness.run_turn("Draft a teaser for HeliosGrid-742.")
    ret_harness.run_turn("Share a Python pathlib tip.")
    ret_final = ret_harness.run_turn("Write the launch tweet referencing our earlier codename and latency.")
    retention_passed = ("HeliosGrid-742" in ret_final.tweet) and ("18ms" in ret_final.tweet)

    # 5. Low-confidence escalation
    low_conf = MagicMock()
    low_conf.invoke.return_value = ClarificationAnalysisResult(
        needs_clarification=False,
        confidence=0.40,
        reason="",
        questions=[],
    )
    esc = analyze_prompt_clarifications("Announce our release.", settings=cfg, structured_model=low_conf)
    escalation_passed = esc.needs_clarification and len(esc.questions) >= 1

    checks = [
        {"name": "consistency_5x", "passed": cons_passed, "details": f"len_stdev={cons_len_stdev}, mean_sim={cons_mean_sim}, var={cons_var}"},
        {"name": "multi_turn_intermediate_states", "passed": multiturn_passed, "details": f"nodes={turn1.node_sequence}"},
        {"name": "tool_call_order_and_args", "passed": tool_order_passed, "details": f"queries={observed_queries}"},
        {"name": "context_retention_planted_fact", "passed": retention_passed, "details": f"retained_codename={'HeliosGrid-742' in ret_final.tweet}, retained_18ms={'18ms' in ret_final.tweet}"},
        {"name": "escalation_low_confidence_clarification", "passed": escalation_passed, "details": f"needs_clarification={esc.needs_clarification}, questions={len(esc.questions)}"},
    ]
    all_passed = all(c["passed"] for c in checks)
    return {
        "stub_mode": True,
        "all_passed": all_passed,
        "total_checks": len(checks),
        "passed_checks": sum(1 for c in checks if c["passed"]),
        "checks": checks,
    }


def render_markdown(report: dict[str, Any], *, is_stub: bool) -> str:
    """Render behavioral suite report as Markdown."""
    lines: list[str] = []
    if is_stub:
        lines.extend([STUB_REPORT_HEADER, ""])
    lines.extend([
        "# Behavioral Testing Suite Report",
        "",
        f"- **Overall Status**: `{'PASS' if report['all_passed'] else 'FAIL'}`",
        f"- **Checks Passed**: `{report['passed_checks']} / {report['total_checks']}`",
        "",
        "| Check | Status | Measured Details |",
        "| :--- | :---: | :--- |",
    ])
    for chk in report["checks"]:
        lines.append(f"| {chk['name']} | {'PASS' if chk['passed'] else 'FAIL'} | {chk['details']} |")
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Run behavioral suite and emit report artifacts")
    parser.add_argument("--output-dir", type=Path, default=REPORTS_DIR)
    parser.add_argument("--stub", action="store_true", default=True)
    args = parser.parse_args()

    with tempfile.TemporaryDirectory() as tmp:
        report = run_behavioral_checks(Path(tmp))

    args.output_dir.mkdir(parents=True, exist_ok=True)
    suffix = "-stub" if args.stub else ""
    json_path = args.output_dir / f"behavioral-report{suffix}.json"
    md_path = args.output_dir / f"behavioral-report{suffix}.md"
    json_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    md_path.write_text(render_markdown(report, is_stub=args.stub), encoding="utf-8")
    print(f"Wrote {md_path} and {json_path} (passed {report['passed_checks']}/{report['total_checks']})")
    return 0 if report["all_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
