"""CLI script to compare LLM judge scores against gold reference labels for judge drift (S22-P3)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from evals.batch_eval import LiveLLMJudge
from evals.judge_drift import evaluate_judge_drift
from evals.stub_models import STUB_REPORT_HEADER, DeterministicStubJudge

DATASETS_DIR = Path(__file__).resolve().parent.parent / "evals" / "datasets"
REPORTS_DIR = Path(__file__).resolve().parent.parent / "evals" / "result_reports"


def render_markdown(report: dict[str, Any], *, is_stub: bool) -> str:
    """Render judge-drift analysis as Markdown."""
    lines: list[str] = []
    if is_stub:
        lines.extend([STUB_REPORT_HEADER, ""])

    ba = report["binary_alignment"]
    lines.extend([
        "# Judge Drift Check Report (Judge vs Gold Reference Labels)",
        "",
        f"- **Examples Compared**: `{report['total_examples']}`",
        f"- **Drift Detected**: `{report['drift_detected']}`",
        f"- **Binary Pass/Fail Agreement**: `{ba['percent_agreement'] * 100:.2f}%`",
        f"- **Binary Cohen's Kappa**: `{ba['cohens_kappa']:.4f}` (min `{report['thresholds']['min_kappa']:.2f}`)",
        "",
        "## Per-Criterion Alignment",
        "| Criterion | MAE | Signed Bias (Judge - Human) | Pearson r | Spearman rho |",
        "| :--- | :---: | :---: | :---: | :---: |",
    ])
    for crit, stats in report["per_criterion"].items():
        lines.append(
            f"| {crit.title()} | {stats['mae']:.4f} | {stats['signed_bias']:+.4f} | "
            f"{stats['pearson_r']:.4f} | {stats['spearman_rho']:.4f} |"
        )
    if report["drift_reasons"]:
        lines.extend(["", "## Drift Alerts"] + [f"- {r}" for r in report["drift_reasons"]])
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Check LLM judge drift against gold reference labels")
    parser.add_argument("--dataset", type=Path, default=DATASETS_DIR / "gold_dataset.json")
    parser.add_argument("--output-dir", type=Path, default=REPORTS_DIR)
    parser.add_argument("--stub", action="store_true", help="Use deterministic offline stub judge")
    args = parser.parse_args()

    examples = json.loads(args.dataset.read_text(encoding="utf-8"))
    judge = DeterministicStubJudge() if args.stub else LiveLLMJudge()
    report = evaluate_judge_drift(examples=examples, judge=judge)
    report["stub_mode"] = args.stub

    args.output_dir.mkdir(parents=True, exist_ok=True)
    suffix = "-stub" if args.stub else ""
    json_path = args.output_dir / f"judge-drift-report{suffix}.json"
    md_path = args.output_dir / f"judge-drift-report{suffix}.md"
    json_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    md_path.write_text(render_markdown(report, is_stub=args.stub), encoding="utf-8")

    print(f"Wrote {md_path} and {json_path}")
    print(
        f"drift_detected={report['drift_detected']} "
        f"binary_kappa={report['binary_alignment']['cohens_kappa']}"
    )
    return 0 if not report["drift_detected"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
