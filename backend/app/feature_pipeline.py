"""Point-in-time gated bridge from raw observations to descriptive features."""
from __future__ import annotations

from datetime import datetime, timezone as datetime_timezone

from app.point_in_time import build_as_of_snapshot, eligible_as_of
from app.quarantine_guard import filter_quarantined_feature_rows, runtime_quarantine_keys, is_quarantined, quarantine_gap_symbols
from app.footprint_features import market_breadth, security_footprint, broker_participation_summary, broker_footprint_features
from app.trend_features import minervini_trend_template
from app.volume_vsa_features import volume_vsa_features
from app.wyckoff_features import wyckoff_event_features
from app.smc_features import smc_features
from app.failed_breakout import detect_failed_breakouts
from app.sector_strength_features import WINDOWS as SECTOR_WINDOWS, sector_strength_features
from app.liquidity_features import liquidity_tradability_features, LiquidityQuoteValidationError
from app.scoring_engine import score_feature_bundle
from app.relative_strength_features import relative_strength_universe
from app.session_calendar_evidence import validate_verified_session_calendar


def build_feature_snapshot(records: list[dict], decision_time: str,
                           expected_symbols: list[str] | None = None,
                           sector_membership: dict | None = None,
                           expected_sector_members: dict | None = None,
                           session_dates: list[str] | None = None,
                           session_calendar_evidence: list[dict] | None = None,
                           session_calendar_manifest: dict | None = None) -> dict:
    """Filter inputs by availability and require reviewed primary session evidence.

    session_dates is never trusted by itself: every date must have one
    date-matched primary-exchange evidence record reviewed and available by
    decision_time. Missing or late calendar evidence withholds score inputs.
    """
    if not isinstance(records, list):
        snapshot = build_as_of_snapshot(records, decision_time)
        raise AssertionError("unreachable")
    raw_liquidity_quote_rows = []
    snapshot_records = []
    invalid_quote_metadata_rows = []
    invalid_quote_availability = []
    for record_index, record in enumerate(records):
        if isinstance(record, dict) and record.get("record_type") == "liquidity_quote":
            raw_liquidity_quote_rows.append((record_index, record))
            if ("record_id" in record
                    and (not isinstance(record["record_id"], str) or not record["record_id"].strip())):
                invalid_quote_metadata_rows.append({
                    "row_index": record_index, "symbol": record.get("symbol"),
                    "reason": "invalid_quote_record_id",
                })
                continue
            available_value = record.get("available_at")
            try:
                if not isinstance(available_value, str) or not available_value.strip():
                    raise ValueError("available_at must be a nonblank ISO-8601 string")
                available_at = datetime.fromisoformat(available_value.replace("Z", "+00:00"))
            except (TypeError, ValueError, OverflowError):
                invalid_quote_availability.append({
                    "row_index": record_index, "symbol": record.get("symbol"),
                    "reason": "invalid_quote_available_at",
                })
                continue
            if available_at.tzinfo is None or available_at.utcoffset() is None:
                invalid_quote_availability.append({
                    "row_index": record_index, "symbol": record.get("symbol"),
                    "reason": "naive_quote_available_at",
                })
                continue
            try:
                available_at.astimezone(datetime_timezone.utc)
            except (OverflowError, TypeError, ValueError):
                invalid_quote_availability.append({
                    "row_index": record_index, "symbol": record.get("symbol"),
                    "reason": "unrepresentable_quote_available_at",
                })
                continue
        snapshot_records.append(record)
    snapshot = build_as_of_snapshot(snapshot_records, decision_time)
    keys = runtime_quarantine_keys()
    rows = filter_quarantined_feature_rows(snapshot["records"], keys)
    quarantined_input_count = len(snapshot["records"]) - len(rows)
    raw_prices = [r for r in rows if r.get("record_type") == "ohlcv"]
    raw_broker_rows = [r for r in rows if r.get("record_type") == "broker"]

    # A sorted list of dates is not proof of an exchange calendar. Require
    # date-matched, reviewed primary-exchange evidence that existed by cutoff.
    valid_calendar, canonical_sessions, calendar_evidence_audit = validate_verified_session_calendar(
        session_dates, session_calendar_evidence, decision_time, session_calendar_manifest
    )
    from datetime import date, timedelta
    local_cutoff_date = datetime.fromisoformat(str(decision_time).replace("Z", "+00:00")).astimezone(
        datetime_timezone(timedelta(hours=5, minutes=45))
    ).date().isoformat()
    canonical_session_list = sorted(day for day in canonical_sessions if day <= local_cutoff_date)
    canonical_sessions = set(canonical_session_list)
    if valid_calendar and not canonical_session_list:
        valid_calendar = False
        calendar_evidence_audit = {**calendar_evidence_audit, "status": "unavailable_or_invalid",
                                   "reason": "no_verified_sessions_at_or_before_decision_date"}
    calendar_evidence_audit = {**calendar_evidence_audit,
                               "usable_as_of_session_count": len(canonical_session_list),
                               "unusable_or_future_calendar_date_count": max(0, len(session_dates or []) - len(canonical_session_list))}

    def date_not_after_cutoff(row, field):
        try:
            return date.fromisoformat(str(row.get(field, ""))).isoformat() <= local_cutoff_date
        except (TypeError, ValueError):
            return False

    as_of_prices = [row for row in raw_prices if date_not_after_cutoff(row, "session_date")]
    # Undated broker rows remain visible only in the descriptive summary so
    # they can be counted as unmapped/unverified; they never enter score rows.
    as_of_broker_rows = [row for row in raw_broker_rows
                         if not row.get("trade_date") or date_not_after_cutoff(row, "trade_date")]

    def valid_digest(value):
        if not isinstance(value, str):
            return False
        digest = value.lower()
        return len(digest) == 64 and all(ch in "0123456789abcdef" for ch in digest)

    price_contract_failures = []
    price_contract_by_symbol = {}
    prices = []
    for index, row in enumerate(raw_prices):
        day = str(row.get("session_date", ""))
        date_valid = False
        try:
            date_valid = date.fromisoformat(day).isoformat() == day
        except ValueError:
            pass
        admitted = (
            date_valid and day <= local_cutoff_date and valid_calendar and day in canonical_sessions
            and row.get("source_validation_status") == "verified"
            and isinstance(row.get("source_id"), str) and bool(row["source_id"].strip())
            and valid_digest(row.get("source_payload_sha256"))
            and row.get("price_basis_status") in {"verified_unadjusted_no_actions", "verified_adjusted"}
            and row.get("corporate_action_status") in {"clear", "adjusted_verified"}
        )
        symbol = str(row.get("symbol", "")).strip().upper()
        contract = price_contract_by_symbol.setdefault(symbol, {"input_rows": 0, "admitted_rows": 0, "exclusions": []})
        contract["input_rows"] += 1
        if admitted:
            prices.append(row)
            contract["admitted_rows"] += 1
        else:
            reason = ("invalid_session_date" if not date_valid else
                      "future_session_after_decision_cutoff" if day > local_cutoff_date else
                      "session_provenance_or_price_basis_unverified")
            failure = {"row_index": index, "symbol": row.get("symbol"),
                "session_date": row.get("session_date"), "reason": reason}
            price_contract_failures.append(failure)
            contract["exclusions"].append(failure)

    broker_contract_failures = []
    broker_contract_by_symbol = {}
    broker_rows = []
    for index, row in enumerate(raw_broker_rows):
        day = str(row.get("trade_date", ""))
        date_valid = False
        try:
            date_valid = date.fromisoformat(day).isoformat() == day
        except ValueError:
            pass
        admitted = (
            date_valid and day <= local_cutoff_date and valid_calendar and day in canonical_sessions
            and row.get("session_calendar_status") == "confirmed_open"
            and row.get("floorsheet_coverage_status") == "verified_complete"
            and row.get("source_validation_status") == "verified"
            and isinstance(row.get("source_id"), str) and bool(row["source_id"].strip())
            and valid_digest(row.get("source_payload_sha256"))
        )
        symbol = str(row.get("symbol", "")).strip().upper()
        contract = broker_contract_by_symbol.setdefault(symbol, {"input_rows": 0, "admitted_rows": 0, "exclusions": []})
        contract["input_rows"] += 1
        if admitted:
            broker_rows.append(row)
            contract["admitted_rows"] += 1
        else:
            reason = ("invalid_trade_date" if not date_valid else
                      "future_trade_date_after_decision_cutoff" if day > local_cutoff_date else
                      "session_or_complete_floorsheet_provenance_unverified")
            failure = {"row_index": index, "symbol": row.get("symbol"),
                "trade_date": row.get("trade_date"), "reason": reason}
            broker_contract_failures.append(failure)
            contract["exclusions"].append(failure)

    # Effective membership and its publication must cover the complete sector lookback.
    sector_membership_contract_ok = False
    sector_window_session_count = max(SECTOR_WINDOWS.values()) + 1
    sector_membership_contract_reason = "verified_effective_dated_sector_membership_missing"
    admitted_membership = {}
    if valid_calendar and len(canonical_session_list) < sector_window_session_count:
        sector_membership_contract_reason = "canonical_session_calendar_too_short_for_sector_membership_window"
    if (valid_calendar and len(canonical_session_list) >= sector_window_session_count
            and isinstance(sector_membership, dict)
            and isinstance(expected_sector_members, dict) and expected_sector_members):
        as_of_session = canonical_session_list[-1]
        sector_window_start = canonical_session_list[-sector_window_session_count]
        required_members = {}
        sector_membership_contract_ok = True
        for sector, members in expected_sector_members.items():
            if not isinstance(sector, str) or not sector.strip() or not isinstance(members, list) or not members:
                sector_membership_contract_ok = False
                break
            for member in members:
                if not isinstance(member, str) or not member.strip():
                    sector_membership_contract_ok = False
                    break
                symbol = member.strip().upper()
                if symbol in required_members:
                    sector_membership_contract_ok = False
                    break
                required_members[symbol] = sector
            if not sector_membership_contract_ok:
                break
        if not sector_membership_contract_ok or not required_members:
            sector_membership_contract_ok = False
            sector_membership_contract_reason = "invalid_expected_sector_membership"
        else:
            for member, sector in required_members.items():
                record = sector_membership.get(member)
                if not isinstance(record, dict):
                    sector_membership_contract_ok = False
                    sector_membership_contract_reason = f"membership_missing:{member}"
                    break
                try:
                    available = eligible_as_of(record, decision_time)
                except (TypeError, ValueError, OverflowError):
                    available = False
                if not available:
                    sector_membership_contract_ok = False
                    sector_membership_contract_reason = "sector_membership_availability_unverified_or_after_cutoff"
                    break
                try:
                    effective_from = date.fromisoformat(str(record.get("effective_from"))).isoformat()
                    effective_to_raw = record.get("effective_to")
                    effective_to = date.fromisoformat(str(effective_to_raw)).isoformat() if effective_to_raw is not None else None
                except (TypeError, ValueError):
                    sector_membership_contract_ok = False
                    sector_membership_contract_reason = f"membership_effective_dates_invalid:{member}"
                    break
                if not (
                    record.get("status") == "verified"
                    and record.get("as_of_status") == "verified"
                    and record.get("sector_code") == sector
                    and effective_from <= sector_window_start
                    and (effective_to is None or as_of_session <= effective_to)
                    and isinstance(record.get("source_id"), str) and bool(record["source_id"].strip())
                    and valid_digest(record.get("source_payload_sha256"))
                ):
                    sector_membership_contract_ok = False
                    sector_membership_contract_reason = f"membership_not_valid_for_full_sector_window:{member}"
                    break
                admitted_membership[member] = record
        if sector_membership_contract_ok:
            sector_membership_contract_reason = None
        else:
            admitted_membership = {}

    for contract in price_contract_by_symbol.values():
        contract["score_eligible"] = contract["input_rows"] > 0 and contract["admitted_rows"] == contract["input_rows"]
    for contract in broker_contract_by_symbol.values():
        contract["score_eligible"] = contract["input_rows"] > 0 and contract["admitted_rows"] == contract["input_rows"]

    # Descriptive diagnostics may use unverified historical rows, but never a
    # future-dated row even if its supplied availability timestamp is erroneous.
    prices = as_of_prices

    input_contracts = {
        "canonical_session_calendar": "verified" if valid_calendar else "unavailable_or_invalid",
        "canonical_session_calendar_evidence": calendar_evidence_audit,
        "ohlcv": {"input_rows": len(raw_prices), "admitted_rows": len(raw_prices) - len(price_contract_failures),
                  "excluded_rows": len(price_contract_failures), "score_eligible": bool(raw_prices) and not price_contract_failures,
                  "exclusions": price_contract_failures, "symbols": price_contract_by_symbol},
        "broker_floorsheet": {"input_rows": len(raw_broker_rows), "admitted_rows": len(broker_rows),
                  "excluded_rows": len(broker_contract_failures), "score_eligible": bool(raw_broker_rows) and len(broker_rows) == len(raw_broker_rows),
                  "exclusions": broker_contract_failures, "symbols": broker_contract_by_symbol},
        "sector_membership": {"score_eligible": sector_membership_contract_ok,
                              "reason": sector_membership_contract_reason},
    }
    # Preserve the exact source symbol for security-footprint grouping.
    # A separate normalized view supports symbol-level analytical consumers;
    # duplicates remain present so the breakout validator can reject collisions.
    by_symbol = {}
    normalized_by_symbol = {}
    for row in prices:
        raw_symbol = str(row.get("symbol", ""))
        normalized_symbol = raw_symbol.strip().upper()
        if raw_symbol:
            by_symbol.setdefault(raw_symbol, []).append(row)
        if normalized_symbol:
            normalized_by_symbol.setdefault(normalized_symbol, []).append(
                {**row, "symbol": normalized_symbol}
            )
    feature_input_failures = {}
    numeric_ohlcv_fields = ("open", "high", "low", "close", "previous_close", "volume")
    for symbol, items in normalized_by_symbol.items():
        boolean_fields = sorted({
            field for item in items for field in numeric_ohlcv_fields
            if isinstance(item.get(field), bool)
        })
        if boolean_fields:
            feature_input_failures[symbol] = [{
                "component": "ohlcv_validation",
                "error_type": "boolean_numeric_value",
                "fields": boolean_fields,
            }]

    def invalid_feature(items, error_type="invalid_ohlcv_input"):
        return {
            "status": "insufficient_evidence", "reason": "invalid_input",
            "score": None, "history_sessions": len(items),
            "validation_error_type": error_type,
        }

    def run_symbol_feature(symbol, component, function, items, extra=None):
        if symbol in feature_input_failures:
            return {**invalid_feature(items), **(extra or {})}
        try:
            return function(items)
        except (TypeError, ValueError, KeyError, OverflowError) as exc:
            feature_input_failures.setdefault(symbol, []).append({
                "component": component, "error_type": type(exc).__name__,
            })
            return {**invalid_feature(items, type(exc).__name__), **(extra or {})}

    security_features = {
        raw_symbol: run_symbol_feature(raw_symbol.strip().upper(), "security_footprint",
                                       security_footprint, items)
        for raw_symbol, items in sorted(by_symbol.items()) if raw_symbol.strip()
    }
    trend_features = {}
    for symbol, items in sorted(normalized_by_symbol.items()):
        if not symbol:
            continue
        required_ohlc = ("session_date", "close", "high", "low")
        duplicate_sessions = len({str(item.get("session_date", "")) for item in items}) != len(items)
        missing_rows = [
            index for index, item in enumerate(items)
            if any(key not in item or item[key] is None for key in required_ohlc)
        ]
        if duplicate_sessions:
            trend_features[symbol] = {
                "status": "insufficient_evidence", "reason": "duplicate_session_date_rows",
                "history_sessions": len(items), "score": None, "checks": {},
            }
        elif missing_rows:
            trend_features[symbol] = {
                "status": "insufficient_evidence",
                "reason": "required_ohlc_fields_missing",
                "missing_row_count": len(missing_rows),
                "history_sessions": len(items),
                "score": None,
                "checks": {},
            }
        else:
            trend_features[symbol] = run_symbol_feature(symbol, "minervini_trend_template", minervini_trend_template, items, extra={"checks": {}})
    volume_features = {}
    wyckoff_features = {}
    for symbol, items in sorted(normalized_by_symbol.items()):
        if not symbol:
            continue
        duplicate_sessions = len({str(item.get("session_date", "")) for item in items}) != len(items)
        if duplicate_sessions:
            unavailable = {"status": "insufficient_evidence", "reason": "duplicate_session_date_rows",
                           "history_sessions": len(items), "score": None}
            volume_features[symbol] = dict(unavailable)
            wyckoff_features[symbol] = dict(unavailable)
        else:
            volume_features[symbol] = run_symbol_feature(symbol, "volume_vsa_features", volume_vsa_features, items)
            wyckoff_features[symbol] = run_symbol_feature(symbol, "wyckoff_event_features", wyckoff_event_features, items)
    smc_features_by_symbol = {}
    for symbol, items in sorted(normalized_by_symbol.items()):
        if not symbol:
            continue
        required_smc_ohlc = ("session_date", "open", "high", "low", "close")
        duplicate_sessions = len({str(item.get("session_date", "")) for item in items}) != len(items)
        missing_smc_rows = [index for index, item in enumerate(items)
                            if any(key not in item or item[key] is None for key in required_smc_ohlc)]
        if duplicate_sessions:
            smc_features_by_symbol[symbol] = {
                "status": "insufficient_evidence", "reason": "duplicate_session_date_rows",
                "history_sessions": len(items), "timeframes": {}, "fvg": [],
                "liquidity_sweeps": [], "score": None,
            }
        elif missing_smc_rows:
            smc_features_by_symbol[symbol] = {
                "status": "insufficient_evidence",
                "reason": "required_ohlc_fields_missing",
                "missing_row_count": len(missing_smc_rows),
                "history_sessions": len(items),
                "timeframes": {}, "fvg": [], "liquidity_sweeps": [], "score": None,
            }
        else:
            smc_features_by_symbol[symbol] = run_symbol_feature(symbol, "smc_features", smc_features, items, extra={"timeframes": {}, "fvg": [], "liquidity_sweeps": []})
    # Research-only breakout observations use the verified input contract,
    # explicit completion markers and the same PIT calendar/cutoff. Never
    # feed them into component candidates or aggregate scoring.
    failed_breakout_by_symbol = {}
    for symbol, items in sorted(normalized_by_symbol.items()):
        if not symbol:
            continue
        scoped_sessions = {str(item.get("session_date", "")) for item in items}
        scoped_failures = [
            failure for failure in price_contract_failures
            if str(failure.get("symbol", "")).strip().upper() == symbol
            and str(failure.get("session_date", "")) in scoped_sessions
        ]
        scoped_contract_ok = bool(scoped_sessions) and not scoped_failures
        if symbol in feature_input_failures:
            failed_breakout_by_symbol[symbol] = {
                "status": "unavailable", "reason": "invalid_ohlcv_input",
                "candidates": [], "production_score": None,
                "recommendation_enabled": False,
            }
        else:
            failed_breakout_by_symbol[symbol] = detect_failed_breakouts(
                items,
                eligible=bool(valid_calendar and scoped_contract_ok),
                verified_sessions=canonical_session_list,
                as_of=canonical_session_list[-1] if canonical_session_list else None,
                decision_at=decision_time,
            )
    # Invalid numeric OHLCV values withhold only the affected symbol's feature evidence.
    for symbol in feature_input_failures:
        items = normalized_by_symbol[symbol]
        fallback = invalid_feature(items)
        for raw_symbol in list(security_features):
            if raw_symbol.strip().upper() == symbol:
                security_features[raw_symbol] = dict(fallback)
        trend_features[symbol] = {**fallback, "checks": {}}
        volume_features[symbol] = dict(fallback)
        wyckoff_features[symbol] = dict(fallback)
        smc_features_by_symbol[symbol] = {
            **fallback, "timeframes": {}, "fvg": [], "liquidity_sweeps": [],
        }
        failed_breakout_by_symbol[symbol] = {
            "status": "unavailable", "reason": "invalid_ohlcv_input",
            "candidates": [], "production_score": None,
            "recommendation_enabled": False,
        }
        if symbol in input_contracts["ohlcv"]["symbols"]:
            input_contracts["ohlcv"]["symbols"][symbol]["score_eligible"] = False
    input_contracts["ohlcv"]["score_eligible"] = (
        input_contracts["ohlcv"]["score_eligible"] and not feature_input_failures
    )
    input_contracts["ohlcv"]["feature_validation_failures"] = feature_input_failures
    valid_prices = [
        row for row in prices
        if str(row.get("symbol", "")).strip().upper() not in feature_input_failures
    ]
    broker_footprint = broker_footprint_features(broker_rows)
    if expected_symbols:
        expected_rs_symbols = [str(symbol).strip().upper() for symbol in expected_symbols]
        benchmark_rows = [
            row for row in rows
            if row.get("record_type") == "index_ohlcv"
            and str(row.get("index_code", "")).upper() == "NEPSE"
            and str(row.get("session_date", "")) in canonical_sessions
        ]
        relative_strength = relative_strength_universe(
            {symbol: normalized_by_symbol.get(symbol, []) for symbol in expected_rs_symbols if symbol not in feature_input_failures},
            benchmark_rows,
            expected_symbols=expected_rs_symbols,
        )
    else:
        relative_strength = {
            "status": "insufficient_evidence",
            "reason": "expected_equity_universe_not_supplied",
            "eligible_symbols": 0,
            "expected_symbols": 0,
            "results": {},
        }
    sector_expected_symbols = {
        str(member).strip().upper()
        for members in (expected_sector_members or {}).values()
        for member in members
    } if isinstance(expected_sector_members, dict) else set()
    sector_price_eligible_symbols = {
        member for member in sector_expected_symbols
        if input_contracts["ohlcv"]["symbols"].get(member, {}).get("score_eligible", False)
        and member not in feature_input_failures
    }
    sector_price_contract_ok = bool(sector_expected_symbols) and (
        len(sector_price_eligible_symbols) == len(sector_expected_symbols)
    )
    sector_price_input_available = bool(sector_price_eligible_symbols)
    input_contracts["sector_membership"]["price_contract_eligible"] = sector_price_contract_ok
    input_contracts["sector_membership"]["price_contract_excluded_symbols"] = sorted(
        sector_expected_symbols - sector_price_eligible_symbols
    )
    if sector_membership_contract_ok and sector_price_input_available:
        sector_features = sector_strength_features(
            valid_prices, sector_membership=admitted_membership,
            expected_sector_members=expected_sector_members,
            session_dates=canonical_session_list,
        )
    else:
        sector_features = {
            "status": "insufficient_evidence",
            "reason": (sector_membership_contract_reason if not sector_membership_contract_ok
                       else "sector_member_price_contract_unverified"),
            "sectors": {},
        }
    snapshot_quote_rows = [
        row for row in snapshot["records"]
        if row.get("record_type") == "liquidity_quote"
    ]
    valid_quote_date_pairs = []
    for row in snapshot_quote_rows:
        symbol = row.get("symbol")
        try:
            day = date.fromisoformat(str(row.get("session_date", ""))).isoformat()
        except (TypeError, ValueError, OverflowError):
            continue
        if isinstance(symbol, str) and symbol.strip():
            valid_quote_date_pairs.append((symbol, day))
    quote_explicit_quarantine_symbols = {
        str(row.get("symbol", "")).strip().upper()
        for row in snapshot_quote_rows if is_quarantined(row)
    }
    quote_gap_symbols = quarantine_gap_symbols(valid_quote_date_pairs, keys) | quote_explicit_quarantine_symbols
    post_guard_quote_rows = [
        row for row in rows if row.get("record_type") == "liquidity_quote"
    ]
    liquidity_quote_rows = []
    for row in post_guard_quote_rows:
        symbol = str(row.get("symbol", "")).strip().upper()
        try:
            day = date.fromisoformat(str(row.get("session_date", ""))).isoformat()
        except (TypeError, ValueError, OverflowError):
            day = None
        blocked_by_ledger = bool(keys and day and (symbol, day) in keys)
        if blocked_by_ledger or symbol in quote_gap_symbols:
            continue
        liquidity_quote_rows.append(row)
    quarantined_input_count += len(post_guard_quote_rows) - len(liquidity_quote_rows)
    normalized_expected_symbols = (
        [str(symbol).strip().upper() for symbol in expected_symbols]
        if expected_symbols is not None else []
    )
    eligible_price_symbols = [
        symbol for symbol in normalized_expected_symbols
        if price_contract_by_symbol.get(symbol, {}).get("score_eligible", False)
        and symbol not in feature_input_failures
    ]
    excluded_price_symbols = [
        symbol for symbol in normalized_expected_symbols
        if symbol not in set(eligible_price_symbols)
    ]
    if expected_symbols is not None and valid_calendar:
        try:
            liquidity_snapshot = liquidity_tradability_features(
                liquidity_quote_rows, expected_symbols=normalized_expected_symbols,
                eligible_symbols=eligible_price_symbols,
                session_dates=canonical_session_list, decision_time=decision_time,
            )
        except LiquidityQuoteValidationError as exc:
            liquidity_snapshot = {
                "status": "insufficient_evidence",
                "reason": "quote_validation_failed",
                "validation_error": str(exc),
                "symbols": {},
                "execution_approval": False,
                "expected_symbols": len(normalized_expected_symbols),
                "observed_symbols": 0,
                "ranking_cohort_symbols": eligible_price_symbols,
            }
    else:
        liquidity_snapshot = {
            "status": "insufficient_evidence",
            "reason": "expected_universe_and_canonical_calendar_not_supplied",
            "symbols": {},
            "execution_approval": False,
        }
    # The generic bronze store does not yet support liquidity_quote, and no
    # authenticated quote-source adapter is connected. Calculator output is
    # therefore diagnostic only and must never enter weighted component scoring.
    liquidity_calculation = liquidity_snapshot
    diagnostic_symbols = liquidity_calculation.get("symbols", {})
    withheld_liquidity_symbols = {}
    if isinstance(diagnostic_symbols, dict):
        for symbol, item in diagnostic_symbols.items():
            if isinstance(item, dict):
                withheld_liquidity_symbols[symbol] = {
                    "status": "insufficient_evidence",
                    "reason": "authenticated_quote_source_adapter_not_connected",
                    "calculation_status": item.get("status"),
                    "observed_sessions": item.get("observed_sessions"),
                    "required_sessions": item.get("required_sessions"),
                    "missing_sessions": item.get("missing_sessions", []),
                    "score": None,
                    "score_status": "insufficient_evidence",
                }
    liquidity_snapshot = {
        "status": "insufficient_evidence",
        "reason": "authenticated_quote_source_adapter_not_connected",
        "diagnostic_calculation_status": liquidity_calculation.get("status"),
        "diagnostic_calculation_reason": liquidity_calculation.get("reason"),
        "expected_symbols": liquidity_calculation.get("expected_symbols", len(normalized_expected_symbols)),
        "observed_symbols": liquidity_calculation.get("observed_symbols", 0),
        "universe_coverage_pct": liquidity_calculation.get("universe_coverage_pct"),
        "ranking_cohort_symbols": eligible_price_symbols,
        "symbols": withheld_liquidity_symbols,
        "rejected_rows": liquidity_calculation.get("rejected_rows", 0),
        "rejection_counts": liquidity_calculation.get("rejection_counts", {}),
        "source_authentication_status": "unavailable",
        "execution_approval": False,
    }
    snapshot_quote_ids = {id(row) for row in snapshot_quote_rows}
    post_guard_quote_ids = {id(row) for row in post_guard_quote_rows}
    filtered_quote_ids = {id(row) for row in liquidity_quote_rows}
    quote_exclusions = [*invalid_quote_metadata_rows, *invalid_quote_availability]
    invalid_quote_row_indexes = {
        item["row_index"] for item in quote_exclusions
    }
    for row_index, row in raw_liquidity_quote_rows:
        if row_index in invalid_quote_row_indexes:
            continue
        if id(row) not in snapshot_quote_ids:
            quote_exclusions.append({
                "row_index": row_index, "symbol": row.get("symbol"),
                "reason": "quote_not_available_as_of_decision_time",
            })
        elif id(row) not in post_guard_quote_ids or id(row) not in filtered_quote_ids:
            quote_exclusions.append({
                "row_index": row_index, "symbol": row.get("symbol"),
                "reason": "quote_quarantined",
            })
    input_contracts["liquidity_quotes"] = {
        "input_rows": len(raw_liquidity_quote_rows),
        "as_of_rows": len(liquidity_quote_rows),
        "excluded_rows": len(raw_liquidity_quote_rows) - len(liquidity_quote_rows),
        "score_eligible": False,
        "reason": "authenticated_quote_source_adapter_not_connected",
        "source_authentication_status": "unavailable",
        "diagnostic_calculation_status": liquidity_calculation.get("status"),
        "diagnostic_calculation_reason": liquidity_calculation.get("reason"),
        "diagnostic_rejected_rows": liquidity_calculation.get("rejected_rows", 0),
        "diagnostic_rejection_counts": liquidity_calculation.get("rejection_counts", {}),
        "pre_calculation_excluded_rows": len(raw_liquidity_quote_rows) - len(liquidity_quote_rows),
        "ranking_cohort_symbols": eligible_price_symbols,
        "excluded_price_unverified_symbols": excluded_price_symbols,
        "exclusions": quote_exclusions,
    }
    component_candidates = {}
    component_feature_bundles = {}
    for symbol in sorted(normalized_by_symbol):
        if not symbol:
            continue
        rs_item = relative_strength.get("results", {}).get(symbol, {})
        broker_item = broker_footprint.get("security_features", {}).get(symbol, {}).get("1W", {})
        liquidity_item = liquidity_snapshot.get("symbols", {}).get(symbol, {})
        sector_code = admitted_membership.get(symbol, {}).get("sector_code")
        sector_item = sector_features.get("sectors", {}).get(sector_code, {}) if sector_code else {}

        # Preserve complete upstream evidence objects. The scoring adapter
        # accepts only status='observed' plus a numeric score; unavailable,
        # partial and experimental outputs remain missing.
        price_score_gate = input_contracts["ohlcv"]["symbols"].get(symbol, {}).get("score_eligible", False)
        broker_score_gate = input_contracts["broker_floorsheet"]["symbols"].get(symbol, {}).get("score_eligible", False)
        feature_bundle = {
            "wyckoff": ({**wyckoff_features[symbol], "status": "input_contract_unverified", "score": None}
                        if not price_score_gate else wyckoff_features[symbol]),
            "trend": ({**trend_features[symbol], "status": "input_contract_unverified", "score": None}
                      if not price_score_gate else trend_features[symbol]),
            "relative_strength": {
                "status": (rs_item.get("score_status", "insufficient_evidence")
                           if price_score_gate else "input_contract_unverified"),
                "score": rs_item.get("score") if price_score_gate else None,
                "as_of_session": rs_item.get("as_of_session"),
                "rank": rs_item.get("rank"),
            },
            "broker": ({**broker_item, "status": "floorsheet_coverage_unverified", "score": None}
                       if not broker_score_gate else broker_item),
            "volume": ({**volume_features[symbol], "status": "input_contract_unverified", "score": None}
                       if not price_score_gate else volume_features[symbol]),
            "liquidity": ({**liquidity_item, "status": "input_contract_unverified", "score": None}
                          if not price_score_gate else liquidity_item),
            "sector": {
                "status": (sector_item.get("score_status", "insufficient_evidence")
                           if (price_score_gate and sector_membership_contract_ok
                               and sector_price_input_available and symbol in sector_expected_symbols)
                           else ("membership_validity_unverified" if not sector_membership_contract_ok
                                 else "input_contract_unverified")),
                "score": sector_item.get("score") if (price_score_gate and sector_membership_contract_ok
                           and sector_price_input_available and symbol in sector_expected_symbols) else None,
                "sector_code": sector_code,
                "score_coverage_pct": sector_item.get("score_coverage_pct"),
            },
            "smc": {
                **smc_features_by_symbol[symbol],
                "status": "insufficient_evidence" if symbol in feature_input_failures else "experimental_only",
                "score": None,
                "score_note": "uncalibrated directional heuristic is retained as descriptive evidence but excluded from weighted production scoring",
            },
        }
        component_feature_bundles[symbol] = feature_bundle
        component_candidates[symbol] = {
            name: (
                feature.get("score")
                if isinstance(feature, dict) and feature.get("status") == "observed"
                else None
            )
            for name, feature in feature_bundle.items()
        }

    aggregate_scores = {}
    for symbol, feature_bundle in component_feature_bundles.items():
        aggregate_scores[symbol] = score_feature_bundle(
            feature_bundle,
            stage1_quality="UNKNOWN",
            structure_confirmed=False,
            liquidity_ok=False,
            market_tradeable=False,
            reward_risk=None,
            hard_blocks=[
                "stage1_hard_gates_not_connected",
                "horizon_trade_plan_not_available",
                "market_regime_gate_not_connected",
            ],
        )
        aggregate_scores[symbol]["decision_status"] = "research_only_fail_closed_stage2_preview"

    latest_by_symbol = []
    for symbol, items in by_symbol.items():
        if symbol.strip().upper() in feature_input_failures:
            continue
        latest = sorted(items, key=lambda r: (r.get("session_date", ""), r.get("available_at", "")))[-1]
        latest_by_symbol.append(latest)
    return {
        "quarantine_checked": keys is not None,
        "quarantined_input_count": quarantined_input_count,
        "decision_time": snapshot["decision_time"],
        "input_contracts": input_contracts,
        "included_input_count": snapshot["included_count"],
        "excluded_input_count": snapshot["excluded_count"] + len(invalid_quote_availability) + len(invalid_quote_metadata_rows),
        "max_input_available_at": snapshot["max_input_available_at"],
        "point_in_time_eligible": snapshot["point_in_time_eligible"],
        "market_breadth": market_breadth(latest_by_symbol, expected_symbols),
        "feature_input_failures": feature_input_failures,
        "security_features": security_features,
        "trend_features": trend_features,
        "volume_features": volume_features,
        "wyckoff_features": wyckoff_features,
        "smc_features": smc_features_by_symbol,
        "failed_breakout_features": failed_breakout_by_symbol,
        "component_candidates": component_candidates,
        "component_feature_bundles": component_feature_bundles,
        "aggregate_scores": aggregate_scores,
        "relative_strength": relative_strength,
        "broker_participation": broker_participation_summary(as_of_broker_rows),
        "broker_footprint": broker_footprint,
        "sector_strength": sector_features,
        "liquidity_tradability": liquidity_snapshot,
        "interpretation": "descriptive_only_not_a_trading_signal",
    }
