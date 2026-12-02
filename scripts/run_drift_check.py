"""CLI script to run PSI and Kolmogorov-Smirnov query drift checks against the gold dataset (S23-P3)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from evals.drift import detect_query_drift

DATASETS_DIR = Path(__file__).resolve().parent.parent / "evals" / "datasets"
REPORTS_DIR = Path(__file__).resolve().parent.parent / "evals" / "result_reports"


def _render_table(label: str, result: dict[str, Any]) -> list[str]:
    lines = [
        f"## {label}",
        f"- **Drift Detected**: `{result['drift_detected']}`",
        f"- **Drifted Features**: `{', '.join(result['drifted_features']) or 'none'}`",
        "",
        "| Feature | PSI | KS D | KS p-value | Baseline Mean | Incoming Mean | Flagged |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for feat, stats in result["features"].items():
        lines.append(
            f"| {feat} | {stats['psi']:.4f} | {stats['ks_statistic']:.4f} | "
            f"{stats['ks_p_value']:.6f} | {stats['baseline_mean']:.2f} | "
            f"{stats['incoming_mean']:.2f} | {stats['drift_flagged']} |"
        )
    lines.append("")
    return lines


def main() -> int:
    parser = argparse.ArgumentParser(description="Run PSI and KS query drift checks")
    parser.add_argument("--gold-dataset", type=Path, default=DATASETS_DIR / "gold_dataset.json")
    parser.add_argument("--synthetic-dataset", type=Path, default=DATASETS_DIR / "synthetic_examples-stub.json")
    parser.add_argument("--output-dir", type=Path, default=REPORTS_DIR)
    args = parser.parse_args()

    gold = json.loads(args.gold_dataset.read_text(encoding="utf-8"))
    baseline_queries = [x["query"] for x in gold]

    # Existing curated benchmark queries (in-distribution check)
    repo_eval_queries: list[str] = []
    for fname in ("llm_generation.json", "rag_search.json", "agentic_workflow.json", "agent_tool_calling.json", "system_specific.json"):
        fpath = DATASETS_DIR / fname
        if fpath.exists():
            repo_eval_queries.extend(x["query"] for x in json.loads(fpath.read_text(encoding="utf-8")))

    in_dist_queries = repo_eval_queries or baseline_queries[:16]

    shifted_queries = [
        "Explain macroeconomic quantitative tightening policy impacts on sovereign bond yield curves in Q4 with detailed multi-paragraph statistical commentary and citations #Economics #Macro #Bonds #Finance",
        "Write an ultra-long technical breakdown comparing distributed Paxos vs Raft consensus state replication logs across 5 geo-replicated datacenters under split-brain partitions #DistributedSystems #Consensus",
        "Draft a concise post about sourdough bread hydration ratios for weekend bakers #Baking #Food",
        "Post a quick recipe for roasted garlic pasta under 140 chars #Cooking #Dinner #Pasta #QuickMeals",
        "Summarize quarterly municipal zoning ordinance revisions for downtown transit corridors without jargon #Urbanism #Transit #Policy #LocalGov #CivicTech",
        "Explain options gamma hedging mechanics in retail derivatives markets under 200 chars #Options #Trading #Quant #Risk",
        "Share tips on pruning heirloom tomato vines in humid coastal greenhouses #Gardening #Horticulture",
        "Announce local community marathon registration deadlines and hydration station locations #Running #Marathon #Community",
    ]

    in_dist_report = detect_query_drift(baseline_queries, in_dist_queries)
    shifted_report = detect_query_drift(baseline_queries, shifted_queries)

    combined = {
        "in_distribution_check": in_dist_report,
        "out_of_distribution_check": shifted_report,
    }

    md_lines = [
        "# Query Distribution Drift Report (PSI & Kolmogorov-Smirnov Test)",
        "",
        f"Baseline dataset: `{args.gold_dataset.name}` (`{len(baseline_queries)}` queries). "
        "Thresholds: `PSI >= 0.25` or `KS p-value < 0.05`.",
        "",
    ]
    md_lines.extend(_render_table("1. In-Distribution Curated Eval Batch", in_dist_report))
    md_lines.extend(_render_table("2. Out-of-Distribution / Shifted Batch (Verification)", shifted_report))

    args.output_dir.mkdir(parents=True, exist_ok=True)
    json_path = args.output_dir / "query-drift-report.json"
    md_path = args.output_dir / "query-drift-report.md"
    json_path.write_text(json.dumps(combined, indent=2) + "\n", encoding="utf-8")
    md_path.write_text("\n".join(md_lines), encoding="utf-8")
    print(f"Wrote {md_path} and {json_path}")
    print(
        f"in_dist_drift={in_dist_report['drift_detected']} "
        f"shifted_drift={shifted_report['drift_detected']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
