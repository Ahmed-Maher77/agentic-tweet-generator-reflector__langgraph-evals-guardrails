"""CLI script to execute parallel batch LLM-as-a-judge evaluation with CI threshold gate (S22-P2/P3)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from evals.batch_eval import BatchEvalThresholds, LiveLLMJudge, run_batch_evaluation
from evals.stub_models import STUB_REPORT_HEADER, DeterministicStubJudge

DATASETS_DIR = Path(__file__).resolve().parent.parent / "evals" / "datasets"
REPORTS_DIR = Path(__file__).resolve().parent.parent / "evals" / "result_reports"


def render_markdown(report: dict[str, Any], *, is_stub: bool) -> str:
    """Render batch evaluation report as Markdown."""
    lines: list[str] = []
    if is_stub:
        lines.extend([STUB_REPORT_HEADER, ""])
    s = report["summary"]
    status_str = "PASS" if report["passed_gate"] else "FAIL"
    lines.extend([
        "# Batch LLM-as-a-Judge Evaluation Report",
        "",
        f"- **Gate Status**: `{status_str}`",
        f"- **Examples Evaluated**: `{report['total_examples']}`",
        f"- **Parallel Workers**: `{report['max_workers']}`",
        "",
        "## Aggregated Metrics",
        "| Metric | Score | Threshold |",
        "| :--- | :---: | :---: |",
        f"| Correctness | {s['mean_correctness']:.4f} | >= {report['thresholds']['min_correctness']:.2f} |",
        f"| Relevance | {s['mean_relevance']:.4f} | >= {report['thresholds']['min_relevance']:.2f} |",
        f"| Format | {s['mean_format']:.4f} | >= {report['thresholds']['min_format']:.2f} |",
        f"| Overall | {s['mean_overall']:.4f} | >= {report['thresholds']['min_overall']:.2f} |",
        f"| Pass Rate | {s['pass_rate'] * 100:.2f}% | >= {report['thresholds']['min_pass_rate'] * 100:.1f}% |",
        f"| ROUGE-L (ref items, backend: `{s['rouge_backend']}`) | {s['mean_rougeL']:.4f} | - |",
        f"| BLEU (ref items) | {s['mean_bleu']:.4f} | - |",
        f"| Semantic Similarity (ref items) | {s['mean_semantic_similarity']:.4f} | - |",
        "",
        "## Per-Category Breakdown",
        "| Category | Count | Mean Overall | Pass Rate |",
        "| :--- | :---: | :---: | :---: |",
    ])
    for cat, stats in report["per_category"].items():
        lines.append(
            f"| {cat} | {stats['count']} | {stats['mean_overall']:.4f} | {stats['pass_rate'] * 100:.1f}% |"
        )
    if report["failures"]:
        lines.extend(["", "## Gate Failures"] + [f"- {f}" for f in report["failures"]])
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Run parallel batch LLM-as-a-judge evaluation")
    parser.add_argument("--dataset", type=Path, default=DATASETS_DIR / "gold_dataset.json")
    parser.add_argument("--output-dir", type=Path, default=REPORTS_DIR)
    parser.add_argument("--max-workers", type=int, default=8)
    parser.add_argument("--min-overall", type=float, default=0.75)
    parser.add_argument("--min-pass-rate", type=float, default=0.65)
    parser.add_argument("--stub", action="store_true", help="Use deterministic offline stub judge")
    args = parser.parse_args()

    examples = json.loads(args.dataset.read_text(encoding="utf-8"))
    judge = DeterministicStubJudge() if args.stub else LiveLLMJudge()
    thresholds = BatchEvalThresholds(
        min_overall=args.min_overall,
        min_pass_rate=args.min_pass_rate,
    )
    report = run_batch_evaluation(
        examples=examples,
        judge=judge,
        max_workers=args.max_workers,
        thresholds=thresholds,
    )
    report["stub_mode"] = args.stub

    args.output_dir.mkdir(parents=True, exist_ok=True)
    suffix = "-stub" if args.stub else ""
    json_path = args.output_dir / f"batch-eval-report{suffix}.json"
    md_path = args.output_dir / f"batch-eval-report{suffix}.md"
    json_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    md_path.write_text(render_markdown(report, is_stub=args.stub), encoding="utf-8")

    print(f"Wrote {md_path} and {json_path}")
    print(
        f"Gate={'PASS' if report['passed_gate'] else 'FAIL'} "
        f"mean_overall={report['summary']['mean_overall']} "
        f"pass_rate={report['summary']['pass_rate']}"
    )
    return 0 if report["passed_gate"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
