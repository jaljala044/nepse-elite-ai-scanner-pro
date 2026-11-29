#!/usr/bin/env python3
"""Regenerate the evidence-gated project file completion register.

Only paths returned by git ls-files are inventoried. Existing human-reviewed
status/evidence fields are preserved; newly discovered files remain UNASSESSED.
"""
from __future__ import annotations

import argparse
import csv
import subprocess
from pathlib import Path

FIELDS = [
    "path", "category", "implementation_status", "test_status",
    "acceptance_status", "priority", "evidence_reference",
    "remaining_work", "reviewed_at",
]
DEFAULTS = {
    "implementation_status": "UNASSESSED",
    "test_status": "NOT_REVIEWED",
    "acceptance_status": "UNASSESSED",
    "priority": "UNASSESSED",
    "evidence_reference": "",
    "remaining_work": "File-level review required; do not infer completion from existence or CI",
    "reviewed_at": "",
}


def classify(path: str) -> str:
    name = Path(path).name
    suffix = Path(name).suffix.lower().lstrip(".")
    if path.startswith("docs/"):
        return "documentation"
    if path.startswith("data/"):
        return "data_or_evidence"
    if path.startswith(".github/"):
        return "ci_or_repository_config"
    if path.startswith("tests/") or "/tests/" in path:
        return "test"
    if suffix in {"py", "js", "mjs", "html", "css", "ts", "tsx"}:
        return "source_code"
    if suffix in {"yml", "yaml", "json", "jsonl", "csv", "txt", "md"}:
        return "configuration_or_documentation"
    return "binary_or_other"


def tracked_paths(root: Path) -> list[str]:
    result = subprocess.run(
        ["git", "-C", str(root), "ls-files", "-z"],
        check=True, capture_output=True,
    )
    return sorted(p for p in result.stdout.decode().split("\0") if p)


def load_existing(path: Path) -> dict[str, dict[str, str]]:
    if not path.exists():
        return {}
    with path.open(newline="", encoding="utf-8") as handle:
        return {row["path"]: row for row in csv.DictReader(handle)}


def build_rows(paths: list[str], existing: dict[str, dict[str, str]]) -> list[dict[str, str]]:
    rows = []
    for path in sorted(set(paths)):
        row = {**DEFAULTS, **existing.get(path, {}), "path": path}
        row["category"] = classify(path)
        rows.append(row)
    return rows


def generate(root: Path, output: Path) -> int:
    old = load_existing(output)
    rows = build_rows(tracked_paths(root), old)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    return len(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument(
        "--output", type=Path,
        default=Path("project/PROJECT_FILE_COMPLETION_REGISTER.csv"),
    )
    args = parser.parse_args()
    count = generate(args.root.resolve(), (args.root / args.output).resolve()
                     if not args.output.is_absolute() else args.output)
    print(f"Updated {count} tracked file records; new records default to UNASSESSED.")


if __name__ == "__main__":
    main()
