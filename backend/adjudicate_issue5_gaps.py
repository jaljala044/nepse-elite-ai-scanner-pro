"""Evidence-gated, retrospective adjudication for Issue #5 equity date gaps.

No absence is inferred from an empty floorsheet or provider response. Only
explicit, source-identified, date-scoped evidence can change a gap's label.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import re
from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.parse import urlsplit
from app.historical_scope import ARCHIVE_START

GAP_REQUIRED = {"repository", "symbol", "trade_date", "gap_status"}
EVIDENCE_REQUIRED = {
    "symbol", "trade_date", "evidence_kind", "authority", "source_id",
    "source_url", "evidence_sha256", "captured_at", "available_at",
    "effective_from", "effective_to", "rights_status",
}
GAP_STATUS = "UNCLASSIFIED_NO_TRADE_OR_MISSING_OR_LIFECYCLE"
OFFICIAL_KINDS = {
    "official_security_no_trade",
    "official_suspension",
    "official_not_listed",
}
OFFICIAL_POSITIVE_KINDS = {"official_positive_trade_observation"}
OBSERVATION_KINDS = {"floorsheet_execution", "counterpart_valid_bar"}
ALLOWED_AUTHORITIES = {"NEPSE", "SEBON"}
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


def _day(value: str, field: str) -> date:
    try:
        parsed = date.fromisoformat(value)
    except (TypeError, ValueError):
        raise ValueError(f"{field} must be canonical YYYY-MM-DD") from None
    if parsed.isoformat() != value:
        raise ValueError(f"{field} must be canonical YYYY-MM-DD")
    return parsed


def _timestamp(value: str, field: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (TypeError, ValueError):
        raise ValueError(f"{field} must be timezone-aware ISO-8601") from None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"{field} must be timezone-aware ISO-8601")
    return parsed


def _finite_decimal(value: str, field: str) -> Decimal:
    try:
        parsed = Decimal(value)
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError(f"{field} must be a finite decimal") from None
    if not parsed.is_finite():
        raise ValueError(f"{field} must be a finite decimal")
    return parsed


def _read_csv(path: Path, required: set[str]) -> tuple[list[dict[str, str]], str]:
    raw_bytes = path.read_bytes()
    digest = hashlib.sha256(raw_bytes).hexdigest()
    try:
        text = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError(f"{path}: CSV must be valid UTF-8: {exc}") from None
    reader = csv.DictReader(io.StringIO(text, newline=""), strict=True)
    headers = reader.fieldnames or []
    if not headers or any(not isinstance(name, str) or not name.strip() for name in headers):
        raise ValueError("CSV headers must be nonblank")
    if len(headers) != len(set(headers)):
        raise ValueError("duplicate CSV headers")
    missing = required - set(headers)
    if missing:
        raise ValueError("missing columns: " + ", ".join(sorted(missing)))
    rows = []
    try:
        for line, row in enumerate(reader, start=2):
            if None in row or any(value is None for value in row.values()):
                raise ValueError(f"malformed CSV row at line {line}")
            for field, value in row.items():
                if value != value.strip():
                    raise ValueError(f"whitespace-padded CSV field at line {line}: {field}")
            rows.append(row)
    except csv.Error as exc:
        raise ValueError(f"malformed CSV quoting: {exc}") from None
    return rows, digest


def adjudicate(gap_csv: Path, evidence_csv: Path, *, decision_cutoff: str | None = None) -> dict:
    gaps, gap_digest = _read_csv(gap_csv, GAP_REQUIRED)
    evidence, evidence_digest = _read_csv(evidence_csv, EVIDENCE_REQUIRED)
    if not gaps:
        raise ValueError("gap inventory must not be empty")
    if not evidence:
        raise ValueError("evidence register must not be empty; use an explicit empty-register file only after documenting the retrieval attempt")

    cutoff = _timestamp(decision_cutoff, "decision_cutoff") if decision_cutoff else None
    gap_map: dict[tuple[str, str], list[dict]] = defaultdict(list)
    seen_gaps = set()
    for line, row in enumerate(gaps, start=2):
        symbol = row["symbol"].upper()
        day = row["trade_date"]
        _day(day, f"gap line {line} trade_date")
        if (not row["repository"] or row["repository"] not in {
                "jaljala044/nepse-smc-data", "jaljala044/nepse-history-starter"}
                or not symbol or row["gap_status"] != GAP_STATUS):
            raise ValueError(f"invalid gap identity or status at line {line}")
        key = (symbol, day)
        source_key = (row["repository"], symbol, day)
        if source_key in seen_gaps:
            raise ValueError(f"duplicate gap source key at line {line}: {source_key}")
        seen_gaps.add(source_key)
        gap_map[key].append(row)

    evidence_map: dict[tuple[str, str], list[dict]] = defaultdict(list)
    seen_evidence = set()
    for line, row in enumerate(evidence, start=2):
        symbol = row["symbol"].upper()
        day = row["trade_date"]
        _day(day, f"evidence line {line} trade_date")
        if not symbol or row["evidence_kind"] not in OFFICIAL_KINDS | OFFICIAL_POSITIVE_KINDS | OBSERVATION_KINDS:
            raise ValueError(f"invalid evidence identity or kind at line {line}")
        if not all(row[field] for field in (
            "authority", "source_id", "source_url", "evidence_sha256",
            "captured_at", "available_at", "effective_from", "rights_status",
        )):
            raise ValueError(f"incomplete evidence provenance at line {line}")
        if not SHA256_RE.fullmatch(row["evidence_sha256"]):
            raise ValueError(f"invalid evidence SHA-256 at line {line}")
        captured = _timestamp(row["captured_at"], f"evidence line {line} captured_at")
        available = _timestamp(row["available_at"], f"evidence line {line} available_at")
        if available < captured:
            raise ValueError(f"evidence available_at precedes captured_at at line {line}")
        effective_from = _day(row["effective_from"], f"evidence line {line} effective_from")
        effective_to = _day(row["effective_to"], f"evidence line {line} effective_to") if row["effective_to"] else None
        target = _day(day, f"evidence line {line} trade_date")
        if effective_to and effective_to < effective_from:
            raise ValueError(f"invalid evidence effective range at line {line}")
        if target < effective_from or (effective_to and target > effective_to):
            raise ValueError(f"evidence effective range does not cover trade date at line {line}")
        kind = row["evidence_kind"]
        if kind in OFFICIAL_KINDS | OFFICIAL_POSITIVE_KINDS:
            if row["authority"] not in ALLOWED_AUTHORITIES:
                raise ValueError(f"official disposition requires NEPSE/SEBON authority at line {line}")
            if row["rights_status"] != "approved":
                raise ValueError(f"official disposition evidence rights not approved at line {line}")
        elif row["rights_status"] != "approved":
            raise ValueError(f"observation evidence rights not approved at line {line}")
        key = (symbol, day)
        if key not in gap_map:
            raise ValueError(f"orphan evidence has no matching gap at line {line}: {key}")
        if kind == "official_security_no_trade" and row["authority"] != "NEPSE":
            raise ValueError(f"explicit no-trade evidence requires NEPSE authority at line {line}")
        if kind in OFFICIAL_POSITIVE_KINDS:
            if row["authority"] != "NEPSE":
                raise ValueError(f"official positive trade evidence requires NEPSE authority at line {line}")
            identity_required = (
                "security_id", "security_identity_source_id", "security_identity_source_url",
                "security_identity_evidence_sha256", "security_identity_rights_status",
                "security_valid_from", "observed_open", "observed_high", "observed_low",
                "observed_close", "observed_volume",
            )
            if any(not row.get(field, "") for field in identity_required):
                raise ValueError(f"official positive trade evidence lacks effective-dated security identity or OHLCV at line {line}")
            if not re.fullmatch(r"[1-9][0-9]*", row["security_id"]):
                raise ValueError(f"official positive trade security_id must be a positive integer at line {line}")
            if row["security_identity_rights_status"] != "approved":
                raise ValueError(f"official positive trade identity rights not approved at line {line}")
            if not SHA256_RE.fullmatch(row["security_identity_evidence_sha256"]):
                raise ValueError(f"invalid security identity evidence SHA-256 at line {line}")
            identity_from = _day(row["security_valid_from"], f"evidence line {line} security_valid_from")
            identity_to = _day(row["security_valid_to"], f"evidence line {line} security_valid_to") if row.get("security_valid_to") else None
            if identity_to and identity_to < identity_from:
                raise ValueError(f"invalid security identity effective range at line {line}")
            if target < identity_from or (identity_to and target > identity_to):
                raise ValueError(f"security identity effective range does not cover trade date at line {line}")
            identity_url = urlsplit(row["security_identity_source_url"])
            if (identity_url.scheme != "https" or not identity_url.hostname
                    or identity_url.username is not None or identity_url.password is not None):
                raise ValueError(f"security identity source_url must be an absolute HTTPS URL without userinfo at line {line}")
            prices = {
                field: _finite_decimal(row[field], f"evidence line {line} {field}")
                for field in ("observed_open", "observed_high", "observed_low", "observed_close", "observed_volume")
            }
            if any(prices[field] <= 0 for field in prices):
                raise ValueError(f"official positive trade OHLCV values must be positive at line {line}")
            if prices["observed_volume"] != prices["observed_volume"].to_integral_value():
                raise ValueError(f"official positive trade volume must be an integer at line {line}")
            if (prices["observed_high"] < max(prices["observed_open"], prices["observed_close"], prices["observed_low"])
                    or prices["observed_low"] > min(prices["observed_open"], prices["observed_close"], prices["observed_high"])):
                raise ValueError(f"official positive trade OHLC geometry is invalid at line {line}")
        parsed_url = urlsplit(row["source_url"])
        if (parsed_url.scheme != "https" or not parsed_url.hostname
                or parsed_url.username is not None or parsed_url.password is not None):
            raise ValueError(f"evidence source_url must be an absolute HTTPS URL without userinfo at line {line}")
        identity = (key, kind, row["source_id"], row["evidence_sha256"])
        if identity in seen_evidence:
            raise ValueError(f"duplicate evidence identity at line {line}")
        seen_evidence.add(identity)
        item = dict(row)
        item["_available"] = available
        evidence_map[key].append(item)

    results = []
    archive_start = ARCHIVE_START.isoformat()
    legacy_scope = {"end_exclusive": archive_start, "gap_source_rows": 0,
                    "unique_symbol_date_keys": 0, "evidence_rows": 0}
    for key, source_gap_rows in sorted(gap_map.items()):
        if key[1] < archive_start:
            legacy_scope["gap_source_rows"] += len(source_gap_rows)
            legacy_scope["unique_symbol_date_keys"] += 1
            legacy_scope["evidence_rows"] += len(evidence_map.get(key, ()))
            continue
        records = evidence_map.get(key, [])
        kinds = {item["evidence_kind"] for item in records}
        official = kinds & OFFICIAL_KINDS
        official_positive = kinds & OFFICIAL_POSITIVE_KINDS
        observations = kinds & OBSERVATION_KINDS
        positive_rows = [item for item in records if item["evidence_kind"] in OFFICIAL_POSITIVE_KINDS]
        positive_signatures = {
            (
                item["security_id"], item["observed_open"], item["observed_high"],
                item["observed_low"], item["observed_close"], item["observed_volume"],
                item["security_identity_evidence_sha256"],
            )
            for item in positive_rows
        }
        positive_conflict = len(positive_signatures) > 1
        if len(official) > 1 or (official and (official_positive or observations)) or positive_conflict:
            disposition = "conflicting_evidence_quarantined"
            reason = "official_disposition_and_or_execution_or_counterpart_observation_conflict"
        elif official_positive:
            disposition = "verified_missing"
            reason = "NEPSE_positive_trade_bar_with_effective_dated_security_identity; source_archive_bar_missing"
        elif official == {"official_security_no_trade"}:
            disposition = "verified_no_trade"
            reason = "explicit_date_scoped_official_no_trade_evidence"
        elif official == {"official_suspension"}:
            disposition = "verified_suspended"
            reason = "explicit_date_scoped_official_suspension_evidence"
        elif official == {"official_not_listed"}:
            disposition = "verified_not_listed"
            reason = "explicit_date_scoped_official_not_listed_evidence"
        elif "floorsheet_execution" in observations:
            disposition = "execution_evidence_without_source_bar"
            reason = "rights_cleared_contract_evidence_requires_bar_reconciliation"
        elif "counterpart_valid_bar" in observations:
            disposition = "counterpart_bar_present_not_authoritative"
            reason = "other_source_bar_does_not_establish_authoritative_value"
        else:
            disposition = "unresolved_no_qualifying_evidence"
            reason = "no_explicit_date_scoped_qualifying_evidence"

        latest_available = max((item["_available"] for item in records), default=None)
        point_in_time_eligible = bool(
            cutoff and records and latest_available and latest_available <= cutoff
        )
        results.append({
            "symbol": key[0],
            "trade_date": key[1],
            "gap_source_count": len(source_gap_rows),
            "gap_sources": ";".join(sorted({r["repository"] for r in source_gap_rows})),
            "evidence_count": len(records),
            "evidence_kinds": ";".join(sorted(kinds)),
            "disposition": disposition,
            "reason": reason,
            "latest_evidence_available_at": latest_available.isoformat() if latest_available else "",
            "point_in_time_eligible_at_cutoff": point_in_time_eligible,
            "evidence_refs": ";".join(sorted({r["source_id"] for r in records})),
            "canonical_promotion_allowed": False,
            "training_promotion_allowed": False,
            "raw_source_modified": False,
        })

    counts = {}
    for row in results:
        counts[row["disposition"]] = counts.get(row["disposition"], 0) + 1
    return {
        "report_type": "issue5_evidence_gated_gap_adjudication",
        "gap_csv_sha256": gap_digest,
        "evidence_csv_sha256": evidence_digest,
        "required_scope_start": archive_start,
        "gap_source_rows": len(gaps) - legacy_scope["gap_source_rows"],
        "unique_symbol_date_keys": len(results),
        "evidence_rows": len(evidence) - legacy_scope["evidence_rows"],
        "legacy_audit_scope": legacy_scope,
        "disposition_counts": dict(sorted(counts.items())),
        "decision_cutoff": decision_cutoff,
        "adjudication_complete": False,
        "independent_review_required": True,
        "canonical_or_training_promotion": False,
        "raw_source_modified": False,
        "results": results,
    }



def write_outputs_exclusive(output_dir: Path, report: dict) -> None:
    """Create both adjudication reports without following or overwriting existing paths."""
    if output_dir.is_symlink():
        raise FileExistsError("adjudication output directory must not be a symlink")
    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / "issue5_gap_adjudication.json"
    csv_path = output_dir / "issue5_gap_adjudication.csv"
    destinations = (json_path, csv_path)
    if any(path.exists() or path.is_symlink() for path in destinations):
        raise FileExistsError("adjudication output already exists; choose a fresh output directory")
    created = []
    try:
        with json_path.open("x", encoding="utf-8") as stream:
            created.append(json_path)
            json.dump(report, stream, indent=2, sort_keys=True)
            stream.write("\n")
        rows = report["results"]
        fields = list(rows[0])
        with csv_path.open("x", encoding="utf-8", newline="") as stream:
            created.append(csv_path)
            writer = csv.DictWriter(stream, fieldnames=fields)
            writer.writeheader()
            writer.writerows(rows)
    except Exception:
        for path in created:
            try:
                path.unlink()
            except OSError:
                pass
        raise


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gaps", required=True, type=Path)
    parser.add_argument("--evidence", required=True, type=Path)
    parser.add_argument("--decision-cutoff")
    parser.add_argument("--output-dir", required=True, type=Path)
    args = parser.parse_args()
    report = adjudicate(args.gaps, args.evidence, decision_cutoff=args.decision_cutoff)
    try:
        write_outputs_exclusive(args.output_dir, report)
    except FileExistsError as exc:
        parser.error(str(exc))
    print(json.dumps({
        "unique_symbol_date_keys": report["unique_symbol_date_keys"],
        "disposition_counts": report["disposition_counts"],
        "adjudication_complete": False,
        "output_dir": str(args.output_dir),
    }))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
