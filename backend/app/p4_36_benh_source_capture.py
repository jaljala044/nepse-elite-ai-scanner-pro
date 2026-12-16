"""Steps 110-119: provider history capture, floorsheet evidence and predecessor identity.

These adapters normalize supplied captures; they do not scrape websites or assert that
an archive is complete. Raw payload hashes and capture metadata remain attached.
"""
from __future__ import annotations
from collections import defaultdict
from datetime import datetime, date, timezone
from hashlib import sha256
import math
from typing import Any
from pathlib import PurePosixPath
from urllib.parse import urlsplit

PROVIDERS = {
    "sharehub": {"date": ("date", "trading_date", "session_date"), "open": ("open", "open_price"), "high": ("high", "high_price"), "low": ("low", "low_price"), "close": ("close", "close_price"), "volume": ("volume", "total_traded_quantity", "quantity")},
    "chukul": {"date": ("date", "trading_date", "session_date"), "open": ("open", "openPrice", "open_price"), "high": ("high", "highPrice", "high_price"), "low": ("low", "lowPrice", "low_price"), "close": ("close", "closePrice", "close_price"), "volume": ("volume", "totalVolume", "total_traded_quantity")},
    "sharesansar": {"date": ("date", "trade_date", "trading_date", "session_date"), "open": ("open", "open_price"), "high": ("high", "high_price"), "low": ("low", "low_price"), "close": ("close", "closing_price"), "volume": ("volume", "quantity", "total_traded_quantity")},
}
PREDECESSORS = ("BPW", "JALPA", "KLBSL", "MKLB")
DEFAULT_PROVIDER_REGISTRY = {
    provider: {
        "publisher_id": None,
        "canonical_hosts": (),
        "product_modality": "daily_ohlcv_chart",
        "upstream_lineage": None,
        "permitted_use": "research_only",
        "evidence_tier": "unverified_distribution",
        "enabled": True,
    }
    for provider in PROVIDERS
}


def _capture_context(*, provider_id: str, source_url: str, captured_at: str,
                     raw_payload: bytes, raw_artifact_ref: str,
                     provider_registry: dict[str, dict[str, Any]] | None = None) -> dict[str, Any]:
    if not isinstance(raw_payload, bytes) or not raw_payload:
        raise ValueError("raw_payload_bytes_required")
    if not isinstance(raw_artifact_ref, str) or not raw_artifact_ref.strip():
        raise ValueError("raw_artifact_ref_required")
    artifact_path = PurePosixPath(raw_artifact_ref)
    if artifact_path.is_absolute() or ".." in artifact_path.parts:
        raise ValueError("raw_artifact_ref_invalid")
    captured = datetime.fromisoformat(captured_at.replace("Z", "+00:00"))
    if captured.tzinfo is None or captured.utcoffset() is None:
        raise ValueError("captured_at_must_be_timezone_aware")
    parsed = urlsplit(source_url)
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username is not None
            or parsed.password is not None or parsed.port not in (None, 443)):
        raise ValueError("source_url_must_be_absolute_https_without_userinfo")
    registry = provider_registry if provider_registry is not None else DEFAULT_PROVIDER_REGISTRY
    entry = registry.get(provider_id)
    host = parsed.hostname.lower().rstrip(".")
    approved_hosts = entry.get("canonical_hosts", ()) if isinstance(entry, dict) else ()
    host_verified = bool(isinstance(approved_hosts, (list, tuple, set)) and host in approved_hosts)
    publisher_id = entry.get("publisher_id") if isinstance(entry, dict) else None
    upstream_lineage = entry.get("upstream_lineage") if isinstance(entry, dict) else None
    registry_match = bool(
        entry and entry.get("enabled") is True and host_verified
        and isinstance(publisher_id, str) and publisher_id.strip()
        and isinstance(upstream_lineage, str) and upstream_lineage.strip()
        and entry.get("permitted_use") == "research_only"
        and isinstance(entry.get("product_modality"), str) and entry["product_modality"].strip()
        and isinstance(entry.get("evidence_tier"), str) and entry["evidence_tier"].strip()
    )
    digest = sha256(raw_payload).hexdigest()
    return {
        "provider_id": provider_id,
        "claimed_publisher_id": publisher_id if registry_match else None,
        "claimed_upstream_lineage": upstream_lineage if registry_match else None,
        "claimed_product_modality": entry.get("product_modality") if isinstance(entry, dict) else None,
        "permitted_use": "research_only",
        "evidence_tier": entry.get("evidence_tier") if registry_match else "unverified_distribution",
        "publisher_registry_match": registry_match,
        "publisher_identity_verified": False,
        "source_verification_status": "REGISTERED_HOST_PENDING_SIGNED_REVIEW" if registry_match else "UNVERIFIED_RESEARCH_ONLY",
        "source_url": source_url,
        "captured_at": captured.astimezone(timezone.utc).isoformat(),
        "raw_payload_sha256": digest,
        "raw_payload_bytes": len(raw_payload),
        "raw_artifact_ref": raw_artifact_ref,
    }

