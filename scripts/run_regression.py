"""CLI script for prompt regression evaluation and CI merge gate enforcement (S25-P2/P3)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from evals.regression import BaselineMissingError, run_prompt_regression
from evals.stub_models import STUB_REPORT_HEADER

DATASETS_DIR = Path(__file__).resolve().parent.parent / "evals" / "datasets"
BASELINES_DIR = Path(__file__).resolve().parent.parent / "evals" / "baselines"
REPORTS_DIR = Path(__file__).resolve().parent.parent / "evals" / "result_reports"


def render_markdown(report: dict[str, Any], *, is_stub: bool) -> str:
    """Render regression gate report as Markdown."""
    lines: list[str] = []
    if is_stub:
        lines.extend([STUB_REPORT_HEADER, ""])

    meta = report["prompt_metadata"]
    s = report["summary"]
    g = report["gate"]
    lines.extend([
        "# Prompt Regression & Merge Gate Report",
        "",
        f"- **Prompt**: `{meta['prompt_id']}` v`{meta['version']}` (owner: `{meta['owner']}`, target: `{meta['target_model']}`)",
        f"- **Gate Result**: `{'PASS' if g['passed'] else 'FAIL'}`",
        f"- **Current Score**: `{g['current_score']:.4f}`",
        f"- **Stored Baseline**: `{g['baseline_score']:.4f}`",
        f"- **Drop (%)**: `{g['drop_pct']:+.2f}%` (max allowed drop: `{g['max_drop_pct']:.2f}%`)",
        f"- **Reason**: {g['reason']}",
        "",
        "## Score Breakdown",
        "| Metric | Value |",
        "| :--- | :---: |",
        f"| Mean Correctness | {s['mean_correctness']:.4f} |",
        f"| Mean Relevance | {s['mean_relevance']:.4f} |",
        f"| Mean Format | {s['mean_format']:.4f} |",
        f"| Mean Overall | {s['mean_overall']:.4f} |",
        f"| Pass Rate | {s['pass_rate'] * 100:.2f}% |",
    ])
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run prompt regression suite and CI merge gate")
    parser.add_argument("--dataset", type=Path, default=DATASETS_DIR / "gold_dataset.json")
    parser.add_argument("--prompt-id", type=str, default="writer_system")
    parser.add_argument(
        "--baseline-path",
        type=Path,
        default=None,
        help="Baseline JSON (default: gold_baseline-stub.json with --stub, gold_baseline.json otherwise).",
    )
    parser.add_argument("--output-dir", type=Path, default=REPORTS_DIR)
    parser.add_argument("--max-drop-pct", type=float, default=5.0)
    parser.add_argument("--min-score", type=float, default=0.70)
    parser.add_argument(
        "--update-baseline",
        action="store_true",
        help="Overwrite the baseline with this run; refused unless the gate passed (or --force).",
    )
    parser.add_argument(
        "--init-baseline",
        action="store_true",
        help="Create the baseline if it does not exist yet (otherwise a missing baseline is an error).",
    )
    parser.add_argument("--force", action="store_true", help="Allow --update-baseline even when the gate failed.")
    parser.add_argument("--stub", action="store_true")
    args = parser.parse_args(argv)
    if args.baseline_path is None:
        args.baseline_path = BASELINES_DIR / ("gold_baseline-stub.json" if args.stub else "gold_baseline.json")

    examples = json.loads(args.dataset.read_text(encoding="utf-8"))
    try:
        report = run_prompt_regression(
            examples=examples,
            prompt_id=args.prompt_id,
            use_stub=args.stub,
            baseline_path=args.baseline_path,
            init_baseline=args.init_baseline,
            max_drop_pct=args.max_drop_pct,
            min_score=args.min_score,
        )
    except BaselineMissingError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    gate_passed = bool(report["gate"]["passed"])
    write_baseline = (args.update_baseline or report["baseline_initialized"]) and (gate_passed or args.force)
    if args.update_baseline and not gate_passed and not args.force:
        print("ERROR: refusing to update baseline because the regression gate failed (use --force to override).", file=sys.stderr)
    elif report["baseline_initialized"] and not gate_passed and not args.force:
        print("ERROR: refusing to initialize baseline because the regression gate failed (use --force to override).", file=sys.stderr)

    if write_baseline:
        args.baseline_path.parent.mkdir(parents=True, exist_ok=True)
        baseline_payload = {
            "provenance_notice": STUB_REPORT_HEADER if args.stub else "Real LLM baseline",
            "prompt_id": args.prompt_id,
            "prompt_version": report["prompt_metadata"]["version"],
            "baseline_score": report["summary"]["mean_overall"],
            "pass_rate": report["summary"]["pass_rate"],
            "total_examples": report["total_examples"],
        }
        args.baseline_path.write_text(json.dumps(baseline_payload, indent=2) + "\n", encoding="utf-8")
        print(f"Wrote baseline at {args.baseline_path} -> {baseline_payload['baseline_score']}")

    args.output_dir.mkdir(parents=True, exist_ok=True)
    suffix = "-stub" if args.stub else ""
    json_path = args.output_dir / f"regression-report{suffix}.json"
    md_path = args.output_dir / f"regression-report{suffix}.md"
    json_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    md_path.write_text(render_markdown(report, is_stub=args.stub), encoding="utf-8")

    print(f"Wrote {md_path} and {json_path}")
    print(
        f"Gate={'PASS' if report['gate']['passed'] else 'FAIL'} "
        f"current={report['gate']['current_score']} baseline={report['gate']['baseline_score']}"
    )
    return 0 if report["gate"]["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
