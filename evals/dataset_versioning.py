"""Dataset versioning, SHA-256 manifest generation, and integrity verification (S23-P3)."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

DATASETS_DIR = Path(__file__).resolve().parent / "datasets"
MANIFEST_PATH = DATASETS_DIR / "manifest.json"
DATASET_VERSION = "1.0.0"


def compute_normalized_sha256(file_path: Path) -> str:
    """Compute SHA-256 over LF-normalized UTF-8 bytes so Windows/Linux checkouts match."""
    raw = file_path.read_bytes().replace(b"\r\n", b"\n")
    return hashlib.sha256(raw).hexdigest()


def count_records(file_path: Path) -> int:
    """Return top-level JSON record count (list length or dict key count)."""
    data = json.loads(file_path.read_text(encoding="utf-8"))
    if isinstance(data, list):
        return len(data)
    if isinstance(data, dict):
        return len(data)
    return 1


def generate_manifest(
    datasets_dir: Path = DATASETS_DIR,
    manifest_path: Path = MANIFEST_PATH,
    version: str = DATASET_VERSION,
) -> dict[str, Any]:
    """Generate a deterministic SHA-256 manifest for all dataset JSON files."""
    files_meta: dict[str, dict[str, Any]] = {}
    for json_file in sorted(datasets_dir.glob("*.json")):
        if json_file.name == manifest_path.name:
            continue
        files_meta[json_file.name] = {
            "sha256": compute_normalized_sha256(json_file),
            "record_count": count_records(json_file),
        }

    manifest: dict[str, Any] = {
        "dataset_version": version,
        "generated_at": datetime.now(UTC).isoformat(),
        "hash_algorithm": "sha256_lf_normalized",
        "files": files_meta,
    }
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


def verify_manifest(
    datasets_dir: Path = DATASETS_DIR,
    manifest_path: Path = MANIFEST_PATH,
) -> tuple[bool, list[str]]:
    """Verify every dataset JSON file in manifest matches its recorded SHA-256 and record count."""
    if not manifest_path.exists():
        return False, [f"Manifest not found at {manifest_path}"]

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    recorded_files: dict[str, dict[str, Any]] = manifest.get("files", {})
    errors: list[str] = []

    for filename, expected in recorded_files.items():
        target = datasets_dir / filename
        if not target.exists():
            errors.append(f"Missing dataset file: {filename}")
            continue
        actual_hash = compute_normalized_sha256(target)
        if actual_hash != expected.get("sha256"):
            errors.append(
                f"Checksum mismatch for {filename}: expected {expected.get('sha256')}, got {actual_hash}"
            )
        actual_count = count_records(target)
        if actual_count != expected.get("record_count"):
            errors.append(
                f"Record count mismatch for {filename}: expected {expected.get('record_count')}, got {actual_count}"
            )

    actual_json_names = {
        p.name for p in datasets_dir.glob("*.json") if p.name != manifest_path.name
    }
    untracked = sorted(actual_json_names - set(recorded_files.keys()))
    for name in untracked:
        errors.append(f"Untracked dataset file not in manifest: {name}")

    return len(errors) == 0, errors


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate or verify dataset SHA-256 manifest")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--generate", action="store_true", help="Generate manifest.json")
    group.add_argument("--verify", action="store_true", help="Verify datasets against manifest.json")
    args = parser.parse_args()

    if args.generate:
        manifest = generate_manifest()
        print(f"Generated manifest v{manifest['dataset_version']} covering {len(manifest['files'])} files.")
        return 0

    ok, errors = verify_manifest()
    if ok:
        print("Dataset manifest verification PASSED (all SHA-256 checksums and counts match).")
        return 0
    for err in errors:
        print(f"ERROR: {err}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