def _first(row: dict[str, Any], names: tuple[str, ...]) -> Any:
    for name in names:
        if row.get(name) not in (None, ""):
            return row[name]
    return None

def _session(value: Any) -> str:
    if isinstance(value, date):
        return value.isoformat()
    raw = str(value).strip()
    try:
        return date.fromisoformat(raw).isoformat()
    except ValueError:
        for fmt in ("%d-%m-%Y", "%Y/%m/%d", "%d/%m/%Y"):
            try:
                return datetime.strptime(raw, fmt).date().isoformat()
            except ValueError:
                pass
    raise ValueError("unparseable_session_date")

def capture_chart_history(*, provider_id: str, symbol: str, rows: list[dict[str, Any]],
                          raw_payload: bytes, raw_artifact_ref: str, source_url: str,
                          captured_at: str,
                          provider_registry: dict[str, dict[str, Any]] | None = None) -> dict[str, Any]:
    provider = provider_id.strip().lower()
    if provider not in PROVIDERS:
        raise ValueError("unsupported_provider")
    context = _capture_context(provider_id=provider, source_url=source_url, captured_at=captured_at,
                               raw_payload=raw_payload, raw_artifact_ref=raw_artifact_ref,
                               provider_registry=provider_registry)
    mapping = PROVIDERS[provider]
    accepted, rejected = [], []
    for index, row in enumerate(rows):
        try:
            values = {field: _first(row, aliases) for field, aliases in mapping.items()}
            session = _session(values.pop("date"))
            if any(v is None for v in values.values()):
                raise ValueError("missing_ohlcv_field")
            numbers = {k: float(v) for k, v in values.items()}
            if any(not math.isfinite(v) for v in numbers.values()):
                raise ValueError("non_finite_ohlcv")
            if any(v < 0 for v in numbers.values()):
                raise ValueError("missing_or_negative_ohlcv")
            if numbers["low"] > min(numbers["open"], numbers["close"]) or numbers["high"] < max(numbers["open"], numbers["close"]) or numbers["low"] > numbers["high"]:
                raise ValueError("invalid_ohlcv_relationship")
            accepted.append({"symbol": symbol.strip().upper(), "session_date": session, **numbers,
                             "capture_index": index, **context})
        except (ValueError, TypeError) as exc:
            rejected.append({"row_index": index, "reason": str(exc), "raw_row": dict(row), **context})
    for row in accepted:
        row["provider_id"] = provider
    return {"provider_id": provider, "symbol": symbol.strip().upper(), **context,
            "records": accepted, "rejected": rejected,
            "status": "CAPTURED" if accepted else "NO_VALID_ROWS",
            "production_admission_allowed": False}

def parse_sharehub_chart(*, symbol: str, rows: list[dict[str, Any]], raw_payload: bytes, raw_artifact_ref: str,
                         source_url: str, captured_at: str,
                         provider_registry: dict[str, dict[str, Any]] | None = None) -> dict[str, Any]:
    return capture_chart_history(provider_id="sharehub", symbol=symbol, rows=rows, raw_payload=raw_payload,
        raw_artifact_ref=raw_artifact_ref, source_url=source_url, captured_at=captured_at,
        provider_registry=provider_registry)

def parse_chukul_chart(*, symbol: str, rows: list[dict[str, Any]], raw_payload: bytes, raw_artifact_ref: str,
                       source_url: str, captured_at: str,
                       provider_registry: dict[str, dict[str, Any]] | None = None) -> dict[str, Any]:
    return capture_chart_history(provider_id="chukul", symbol=symbol, rows=rows, raw_payload=raw_payload,
        raw_artifact_ref=raw_artifact_ref, source_url=source_url, captured_at=captured_at,
        provider_registry=provider_registry)

def parse_sharesansar_chart(*, symbol: str, rows: list[dict[str, Any]], raw_payload: bytes, raw_artifact_ref: str,
                            source_url: str, captured_at: str,
                            provider_registry: dict[str, dict[str, Any]] | None = None) -> dict[str, Any]:
    return capture_chart_history(provider_id="sharesansar", symbol=symbol, rows=rows, raw_payload=raw_payload,
        raw_artifact_ref=raw_artifact_ref, source_url=source_url, captured_at=captured_at,
        provider_registry=provider_registry)

