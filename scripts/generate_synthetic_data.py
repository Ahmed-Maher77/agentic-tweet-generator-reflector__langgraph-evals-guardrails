"""CLI script to generate synthetic evaluation examples and human-review sample (S23-P2)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from evals.synthetic_data import generate_synthetic_dataset

DATASETS_DIR = Path(__file__).resolve().parent.parent / "evals" / "datasets"


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate synthetic evaluation dataset and review sample")
    parser.add_argument("--count", type=int, default=15)
    parser.add_argument("--output-dir", type=Path, default=DATASETS_DIR)
    parser.add_argument("--stub", action="store_true", help="Use deterministic offline stub generator")
    args = parser.parse_args()

    generated, review_sample = generate_synthetic_dataset(
        count=args.count,
        use_stub=args.stub,
        gold_path=args.output_dir / "gold_dataset.json",
    )

    suffix = "-stub" if args.stub else ""
    synth_path = args.output_dir / f"synthetic_examples{suffix}.json"
    review_path = args.output_dir / f"synthetic_human_review_sample{suffix}.json"

    synth_path.write_text(json.dumps(generated, indent=2) + "\n", encoding="utf-8")
    review_path.write_text(json.dumps(review_sample, indent=2) + "\n", encoding="utf-8")
    print(f"Generated {len(generated)} synthetic examples -> {synth_path}")
    print(f"Sampled {len(review_sample)} items for human review -> {review_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
