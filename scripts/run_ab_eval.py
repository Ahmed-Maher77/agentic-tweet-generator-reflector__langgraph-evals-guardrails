"""CLI script to execute paired A/B prompt evaluation workflow (S25-P2)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from evals.ab_testing import run_ab_evaluation
from evals.stub_models import STUB_REPORT_HEADER

DATASETS_DIR = Path(__file__).resolve().parent.parent / "evals" / "datasets"
REPORTS_DIR = Path(__file__).resolve().parent.parent / "evals" / "result_reports"


def render_markdown(report: dict[str, Any], *, is_stub: bool) -> str:
    """Render A/B evaluation summary as Markdown."""
    lines: list[str] = []
    if is_stub:
        lines.extend([STUB_REPORT_HEADER, ""])

    va = report["variant_a"]
    vb = report["variant_b"]
    s = report["summary"]
    lines.extend([
        "# Paired A/B Prompt Evaluation Report",
        "",
        f"- **Variant A**: `{va['prompt_id']}` v`{va['version']}` ({va['lifecycle_stage']})",
        f"- **Variant B**: `{vb['prompt_id']}` v`{vb['version']}` ({vb['lifecycle_stage']})",
        f"- **Paired Cases Evaluated**: `{report['total_paired_cases']}`",
        f"- **Recommendation**: `{s['recommendation']}`",
        "",
        "## Aggregated Scores",
        "| Metric | Value |",
        "| :--- | :---: |",
        f"| Mean Overall (A) | {s['mean_overall_a']:.4f} |",
        f"| Mean Overall (B) | {s['mean_overall_b']:.4f} |",
        f"| Delta (B - A) | {s['mean_delta_b_minus_a']:+.4f} |",
        f"| Wins (A / B / Tie) | {s['wins_a']} / {s['wins_b']} / {s['ties']} |",
    ])
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Run paired A/B prompt evaluation")
    parser.add_argument("--dataset", type=Path, default=DATASETS_DIR / "gold_dataset.json")
    parser.add_argument("--prompt-a", type=str, default="writer_system")
    parser.add_argument("--prompt-b", type=str, default="writer_system_v2")
    parser.add_argument("--output-dir", type=Path, default=REPORTS_DIR)
    parser.add_argument("--stub", action="store_true")
    args = parser.parse_args()

    examples = json.loads(args.dataset.read_text(encoding="utf-8"))
    report = run_ab_evaluation(
        examples=examples,
        prompt_a_id=args.prompt_a,
        prompt_b_id=args.prompt_b,
        use_stub=args.stub,
    )

    args.output_dir.mkdir(parents=True, exist_ok=True)
    suffix = "-stub" if args.stub else ""
    json_path = args.output_dir / f"ab-eval-report{suffix}.json"
    md_path = args.output_dir / f"ab-eval-report{suffix}.md"
    json_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    md_path.write_text(render_markdown(report, is_stub=args.stub), encoding="utf-8")

    print(f"Wrote {md_path} and {json_path}")
    print(
        f"A={report['summary']['mean_overall_a']} "
        f"B={report['summary']['mean_overall_b']} "
        f"delta={report['summary']['mean_delta_b_minus_a']:+.4f} "
        f"({report['summary']['wins_a']}/{report['summary']['wins_b']}/{report['summary']['ties']})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