def aggregate_floorsheet(*, symbol: str, trades: list[dict[str, Any]], raw_payload: bytes,
                         raw_artifact_ref: str, source_url: str, captured_at: str,
                         provider_id: str = "sharehub",
                         provider_registry: dict[str, dict[str, Any]] | None = None) -> dict[str, Any]:
    context = _capture_context(provider_id=provider_id, source_url=source_url, captured_at=captured_at,
                               raw_payload=raw_payload, raw_artifact_ref=raw_artifact_ref,
                               provider_registry=provider_registry)
    daily = defaultdict(lambda: {"trade_count": 0, "volume": 0.0, "turnover": 0.0})
    rejected = []
    for i, trade in enumerate(trades):
        try:
            day = _session(_first(trade, ("date", "trade_date", "trading_date", "session_date")))
            qty = float(_first(trade, ("quantity", "qty", "contract_quantity")))
            price = float(_first(trade, ("rate", "price", "contract_rate")))
            if not math.isfinite(qty) or not math.isfinite(price):
                raise ValueError("non_finite_trade_quantity_or_price")
            if qty <= 0 or price <= 0:
                raise ValueError("non_positive_trade_quantity_or_price")
            daily[day]["trade_count"] += 1
            daily[day]["volume"] += qty
            daily[day]["turnover"] += qty * price
        except (ValueError, TypeError) as exc:
            rejected.append({"row_index": i, "reason": str(exc), "raw_row": dict(trade), **context})
    records = [{"symbol": symbol.strip().upper(), "session_date": day, **vals,
                "provider_id": context["provider_id"], **context} for day, vals in sorted(daily.items())]
    return {"symbol": symbol.strip().upper(), **context, "records": records, "rejected": rejected,
            "coverage_start": records[0]["session_date"] if records else None,
            "coverage_end": records[-1]["session_date"] if records else None,
            "coverage_verified": False, "production_admission_allowed": False}

def reconcile_history_sources(*, chart_captures: list[dict[str, Any]], floorsheet: dict[str, Any] | None) -> dict[str, Any]:
    rows = [r for capture in chart_captures for r in capture.get("records", [])]
    by_day = defaultdict(list)
    for row in rows:
        by_day[row["session_date"]].append(row)
    comparisons = []
    for day, group in sorted(by_day.items()):
        fields = ("open", "high", "low", "close", "volume")
        conflicts = {f: sorted({r[f] for r in group}) for f in fields if len({r[f] for r in group}) > 1}
        claimed_lineages = {r.get("claimed_upstream_lineage") for r in group
                            if r.get("publisher_registry_match") is True and r.get("claimed_upstream_lineage")}
        verified_lineages = {r.get("upstream_lineage") for r in group
                             if r.get("publisher_identity_verified") is True and r.get("upstream_lineage")}
        status = "CONFLICT_REVIEW" if conflicts else (
            "MATCHED" if len(verified_lineages) >= 2 else "SAME_LINEAGE_OR_UNVERIFIED"
        )
        comparisons.append({"session_date": day, "providers": sorted({r["provider_id"] for r in group}),
                            "independent_lineage_count": len(verified_lineages),
                            "candidate_lineage_count": len(claimed_lineages),
                            "conflicts": conflicts, "status": status})
    chart_first = min((r["session_date"] for r in rows), default=None)
    floor_rows = (floorsheet or {}).get("records", [])
    floor_first = min((r["session_date"] for r in floor_rows if r.get("trade_count", 0) > 0), default=None)
    complete = bool(floorsheet and floorsheet.get("coverage_verified") is True)
    agrees = bool(chart_first and floor_first and chart_first == floor_first)
    status = "FIRST_TRADE_CORROBORATED" if agrees and complete else ("PARTIAL_EVIDENCE" if chart_first or floor_first else "NO_EVIDENCE")
    return {"symbol": "BENH", "chart_first_session": chart_first, "floorsheet_first_trade_session": floor_first,
            "chart_floorsheet_agree": agrees, "floorsheet_coverage_verified": complete,
            "provider_comparisons": comparisons, "status": status,
            "first_trade_date_verified": status == "FIRST_TRADE_CORROBORATED",
            "official_listing_date": None, "listing_date_verified": False,
            "production_admission_allowed": False}

def assess_predecessor_identity(*, symbol: str, security_id: str | None,
                                effective_from: str | None, effective_to: str | None,
                                evidence_refs: list[str], evidence_type: str | None) -> dict[str, Any]:
    code = symbol.strip().upper()
    if code not in PREDECESSORS:
        return {"symbol": code, "status": "NOT_IN_TARGET_PREDECESSOR_SET", "production_identity_approved": False}
    try:
        start = _session(effective_from) if effective_from else None
        end = _session(effective_to) if effective_to else None
        if start and end and end < start:
            raise ValueError("effective_date_order_invalid")
    except ValueError as exc:
        return {"symbol": code, "status": "BLOCKED", "errors": [str(exc)], "production_identity_approved": False}
    ready = bool(security_id and start and evidence_refs and evidence_type in {"official_listing", "official_renaming", "cdsc_security_master", "issuer_notice"})
    return {"symbol": code, "security_id": security_id, "effective_from": start, "effective_to": end,
            "evidence_refs": evidence_refs, "evidence_type": evidence_type,
            "status": "EVIDENCE_BACKED_CANDIDATE" if ready else "UNRESOLVED",
            "production_identity_approved": False}
