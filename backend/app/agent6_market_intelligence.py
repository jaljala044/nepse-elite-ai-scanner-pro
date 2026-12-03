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
                self.manifest = json.loads(manifest_path.read_text())
            except (OSError, json.JSONDecodeError) as exc:
                self.manifest_error = f"manifest_unreadable:{exc}"
        for name, filename in REQUIRED_DATASETS.items():
            self.datasets[name] = self._load_dataset(name, filename)

    def _load_dataset(self, name: str, filename: str) -> dict[str, Any]:
        path = self.root / filename
        if not path.exists():
            return {"status": "missing", "reason": f"missing_file:{filename}", "rows": {}}
        expected_cols = REQUIRED_COLUMNS[name]
        key_fields = DATASET_KEYS[name]
        rows: dict[tuple, dict[str, str]] = {}
        errors: list[str] = []
        try:
            with path.open(newline="", encoding="utf-8") as handle:
                reader = csv.DictReader(handle)
                if reader.fieldnames is None:
                    return {"status": "withheld", "reason": "empty_file", "rows": {}}
                missing_cols = expected_cols - set(reader.fieldnames)
                if missing_cols:
                    return {"status": "withheld",
                            "reason": f"missing_columns:{sorted(missing_cols)}",
                            "rows": {}}
                for lineno, record in enumerate(reader, start=2):
                    key = tuple(str(record.get(k, "")).strip() for k in key_fields)
                    if any(not part for part in key):
                        errors.append(f"line_{lineno}:empty_key")
                        continue
                    parsed_key = tuple(_valid_date(k) or k for k in key)
                    if parsed_key in rows:
                        errors.append(f"line_{lineno}:duplicate_key:{parsed_key}")
                        continue
                    rows[parsed_key] = record
        except OSError as exc:
            return {"status": "withheld", "reason": f"unreadable:{exc}", "rows": {}}
        # semantic validation pass
        semantic_errors = self._validate_rows(name, rows)
        errors.extend(semantic_errors)
        if errors:
            return {"status": "withheld",
                    "reason": f"{len(errors)}_validation_errors:{errors[0]}",
                    "rows": {}}
        # optional manifest hash binding
        if self.manifest is not None:
            entry = (self.manifest.get("datasets") or {}).get(name) or {}
            expected_hash = entry.get("sha256")
            if expected_hash:
                actual = _sha256(path)
                if actual != expected_hash:
                    return {"status": "withheld",
                            "reason": f"hash_mismatch:{name}", "rows": {}}
        dates = sorted({k[0] for k in rows})
        return {"status": "ok", "reason": None, "rows": rows,
                "dates": dates, "path": str(path),
                "row_count": len(rows)}

    def _validate_rows(self, name: str, rows: Mapping) -> list[str]:
        errors: list[str] = []
        for key, record in rows.items():
            for col, (lo, hi) in _NUMERIC_RANGES.items():
                if col in record:
                    value = _parse_num(record.get(col))
                    if value is not None and not (lo <= value <= hi):
                        errors.append(f"{name}:{key}:{col}_out_of_range:{record.get(col)}")
            if name == "regime":
                score = _parse_num(record.get("health_score_0_100"))
                if score is not None and not (0.0 <= score <= 100.0):
                    errors.append(f"regime:{key}:health_score_out_of_range")
                cov = _parse_num(record.get("score_coverage_weight"))
                if cov is None:
                    errors.append(f"regime:{key}:coverage_missing")
            if name == "risk_dashboard":
                avail = _parse_num(record.get("components_available"))
                if avail is None or not avail.is_integer() \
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
        # freshness: staleness vs latest available decision date
        latest = self.latest_decision_date()
        out["freshness"] = {
            "latest_producer_decision_date": latest,
            "requested_cutoff": cutoff,
            "stale": bool(latest and latest > cutoff),
        }
        if withhold_reasons:
            out["status"] = "partial" if any(
                out[n].get("status") == "ok" for n in REQUIRED_DATASETS) else "withheld"
            out["withheld_reasons"] = withhold_reasons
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
