"""CLI script to compute inter-annotator agreement (Cohen's kappa) and verify adjudication (S23-P1)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from evals.inter_annotator import evaluate_inter_annotator_agreement

DATASETS_DIR = Path(__file__).resolve().parent.parent / "evals" / "datasets"
REPORTS_DIR = Path(__file__).resolve().parent.parent / "evals" / "result_reports"


def render_markdown(report: dict[str, Any]) -> str:
    """Render inter-annotator agreement metrics as Markdown."""
    op = report["overall_pass"]
    cm = op["confusion_matrix"]
    lines = [
        "# Inter-Annotator Agreement & Adjudication Report",
        "",
        "## Label Provenance (Disclosure)",
        "- **Label Set A (`labels_annotator_a.json`)**: Draft rubric labels across all gold examples, written by an AI coding assistant during this build; not yet reviewed by a human.",
        "- **Label Set B (`labels_annotator_b.json`)**: Independent blinded programmatic annotator (`evals/annotation/secondary_annotator.py`) scoring strictly from prompt, candidate tweet, constraints, trusted context, and deterministic guardrails without access to Set A.",
        "- **Adjudication (`adjudication.json`)**: AI-coding-assistant-drafted resolutions of disagreements between Set A and Set B, stored as `reference_labels` in `gold_dataset.json`; not yet reviewed by a human.",
        "",
        "### Human review pending",
        "The dataset owner must review Label Set A and the adjudication before kappa can be read as human-vs-machine agreement. Until then, it measures agreement between AI-drafted reference labels and the programmatic secondary annotator only.",
        "",
        "## Overall Pass/Fail Agreement",
        f"- **Total Examples**: `{report['total_items']}`",
        f"- **Percent Agreement**: `{op['percent_agreement'] * 100:.2f}%`",
        f"- **Cohen's Kappa (unweighted)**: `{op['cohens_kappa']:.4f}`",
        f"- **Binary Disagreements**: `{op['disagreement_count']}`",
        "",
        "### Confusion Matrix (Set A vs Set B)",
        "| Set A \\ Set B | Pass | Fail |",
        "| :--- | :---: | :---: |",
        f"| **Pass** | {cm['both_pass']} | {cm['a_pass_b_fail']} |",
        f"| **Fail** | {cm['a_fail_b_pass']} | {cm['both_fail']} |",
        "",
        "## Per-Criterion Agreement (1-5 Rubric)",
        "| Criterion | Exact Agreement | Quadratic Weighted Kappa | Unweighted Kappa |",
        "| :--- | :---: | :---: | :---: |",
    ]
    for crit, stats in report["criteria"].items():
        lines.append(
            f"| {crit.title()} | {stats['exact_agreement'] * 100:.2f}% | "
            f"{stats['quadratic_weighted_kappa']:.4f} | {stats['unweighted_kappa']:.4f} |"
        )

    lines.extend([
        "",
        "## Adjudication Coverage",
        f"- **Items With At Least One Disagreement (any field)**: `{report['all_disagreements_count']}`",
        f"- **Adjudicated Records**: `{report['adjudicated_count']}`",
        f"- **Unresolved Disagreements**: `{len(report['unresolved_disagreement_ids'])}`",
    ])
    return "\n".join(lines) + "\n"


def main() -> int:
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    report = evaluate_inter_annotator_agreement(
        labels_a_path=DATASETS_DIR / "labels_annotator_a.json",
        labels_b_path=DATASETS_DIR / "labels_annotator_b.json",
        adjudication_path=DATASETS_DIR / "adjudication.json",
    )
    json_path = REPORTS_DIR / "inter-annotator-report.json"
    md_path = REPORTS_DIR / "inter-annotator-report.md"
    json_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    md_path.write_text(render_markdown(report), encoding="utf-8")
    print(f"Wrote {md_path} and {json_path}")
    print(
        f"Overall Pass Cohen's kappa={report['overall_pass']['cohens_kappa']}, "
        f"unresolved={len(report['unresolved_disagreement_ids'])}"
    )
    return 0 if not report["unresolved_disagreement_ids"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
