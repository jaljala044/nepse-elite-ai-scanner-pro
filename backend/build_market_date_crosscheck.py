#!/usr/bin/env python3
"""Cross-check recent market dates using audited OHLCV and SocrateAI index rows.

Index file presence is a strong activity candidate, not exchange-certified calendar
evidence. No missing date is automatically labelled a holiday or a data failure.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
import re
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlsplit

import httpx

API = "https://api.github.com"
RAW = "https://raw.githubusercontent.com"
INDEX_REPO = "socrateai-official/nepse-open-data"
INDEX_RE = re.compile(r"^ohlc_index/adj_(\d{4}-\d{2}-\d{2})\.csv$")

def index_path_date(path: str) -> str | None:
    match = INDEX_RE.fullmatch(path)
    if not match:
        return None
    try:
        return date.fromisoformat(match.group(1)).isoformat()
    except ValueError:
        return None



def _get(client: httpx.Client, url: str) -> httpx.Response:
    token = os.getenv("GITHUB_TOKEN", "").strip()
    parsed = urlsplit(url)
    if token and parsed.scheme == "https" and parsed.netloc == "api.github.com":
        # Scope the credential to the API origin; never forward it on redirects.
        response = client.get(url, headers={"Authorization": f"Bearer {token}"}, follow_redirects=False)
    else:
        response = client.get(url)
    response.raise_for_status()
    return response


def _num(value: Any) -> Decimal:
    number = Decimal(str(value).strip())
    if not number.is_finite():
        raise ValueError("non_finite_numeric")
    return number


def validate_index_csv(content: bytes, expected_date: str) -> dict[str, Any]:
    digest = hashlib.sha256(content).hexdigest()
    reader = csv.DictReader(io.StringIO(content.decode("utf-8-sig")))
    required = {"date", "symbol", "open", "high", "low", "close", "volume"}
    if not required.issubset(set(reader.fieldnames or [])):
        raise ValueError("index_csv_missing_required_columns")
    raw_rows = [
        raw for raw in reader
        if str(raw.get("symbol", "")).strip().upper() == "NEPSE_INDEX"
    ]
    if not raw_rows:
        raise ValueError("nepse_index_row_missing")
    parsed_rows = []
    validation_errors = []
    for row_number, row in enumerate(raw_rows, 1):
        if str(row["date"]).strip() != expected_date:
            validation_errors.append(f"row_{row_number}:index_row_date_mismatch")
        values = {key: _num(row[key]) for key in ("open", "high", "low", "close", "volume")}
        if any(values[k] <= 0 for k in ("open", "high", "low", "close")) or values["volume"] < 0:
            validation_errors.append(f"row_{row_number}:index_non_positive_price_or_negative_volume")
        if values["high"] < max(values["open"], values["low"], values["close"]):
            validation_errors.append(f"row_{row_number}:index_high_below_ohlc")
        if values["low"] > min(values["open"], values["high"], values["close"]):
            validation_errors.append(f"row_{row_number}:index_low_above_ohlc")
        parsed_rows.append({key: str(values[key]) for key in values})

    signatures = {tuple(sorted(row.items())) for row in parsed_rows}
    duplicate_kind = "none"
    if len(parsed_rows) > 1:
        duplicate_kind = "exact_duplicate_rows" if len(signatures) == 1 else "conflicting_duplicate_rows"
        validation_errors.append(duplicate_kind)
    row_valid = len(parsed_rows) == 1 and not validation_errors
    if row_valid:
        status = "valid_single_row"
    elif duplicate_kind != "none":
        status = duplicate_kind
    else:
        status = "row_validation_error"

    return {
        "date": expected_date,
        "nepse_index_row_valid": row_valid,
        "index_row_status": status,
        "nepse_index_row_count": len(parsed_rows),
        "duplicate_kind": duplicate_kind,
        "validation_errors": validation_errors,
        "nepse_index_rows": parsed_rows,
        "file_bytes": len(content),
        "file_sha256": digest,
    }

def load_floorsheet_dates(paths: list[str | Path]) -> dict[str, dict[str, int]]:
    result: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for manifest in paths:
        with Path(manifest).open(encoding="utf-8") as handle:
            for line_no, line in enumerate(handle, 1):
                if not line.strip():
                    continue
                row = json.loads(line)
                day = date.fromisoformat(str(row["date"])).isoformat()
                source = str(row.get("repo_id") or row.get("repository") or row.get("source_id") or row.get("source") or "").strip()
                if not source or not row.get("path"):
                    raise ValueError(f"{manifest}:{line_no}: missing source or path")
                result[day][source] += 1
    return result


def ohlcv_audit_scope_status(audit: dict[str, Any], day: str) -> str:
    """Return whether a market date is covered by the supplied OHLCV audit."""
    if "start_date" not in audit:
        return "scope_not_recorded"
    start_value = audit.get("start_date")
    if not start_value:
        return "within_audit_scope"
    cutoff = date.fromisoformat(str(start_value))
    return "before_audit_start_date" if date.fromisoformat(day) < cutoff else "within_audit_scope"


def apply_index_anomaly_quarantine(
    index_rows: dict[str, dict[str, Any]],
    manifest: dict[str, Any] | None,
    *,
    source_commit_sha: str,
    repo: str,
) -> list[dict[str, str]]:
    """Mark only exact, reviewed third-party source anomalies as quarantined.

    Quarantine never changes source values or makes an anomalous row valid.
    A date/path/hash/commit mismatch leaves the anomaly unquarantined.
    """
    manifest_repo = str((manifest or {}).get("source_repo") or "").strip()
    if manifest_repo and manifest_repo != repo:
        raise ValueError("index anomaly quarantine manifest source_repo mismatch")
    # A stale manifest remains diagnostic input only: entry-level commit/path/hash
    # checks below leave every anomaly unquarantined against a newer source commit.
    entries = (manifest or {}).get("quarantines", [])
    if not isinstance(entries, list):
        raise ValueError("index anomaly quarantine manifest must contain a list")
    by_date: dict[str, dict[str, Any]] = {}
    for entry in entries:
        if not isinstance(entry, dict):
            raise ValueError("invalid index anomaly quarantine entry")
        day = str(entry.get("date", ""))
        if day in by_date:
            raise ValueError(f"duplicate index anomaly quarantine date: {day}")
        if not all(str(entry.get(key, "")).strip() for key in ("date", "path", "sha256", "reason", "source_commit_sha")):
            raise ValueError("incomplete index anomaly quarantine entry")
        entry_repo = str(entry.get("source_repo") or manifest_repo).strip()
        if not entry_repo:
            raise ValueError("index anomaly quarantine entry requires source_repo or manifest source_repo")
        if entry_repo != repo or (manifest_repo and entry_repo != manifest_repo):
            raise ValueError("index anomaly quarantine source_repo mismatch")
        by_date[day] = {**entry, "source_repo": entry_repo}
    unquarantined = []
    for day, row in sorted(index_rows.items()):
        if row.get("nepse_index_row_valid"):
            continue
        entry = by_date.get(day)
        matches = bool(entry) and (
            entry.get("source_repo") == repo
            and entry.get("source_commit_sha") == source_commit_sha
            and entry.get("path") == row.get("path")
            and entry.get("sha256") == row.get("file_sha256")
        )
        if matches:
            row["quarantine_status"] = "quarantined_exact_source_hash"
            row["quarantine_reason"] = entry["reason"]
        else:
            row["quarantine_status"] = "unquarantined"
            unquarantined.append({"date": day, "status": row["index_row_status"], "errors": row["validation_errors"]})
    return unquarantined


def build_crosscheck(
    audit: dict[str, Any],
    *,
    repo: str = INDEX_REPO,
    recent_index_dates: int = 120,
    floorsheet_manifests: list[str | Path] | None = None,
    workers: int = 8,
    anomaly_quarantine: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if recent_index_dates < 1 or workers < 1 or workers > 16:
        raise ValueError("recent_index_dates must be positive and workers must be 1..16")
    with httpx.Client(timeout=httpx.Timeout(45, connect=15), follow_redirects=True) as client:
        metadata = _get(client, f"{API}/repos/{repo}").json()
        branch = metadata["default_branch"]
        commit = _get(client, f"{API}/repos/{repo}/commits/{quote(branch, safe='')}").json()
        commit_sha = str(commit["sha"])
        tree_sha = str(commit["commit"]["tree"]["sha"])
        tree = _get(client, f"{API}/repos/{repo}/git/trees/{tree_sha}?recursive=1").json()
        if tree.get("truncated"):
            raise RuntimeError("index repository tree is truncated; refusing incomplete inventory")
        index_paths = {}
        for item in tree.get("tree", []):
            path = str(item.get("path", ""))
            day = index_path_date(path)
            if item.get("type") == "blob" and day:
                index_paths[day] = path
        selected_dates = sorted(index_paths)[-recent_index_dates:]
        index_rows: dict[str, dict[str, Any]] = {}
        errors = []
        def fetch_day(day: str) -> dict[str, Any]:
            path = index_paths[day]
            url = f"{RAW}/{repo}/{commit_sha}/{quote(path, safe='/')}"
            content = _get(client, url).content
            return validate_index_csv(content, day) | {"path": path, "url": url}
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = {pool.submit(fetch_day, day): day for day in selected_dates}
            for future in as_completed(futures):
                day = futures[future]
                try:
                    index_rows[day] = future.result()
                except Exception as exc:
                    errors.append({"date": day, "error": f"{type(exc).__name__}: {exc}"})

    unquarantined_index_anomalies = apply_index_anomaly_quarantine(
        index_rows, anomaly_quarantine, source_commit_sha=commit_sha, repo=repo,
    )

    ohlcv_by_repo: dict[str, dict[str, Any]] = {}
    for source_repo, result in audit.get("repositories", {}).items():
        ohlcv_by_repo[source_repo] = {
            str(row["date"]): {"unique_symbols": int(row["unique_symbols"]), "symbols": row.get("symbols", [])}
            for row in result.get("date_coverage", [])
        }
    floorsheet = load_floorsheet_dates(floorsheet_manifests or [])
    rows = []
    for day in selected_dates:
        audit_scope_status = ohlcv_audit_scope_status(audit, day)
        per_repo = (
            {source: dates[day] for source, dates in ohlcv_by_repo.items() if day in dates}
            if audit_scope_status == "within_audit_scope" else None
        )
        fs = dict(floorsheet.get(day, {}))
        rows.append({
            "date": day,
            "ohlcv_audit_scope_status": audit_scope_status,
            "classification": (
                "observed_index_session_candidate"
                if day in index_rows and index_rows[day]["nepse_index_row_valid"]
                else "observed_index_file_with_row_anomaly"
                if day in index_rows
                else "index_file_present_but_row_unverified"
            ),
            "index_row": index_rows.get(day),
            "ohlcv_sources": per_repo,
            "floorsheet_sources_file_count": fs,
            "cross_source_ohlcv_presence": len(per_repo) if per_repo is not None else None,
        })
    return {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "index_source": repo,
        "index_commit_sha": commit_sha,
        "index_files_in_tree": len(index_paths),
        "selected_recent_index_file_dates": len(selected_dates),
        "selected_start_date": selected_dates[0] if selected_dates else None,
        "selected_end_date": selected_dates[-1] if selected_dates else None,
        "observed_index_files": len(index_rows),
        "valid_index_rows": sum(bool(row["nepse_index_row_valid"]) for row in index_rows.values()),
        "index_row_anomaly_dates": [
            {"date": day, "status": row["index_row_status"], "errors": row["validation_errors"]}
            for day, row in sorted(index_rows.items()) if not row["nepse_index_row_valid"]
        ],
        "index_download_errors": errors,
        "unquarantined_index_row_anomaly_dates": unquarantined_index_anomalies,
        "ohlcv_audit_start_date": audit.get("start_date") if "start_date" in audit else None,
        "ohlcv_audit_scope_status": "recorded" if "start_date" in audit else "not_recorded",
        "ohlcv_source_commits": {
            source: result.get("commit_sha") for source, result in audit.get("repositories", {}).items()
        },
        "floorsheet_manifest_files": [str(p) for p in (floorsheet_manifests or [])],
        "dates": rows,
        "limitations": [
            "SocrateAI index files are third-party data, not an exchange-certified session calendar.",
            "Index file presence plus a valid NEPSE_index row is an observed-session candidate, not primary NEPSE evidence.",
            "OHLCV source dates and floorsheet filenames are cross-check signals, not proof of full market-wide completeness.",
            "Missing files are not automatically holidays; they may be publisher gaps, partial publication, or genuine closures.",
            "No date is promoted to verified_open or verified_closed by this report.",
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--audit-report", type=Path, required=True)
    parser.add_argument("--floorsheet-manifest", action="append", default=[])
    parser.add_argument("--recent-index-dates", type=int, default=120)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--anomaly-quarantine", type=Path)
    parser.add_argument("--output", type=Path, default=Path("data/reports/market-date-crosscheck.json"))
    args = parser.parse_args()
    audit = json.loads(args.audit_report.read_text(encoding="utf-8"))
    quarantine = json.loads(args.anomaly_quarantine.read_text(encoding="utf-8")) if args.anomaly_quarantine else None
    report = build_crosscheck(
        audit, recent_index_dates=args.recent_index_dates,
        floorsheet_manifests=args.floorsheet_manifest, workers=args.workers,
        anomaly_quarantine=quarantine,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({
        "output": str(args.output),
        "index_commit_sha": report["index_commit_sha"],
        "selected_dates": report["selected_recent_index_file_dates"],
        "valid_index_rows": report["valid_index_rows"],
        "index_row_anomalies": len(report["index_row_anomaly_dates"]),
        "unquarantined_index_row_anomalies": len(report["unquarantined_index_row_anomaly_dates"]),
        "index_download_errors": len(report["index_download_errors"]),
        "date_range": [report["selected_start_date"], report["selected_end_date"]],
    }, indent=2))
    if report["index_download_errors"] or report["unquarantined_index_row_anomaly_dates"]:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
