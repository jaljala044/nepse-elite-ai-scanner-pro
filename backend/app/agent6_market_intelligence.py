"""Agent-6 market-intelligence artifact consumer — research-only, fail-closed.

Loads the frozen Agent-6 market regime & risk engine outputs
(``agent6_*_v3`` datasets) from an operator-supplied artifact directory and
exposes validated point-in-time snapshots through the research API.

Trust model:
- Artifacts are producer outputs from ``nepse-master-data``
  (branch ``agent6/market-regime-risk-intelligence``, frozen engine
  ``96265d39e1b5f0f2638eab070183739697d2b453``). They carry
  ``admitted_records=0`` and Tier-A research lineage only.
- This consumer NEVER promotes them to production. Every response is
  ``research_only`` with ``production_authorization=false``.
- Missing files, missing columns, duplicate keys, malformed values,
  impossible counts, hash mismatches or stale decision dates cause the
  affected dataset (or the whole snapshot) to be ``withheld`` — never
  silently repaired or zero-filled.

Artifact root resolution order:
1. ``AGENT6_MARKET_INTELLIGENCE_DIR`` environment variable.
2. ``<repo>/data/agent6_market_intelligence`` if it exists.
Otherwise the store reports ``unavailable``.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import os
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Mapping

REQUIRED_DATASETS = {
    "breadth": "agent6_breadth_intelligence_v3_2026-12-01.csv",
    "regime": "agent6_market_regime_v3_2026-12-01.csv",
    "risk_dashboard": "agent6_market_risk_dashboard_v3_2026-12-01.csv",
    "exposure_rules": "agent6_market_exposure_rules_v3_2026-12-01.csv",
    "sector_rotation": "agent6_sector_rotation_intelligence_v3_2026-12-01.csv",
}

REQUIRED_COLUMNS = {
    "breadth": {"trade_date", "universe", "advancing", "declining",
                "ad_ratio", "pct_above50", "dma50_coverage"},
    "regime": {"date", "health_score_0_100", "score_coverage_weight",
               "regime_v2", "mandatory_health_ok"},
    "risk_dashboard": {"date", "components_available", "component_availability",
                       "risk_level", "risk_flags"},
    "exposure_rules": {"date", "regime_v2", "risk_level", "components_available",
                       "exposure_rule", "activation"},
    "sector_rotation": {"date", "sector", "ret_1M", "rs_1M", "rank_pct_1M",
                        "rotation_transition", "turnover_share"},
}

# Rows are keyed by decision date; rotation is keyed by (date, sector).
DATASET_KEYS = {
    "breadth": ("trade_date",),
    "regime": ("date",),
    "risk_dashboard": ("date",),
    "exposure_rules": ("date",),
    "sector_rotation": ("date", "sector"),
}

MAX_RISK_COMPONENTS = 6
MIN_RISK_COMPONENTS_FOR_SCORE = 3
STALE_AFTER_SESSIONS = 3  # calendar sessions per API v3 staleness semantics

_NUMERIC_RANGES = {
    "score_coverage_weight": (0.0, 1.0),
    "pct_above50": (0.0, 1.0),
    "dma50_coverage": (0.0, 1.0),
    "turnover_share": (0.0, 1.0),
    "rank_pct_1M": (0.0, 1.0),
}


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _parse_num(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return number


def _valid_date(value: Any) -> str | None:
    try:
        return date.fromisoformat(str(value)).isoformat()
    except (TypeError, ValueError):
        return None


class Agent6MarketIntelligenceStore:
    """Fail-closed reader for frozen Agent-6 v3.1 artifacts."""

    def __init__(self, root: str | os.PathLike | None = None):
        self.root = self._resolve_root(root)
        self.datasets: dict[str, dict[str, Any]] = {}
        self.dataset_errors: dict[str, str] = {}
        self.manifest: dict[str, Any] | None = None
        self.manifest_error: str | None = None
        self.certified_sessions: set[str] = set()
        if self.root is not None:
            self._load()

    # -- loading ---------------------------------------------------------

    @staticmethod
    def _resolve_root(root) -> Path | None:
        if root is not None:
            candidate = Path(root)
            return candidate if candidate.is_dir() else None
        env = os.environ.get("AGENT6_MARKET_INTELLIGENCE_DIR")
        if env:
            candidate = Path(env)
            return candidate if candidate.is_dir() else None
        repo_data = Path(__file__).resolve().parents[2] / "data" / "agent6_market_intelligence"
        return repo_data if repo_data.is_dir() else None

    def _load(self) -> None:
        manifest_path = self.root / "agent6_artifact_manifest.json"
        if manifest_path.exists():
            try:
                parsed = json.loads(manifest_path.read_text())
                if not isinstance(parsed, dict):
                    self.manifest_error = "manifest_malformed_root"
                elif not isinstance(parsed.get("datasets"), dict):
                    self.manifest_error = "manifest_datasets_malformed"
                else:
                    self.manifest = parsed
            except (OSError, json.JSONDecodeError, UnicodeDecodeError) as exc:
                self.manifest_error = f"manifest_unreadable:{type(exc).__name__}"
        else:
            # M89-A: externally pinned artifact identity is mandatory —
            # without a manifest every dataset is withheld.
            self.manifest_error = "manifest_absent"
        for name, filename in REQUIRED_DATASETS.items():
            self.datasets[name] = self._load_dataset(name, filename)
        self.certified_sessions = self._load_calendar()

    def _load_dataset(self, name: str, filename: str) -> dict[str, Any]:
        path = self.root / filename
        if not path.exists():
            return {"status": "missing", "reason": f"missing_file:{filename}", "rows": {}}
        expected_cols = REQUIRED_COLUMNS[name]
        key_fields = DATASET_KEYS[name]
        rows: dict[tuple, dict[str, str]] = {}
        errors: list[str] = []
        try:
            raw_bytes = path.read_bytes()
            try:
                csv_text = raw_bytes.decode("utf-8")
            except UnicodeDecodeError:
                return {"status": "withheld", "reason": "invalid_utf8", "rows": {}}
            reader = csv.DictReader(io.StringIO(csv_text, newline=""))
            if reader.fieldnames is None:
                return {"status": "withheld", "reason": "empty_file", "rows": {}}
            missing_cols = expected_cols - set(reader.fieldnames)
            if missing_cols:
                return {"status": "withheld",
                        "reason": f"missing_columns:{sorted(missing_cols)}",
                        "rows": {}}
            for lineno, record in enumerate(reader, start=2):
                key_raw = tuple(str(record.get(k, "")).strip()
                                for k in key_fields)
                if any(not part for part in key_raw):
                    errors.append(f"line_{lineno}:empty_key")
                    continue
                parsed_key = []
                bad_date = False
                for k_field, k in zip(key_fields, key_raw):
                    if k_field in ("date", "trade_date"):
                        parsed = _valid_date(k)
                        if parsed is None:
                            bad_date = True
                            break
                        parsed_key.append(parsed)
                    else:
                        parsed_key.append(k)
                if bad_date:
                    errors.append(f"line_{lineno}:invalid_date:{key_raw}")
                    continue
                parsed_key = tuple(parsed_key)
                if parsed_key in rows:
                    errors.append(f"line_{lineno}:duplicate_key:{parsed_key}")
                    continue
                rows[parsed_key] = record
        except OSError as exc:
            return {"status": "withheld", "reason": f"unreadable:{type(exc).__name__}", "rows": {}}
        # semantic validation pass
        semantic_errors = self._validate_rows(name, rows)
        errors.extend(semantic_errors)
        if errors:
            return {"status": "withheld",
                    "reason": f"{len(errors)}_validation_errors:{errors[0]}",
                    "rows": {}}
        # M89-A/B/J: manifest is mandatory; every required dataset must
        # carry an explicit sha256 pin or the dataset is withheld.
        if self.manifest is None:
            return {"status": "withheld",
                    "reason": f"manifest_{self.manifest_error or 'absent'}",
                    "rows": {}}
        datasets = self.manifest.get("datasets")
        entry = datasets.get(name) if isinstance(datasets, dict) else None
        if not isinstance(entry, dict):
            return {"status": "withheld", "reason": f"manifest_entry_malformed:{name}", "rows": {}}
        expected_hash = entry.get("sha256")
        if not isinstance(expected_hash, str) or len(expected_hash) != 64:
            return {"status": "withheld",
                    "reason": f"manifest_hash_missing:{name}", "rows": {}}
        if hashlib.sha256(raw_bytes).hexdigest() != expected_hash:
            return {"status": "withheld",
                    "reason": f"hash_mismatch:{name}", "rows": {}}
        dates = sorted({k[0] for k in rows})
        return {"status": "ok", "reason": None, "rows": rows,
                "dates": dates, "path": str(path),
                "row_count": len(rows)}

    _CALENDAR_OPEN = {"verified_open", "verified_exceptional_open",
                      "project_accepted_open"}

    def _load_calendar(self) -> set[str]:
        """Optional certified-session calendar (M89-F/G/H)."""
        path = self.root / "trading_calendar.csv"
        if not path.exists() or self.manifest is None:
            return set()
        # A calendar is authoritative only when explicitly pinned. Hash and
        # parse the same captured bytes so a path replacement cannot split
        # the integrity check from the rows that become trusted sessions.
        datasets = self.manifest.get("datasets")
        entry = datasets.get("trading_calendar") if isinstance(datasets, dict) else None
        expected = entry.get("sha256") if isinstance(entry, dict) else None
        if not isinstance(expected, str) or len(expected) != 64:
            return set()
        sessions = set()
        try:
            raw_bytes = path.read_bytes()
            if hashlib.sha256(raw_bytes).hexdigest() != expected:
                return set()
            text = raw_bytes.decode("utf-8")
            for rec in csv.DictReader(io.StringIO(text, newline="")):
                d = _valid_date(rec.get("date"))
                if d and str(rec.get("status", "")).strip() in \
                        self._CALENDAR_OPEN:
                    sessions.add(d)
        except (OSError, UnicodeDecodeError, csv.Error):
            return set()
        return sessions

    def _validate_rows(self, name: str, rows: Mapping) -> list[str]:
        errors: list[str] = []
        for key, record in rows.items():
            for col, (lo, hi) in _NUMERIC_RANGES.items():
                if col in record:
                    raw = record.get(col)
                    if raw is None or str(raw).strip() == "":
                        continue
                    value = _parse_num(raw)
                    if value is None:
                        errors.append(f"{name}:{key}:{col}_malformed:{raw}")
                    elif not (lo <= value <= hi):
                        errors.append(f"{name}:{key}:{col}_out_of_range:{raw}")
            if name == "regime":
                # M89-D: mandatory numerics must be finite; empty score is
                # legitimate ONLY for UNSCORED_INSUFFICIENT_INPUTS rows.
                raw_score = str(record.get("health_score_0_100", "")).strip()
                score = _parse_num(record.get("health_score_0_100"))
                unsored = str(record.get("regime_v2", "")) == \
                    "UNSCORED_INSUFFICIENT_INPUTS"
                if raw_score.lower() in ("nan", "inf", "-inf", "infinity"):
                    errors.append(f"regime:{key}:health_score_malformed")
                elif score is None and not (unsored and raw_score == ""):
                    errors.append(f"regime:{key}:health_score_missing_or_malformed")
                elif score is not None and not (0.0 <= score <= 100.0):
                    errors.append(f"regime:{key}:health_score_out_of_range")
                cov = _parse_num(record.get("score_coverage_weight"))
                if cov is None:
                    errors.append(f"regime:{key}:coverage_missing")
            if name == "risk_dashboard":
                avail = _parse_num(record.get("components_available"))
                if avail is None or str(record.get("components_available","")).strip().lower() in ("nan","inf","-inf","infinity") \
                        or not avail.is_integer() \
                        or not (0 <= avail <= MAX_RISK_COMPONENTS):
                    errors.append(f"risk:{key}:impossible_components_available:{record.get('components_available')}")
                elif avail < MIN_RISK_COMPONENTS_FOR_SCORE \
                        and str(record.get("risk_level")) not in (
                            "UNSCORED_INSUFFICIENT_INPUTS", ""):
                    errors.append(f"risk:{key}:scored_with_insufficient_components")
            if name == "exposure_rules":
                rule = str(record.get("exposure_rule", ""))
                activation = str(record.get("activation", ""))
                if "AGGRESSIVE" in rule and "RESEARCH_ONLY" not in rule:
                    errors.append(f"exposure:{key}:aggressive_without_research_label")
                if activation not in ("", "RESEARCH_RULES_NOT_ACTIVATED"):
                    errors.append(f"exposure:{key}:unexpected_activation:{activation}")
        return errors[:50]

    # -- queries ---------------------------------------------------------

    def status(self) -> dict[str, Any]:
        if self.root is None:
            return {"status": "unavailable", "reason": "artifact_root_not_configured"}
        datasets = {name: {"status": ds["status"], "reason": ds.get("reason"),
                           "row_count": ds.get("row_count"),
                           "latest_date": (ds.get("dates") or [None])[-1]}
                    for name, ds in self.datasets.items()}
        return {
            "status": "ok" if all(d["status"] == "ok" for d in datasets.values())
                      else "partial",
            "artifact_root": str(self.root),
            "manifest": "present" if self.manifest else
                        (f"error:{self.manifest_error}" if self.manifest_error else "absent"),
            "producer": {
                "repo": "jaljala044/nepse-master-data",
                "branch": "agent6/market-regime-risk-intelligence",
                "frozen_engine_sha": "96265d39e1b5f0f2638eab070183739697d2b453",
                "api_version": "v3.1",
            },
            "datasets": datasets,
            "research_only": True,
            "production_authorization": False,
            "admitted_records": 0,
        }

    def latest_decision_date(self) -> str | None:
        dates = [ds["dates"][-1] for ds in self.datasets.values()
                 if ds.get("status") == "ok" and ds.get("dates")]
        return min(dates) if dates else None

    def snapshot(self, decision_date: str | None = None,
                 as_of: str | None = None) -> dict[str, Any]:
        """Point-in-time snapshot; date <= as_of/decision_date only."""
        cutoff = _valid_date(as_of or decision_date or self.latest_decision_date())
        if cutoff is None:
            return {"status": "withheld", "reason": "invalid_or_missing_decision_date"}
        out: dict[str, Any] = {
            "status": "ok", "decision_date": cutoff,
            "research_only": True, "production_authorization": False,
            "admitted_records": 0,
            "generated_at": datetime.now(timezone.utc).isoformat(),
        }
        withhold_reasons: list[str] = []
        dataset_days: dict[str, str] = {}
        for name in REQUIRED_DATASETS:
            ds = self.datasets.get(name, {})
            if ds.get("status") != "ok":
                withhold_reasons.append(f"{name}:{ds.get('reason') or ds.get('status')}")
                out[name] = {"status": ds.get("status", "missing")}
                continue
            eligible = [d for d in ds["dates"] if d <= cutoff]
            if not eligible:
                withhold_reasons.append(f"{name}:no_rows_on_or_before_{cutoff}")
                out[name] = {"status": "withheld", "reason": "no_eligible_rows"}
                continue
            day = eligible[-1]
            dataset_days[name] = day
            if name == "sector_rotation":
                sectors = {k: v for k, v in ds["rows"].items() if k[0] == day}
                out[name] = {
                    "status": "ok", "decision_date": day,
                    "sectors": {k[1]: dict(v) for k, v in sorted(sectors.items())},
                    "sector_count": len(sectors),
                }
            else:
                key_field = DATASET_KEYS[name][0]
                record = next(v for k, v in ds["rows"].items()
                              if k[0] == day)
                row = dict(record)
                row["decision_date"] = day
                row["_key_field"] = key_field
                out[name] = {"status": "ok", "row": row}
        # M89-E: core decision datasets must agree on one decision date
        core = ["regime", "risk_dashboard", "exposure_rules"]
        core_days = {dataset_days[n] for n in core if n in dataset_days}
        if len(core_days) > 1:
            out["status"] = "withheld"
            out["withheld_reasons"] = [
                f"cross_dataset_decision_date_mismatch:{sorted(core_days)}"]
            out["freshness"] = self._freshness(
            cutoff, producer_decision_date=(next(iter(core_days)) if len(core_days) == 1 else None))
            return out
        # M89-I: exposure classification must not contradict risk level
        risk_row = ((out.get("risk_dashboard") or {}).get("row")) or {}
        exp_row = ((out.get("exposure_rules") or {}).get("row")) or {}
        risk_level = str(risk_row.get("risk_level", ""))
        exposure_rule = str(exp_row.get("exposure_rule", ""))
        inconsistent = (
            ("AGGRESSIVE" in exposure_rule and risk_level != "LOW")
            or (risk_level in ("SEVERE", "HIGH",
                               "UNSCORED_INSUFFICIENT_INPUTS")
                and "AGGRESSIVE" in exposure_rule)
        )
        if inconsistent:
            out["exposure_rules"] = {"status": "withheld",
                                     "reason": "exposure_contradicts_risk_level"}
            withhold_reasons.append("exposure_rules:exposure_contradicts_risk_level")
        # freshness vs certified completed sessions (M89-F/G/H)
        out["freshness"] = self._freshness(
            cutoff, producer_decision_date=(next(iter(core_days)) if len(core_days) == 1 else None))
        if withhold_reasons:
            out["status"] = "partial" if any(
                out[n].get("status") == "ok" for n in REQUIRED_DATASETS) else "withheld"
            out["withheld_reasons"] = withhold_reasons
        out["point_in_time"] = {
            "cutoff": cutoff,
            "rows_filtered_to_decision_date_or_earlier": True,
            "provenance": "manifest_sha256_bound",
        }
        # concise consumer-facing summary
        regime = (out.get("regime") or {}).get("row") or {}
        risk = (out.get("risk_dashboard") or {}).get("row") or {}
        exposure = (out.get("exposure_rules") or {}).get("row") or {}
        breadth = (out.get("breadth") or {}).get("row") or {}
        out["summary"] = {
            "market_health_score": _parse_num(regime.get("health_score_0_100")),
            "score_coverage_weight": _parse_num(regime.get("score_coverage_weight")),
            "regime": regime.get("regime_v2"),
            "mandatory_health_ok": regime.get("mandatory_health_ok"),
            "risk_level": risk.get("risk_level"),
            "components_available": _parse_num(risk.get("components_available")),
            "exposure_rule": exposure.get("exposure_rule"),
            "advance_decline_ratio": _parse_num(breadth.get("ad_ratio")),
            "pct_above_50dma": _parse_num(breadth.get("pct_above50")),
            "dma50_coverage": _parse_num(breadth.get("dma50_coverage")),
        }
        return out

    def _freshness(self, cutoff: str, *,
                   producer_decision_date: str | None = None) -> dict[str, Any]:
        """Compare producer data with the completed session applicable to cutoff.

        An explicit historical cutoff is HISTORICAL only when producer data
        reaches the latest certified session on or before that cutoff. A
        current calendar date must never make older producer rows CURRENT.
        """
        producer_date = producer_decision_date or self.latest_decision_date()
        base = {
            "requested_cutoff": cutoff,
            "latest_producer_decision_date": producer_date,
            "production_eligible": False,
        }
        if not self.certified_sessions:
            return {**base, "status": "UNKNOWN",
                    "reason": "certified_calendar_unavailable"}
        applicable = [d for d in self.certified_sessions if d <= cutoff]
        if not applicable:
            return {**base, "status": "UNKNOWN",
                    "reason": "no_certified_session_on_or_before_cutoff"}
        expected_session = max(applicable)
        latest_certified = max(self.certified_sessions)
        if not producer_date or producer_date < expected_session:
            status = "STALE"
        elif cutoff < latest_certified:
            status = "HISTORICAL"
        else:
            status = "CURRENT"
        return {**base, "status": status,
                "expected_completed_session": expected_session,
                "latest_certified_session": latest_certified,
                "certified_sessions_loaded": len(self.certified_sessions)}
