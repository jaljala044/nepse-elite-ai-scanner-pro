#!/usr/bin/env python3
"""Measure whether invalid SMC Open values equal the preceding session Close.

This is a diagnostic, not an automatic correction. Matching the previous close
is evidence of a possible previous-close substitution, not proof of the true open.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
from collections import Counter
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

REPOSITORY = "jaljala044/nepse-smc-data"
EXPECTED_COMMIT = "ef9e217cd143f840ab22521b51293284d8e7a063"


def number(value: Any) -> Decimal | None:
    try:
        result = Decimal(str(value).strip())
        return result if result.is_finite() else None
    except (InvalidOperation, ValueError, TypeError):
        return None


def git_blob_sha1(content: bytes) -> str:
    return hashlib.sha1(f"blob {len(content)}\0".encode("ascii") + content).hexdigest()


def analyze(audit: dict[str, Any], source_root: Path) -> dict[str, Any]:
    repo = audit.get("repositories", {}).get(REPOSITORY)
    if not isinstance(repo, dict) or repo.get("commit_sha") != EXPECTED_COMMIT:
        raise ValueError("audit does not reference the expected pinned SMC commit")
    counts: Counter[str] = Counter()
    output: list[dict[str, Any]] = []

    for file_audit in repo.get("files", []):
        invalid_rows = file_audit.get("invalid_rows", [])
        if not invalid_rows:
            continue
        path = source_root / str(file_audit["path"])
        raw = path.read_bytes()
        file_sha = hashlib.sha256(raw).hexdigest()
        blob_sha = git_blob_sha1(raw)
        if file_sha != file_audit.get("sha256"):
            raise ValueError(f"SHA-256 mismatch for {file_audit['path']}")
        if blob_sha != file_audit.get("repository_blob_sha"):
            raise ValueError(f"Git blob mismatch for {file_audit['path']}")

        with path.open(encoding="utf-8-sig", newline="") as stream:
            parsed = list(csv.DictReader(stream))

        for invalid in invalid_rows:
            line = int(invalid["line"])
            index = line - 2  # CSV line 1 is the header; first data row is line 2.
            raw_row = invalid.get("row") or {}
            if index < 0 or index >= len(parsed) or parsed[index].get("Date") != raw_row.get("Date"):
                matches = [i for i, row in enumerate(parsed) if row.get("Date") == raw_row.get("Date")]
                if len(matches) != 1:
                    status = "source_line_or_date_ambiguous"
                    previous = None
                    current = raw_row
                else:
                    index = matches[0]
                    current = parsed[index]
                    previous = parsed[index - 1] if index > 0 else None
                    status = "no_previous_session_row" if previous is None else "open_differs_from_previous_close"
            else:
                current = parsed[index]
                previous = parsed[index - 1] if index > 0 else None
                status = "no_previous_session_row" if previous is None else "open_differs_from_previous_close"

            open_value = number(current.get("Open"))
            previous_close = number(previous.get("Close")) if previous else None
            if previous is not None and open_value is not None and previous_close is not None and open_value == previous_close:
                status = "open_equals_previous_session_close"

            counts[status] += 1
            output.append({
                "symbol": file_audit.get("symbol"),
                "date": current.get("Date"),
                "source_line": line,
                "open": current.get("Open"),
                "previous_session_date": previous.get("Date") if previous else None,
                "previous_session_close": previous.get("Close") if previous else None,
                "status": status,
                "source_path": file_audit.get("path"),
                "source_sha256": file_sha,
                "source_git_blob_sha1": blob_sha,
                "automatic_open_correction_allowed": False,
            })

    output.sort(key=lambda row: (str(row["symbol"]), str(row["date"])))
    total = sum(counts.values())
    return {
        "schema_version": "1.0",
        "mode": "diagnostic_only_no_open_correction",
        "source": {"repository": REPOSITORY, "commit_sha": EXPECTED_COMMIT},
        "summary": {
            "invalid_rows": total,
            "open_equals_previous_session_close": counts["open_equals_previous_session_close"],
            "open_differs_from_previous_session_close": counts["open_differs_from_previous_close"],
            "no_previous_session_row": counts["no_previous_session_row"],
            "source_line_or_date_ambiguous": counts["source_line_or_date_ambiguous"],
            "previous_close_available": total - counts["no_previous_session_row"] - counts["source_line_or_date_ambiguous"],
        },
        "rows": output,
        "limitation": "Previous-close equality identifies a likely field substitution pattern; it does not prove the correct opening trade price.",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--audit-report", type=Path, required=True)
    parser.add_argument("--source-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = analyze(json.loads(args.audit_report.read_text(encoding="utf-8")), args.source_root)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(result["summary"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
