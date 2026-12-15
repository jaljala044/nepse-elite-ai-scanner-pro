import json
import os
import re
from datetime import date, datetime, timezone, time
from pathlib import Path
from zoneinfo import ZoneInfo
from fastapi import FastAPI, File, Header, HTTPException, UploadFile, Request, Depends
from pydantic import BaseModel, Field, ConfigDict
from .broker_context_server import server_context
from .broker_mode_research import mode_research
from .broker_strategy_confluence import unified_research
from .broker_research_leaderboards import research_leaderboards
from .broker_ledger_profiles import ledger_profiles
from .broker_research_security import BrokerResearchSecurity
from .broker_context_metrics import concentration, sector_rotation
from .market_structure import add_event_evidence, detect_structure
from .scanner import analyze
from .historical_scope import market_scope_status
from .structure_timeframes import evaluate_timeframes
from .smc_confluence import evaluate_confluence
from .idpat_v3 import evaluate_idpat_v3, evaluate_provisional
from .scanner_eligibility import assess, REVIEWED_ROWS
from .equity_universe_manifest import load_equity_universe_manifest
from .storage import DATA, IMPORTS, store_rows, snapshot
from .broker_intelligence_dashboard import build_broker_intelligence_dashboard
from .early_entry_exit_signals import generate_early_entry_exit_signals
from .broker_pattern_detector import detect_broker_patterns
from .index_intelligence import build_verified_index_intelligence
from .verified_sector_rotation import build_verified_sector_rotation
from .sector_intelligence_confluence import build_sector_intelligence_confluence
from .idpat_scanner_integration import build_idpat_scanner_bundle, persist_idpat_bundle
from .idpat_deployment_readiness import load_deployment_idpat_gate_readiness
from .backtest_dashboard_export import build_dashboard_payload
from .canonical_history_consumer import load_certified_ohlcv_bars
from .runtime_generation import artifact_authorized, generation_status as gen_status
from .ca_research_endpoints import register_ca_research_routes

# Private stores and SQLite journals/WAL/SHM/temp files are created by the
# kernel with the process umask. A permissive default (022) would expose them
# between creation and the explicit chmod, so the service starts restrictive.
# The container command sets the same value for processes that start before
# this module is imported.
os.umask(0o077)

app = FastAPI(title="NEPSE ELITE AI SCANNER PRO", version="0.1.0",
              description="Research-only NEPSE analytics API. No trade execution.")
app.add_middleware(BrokerResearchSecurity)
register_ca_research_routes(app)

_UNIVERSE_PATH = Path(__file__).resolve().parents[2] / "data/reference/nepse_active_equity_manifest_2026-11-26.csv"
try:
    EQUITY_UNIVERSE = load_equity_universe_manifest(_UNIVERSE_PATH)
    UNIVERSE_LOAD_ERROR = None
except (OSError, ValueError) as exc:
    # Fail closed: no scan is permitted when the candidate universe is absent or invalid.
    EQUITY_UNIVERSE = None
    UNIVERSE_LOAD_ERROR = str(exc)
class ScanRequest(BaseModel):
    symbols: list[str] | None = None
    as_of: date | None = None

class BrokerDashboardRequest(BaseModel):
    as_of_date: date
    as_of_timestamp: str
    rolling_profiles: dict
    source_manifest: dict
    sector_rotation_by_window: dict = Field(default_factory=dict)
    candidates: list[dict] = Field(default_factory=list)


class BrokerContextRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    snapshot: dict
    prices: list[dict] = Field(max_length=100000)
    memberships: list[dict] = Field(max_length=10000)
    sector_prices: list[dict] = Field(max_length=100000)
    decision_time: str
    expected_sessions: list[str] = Field(min_length=5, max_length=252)


@app.post("/v1/research/broker-context")
def broker_context_research(request: BrokerContextRequest):
    """Research-only context. Calendar and quarantine are server-owned."""
    try:
        return server_context(
            request.snapshot, request.prices, request.memberships, request.sector_prices,
            decision_time=request.decision_time, expected_sessions=request.expected_sessions,
        )
    except OSError as exc:
        raise HTTPException(503, "Server evidence unavailable") from exc
    except (ValueError, TypeError, KeyError, AttributeError) as exc:
        raise HTTPException(422, "Invalid broker context evidence") from exc


@app.post("/v1/research/broker-leaderboards")
def broker_leaderboards(request: BrokerContextRequest):
    try:
        return research_leaderboards(broker_context_research(request))
    except (ValueError, TypeError, KeyError, ArithmeticError) as exc:
        raise HTTPException(422, "Invalid leaderboard evidence") from exc


class BrokerModeRequest(BrokerContextRequest):
    mode: str


@app.post("/v1/research/broker-mode")
def broker_mode(request: BrokerModeRequest):
    try:
        return mode_research(
            request.snapshot, request.prices, request.memberships, request.sector_prices,
            mode=request.mode, decision_time=request.decision_time,
            expected_sessions=request.expected_sessions,
        )
    except OSError as exc:
        raise HTTPException(503, "Server evidence unavailable") from exc
    except (ValueError, TypeError, KeyError, ArithmeticError) as exc:
        raise HTTPException(422, "Invalid broker mode evidence") from exc


class UnifiedResearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    symbol: str
    as_of: date
    mode: str
    ohlcv: list[dict] = Field(max_length=10000)
    smc_result: dict
    ict_result: dict
    idpat_result: dict
    broker_result: dict


@app.post("/v1/research/unified-broker-confluence")
def unified_broker_confluence(request: UnifiedResearchRequest):
    try:
        return unified_research(
            symbol=request.symbol, as_of=request.as_of.isoformat(), mode=request.mode,
            ohlcv=request.ohlcv, smc_result=request.smc_result,
            ict_result=request.ict_result, idpat_result=request.idpat_result,
            broker_result=request.broker_result,
        )
    except (ValueError, TypeError, KeyError) as exc:
        raise HTTPException(422, "Invalid unified research evidence") from exc


class BrokerConcentrationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    rows: list[dict] = Field(max_length=1000)
    matched_turnover: str


class BrokerRotationContextRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    prior: BrokerContextRequest
    current: BrokerContextRequest


@app.post("/v1/research/broker-concentration")
def broker_concentration_research(request: BrokerConcentrationRequest):
    try:
        result = concentration(request.rows, matched_turnover=request.matched_turnover)
        return {**result, "source_authentication_performed": False, "signals_enabled": False}
    except (ValueError, TypeError, KeyError, ArithmeticError) as exc:
        raise HTTPException(422, "Invalid concentration evidence") from exc


@app.post("/v1/research/broker-context-rotation")
def broker_context_rotation_research(request: BrokerRotationContextRequest):
    try:
        prior = broker_context_research(request.prior)
        current = broker_context_research(request.current)
        if not prior.get("profiles") or not current.get("profiles"):
            return {
                "status": "insufficient_evidence", "reason": "context_unavailable",
                "production_eligible": False, "signals_enabled": False,
            }
        return sector_rotation(prior, current)
    except (ValueError, TypeError, KeyError, ArithmeticError) as exc:
        raise HTTPException(422, "Invalid rotation evidence") from exc


class BrokerLedgerRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    as_of_date: date
    decision_time: str
    window: str = "weekly"


@app.post("/v1/research/broker-ledger-profiles")
def broker_ledger_research(request: BrokerLedgerRequest):
    try:
        return ledger_profiles(
            as_of_date=request.as_of_date.isoformat(),
            decision_time=request.decision_time, window=request.window,
        )
    except (ValueError, TypeError, KeyError, ArithmeticError) as exc:
        raise HTTPException(422, "Invalid ledger evidence") from exc
    except OSError as exc:
        raise HTTPException(503, "Ledger evidence unavailable") from exc


class BacktestDashboardRequest(BaseModel):
    ledger: dict
    trades: list[dict] = Field(default_factory=list)
    result_label: str = "RESEARCH_ONLY"
    benchmark_label: str | None = None
    periods_per_year: int | None = None
    market_regime_of: dict | None = None

class EarlySignalRequest(BaseModel):
    as_of_date: date
    as_of_timestamp: str
    snapshot: dict

class TradePlanRequest(BaseModel):
    horizon: str
    plan: dict
    eligible: bool = False
    as_of: str | None = None
    cost_model: dict | None = None
    sizing: dict | None = None

class RiskGateRequest(BaseModel):
    horizon: str
    evidence: dict = {}
    evidence_record_ids: list[str] | None = None
    as_of: str | None = None
    require_authenticated: bool = False
    requires_broker_evidence: bool = False

class HorizonScreenRequest(BaseModel):
    decision_time: str
    candidates: dict
    market_health: dict | None = None
    sector_rotation: dict | None = None

class SignalFreezeRequest(BaseModel):
    symbol: str
    decision_time: str
    horizon: str
    action: str
    methodology: str
    evidence: list[dict]
    details: dict

class SignalOutcomeRequest(BaseModel):
    signal_id: str
    horizon: str
    observed_at: str
    outcome: dict

class InvestmentReviewRequest(BaseModel):
    as_of_date: date
    as_of_timestamp: str
    snapshot: dict
    fundamentals_record_ids: list[str] | None = None
    valuation_record_ids: list[str] | None = None

class MarketHealthRequest(BaseModel):
    index_rows: list[dict]
    equity_ohlcv_rows: list[dict]
    market_summary_rows: list[dict]
    session_dates: list[str]
    session_calendar_evidence: list[dict]
    session_calendar_manifest: dict
    expected_symbols: list[str]
    equity_universe_provenance: dict
    sector_features: dict
    sector_universe_provenance: dict
    sector_price_evidence: dict
    decision_time: str
    minimum_coverage_pct: float = 80.0

class IDPATResearchRequest(BaseModel):
    as_of_date: date
    as_of_timestamp: str
    snapshot: dict
    session_calendar: dict | None = None
    risk_inputs: dict | None = None
    persist_signal: bool = False
    horizon: str = "swing"

class IDPATGateReadinessRequest(BaseModel):
    decision_date: date
    decision_time: str

class BrokerPatternRequest(BaseModel):
    symbol: str
    broker_rows: list[dict]
    price_rows: list[dict]
    market_context: list[dict]
    expected_sessions: list[str]
    complete_broker_sessions: list[str]
    decision_at: str

class IndexIntelligenceRequest(BaseModel):
    rows: list[dict]
    verified_session_dates: list[str]
    session_calendar_evidence: list[dict]
    session_calendar_manifest: dict
    decision_time: str
    index_code: str = "NEPSE"

class SectorRotationRequest(BaseModel):
    stock_rows: list[dict]
    benchmark_rows: list[dict]
    expected_sector_members: dict[str, list[str]]
    sector_membership: dict[str, dict]
    verified_session_dates: list[str]
    decision_time: str

class SectorConfluenceRequest(BaseModel):
    market_rotation: dict
    broker_rotation: dict
    decision_time: str
    minimum_broker_count: int = 1

@app.get("/health")
def health():
    return {"status": "ok", "version": app.version, "mode": "research_only"}


_CONSUMER_ID_RE = re.compile(r"^[A-Za-z0-9_.:\-]{1,200}$")
_CONSUMER_SYMBOL_RE = re.compile(r"^[A-Za-z0-9_.\-]{1,64}$")


def _operator_or_401(authorization: str, scope: str):
    """Authenticate the operator bearer token for ``scope``; fail closed."""
    from .research_trust import verify_operator_token
    verdict = verify_operator_token(authorization, required_scope=scope)
    if not verdict.get("ok"):
        raise HTTPException(401, "Invalid operator authorization")
    return verdict


def _sanitized_http_error(status: int, prefix: str, exc: Exception):
    """External error without internal paths, credentials or traces."""
    raise HTTPException(status, f"{prefix}: {type(exc).__name__}") from exc


def _sanitize_reasons(reasons, bundle_path=None) -> list:
    """Strip absolute paths and oversized detail from consumer reasons.

    Reasons are machine tokens (``kind:detail``); any detail containing an
    absolute path, the bundle location, or control characters is replaced
    with a generic marker. Capped at 20 entries.
    """
    out = []
    root_str = str(bundle_path.parent) if bundle_path else ""
    for r in (reasons or [])[:20]:
        s = str(r)
        if root_str and root_str in s:
            s = s.replace(root_str, "<bundle>")
        # redact absolute-path-looking fragments and home dirs
        s = re.sub(r"(/[^\s:]+){2,}", "<path>", s)
        s = re.sub(r"~[/\\][^\s:]*", "<home>", s)
        if len(s) > 200:
            s = s[:200] + "…"
        out.append(s)
    return out


def _validated_decision_cutoff(value: str | None) -> str:
    """D10: require a valid, timezone-aware, non-future PIT cutoff."""
    if not value:
        raise HTTPException(422, "decision_cutoff is required")
    try:
        cutoff = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError as exc:
        raise HTTPException(422, "decision_cutoff is not a valid timestamp") from exc
    if cutoff.tzinfo is None or cutoff.utcoffset() is None:
        raise HTTPException(422, "decision_cutoff must be timezone-aware")
    if cutoff > datetime.now(timezone.utc):
        raise HTTPException(422, "decision_cutoff must not be in the future")
    return str(value)


class GenerationImportRequest(BaseModel):
    bundle_json: str
    release_id: str | None = None
    decision_cutoff: str | None = None


@app.post("/v1/research/consumer/import")
def import_generation(request: GenerationImportRequest, request_obj: Request,
                      authorization: str = Header(default="")):
    """Dual-authenticated, path-confined bundle import.

    Requires BOTH deployment-user authentication (proxy principal) AND
    an operator bearer token with the ``consumer:import`` scope, a
    server-allowlisted bundle path (``NEPSE_BUNDLE_ROOT``, optional
    ``NEPSE_BUNDLE_SHA256`` byte pin) and a mandatory point-in-time
    decision cutoff. Runs the full certified-history verification chain
    (signature, release-gate approval bound to bundle_id+dataset_sha256,
    revocations, certification ledger, PIT filtering) and persists
    verified bars into typed generation tables. Research-only;
    admitted_records stays 0.
    """
    from .private_accounts import principal
    from .research_trust import (SCOPE_CONSUMER_IMPORT,
                                 resolve_confined_bundle_path)
    from .storage import persist_generation

    _operator_or_401(authorization, SCOPE_CONSUMER_IMPORT)
    principal(request_obj)

    cutoff = _validated_decision_cutoff(request.decision_cutoff)
    bundle_path, confinement_reason = resolve_confined_bundle_path(
        request.bundle_json)
    if bundle_path is None:
        raise HTTPException(
            422, {"detail": "bundle_rejected",
                  "reasons": [confinement_reason]})

    try:
        loaded = load_certified_ohlcv_bars(
            bundle_path,
            approval_path=os.environ.get("NEPSE_RELEASE_GATE_APPROVAL"),
            keyring_path=os.environ.get("NEPSE_OPERATOR_KEYRING"),
            decision_cutoff=cutoff,
        )
    except Exception as exc:
        _sanitized_http_error(500, "Bundle load failed", exc)

    if loaded.get("status") != "LOADED":
        raise HTTPException(
            422, {"detail": "bundle_rejected",
                  "reasons": _sanitize_reasons(loaded.get("reasons"),
                                               bundle_path)})

    verdict = loaded.get("verdict")
    if not isinstance(verdict, dict):
        raise HTTPException(422, "Verified bundle identity missing")
    release_id = verdict.get("release_id")
    generation_id = verdict.get("generation_id")
    if (not isinstance(release_id, str) or not release_id.strip()
            or not isinstance(generation_id, str) or not generation_id.strip()):
        raise HTTPException(422, "Verified bundle identity missing")
    if request.release_id is not None and request.release_id != release_id:
        raise HTTPException(422, "Requested release does not match verified bundle")
    bars = loaded.get("bars")
    if not isinstance(bars, list) or not bars:
        raise HTTPException(422, "No verified historical bars available")

    try:
        persisted = persist_generation(loaded)
    except Exception as exc:
        _sanitized_http_error(500, "Persistence failed", exc)

    if not isinstance(persisted, dict):
        raise HTTPException(500, "Invalid persistence result")

    if persisted.get("status") == "rejected":
        raise HTTPException(
            409, {"detail": "generation_payload_conflict",
                  "reasons": persisted.get("reasons", []),
                  "generation_id": persisted.get("generation_id")})

    if persisted.get("status") not in ("imported", "already_imported"):
        raise HTTPException(500, "Unexpected persistence status")
    if (persisted.get("release_id") != release_id
            or persisted.get("generation_id") != generation_id
            or type(persisted.get("records_count")) is not int
            or persisted["records_count"] != len(bars)):
        raise HTTPException(500, "Persistence result does not match verified bundle")

    # A successful metadata write is not proof of a typed database readback.
    # The storage layer checks actual typed rows before committing and returns
    # a receipt bound to the verified source dataset and generation.
    bundle_id = loaded.get("bundle_id") or verdict.get("bundle_id")
    source_digest = loaded.get("dataset_sha256")
    if (not isinstance(bundle_id, str) or not bundle_id.strip()
            or not isinstance(source_digest, str)
            or not re.fullmatch(r"[0-9a-f]{64}", source_digest)
            or persisted.get("bundle_id") != bundle_id
            or persisted.get("typed_readback_verified") is not True
            or persisted.get("readback_release_id") != release_id
            or persisted.get("readback_generation_id") != generation_id
            or persisted.get("readback_bundle_id") != bundle_id
            or type(persisted.get("readback_count")) is not int
            or persisted["readback_count"] != len(bars)
            or persisted.get("readback_payload_sha256") != source_digest):
        raise HTTPException(500, "Typed persistence readback does not match verified bundle")

    already = persisted.get("status") == "already_imported"
    return {
        "status": "ADMITTED_FOR_RESEARCH",
        "idempotent": already,
        "release_id": persisted.get("release_id"),
        "generation_id": persisted.get("generation_id"),
        "bundle_id": persisted.get("bundle_id"),
        "records": persisted.get("records_count"),
        "batch_id": persisted.get("batch_id"),
        "typed_readback_verified": persisted["typed_readback_verified"],
        "readback_release_id": persisted["readback_release_id"],
        "readback_generation_id": persisted["readback_generation_id"],
        "readback_bundle_id": persisted["readback_bundle_id"],
        "readback_count": persisted["readback_count"],
        "readback_payload_sha256": persisted["readback_payload_sha256"],
        "readback_typed_sha256": persisted.get("readback_typed_sha256"),
        "readback_source_dataset_sha256": persisted.get("readback_source_dataset_sha256"),
        "quarantined_rows": persisted.get("quarantined_rows"),
        "result_label": "HISTORICAL_RESEARCH",
        "research_only": True,
        "production_activation": False,
        "admitted_records": 0,
    }


@app.get("/v1/research/consumer/status")
def consumer_status(authorization: str = Header(default="")):
    """Operator-authenticated consumer/generation status readback.

    Requires an operator bearer token with the ``consumer:status``
    scope — generation internals are operator-sensitive diagnostics.
    """
    from .research_trust import SCOPE_CONSUMER_STATUS
    from .storage import generation_summary

    _operator_or_401(authorization, SCOPE_CONSUMER_STATUS)
    return {
        "consumer": "canonical_history_consumer",
        "runtime_generation": gen_status(),
        "database": generation_summary(),
        "research_only": True,
        "admitted_records": 0,
    }


class GenerationActivateRequest(BaseModel):
    release_id: str
    generation_id: str
    decision_cutoff: str | None = None


@app.post("/v1/research/consumer/activate")
def activate_generation_endpoint(request: GenerationActivateRequest,
                                 request_obj: Request,
                                 authorization: str = Header(default="")):
    """Activate an imported generation. Dual-authenticated; atomic;
    research-only. Requires an effective ``decision_cutoff`` so
    future-dated records cannot bypass PIT controls."""
    from .private_accounts import principal
    from .research_trust import SCOPE_CONSUMER_ACTIVATE
    from .storage import activate_generation

    _operator_or_401(authorization, SCOPE_CONSUMER_ACTIVATE)
    principal(request_obj)

    if not _CONSUMER_ID_RE.match(request.generation_id or ""):
        raise HTTPException(422, "Invalid generation_id")
    cutoff = _validated_decision_cutoff(request.decision_cutoff)

    try:
        result = activate_generation(request.release_id,
                                     request.generation_id,
                                     decision_cutoff=cutoff)
    except Exception as exc:
        _sanitized_http_error(500, "Activation failed", exc)

    return result


@app.post("/v1/research/consumer/rollback")
def rollback_generation_endpoint(request: GenerationActivateRequest,
                                 request_obj: Request,
                                 authorization: str = Header(default="")):
    """Rollback a generation activation. Dual-authenticated; preserves
    all certified data and generation audit rows."""
    from .private_accounts import principal
    from .research_trust import SCOPE_CONSUMER_ROLLBACK
    from .storage import rollback_generation

    _operator_or_401(authorization, SCOPE_CONSUMER_ROLLBACK)
    principal(request_obj)

    if not _CONSUMER_ID_RE.match(request.generation_id or ""):
        raise HTTPException(422, "Invalid generation_id")

    try:
        result = rollback_generation(request.release_id, request.generation_id)
    except Exception as exc:
        _sanitized_http_error(500, "Rollback failed", exc)

    return result


@app.get("/v1/research/consumer/data/{generation_id}")
def get_generation_data_endpoint(
        generation_id: str,
        request_obj: Request,
        authorization: str = Header(default=""),
        symbol: str | None = None,
        limit: int = 500):
    """Generation-scoped research data.

    Requires BOTH an operator bearer token (``consumer:status`` scope)
    and the deployment proxy principal on every request. Returns
    generation-isolated rows only; never merges with certified DATA.
    Responses are bounded (``limit`` rows per symbol, capped).
    """
    from .private_accounts import principal
    from .research_trust import SCOPE_CONSUMER_STATUS
    from .storage import get_generation_data

    _operator_or_401(authorization, SCOPE_CONSUMER_STATUS)
    principal(request_obj)

    if not _CONSUMER_ID_RE.match(generation_id or ""):
        raise HTTPException(422, "Invalid generation_id")
    if symbol is not None and not _CONSUMER_SYMBOL_RE.match(symbol):
        raise HTTPException(422, "Invalid symbol")
    limit = max(1, min(int(limit), 5000))

    try:
        result = get_generation_data(generation_id, symbol)
    except Exception as exc:
        _sanitized_http_error(500, "Data retrieval failed", exc)

    if result.get("status") == "ok":
        if symbol:
            rows = result.get("rows") or []
            result["rows"] = rows[:limit]
            result["truncated"] = len(rows) > limit
        else:
            symbols = result.get("symbols") or []
            result["symbols"] = symbols[:500]
            result["symbols_truncated"] = len(symbols) > 500

    return result

@app.get("/v1/market-health")
def market_health():
    """Live research market-health read model.

    Computes descriptive components (trend, breadth, turnover, sector
    participation, volatility) from the verified staging database.
    Research-only: no certified score, regime authority or trade
    recommendation. Missing inputs report UNAVAILABLE with reasons;
    ``decision_session`` and ``data_timestamp`` are always real values
    from the data, never assumed. Falls back to insufficient_evidence
    when no staging DB is connected."""
    from .market_health_live import build_market_health
    return build_market_health()

@app.post("/v1/research/market-health")
def market_health_research(request: MarketHealthRequest):
    """Research market-health snapshot from caller-supplied PIT evidence.

    Upstream record-level verification is not independently re-attested
    here; the GET /v1/market-health stub remains the production view until
    a trusted persistent evidence store is connected.
    """
    from .market_health_pipeline import build_market_health_snapshot
    try:
        result = build_market_health_snapshot(
            index_rows=request.index_rows,
            equity_ohlcv_rows=request.equity_ohlcv_rows,
            market_summary_rows=request.market_summary_rows,
            session_dates=request.session_dates,
            session_calendar_evidence=request.session_calendar_evidence,
            session_calendar_manifest=request.session_calendar_manifest,
            expected_symbols=request.expected_symbols,
            equity_universe_provenance=request.equity_universe_provenance,
            sector_features=request.sector_features,
            sector_universe_provenance=request.sector_universe_provenance,
            sector_price_evidence=request.sector_price_evidence,
            decision_time=request.decision_time,
            minimum_coverage_pct=request.minimum_coverage_pct,
        )
    except (ValueError, TypeError) as exc:
        raise HTTPException(422, str(exc)) from exc
    result["caller_attested"] = True
    result["note"] = ("Caller-supplied evidence manifests are evaluated as "
                      "provided; this endpoint does not re-attest source "
                      "authenticity or promote anything to production.")
    return result


@app.post("/v1/research/broker-dashboard")
def broker_dashboard(request: BrokerDashboardRequest):
    """Read-only broker dashboard; upstream provenance is not independently re-attested."""
    try:
        return build_broker_intelligence_dashboard(
            as_of_date=request.as_of_date.isoformat(),
            as_of_timestamp=request.as_of_timestamp,
            rolling_profiles=request.rolling_profiles,
            source_manifest=request.source_manifest,
            sector_rotation_by_window=request.sector_rotation_by_window,
            candidates=request.candidates,
        )
    except (ValueError, TypeError) as exc:
        raise HTTPException(422, str(exc)) from exc

@app.post("/v1/research/backtest-dashboard")
def backtest_dashboard(request: BacktestDashboardRequest):
    """Read-only backtest dashboard payload from authoritative engine
    outputs. Results are always labelled RESEARCH_ONLY-class and never
    produce production recommendations."""
    if request.result_label not in (
            "RESEARCH_ONLY", "BACKTEST_BLOCKED_DATA",
            "SYNTHETIC_TEST_PASS", "HISTORICAL_RESEARCH"):
        raise HTTPException(422, "unsupported result_label")
    try:
        return build_dashboard_payload(
            ledger=request.ledger, trades=request.trades,
            result_label=request.result_label,
            benchmark_label=request.benchmark_label,
            periods_per_year=request.periods_per_year,
            market_regime_of=request.market_regime_of)
    except (ValueError, TypeError, KeyError) as exc:
        raise HTTPException(422, str(exc)) from exc

@app.post("/v1/research/early-signals")
def early_signals(request: EarlySignalRequest):
    """Conservative research-only signals; no orders or confirmed fills."""
    try:
        return generate_early_entry_exit_signals(
            request.snapshot, as_of_date=request.as_of_date.isoformat(),
            as_of_timestamp=request.as_of_timestamp,
        )
    except (ValueError, TypeError) as exc:
        raise HTTPException(422, str(exc)) from exc

@app.post("/v1/research/trade-plan")
def trade_plan(request: TradePlanRequest):
    """Evidence-bound research trade-plan geometry; never an order."""
    from .trade_plan import build_trade_plan
    try:
        return build_trade_plan(
            request.plan, horizon=request.horizon,
            eligible=request.eligible, as_of=request.as_of,
            cost_model=request.cost_model,
            sizing=request.sizing)
    except (ValueError, TypeError) as exc:
        raise HTTPException(422, str(exc)) from exc


@app.post("/v1/research/risk-gates")
def risk_gates(request: RiskGateRequest):
    """Horizon-level risk-gate evaluation; fail-closed on missing evidence.

    ``evidence`` items are caller-attested unless ``evidence_record_ids``
    resolves them from the authenticated evidence store.
    ``require_authenticated=True`` rejects caller-attested items.
    ``as_of`` is the explicit evaluation cutoff (timezone-aware).
    """
    from .risk_gates import evaluate_risk_gates
    from .research_trust import merge_evidence
    try:
        evidence, report = merge_evidence(
            request.evidence, request.evidence_record_ids)
        result = evaluate_risk_gates(
            evidence, horizon=request.horizon, as_of=request.as_of,
            require_authenticated=request.require_authenticated,
            requires_broker_evidence=request.requires_broker_evidence)
        result["evidence_resolution"] = report
        return result
    except (ValueError, TypeError) as exc:
        raise HTTPException(422, str(exc)) from exc


_AGENT6_STORE = None


def _agent6_store():
    """Lazily resolve the Agent-6 artifact store (fail-closed)."""
    global _AGENT6_STORE
    if _AGENT6_STORE is None:
        from .agent6_market_intelligence import Agent6MarketIntelligenceStore
        _AGENT6_STORE = Agent6MarketIntelligenceStore()
    return _AGENT6_STORE


@app.get("/v1/research/agent6-market-intelligence")
def agent6_market_intelligence_status():
    """Status of the frozen Agent-6 market-intelligence artifact feed.

    Research-only: artifacts carry admitted_records=0 and Tier-A lineage.
    Missing or invalid artifacts report unavailable/partial, never
    fabricated values.
    """
    return _agent6_store().status()


@app.get("/v1/research/agent6-market-intelligence/snapshot")
def agent6_market_intelligence_snapshot(decision_date: str | None = None,
                                        as_of: str | None = None):
    """Point-in-time Agent-6 market snapshot for a decision date.

    Only rows on or before the cutoff are returned; future-dated rows are
    never visible. Research classifications only — this endpoint cannot
    authorize trading.
    """
    if decision_date is not None and as_of is not None:
        raise HTTPException(422, "provide decision_date or as_of, not both")
    try:
        result = _agent6_store().snapshot(decision_date=decision_date,
                                          as_of=as_of)
    except (ValueError, TypeError) as exc:
        raise HTTPException(422, str(exc)) from exc
    if result.get("status") == "withheld" and not result.get("summary"):
        raise HTTPException(422, result.get("reason", "snapshot_withheld"))
    return result


@app.post("/v1/research/horizon-screen")
def horizon_screen(request: HorizonScreenRequest):
    """End-to-end V3.1 per-horizon research screen with Top-20/10/5 views."""
    from .v31_orchestrator import build_horizon_screen
    try:
        return build_horizon_screen(
            request.candidates, decision_time=request.decision_time,
            market_health=request.market_health,
            sector_rotation=request.sector_rotation)
    except (ValueError, TypeError) as exc:
        raise HTTPException(422, str(exc)) from exc


@app.post("/v1/research/signal-freeze")
def signal_freeze(request: SignalFreezeRequest):
    """Freeze a research-only signal record immutably (NO_TRADE only)."""
    from .signal_tracking import freeze_signal
    from . import signal_store
    try:
        envelope = freeze_signal(
            symbol=request.symbol, decision_time=request.decision_time,
            horizon=request.horizon, action=request.action,
            methodology=request.methodology, evidence=request.evidence,
            details=request.details)
        stored = signal_store.store_signal(envelope)
        return {"signal_id": envelope["signal_id"],
                "record": envelope["record"], **stored,
                "research_only": True, "production_eligible": False}
    except (ValueError, TypeError) as exc:
        raise HTTPException(422, str(exc)) from exc


@app.get("/v1/research/signals")
def signal_history(limit: int = 100):
    """List frozen research-only signals, newest first."""
    from . import signal_store
    try:
        signals = signal_store.list_signals(limit=min(max(limit, 1), 500))
        return {"signals": signals, "count": len(signals),
                "research_only": True, "production_eligible": False}
    except (ValueError, TypeError) as exc:
        raise HTTPException(422, str(exc)) from exc


@app.post("/v1/research/signal-outcome")
def signal_outcome(request: SignalOutcomeRequest):
    """Append an immutable point-in-time outcome to a frozen signal."""
    from . import signal_store
    try:
        return signal_store.store_outcome(
            signal_id=request.signal_id, horizon=request.horizon,
            observed_at=request.observed_at, outcome=request.outcome)
    except (ValueError, TypeError) as exc:
        raise HTTPException(422, str(exc)) from exc


@app.post("/v1/research/investment-review")
def investment_review(request: InvestmentReviewRequest):
    """Investment-horizon review; requires verified fundamentals+valuation."""
    from .investment_horizon import generate_investment_review
    from .research_trust import resolve_record_ids
    try:
        snapshot = dict(request.snapshot)
        resolution = {"fundamentals": [], "valuation": [], "errors": []}
        for key, record_ids in (
                ("fundamentals", request.fundamentals_record_ids),
                ("valuation", request.valuation_record_ids)):
            if record_ids:
                items, errors = resolve_record_ids(record_ids)
                resolution["errors"].extend(errors)
                # First resolved record supplies the evidence item.
                if items:
                    snapshot[key] = next(iter(items.values()))
                    resolution[key] = list(items)
        result = generate_investment_review(
            snapshot, as_of_date=request.as_of_date.isoformat(),
            as_of_timestamp=request.as_of_timestamp)
        result["evidence_resolution"] = resolution
        return result
    except (ValueError, TypeError) as exc:
        raise HTTPException(422, str(exc)) from exc



@app.post("/v1/research/idpat")
def idpat_research(request: IDPATResearchRequest):
    """Research-only IDPAT bundle; missing independent gates force NO_TRADE."""
    if request.persist_signal:
        raise HTTPException(503, "server_side_source_evidence_adapters_not_configured")
    try:
        # Client-submitted attestations are deliberately not accepted as proof.
        # Until trusted server adapters are wired to verified source stores, all
        # seven independent gates remain blocked and the route returns NO_TRADE.
        return build_idpat_scanner_bundle(
            snapshot=request.snapshot,
            as_of_date=request.as_of_date.isoformat(),
            as_of_timestamp=request.as_of_timestamp,
            session_calendar=request.session_calendar,
            gate_evidence={},
            risk_inputs=request.risk_inputs,
        )
    except (ValueError, TypeError) as exc:
        raise HTTPException(422, str(exc)) from exc

@app.post("/v1/research/idpat/gate-readiness")
def idpat_gate_readiness(request: IDPATGateReadinessRequest):
    """Return readiness from deployment-pinned artifacts, never caller attestations."""
    try:
        return load_deployment_idpat_gate_readiness(
            decision_date=request.decision_date.isoformat(),
            decision_time=request.decision_time,
        )
    except (ValueError, TypeError) as exc:
        raise HTTPException(422, str(exc)) from exc

@app.get("/v1/research/financial-evidence")
def financial_evidence(as_of: str, symbol: str | None = None,
                       record_type: str | None = None):
    """Read-only, manifest-bound, point-in-time financial evidence.

    Serves fundamental_observation and valuation records whose
    authoritative available_at <= as_of. Fails closed on store or
    manifest hash mismatch. Research-only; never promotes records.
    """
    from . import evidence_store
    from .financial_data_service import (FinancialDataService,
                                         FinancialDataServiceError)
    try:
        svc = FinancialDataService(evidence_store._database_path(None))
        return svc.query(as_of=as_of, symbol=symbol,
                         record_type=record_type)
    except FinancialDataServiceError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.post("/v1/research/broker-patterns")
def broker_patterns(request: BrokerPatternRequest):
    """Point-in-time accumulation/distribution candidates, never trading instructions."""
    try:
        return detect_broker_patterns(
            request.symbol, request.broker_rows, request.price_rows, request.market_context,
            expected_sessions=request.expected_sessions,
            complete_broker_sessions=request.complete_broker_sessions,
            decision_at=request.decision_at,
        )
    except (ValueError, TypeError) as exc:
        raise HTTPException(422, str(exc)) from exc

@app.post("/v1/research/index-intelligence")
def index_intelligence_research(request: IndexIntelligenceRequest):
    """Verified-input research calculator; caller-supplied rows are not independently sourced here."""
    try:
        return build_verified_index_intelligence(
            request.rows, verified_session_dates=request.verified_session_dates,
            session_calendar_evidence=request.session_calendar_evidence,
            session_calendar_manifest=request.session_calendar_manifest,
            index_code=request.index_code, decision_time=request.decision_time,
        )
    except (ValueError, TypeError) as exc:
        raise HTTPException(422, str(exc)) from exc

@app.post("/v1/research/sector-rotation")
def sector_rotation_research(request: SectorRotationRequest):
    """Verified-input sector rotation calculator; no BUY/SELL actions."""
    try:
        return build_verified_sector_rotation(
            request.stock_rows, request.benchmark_rows,
            expected_sector_members=request.expected_sector_members,
            sector_membership=request.sector_membership,
            verified_session_dates=request.verified_session_dates,
            decision_time=request.decision_time,
        )
    except (ValueError, TypeError) as exc:
        raise HTTPException(422, str(exc)) from exc

@app.post("/v1/research/sector-confluence")
def sector_confluence_research(request: SectorConfluenceRequest):
    """Join price and broker-sector outputs descriptively; never infer ownership or intent."""
    try:
        return build_sector_intelligence_confluence(
            request.market_rotation, request.broker_rotation,
            decision_time=request.decision_time,
            minimum_broker_count=request.minimum_broker_count,
        )
    except (ValueError, TypeError) as exc:
        raise HTTPException(422, str(exc)) from exc

@app.get("/v1/release-status")
def release_status():
    """T10: actual release-status read model. All values API-backed;
    unconnected sources report UNKNOWN, never assumed."""
    from .release_status import build_release_status
    return build_release_status()


def _active_generation_price_symbols() -> set[str] | None:
    """Return symbols from the active generation's physical OHLCV tables.

    None means the generation store is unavailable or its manifest/schema is
    invalid; an empty set means a verified active generation contains no rows.
    Legacy upload DATA is not substituted for a generation-bound store.
    """
    import json
    import os
    import re
    from pathlib import Path
    path = (os.environ.get("NEPSE_STAGING_DB") or "").strip() or (
        os.environ.get("NEPSE_API_DATABASE") or "").strip()
    if not path or not Path(path).expanduser().is_file():
        return None
    try:
        import duckdb
        con = duckdb.connect(str(Path(path).expanduser()), read_only=True)
        try:
            tables = {r[0] for r in con.execute(
                "SELECT table_name FROM information_schema.tables").fetchall()}
            result: set[str] = set()
            if "generation_state" in tables:
                active = con.execute(
                    "SELECT generation_id FROM generation_state "
                    "WHERE status='activated' ORDER BY created_at DESC LIMIT 1"
                ).fetchone()
                if not active:
                    return None
                if "gen_historical_ohlcv" not in tables:
                    return None
                cols = {r[1] for r in con.execute(
                    'PRAGMA table_info("gen_historical_ohlcv")').fetchall()}
                if "security_id" not in cols:
                    return None
                rows = con.execute(
                    "SELECT DISTINCT security_id FROM gen_historical_ohlcv "
                    "WHERE generation_id=?", [active[0]]).fetchall()
                for (value,) in rows:
                    text = str(value or "").strip().upper()
                    result.add(text.split(":", 1)[1] if text.startswith("NEPSE:")
                               else text)
                return result
            if "staging_release_state" not in tables or \
                    "staging_release_generations" not in tables:
                return None
            state = con.execute(
                "SELECT active_bundle FROM staging_release_state WHERE id=1"
            ).fetchone()
            if not state or not state[0]:
                return None
            row = con.execute(
                "SELECT manifest_json FROM staging_release_generations "
                "WHERE bundle_id=?", [state[0]]).fetchone()
            if not row or not row[0]:
                return None
            manifest = json.loads(row[0])
            views = manifest.get("views")
            if not isinstance(views, dict):
                return None
            price_views = [(name, info) for name, info in views.items()
                           if name.startswith("ohlcv_") or name in {
                               "agent6_deduplicated_history",
                               "agent6_floorsheet_reconstructed_ohlcv",
                               "daily_ohlcv_extension",
                               "lifecycle_unverified_history"}]
            if not price_views:
                return None
            for _, info in price_views:
                table = (info or {}).get("table")
                if not isinstance(table, str) or not re.fullmatch(
                        r"[A-Za-z_][A-Za-z0-9_]*", table) or table not in tables:
                    return None
                cols = {r[1] for r in con.execute(
                    f'PRAGMA table_info("{table}")').fetchall()}
                symbol_col = "symbol" if "symbol" in cols else (
                    "security_id" if "security_id" in cols else None)
                if not symbol_col:
                    return None
                for (value,) in con.execute(
                        f'SELECT DISTINCT "{symbol_col}" FROM "{table}"').fetchall():
                    text = str(value or "").strip().upper()
                    result.add(text.split(":", 1)[1] if text.startswith("NEPSE:")
                               else text)
            return result
        finally:
            con.close()
    except Exception:
        return None


def _staging_db_counts(candidate_symbols=None) -> dict:
    """Owner-testing: honest record/universe reconciliation from the
    connected staging DB. Every field degrades to UNKNOWN on failure —
    nothing is assumed. When ``candidate_symbols`` is given,
    ``symbols_with_price_history`` counts only the intersection with
    that universe (non-candidate histories are reported separately
    under ``symbols_with_price_history_all``)."""
    import os
    out = {"staging_db": "not_connected", "symbols_with_price_history": None,
           "loaded_price_bars": None, "certification_rows": None,
           "eligible_records": None, "held_records": None,
           "restricted_or_quarantined": None, "latest_session": None,
           "turnover_rows": None, "gap_fill_rows": None,
           "active_generation": None, "previous_generation": None,
           "quarantined_records": None, "generation_states": None,
           "symbols_with_price_history_all": None,
           "candidate_symbols_with_price_history": None}
    cands = sorted({str(s).upper() for s in (candidate_symbols or [])})
    path = (os.environ.get("NEPSE_STAGING_DB") or "").strip() or \
        (os.environ.get("NEPSE_API_DATABASE") or "").strip()
    if not path:
        return out
    from pathlib import Path
    if not Path(path).expanduser().is_file():
        out["staging_db"] = "missing"
        return out
    try:
        import duckdb
        con = duckdb.connect(str(Path(path).expanduser()), read_only=True)
    except Exception as exc:
        out["staging_db"] = "unreadable"
        return out
    def q(sql, params=None):
        try:
            return con.execute(sql, params or []).fetchone()
        except Exception:
            return None
    def sym_in(expr):
        vals = ",".join("'" + s.replace("'", "''") + "'" for s in cands)
        return f"{expr} IN ({vals})"
    try:
        out["staging_db"] = "connected"

        # Generation-bound counts: the certified research pipeline writes
        # to gen_* tables keyed by generation_id; generation_state records
        # which generation is active. Legacy daily_ohlcv is only the
        # interactive CSV-upload path and is used as a fallback.
        states = con.execute(
            "SELECT generation_id, release_id, status, symbol_count, "
            "record_count FROM generation_state ORDER BY created_at"
        ).fetchall() if _table_exists(con, "generation_state") else []
        out["generation_states"] = [
            {"generation_id": s[0], "release_id": s[1], "status": s[2],
             "symbol_count": int(s[3]) if s[3] is not None else None,
             "record_count": int(s[4]) if s[4] is not None else None}
            for s in states]
        active = next((s for s in states if s[2] == "activated"), None)
        if active is not None:
            out["active_generation"] = active[0]
            gid = active[0]
            sym_expr = ("CASE WHEN security_id LIKE 'NEPSE:%' THEN "
                        "upper(split_part(security_id, ':', 2)) "
                        "ELSE upper(security_id) END")
            cand_filter = sym_in(sym_expr) if cands else None
            r = q(f"SELECT count(*), count(distinct {sym_expr}), "
                  f"count(distinct {sym_expr})"
                  + (f" FILTER (WHERE {cand_filter})"
                     if cand_filter else "")
                  + ", count(*) FILTER (WHERE eligibility_status <> 'ELIGIBLE' "
                    "OR (restriction_flags IS NOT NULL AND "
                    "CAST(restriction_flags AS VARCHAR) NOT IN ('', '[]'))), "
                    "max(trading_date) "
                    "FROM gen_historical_ohlcv WHERE generation_id = ?",
                  [gid])
            if r:
                out["loaded_price_bars"], out["latest_session"] = \
                    int(r[0]), str(r[4]) if r[4] is not None else None
                out["symbols_with_price_history_all"] = int(r[1])
                out["symbols_with_price_history"] = int(
                    r[2] if cand_filter else r[1])
                out["restricted_or_quarantined"] = int(r[3])
            r = q("SELECT count(*), count(*) FILTER "
                  "(WHERE eligibility_status = 'ELIGIBLE') "
                  "FROM gen_certification WHERE generation_id = ?", [gid])
            if r:
                out["certification_rows"], out["eligible_records"] = \
                    int(r[0]), int(r[1])
            r = q("SELECT count(*) FROM gen_turnover_extensions "
                  "WHERE generation_id = ?", [gid])
            if r:
                out["turnover_rows"] = int(r[0])
        else:
            # Staging-release schema (scripts/staging_release_refresh.py):
            # generation state lives in staging_release_state /
            # staging_release_generations with per-generation typed
            # tables behind live views named by payload stem.
            if _table_exists(con, "staging_release_state"):
                srow = q("SELECT active_bundle, previous_bundle, "
                         "updated_at FROM staging_release_state WHERE id=1")
                if srow:
                    out["active_generation"] = srow[0] or None
                    out["previous_generation"] = srow[1] or None
                gens = con.execute(
                    "SELECT bundle_id, manifest_json FROM "
                    "staging_release_generations").fetchall()
                out["generation_states"] = [
                    {"generation_id": b, "status": "imported",
                     "tables": len(
                         (json.loads(man) or {}).get("views") or {})}
                    for b, man in gens] if gens else []
                views = {}
                if srow and srow[0]:
                    for b, man in gens:
                        if b == srow[0]:
                            try:
                                views = (json.loads(man) or {}).get(
                                    "views") or {}
                            except (json.JSONDecodeError, TypeError):
                                views = {}
                            break
                # price-bearing payload stems of the ACTIVE generation
                price_prefixes = ("ohlcv_",)
                price_exact = {"agent6_deduplicated_history",
                               "agent6_floorsheet_reconstructed_ohlcv",
                               "daily_ohlcv_extension",
                               "lifecycle_unverified_history"}
                price_tables = []
                price_dates = {}
                for view, info in views.items():
                    tbl = (info or {}).get("table")
                    if not tbl or not (
                            view in price_exact
                            or view.startswith(price_prefixes)):
                        continue
                    if _table_exists(con, tbl):
                        cols = {row[1] for row in con.execute(
                            f'PRAGMA table_info("{tbl}")').fetchall()}
                        dc = next((v for v in ("trade_date", "trading_date")
                                   if v in cols), None)
                        if dc is None or "symbol" not in cols:
                            out["history_unavailable_reason"] = (
                                "required_date_column_missing" if dc is None
                                else "history_unavailable")
                            price_tables = []
                            break
                        price_tables.append(tbl)
                        price_dates[tbl] = dc
                if price_tables:
                    union = " UNION ALL ".join(
                        f'SELECT upper("symbol") AS symbol, "{price_dates[t]}" AS trade_date '
                        f'FROM "{t}"' for t in price_tables)
                    cand_filter = sym_in("symbol") if cands else None
                    r = q(f"SELECT count(*), count(distinct symbol), "
                          f"count(distinct symbol)"
                          + (f" FILTER (WHERE {cand_filter})"
                             if cand_filter else "")
                          + f", max(trade_date) FROM ({union})")
                    if r:
                        out["loaded_price_bars"], out["latest_session"] = \
                            int(r[0]), str(r[3]) if r[3] is not None else None
                        out["symbols_with_price_history_all"] = int(r[1])
                        out["symbols_with_price_history"] = int(
                            r[2] if cand_filter else r[1])
                    # restricted observations flagged by domain
                    # adjudication columns on the price-bearing tables
                    restricted = 0
                    found = False
                    for t in price_tables:
                        tcols = {r[1] for r in con.execute(
                            f'PRAGMA table_info("{t}")').fetchall()}
                        if "agent5_broker_adjudication" in tcols:
                            rr = q(f'SELECT count(*) FROM "{t}" WHERE '
                                   "agent5_broker_adjudication IS NOT NULL "
                                   "AND agent5_broker_adjudication <> 'OK'")
                            if rr:
                                restricted += int(rr[0])
                                found = True
                    if found:
                        out["restricted_or_quarantined"] = restricted
                # certification ledger view of the active generation
                for view, info in views.items():
                    tbl = (info or {}).get("table")
                    cols = set((info or {}).get("columns") or {})
                    if "eligible" in cols and tbl \
                            and _table_exists(con, tbl):
                        r = q(f'SELECT count(*), count(*) FILTER '
                              f"(WHERE eligible='ELIGIBLE') FROM \"{tbl}\"")
                        if r:
                            out["certification_rows"], \
                                out["eligible_records"] = int(r[0]), int(r[1])
                        break
                for view, info in views.items():
                    tbl = (info or {}).get("table")
                    if "turnover" in view and tbl \
                            and _table_exists(con, tbl):
                        r = q(f'SELECT count(*) FROM "{tbl}"')
                        if r:
                            out["turnover_rows"] = int(r[0])
                        break
                # Gap-fill counts are generation-bound. Resolve only the
                # exact manifest view; never fall back to an unrelated legacy
                # table when an active generation exists.
                gap_info = views.get("turnover_gap_fill")
                gap_table = (gap_info or {}).get("table") if isinstance(
                    gap_info, dict) else None
                if gap_table and re.fullmatch(
                        r"[A-Za-z_][A-Za-z0-9_]*", str(gap_table)) \
                        and _table_exists(con, gap_table):
                    gap_count = q(f'SELECT count(*) FROM "{gap_table}"')
                    if gap_count is not None:
                        out["gap_fill_rows"] = int(gap_count[0])
                elif "turnover_gap_fill" in views:
                    out["gap_fill_unavailable_reason"] = (
                        "manifest_gap_fill_table_missing_or_invalid")
                else:
                    out["gap_fill_unavailable_reason"] = (
                        "turnover_gap_fill_view_absent_from_active_manifest")
                for view in ("held_records", "duplicate_groups"):
                    tbl = None
                    for v, info in views.items():
                        if v == view:
                            tbl = (info or {}).get("table")
                            break
                    if tbl is None:
                        continue
                    if _table_exists(con, tbl):
                        r = q(f'SELECT count(*) FROM "{tbl}"')
                        if r:
                            key = ("held_records" if view == "held_records"
                                   else "quarantined_records")
                            out[key] = int(r[0])
            # Fallback: legacy interactive-upload table (only when no
            # generation store reported price history).
            if (out["symbols_with_price_history"] is None
                    and not _table_exists(con, "generation_state")
                    and not _table_exists(con, "staging_release_state")):
                cand_filter = sym_in("upper(symbol)") if cands else None
                r = q("SELECT count(*), count(distinct upper(symbol)), "
                      "count(distinct upper(symbol))"
                      + (f" FILTER (WHERE {cand_filter})"
                         if cand_filter else "")
                      + ", max(trading_date) FROM daily_ohlcv")
                if r:
                    out["loaded_price_bars"], out["latest_session"] = \
                        int(r[0]), str(r[3]) if r[3] is not None else None
                    out["symbols_with_price_history_all"] = int(r[1])
                    out["symbols_with_price_history"] = int(
                        r[2] if cand_filter else r[1])
        if (out["active_generation"] is not None
                and out["symbols_with_price_history"] is None):
            out.setdefault("history_unavailable_reason",
                           "active_generation_table_missing")
        # discover generation-suffixed certification/turnover tables
        cert_t = turnover_t = None
        for (t,) in con.execute(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_name LIKE 'canonical_record_certification_%' "
                "AND table_name NOT LIKE 'staging_gen%' "
                "ORDER BY table_name DESC").fetchall():
            cert_t = t
            break
        for (t,) in con.execute(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_name LIKE 'canonical_record_turnover_%' "
                "AND table_name NOT LIKE 'staging_gen%' "
                "ORDER BY table_name DESC").fetchall():
            turnover_t = t
            break
        generation_bound = (_table_exists(con, "generation_state") or
                            _table_exists(con, "staging_release_state"))
        if not generation_bound and cert_t and out["certification_rows"] is None:
            r = q(f'SELECT count(*) FROM "{cert_t}"')
            if r:
                out["certification_rows"] = int(r[0])
            r = q(f'SELECT count(*) FROM "{cert_t}" WHERE eligible=\'ELIGIBLE\'')
            if r:
                out["eligible_records"] = int(r[0])
        if not generation_bound and turnover_t and out["turnover_rows"] is None:
            r = q(f'SELECT count(*) FROM "{turnover_t}"')
            if r:
                out["turnover_rows"] = int(r[0])
        for t in (() if generation_bound else
                  ("held_records", "research_turnover_gap_fill_g04")):
            r = q(f"SELECT count(*) FROM {t}")
            if r:
                key = {"held_records": "held_records",
                       "research_turnover_gap_fill_g04":
                           "gap_fill_rows"}[t]
                out[key] = int(r[0])
    except Exception:
        pass
    finally:
        con.close()
    if candidate_symbols is not None:
        out["candidate_symbols_with_price_history"] = (
            out["symbols_with_price_history"] if cands else
            (0 if out["symbols_with_price_history"] is not None else None))
    return out


def _table_exists(con, name: str) -> bool:
    try:
        return bool(con.execute(
            "SELECT count(*) FROM information_schema.tables "
            "WHERE table_name = ?", [name]).fetchone()[0])
    except Exception:
        return False


@app.get("/v1/research/readiness")
def research_readiness():
    """Read-only UI contract. Never exposes uploaded data or authorizes recommendations."""
    candidates = len(EQUITY_UNIVERSE["symbols"]) if EQUITY_UNIVERSE else None
    cand_syms = (EQUITY_UNIVERSE["symbols"] if EQUITY_UNIVERSE else None)
    db = _staging_db_counts(cand_syms)
    # Only expose candidate membership, not the total history population.
    db = {k: v for k, v in db.items() if k != "internal_error"}
    total = db.get("history_symbols_total",
                   db.get("symbols_with_price_history_all"))
    with_bars = db.get("candidate_symbols_with_price_history")
    if type(total) is not int or total < 0:
        total = None
        with_bars = None
    history_status = db.get("history_status")
    if history_status not in (None, "OK"):
        with_bars = None
    if (type(with_bars) is not int or candidates is None
            or not 0 <= with_bars <= candidates
            or (type(total) is int and with_bars > total)):
        with_bars = None
    history_status = "OK" if with_bars is not None else "UNAVAILABLE"
    reason = db.get("history_unavailable_reason")
    allowed_reasons = {"active_generation_table_missing",
                       "required_date_column_missing", "history_unavailable"}
    if history_status != "OK":
        reason = reason if reason in allowed_reasons else "history_unavailable"
        db["latest_session"] = None
        db["symbols_with_price_history"] = None
        db["candidate_symbols_with_price_history"] = None
        total = None
    else:
        reason = None
    db["history_status"] = history_status
    db["history_unavailable_reason"] = reason
    db["admitted_records"] = 0
    if str(db.get("staging_db", "")).startswith("unreadable:"):
        db["staging_db"] = "unreadable"
    db["symbols_with_price_history"] = with_bars
    db["symbols_with_price_history_all"] = total
    db["history_symbols_total"] = total
    db["history_symbols_outside_candidate_universe"] = (
        total - with_bars if type(total) is int and with_bars is not None else None)
    return {
        "mode": "research_only",
        "active_generation": db.get("active_generation"),
        "previous_generation": db.get("previous_generation"),
        "latest_session": db.get("latest_session"),
        "latest_loaded_session": db.get("latest_session"),
        "latest_observed_session": db.get("latest_observed_session"),
        "latest_eligible_session": db.get("latest_eligible_session"),
        "latest_admitted_session": None,
        "history_status": history_status,
        "history_unavailable_reason": reason,
        "candidate_equities": candidates,
        "symbols_with_price_history": with_bars,
        "universe_reconciliation": {
            "candidate_equities": candidates,
            "symbols_with_loaded_price_history": with_bars,
            "symbols_with_price_history_all": total,
            "non_candidate_price_symbols": db.get("history_symbols_outside_candidate_universe"),
            "without_price_history": (
                candidates - with_bars
                if candidates is not None and with_bars is not None
                else None),
            "explanation": (
                "candidate_equities is the secondary candidate manifest "
                f"({candidates} symbols); symbols_with_price_history ({with_bars}) counts "
                "candidate symbols with verified OHLCV bars actually "
                "loaded in the staging database for the active generation "
                f"({db.get('active_generation') or 'none'}); "
                "symbols_with_price_history_all counts every loaded "
                "symbol including non-candidates. The difference "
                "are candidates lacking loaded research history — shown, "
                "never filled."),
        },
        "record_counts": db,
        "canonical_reviewed_rows": len(REVIEWED_ROWS),
        "universe_available": EQUITY_UNIVERSE is not None,
        "independent_strategy_validation": False,
        "production_recommendations_enabled": False,
        "ai_recommendations_enabled": False,
        "ranking_enabled": False,
        "modules": {
            "market_structure": "research_only",
            "ipda": "implemented_not_production_certified",
            "zone_lifecycle": "implemented_not_production_certified",
            "multitimeframe": "implemented_not_production_certified",
            "broker_confluence": "implemented_not_production_certified",
            "combined_strategy": "research_test_not_approved",
        },
        "missing_evidence_policy": "UNKNOWN",
    }

@app.get("/v1/symbols")
def symbols():
    candidate_symbols = set(EQUITY_UNIVERSE["symbols"]) if EQUITY_UNIVERSE else set()
    generation_symbols = _active_generation_price_symbols()
    if generation_symbols is None:
        # Retain interactive-upload visibility only when no generation DB is
        # configured. A connected but invalid generation must not be masked.
        import os
        configured = bool((os.environ.get("NEPSE_STAGING_DB") or "").strip()
                          or (os.environ.get("NEPSE_API_DATABASE") or "").strip())
        source = set(DATA.keys()) if not configured else set()
        status = "unavailable" if configured else "interactive_upload_only"
    else:
        source = generation_symbols
        status = "active_generation_verified"
    loaded = sorted(source & candidate_symbols)
    return {
        "symbols": loaded,
        "count": len(loaded),
        "candidate_universe_count": len(candidate_symbols),
        "universe_status": status if EQUITY_UNIVERSE else "unavailable",
        "loaded_symbol_source": "active_generation_physical_ohlcv"
            if generation_symbols is not None else status,
        "research_only": True,
        "production_eligible": False,
        "admitted_records": 0,
    }

@app.get("/v1/universe/symbols")
def universe_symbols():
    """Owner-testing: searchable candidate universe with per-symbol
    price-history status and company names.

    Names/sectors come from the committed secondary candidate manifest;
    ``price_history`` reflects symbols with verified bars actually
    loaded in the API data store; ``held_reasons`` reports staging-DB
    hold/quarantine reasons when connected. Candidates without admitted
    price history are labelled ``candidate_only`` — never estimated."""
    import csv as _csv
    import os as _os
    from pathlib import Path as _P
    generation_symbols = _active_generation_price_symbols()
    db_configured = bool(
        (_os.environ.get("NEPSE_STAGING_DB") or "").strip()
        or (_os.environ.get("NEPSE_API_DATABASE") or "").strip()
    )
    if generation_symbols is not None:
        loaded = generation_symbols
        loaded_source = "active_generation_physical_ohlcv"
    elif db_configured:
        # A configured but unavailable/invalid generation must fail closed;
        # upload-cache rows cannot masquerade as generation history.
        loaded = set()
        loaded_source = "unavailable"
    else:
        loaded = set(DATA.keys())
        loaded_source = "interactive_upload_cache_only"
    if EQUITY_UNIVERSE:
        loaded &= set(EQUITY_UNIVERSE["symbols"])
    held_reasons: dict[str, list[str]] = {}
    try:
        import duckdb as _dd
        p = (_os.environ.get("NEPSE_STAGING_DB") or "").strip() or \
            (_os.environ.get("NEPSE_API_DATABASE") or "").strip()
        if p and _P(p).expanduser().is_file():
            con = _dd.connect(str(_P(p).expanduser()), read_only=True)
            try:
                for sym, reason, n in con.execute(
                        "SELECT symbol, reason, count(*) FROM held_records "
                        "GROUP BY symbol, reason").fetchall():
                    held_reasons.setdefault(str(sym), []).append(
                        f"{reason}×{n}")
            finally:
                con.close()
    except Exception:
        pass
    mpath = _P(__file__).resolve().parents[2] / \
        "data/reference/nepse_active_equity_manifest_2026-11-26.csv"
    rows = []
    if mpath.is_file():
        with mpath.open(newline="", encoding="utf-8-sig") as fh:
            rows = list(_csv.DictReader(fh))
    manifest_syms = {r["symbol"] for r in rows}
    entries = []
    for r in rows:
        sym = r["symbol"]
        has = sym in loaded
        entries.append({
            "symbol": sym,
            "name": r.get("security_name"),
            "sector": r.get("sector"),
            "security_id": r.get("security_id"),
            "price_history": "loaded" if has else "candidate_only",
            "price_history_source": loaded_source if has else "none",
            "held_reasons": held_reasons.get(sym, []),
            "note": (
                "interactive_upload_only_not_active_generation"
                if has and loaded_source == "interactive_upload_cache_only"
                else None if has else
                "no_admitted_price_history_in_active_generation"
            ),
        })
    if not db_configured:
        for sym in sorted(set(DATA.keys()) - manifest_syms):
            entries.append({
                "symbol": sym, "name": None, "sector": None,
                "security_id": None, "price_history": "loaded",
                "price_history_source": "interactive_upload_cache_only",
                "held_reasons": held_reasons.get(sym, []),
                "note": "interactive_upload_only_not_in_active_generation",
            })
    entries.sort(key=lambda e: e["symbol"])
    return {
        "schema": "nepse-universe-symbols/1",
        "research_only": True,
        "production_eligible": False,
        "count": len(entries),
        "loaded_count": sum(1 for e in entries
                            if e["price_history"] == "loaded"),
        "candidate_only_count": sum(1 for e in entries
                                    if e["price_history"] == "candidate_only"),
        "loaded_symbol_source": loaded_source,
        "symbols": entries,
    }


@app.get("/v1/universe")
def universe():
    if EQUITY_UNIVERSE is None:
        raise HTTPException(503, "Equity candidate universe unavailable; scanner is fail-closed")
    return {
        key: value for key, value in EQUITY_UNIVERSE.items()
        if key not in {"security_ids_by_symbol", "manifest_path"}
    } | {
        "membership_authoritatively_verified": False,
        "promotion_allowed": False,
    }

@app.get("/v1/imports")
def imports():
    return {"imports": IMPORTS[-100:]}

MAX_CSV_UPLOAD_BYTES = 15 * 1024 * 1024
CSV_UPLOAD_CHUNK_BYTES = 64 * 1024
# A multipart body wraps the file in a boundary and part headers. Allow a small
# envelope on top of the file limit so a legal 15 MiB upload is never refused by
# the transport cap below.
CSV_MULTIPART_OVERHEAD_BYTES = 64 * 1024
MAX_CSV_REQUEST_BYTES = MAX_CSV_UPLOAD_BYTES + CSV_MULTIPART_OVERHEAD_BYTES
CSV_INGEST_PATH = "/v1/ingest/csv"


class CsvUploadGuardMiddleware:
    """Reject an oversized CSV body before multipart parsing spools it to disk.

    ``_read_csv_upload`` stops the application from buffering an oversized file
    in memory, but Starlette's multipart parser has already streamed the whole
    part to a spool file before the endpoint runs. A declared ``Content-Length``
    above the cap is therefore rejected without reading the body at all, and a
    chunked body (no ``Content-Length``) is counted as it arrives so parsing is
    aborted at the cap instead of after the complete upload.
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http" or scope.get("path") != CSV_INGEST_PATH:
            await self.app(scope, receive, send)
            return
        declared = None
        for name, value in scope.get("headers", ()):
            if name.lower() == b"content-length":
                try:
                    declared = int(value)
                except ValueError:
                    declared = None
                break
        if declared is not None and declared > MAX_CSV_REQUEST_BYTES:
            await _send_csv_too_large(send)
            return
        received = 0

        async def guarded_receive():
            nonlocal received
            message = await receive()
            if message.get("type") == "http.request":
                received += len(message.get("body", b""))
                if received > MAX_CSV_REQUEST_BYTES:
                    # Raised while the body is still being read. The inner
                    # ExceptionMiddleware turns it into the 413 response; no
                    # spool file is completed because parsing stops here.
                    raise HTTPException(413, "CSV exceeds 15 MiB limit")
            return message

        await self.app(scope, guarded_receive, send)


async def _send_csv_too_large(send):
    body = b'{"detail":"CSV exceeds 15 MiB limit"}'
    await send({
        "type": "http.response.start",
        "status": 413,
        "headers": [(b"content-type", b"application/json"),
                    (b"content-length", str(len(body)).encode()),
                    (b"x-content-type-options", b"nosniff")],
    })
    await send({"type": "http.response.body", "body": body})


# Registered before the authentication gate so the gate stays outermost: an
# unauthenticated caller is still rejected on headers alone, and an
# authenticated oversized body is refused before it is spooled.
app.add_middleware(CsvUploadGuardMiddleware)


async def _read_csv_upload(file) -> bytes:
    """Read at most 15 MiB so an oversized upload is rejected while streaming.

    Reading the whole upload first let one request buffer an unbounded body in
    memory before the size check ran.
    """
    content = bytearray()
    while True:
        chunk = await file.read(CSV_UPLOAD_CHUNK_BYTES)
        if not chunk:
            break
        if len(content) + len(chunk) > MAX_CSV_UPLOAD_BYTES:
            raise HTTPException(413, "CSV exceeds 15 MiB limit")
        content.extend(chunk)
    return bytes(content)


@app.post("/v1/ingest/csv")
async def ingest_csv(file: UploadFile = File(...), x_source_label: str = Header(default="user_upload")):
    if not file.filename or not file.filename.lower().endswith(".csv"):
        raise HTTPException(400, "Upload a .csv file")
    raw = await _read_csv_upload(file)
    try:
        result = store_rows(raw.decode("utf-8-sig"), x_source_label[:100])
    except (ValueError, UnicodeDecodeError) as exc:
        raise HTTPException(422, str(exc)) from exc
    return result

@app.post("/v1/scan")
def scan(request: ScanRequest):
    # ``null``/omitted symbols means the whole candidate universe. An explicit
    # empty list means the caller selected nothing and must not silently be
    # expanded into a full-universe scan.
    requested = request.symbols
    selected = sorted(DATA.keys()) if requested is None else list(requested)
    results = []
    if EQUITY_UNIVERSE is None:
        unavailable = [{
            "symbol": symbol.upper(),
            "status": "universe_unavailable",
            "result_bucket": "universe_unavailable",
            "ranking_eligible": False,
            "buy_list_eligible": False,
            "eligibility": {"eligible": False, "reasons": ["candidate_universe_unavailable"]},
            "signals": [],
            "metrics": {},
        } for symbol in selected]
        return {
            "mode": "research_only",
            "results": unavailable,
            "unknown_results": [],
            "ranked_results": [],
            "buy_candidates": [],
            "out_of_scope_results": [],
            "research_only_results": [],
            "universe_unavailable_results": unavailable,
            "disclaimer": "Fail-closed: no equity universe manifest is available.",
        }
    candidate_symbols = set(EQUITY_UNIVERSE["symbols"])
    selected = sorted(candidate_symbols) if requested is None else list(requested)
    for symbol in selected:
        normalized_symbol = symbol.upper()
        if normalized_symbol not in candidate_symbols:
            results.append({
                "symbol": normalized_symbol,
                "status": "out_of_scope",
                "result_bucket": "out_of_scope",
                "ranking_eligible": False,
                "buy_list_eligible": False,
                "eligibility": {"eligible": False, "reasons": ["not_in_active_equity_candidate_universe"]},
                "signals": [],
                "metrics": {},
            })
            continue
        symbol = normalized_symbol
        if symbol == "UNL":
            results.append({
                "symbol": "UNL",
                "status": "unknown_result",
                "result_bucket": "unknown_results",
                "ranking_eligible": False,
                "buy_list_eligible": False,
                "ranking_exclusion_reason": "insufficient_validated_evidence",
                "eligibility": {
                    "eligible": False,
                    "reasons": [
                        "unl_historical_ohlcv_quarantined",
                        "session_level_trade_vs_no_trade_not_reconciled",
                        "complete_primary_floorsheet_coverage_not_verified",
                        "historical_source_lineage_and_ohlcv_integrity_unresolved",
                    ],
                },
                "signals": [],
                "metrics": {},
                "data_quality": "LOW_CONFIDENCE",
                "data_status": "UNKNOWN",
                "overall_rating": "NOT_RATED",
                "horizon_actions": {
                    "t_plus_2": "UNKNOWN",
                    "swing": "UNKNOWN",
                    "positional": "UNKNOWN",
                    "investment": "UNKNOWN",
                },
                "scan_note": (
                    "UNL is retained in scan output as UNKNOWN, not excluded and not "
                    "treated as a no-trade security. A session is a verified no-trade "
                    "only when the exchange session is confirmed open and complete "
                    "floorsheet coverage contains zero UNL contracts. Do not carry "
                    "forward OHLCV or score missing evidence as neutral."
                ),
            })
            continue
        # Keep the preserved archive out of every primary scanner consumer.
        # Invalid dates remain visible to structural validation.
        stored_rows = DATA.get(symbol.upper(), [])
        rows = [r for r in stored_rows if market_scope_status(r.get("date"))
                not in {"pre_2011_archive", "excluded_2011_2014"}]
        if request.as_of:
            rows = [r for r in rows if market_scope_status(r.get("date")) == "unparseable"
                    or date.fromisoformat(str(r["date"])[:10]) <= request.as_of]
        result = analyze(symbol.upper(), rows)
        result["historical_scope"] = {
            "primary_start": "2015-01-01",
            "archive_only_rows": sum(market_scope_status(r.get("date")) == "pre_2011_archive"
                                     for r in stored_rows),
            "excluded_period_rows": sum(market_scope_status(r.get("date")) == "excluded_2011_2014"
                                         for r in stored_rows),
        }
        cutoff = datetime.now(timezone.utc)
        if request.as_of:
            cutoff = min(cutoff, datetime.combine(request.as_of, time.max, ZoneInfo("Asia/Kathmandu")))
        errors = assess(symbol.upper(), rows, cutoff.isoformat(), REVIEWED_ROWS)
        result["eligibility"] = {"eligible": not errors, "reasons": errors}
        if errors:
            structure_status = (
                result["status"] if result["status"] == "data_quality_failed" else "eligibility_unverified"
            )
            result["market_structure"] = {"status": structure_status, "bias": "neutral", "events": []}
            result["signals"] = []
            result["metrics"] = {}
            if result["status"] == "screened":
                result["status"] = "eligibility_unverified"
        else:
            structure = detect_structure(rows)
            reviewed_rows = [REVIEWED_ROWS[(symbol.upper(), str(row["date"]))] for row in rows]
            add_event_evidence(structure, reviewed_rows)
            result["market_structure"] = structure
        result["idpat_v3"] = evaluate_idpat_v3(rows, eligible=not errors)
        result["provisional_research"] = evaluate_provisional(rows, eligible=not errors)
        timeframes = evaluate_timeframes(rows, eligible=not errors)
        if not errors:
            # Return the reviewed event objects, rather than unlinked duplicates.
            recent = {str(row["date"]) for row in sorted(rows,key=lambda row:str(row["date"]))[-5:]}
            timeframes["t_plus_2"]["recent_events"] = [
                event for event in result["market_structure"]["events"] if event["date"] in recent
            ]
        result["structure_timeframes"] = timeframes
        result["smc_confluence"] = evaluate_confluence(result["market_structure"], timeframes, eligible=not errors)

        # Unknown is a first-class scan outcome for every equity whose evidence
        # is incomplete, not a special case for UNL. A structurally plausible
        # chart is not enough to authorize scoring when provenance/session/
        # point-in-time review is absent, and short history is not a no-trade.
        if errors or result.get("status") != "screened":
            unknown_reasons = list(errors)
            if result.get("status") == "data_quality_failed":
                unknown_reasons.extend(result.get("limitations", []))
            elif result.get("status") == "insufficient_data":
                unknown_reasons.append("insufficient_validated_observation_history")
            if not unknown_reasons:
                unknown_reasons.append("validated_scan_evidence_unavailable")
            result["status"] = "unknown_result"
            result["result_bucket"] = "unknown_results"
            result["ranking_eligible"] = False
            result["buy_list_eligible"] = False
            result["ranking_exclusion_reason"] = "insufficient_validated_evidence"
            result["data_status"] = "UNKNOWN"
            result["data_quality"] = "LOW_CONFIDENCE"
            result["overall_rating"] = "NOT_RATED"
            result["horizon_actions"] = {
                "t_plus_2": "UNKNOWN",
                "swing": "UNKNOWN",
                "positional": "UNKNOWN",
                "investment": "UNKNOWN",
            }
            result["eligibility"] = {"eligible": not errors, "reasons": unknown_reasons}
            result["signals"] = []
            result["metrics"] = {}
            if errors:
                result["market_structure"] = {
                    "status": "unknown", "bias": "unavailable", "events": []
                }
            result["idpat_v3"] = {"status": "unavailable", "score": None}
            result["provisional_research"] = {"status": "unavailable", "score": None}
            result["structure_timeframes"] = {
                "status": "unavailable",
                "t_plus_2": {"action": "UNKNOWN"},
                "swing": {"action": "UNKNOWN"},
                "positional": {"action": "UNKNOWN"},
                "investment": {"action": "UNKNOWN"},
            }
            result["smc_confluence"] = {"status": "unavailable", "score": None}
            result["scan_note"] = (
                "Insufficient validated evidence: result is UNKNOWN, not BUY, SELL, "
                "HOLD or NO_TRADE. No rating or horizon action is assigned. "
                "NO_TRADE requires verified open-session status and complete "
                "date-matched floorsheet coverage with zero contracts."
            )
        else:
            result["data_status"] = "VALIDATED_FOR_RESEARCH_SCREEN"
            result["data_quality"] = "MEDIUM_CONFIDENCE"
            result["overall_rating"] = "NOT_RATED"
            result["horizon_actions"] = {
                "t_plus_2": "NOT_ASSESSED",
                "swing": "NOT_ASSESSED",
                "positional": "NOT_ASSESSED",
                "investment": "NOT_ASSESSED",
            }
            result["result_bucket"] = "research_only"
            result["ranking_eligible"] = False
            result["buy_list_eligible"] = False
            result["ranking_exclusion_reason"] = "scoring_and_recommendation_engine_not_authorized"
        results.append(result)
    unknown_results = [item for item in results if item.get("status") == "unknown_result"]
    ranked_results = [
        item for item in results
        if item.get("ranking_eligible") is True and item.get("overall_rating") != "NOT_RATED"
    ]
    buy_candidates = [
        item for item in ranked_results
        if item.get("buy_list_eligible") is True
        and any(str(action).upper() == "BUY" for action in item.get("horizon_actions", {}).values())
    ]
    return {
        "mode": "research_only",
        "results": results,
        "unknown_results": unknown_results,
        "ranked_results": ranked_results,
        "buy_candidates": buy_candidates,
        "out_of_scope_results": [item for item in results if item.get("status") == "out_of_scope"],
        "research_only_results": [item for item in results if item.get("result_bucket") == "research_only"],
        "disclaimer": "Rule-based observations only; not investment advice or a guaranteed signal.",
    }

@app.get("/v1/live/status")
def live_status():
    """Provisional live-market freshness — uncertified, research-only."""
    from . import live_market
    return live_market.live_status()


@app.get("/v1/live/refresh")
def live_refresh():
    """Rate-limited upstream refresh (>=30s). Read-only safe."""
    from . import live_market
    return live_market.refresh(force=False)


@app.get("/v1/live/market")
def live_market_payload():
    from . import live_market
    return live_market.live_market_response()


@app.get("/v1/live/quote/{symbol}")
def live_quote(symbol: str):
    from . import live_market
    return live_market.live_quote(symbol)


@app.get("/v1/live/floorsheet/{symbol}")
def live_floorsheet(symbol: str, date: str | None = None):
    from . import live_market
    return live_market.live_floorsheet(symbol, date)


@app.get("/v1/live/history/{symbol}")
def live_history(symbol: str):
    """Certified bars + provisional floorsheet-derived bars, separate."""
    from . import live_market
    rows = DATA.get(symbol.upper())
    if rows is None:
        # Candidate equities without admitted price history still get a
        # profile: provisional floorsheet/intraday rows only, certified
        # array stays empty. Unknown symbols remain 404.
        cand = set(EQUITY_UNIVERSE["symbols"]) if EQUITY_UNIVERSE else set()
        if symbol.upper() not in cand:
            raise HTTPException(404, "Symbol not found")
        rows = []
    return live_market.live_history(symbol, rows)


@app.get("/v1/data/{symbol}")
def history(symbol: str):
    rows = DATA.get(symbol.upper())
    if rows is None:
        raise HTTPException(404, "Symbol not found")
    return {"symbol": symbol.upper(), "rows": rows,
            "historical_scope": {
                "excluded_market_period": "2011-01-01..2014-12-31",
                "excluded_rows_filtered": True,
                "note": "Excluded-period observations are never served; "
                        "absence of rows inside the window is not a "
                        "confirmed no-trade session."}}

@app.get("/v1/volume-profile/{symbol}")
def volume_profile(symbol: str, start: date, end: date):
    from .volume_profile_store import load_profile
    symbol=symbol.upper()
    if EQUITY_UNIVERSE is None or symbol not in EQUITY_UNIVERSE["symbols"]:
        return {"status":"unavailable","symbol":symbol,"levels":[],"reason":"equity_universe_gate"}
    return load_profile(symbol,start,end)


@app.get("/v1/broker/summary/{symbol}")
def broker_summary(symbol: str, start: date, end: date):
    from decimal import Decimal
    from .volume_profile_store import load_profile
    symbol = symbol.upper()
    if EQUITY_UNIVERSE is None or symbol not in EQUITY_UNIVERSE["symbols"]:
        return {"status":"unavailable","reason":"equity_universe_gate"}
    profile = load_profile(symbol, start, end)
    if profile.get("status") != "research_only":
        return {"status":profile.get("status","unavailable"),"reason":profile.get("reason"),"symbol":symbol}
    brokers = {}
    for level in profile["levels"]:
        for side in ("buyer","seller"):
            for code, qty in level[side+"_broker_quantity"].items():
                b = brokers.setdefault(code, {"buy_qty":Decimal(0),"sell_qty":Decimal(0),"buy_amount":Decimal(0),"sell_amount":Decimal(0)})
                prefix = "buy" if side=="buyer" else "sell"
                b[prefix+"_qty"] += Decimal(qty)
                b[prefix+"_amount"] += Decimal(qty)*Decimal(level["price"])
    rows = []
    for code, b in brokers.items():
        rows.append({"broker_code":code, **{k:str(v) for k,v in b.items()},
                     "net_qty":str(b["buy_qty"]-b["sell_qty"]),
                     "net_amount":str(b["buy_amount"]-b["sell_amount"])})
    rows.sort(key=lambda x:(-Decimal(x["net_amount"]),x["broker_code"]))
    total = Decimal(profile["total_amount"])*2
    gross = sorted((b["buy_amount"]+b["sell_amount"] for b in brokers.values()),reverse=True)
    return {"status":"research_only","symbol":symbol,"start":str(start),"end":str(end),
            "brokers":rows,"top3_gross_share_pct":str(sum(gross[:3])/total*100) if total else None,
            "control_evidence_ids":profile["control_evidence_ids"],
            "limitations":["Broker codes are execution channels, not verified beneficial owners.",
                           "Net buying is not proof of accumulation or future return."]}

@app.get("/v1/research/strategy-modes")
def strategy_modes():
    return {"status":"research_only","production_recommendations_enabled":False,
            "modes":{"swing":{"holding_days":[3,15],"broker_confirmation_sessions":5},
                     "positional":{"holding_weeks":[2,8],"broker_confirmation_sessions":21}},
            "minimum_reward_risk":2,"short_selling_enabled":False,
            "parameters_status":"research_policy_not_validated"}


@app.get("/v1/research/reliability")
def reliability():
    return {"status":"research_only","independent_validation":False,
            "production_recommendations_enabled":False,
            "experiments":[{"id":"P7.10.9","classification":"exploratory_not_holdout",
              "period":"2026","cost_percentage_points":1,
              "strategy":"All four combined structural proxies",
              "outcomes":[{"sessions":5,"n":93,"mean_net_pct":-1.530,"win_pct":29.03,"profit_factor":0.392},
                          {"sessions":20,"n":76,"mean_net_pct":-0.835,"win_pct":32.89,"profit_factor":0.746},
                          {"sessions":40,"n":66,"mean_net_pct":-1.916,"win_pct":33.33,"profit_factor":0.574}],
              "decision":"not_approved","limitations":["Uncertified session calendar and historical data",
              "No independent holdout; incomplete broker, sector and corporate-action evidence",
              "Overlapping research observations, not portfolio performance"]}]}


from .private_accounts import principal, watchlist, set_watchlist

class WatchlistRequest(BaseModel):
    symbols: list[str] = Field(max_length=300)

@app.get("/v1/account/watchlist")
def account_watchlist(owner: str = Depends(principal)):
    return {"symbols":watchlist(owner)}

@app.put("/v1/account/watchlist")
def account_watchlist_update(payload: WatchlistRequest, owner: str = Depends(principal)):
    try:
        return {"symbols":set_watchlist(owner,payload.symbols)}
    except ValueError as exc:
        raise HTTPException(422,str(exc)) from exc

def _is_public_shell_asset(request: Request) -> bool:
    """Static PWA shell assets under the /terminal mount are public by
    design: they contain no user data, and browsers cannot attach the
    proxy-auth headers to service-worker script/update requests, so
    gating them makes offline/PWA operation impossible in private mode.
    API routes (/v1/*), non-GET methods and any path that does not
    resolve to a real file inside NEPSE_PUBLIC_FRONTEND remain gated.
    """
    if request.method not in ("GET", "HEAD"):
        return False
    path = request.url.path
    prefix = "/terminal/"
    if not path.startswith(prefix):
        return False
    rel = path[len(prefix):]
    if not rel:
        # The mount root is the PWA start_url (manifest scope /terminal/);
        # StaticFiles(html=True) serves index.html for it.
        rel = "index.html"
    if ".." in rel.split("/"):
        return False
    try:
        root = Path(os.environ.get(
            "NEPSE_PUBLIC_FRONTEND",
            str(Path(__file__).resolve().parents[2] / "frontend"
                / "public-build")))
        target = (root / rel).resolve()
        target.relative_to(root.resolve())
        return target.is_file()
    except (OSError, ValueError):
        return False
_DEVELOPMENT_DEPLOYMENT_MODES = frozenset({"development", "dev", "local", "test"})
ALLOW_UNAUTHENTICATED_DEVELOPMENT_ENV = "NEPSE_ALLOW_UNAUTHENTICATED_DEVELOPMENT"
_ENVIRONMENT_KEYS = ("NEPSE_ENVIRONMENT", "NEPSE_ENV", "APP_ENV", "ENVIRONMENT")
_NON_DEVELOPMENT_ENVIRONMENT_VALUES = frozenset({
    "production", "prod", "live",
    # Staging, pre-production and QA run against production-like data and
    # credentials, so they must never inherit the unauthenticated local
    # contract even when the deployment mode says ``development``.
    "staging", "stage", "preprod", "pre-production", "qa", "uat",
})


def _environment_flag(name: str) -> bool:
    return os.getenv(name, "").strip().lower() in {"1", "true", "yes", "on"}


def _non_development_environment_declared() -> bool:
    """True when the process declares staging, production or equivalent."""
    if _environment_flag("NEPSE_PRODUCTION"):
        return True
    return any(
        os.getenv(key, "").strip().lower() in _NON_DEVELOPMENT_ENVIRONMENT_VALUES
        for key in _ENVIRONMENT_KEYS
    )


def _deployment_mode_requires_auth() -> bool:
    """Only an explicit, opted-in development process may skip authentication.

    Unauthenticated local development is an opt-in, not a default: an unset or
    empty ``NEPSE_DEPLOYMENT_MODE`` requires the perimeter, and a development
    mode requires ``NEPSE_ALLOW_UNAUTHENTICATED_DEVELOPMENT=1`` as well. Any
    unknown mode value (``production``, ``staging``, a misspelling) and any
    staging/production environment declaration fail closed regardless of the
    opt-in.
    """
    if _non_development_environment_declared():
        return True
    mode = os.getenv("NEPSE_DEPLOYMENT_MODE", "").strip().lower()
    if mode not in _DEVELOPMENT_DEPLOYMENT_MODES:
        return True
    return not _environment_flag(ALLOW_UNAUTHENTICATED_DEVELOPMENT_ENV)


@app.middleware("http")
async def private_deployment_gate(request: Request, call_next):
    # Portfolio and account payloads contain private financial information.
    # Apply no-store to successful and rejected responses, including auth failures.
    private_path = request.url.path.startswith(("/v1/account/", "/v1/portfolios"))
    def protect_private_response(response):
        if private_path:
            response.headers["Cache-Control"] = "private, no-store, max-age=0"
            response.headers["Pragma"] = "no-cache"
        return response

    # Opt-in development API only. A deployed service must authenticate all
    # non-health routes. Fail closed: only an explicit development mode may
    # skip the perimeter, so a misspelled or unknown deployment mode cannot
    # silently expose unauthenticated ingest and market routes. Public PWA
    # shell assets stay exempt so the offline shell keeps working.
    if _deployment_mode_requires_auth() and request.url.path != "/health" \
            and not _is_public_shell_asset(request):
        try:
            owner = principal(request)
            if request.url.path in {"/v1/ingest/csv","/v1/imports"}:
                admins = {s.strip() for s in os.getenv("NEPSE_ADMIN_SUBJECTS","").split(",") if s.strip()}
                if owner not in admins:
                    from fastapi.responses import JSONResponse
                    return protect_private_response(JSONResponse({"detail":"Administrator required"},status_code=403))
        except HTTPException:
            from fastapi.responses import JSONResponse
            return protect_private_response(JSONResponse({"detail":"Authentication required"},status_code=401))
    response=await call_next(request)
    response.headers["X-Content-Type-Options"]="nosniff"
    response.headers["Referrer-Policy"]="no-referrer"
    return protect_private_response(response)


@app.get("/v1/research/unified-coverage")
def unified_coverage():
    import json
    import csv
    root = Path(os.getenv("NEPSE_UNIFIED_RESEARCH_DIR", "/srv/private/unified-research"))
    unavailable = {"status":"unavailable","production_eligible":False,"rows":[]}
    try:
        summary = json.loads((root/"summary.json").read_text())
        if summary.get("production_eligible") is not False or summary.get("symbols") != 281:
            return dict(unavailable,reason="invalid_research_summary")
        with (root/"stock_coverage.csv").open(newline="") as f:
            rows = list(csv.DictReader(f))
        if len(rows)!=281 or len({r["symbol"] for r in rows})!=281 or any(r.get("production_score") or r.get("action")!="UNKNOWN" or r.get("as_of")!=summary.get("as_of") for r in rows):
            return dict(unavailable,reason="invalid_research_rows")
        fields=("symbol","as_of","historical_rows","contiguous_observed_rows","trend_status","wyckoff_status","volume_status","smc_status","broker_status","broker_net_buy_profiles","broker_net_sell_profiles","relative_strength_status","sector_status","liquidity_status")
        return {"status":"archive_research_only","production_eligible":False,
                "independent_validation":False,"summary":summary,
                "rows":[{k:r.get(k) for k in fields} for r in rows]}
    except (OSError,ValueError,TypeError,KeyError):
        return dict(unavailable,reason="research_artifact_missing_or_invalid")

@app.get("/v1/research/release-status")
def release_status():
    """Legacy alias for the canonical release status (F03: single
    authoritative service). Returns the identical unified
    ``nepse-release-status/1`` payload as ``/v1/release-status``;
    read-only, fail-closed."""
    from . import release_status as _rs
    return _rs.release_status()


@app.get("/v1/research/financial-symbols")
def financial_symbols():
    """P03: read-only financial dashboard symbol list (Agent-2 contract).
    Research-only; production_eligible=false."""
    from . import financial_dashboard as _fd
    return _fd.financial_symbols()


@app.get("/v1/research/financial-overview")
def financial_overview(symbol: str = "", as_of: str = ""):
    """P03: per-symbol financial dashboard payload — statement metrics,
    growth, valuation multiples with unavailable reasons, provenance,
    quality, quarantine and review classification. Read-only.
    ``as_of`` enforces point-in-time filtering (ISO-8601)."""
    from . import financial_dashboard as _fd
    return _fd.financial_overview(symbol, as_of or None)



# Server-owned immutable history connection. No arbitrary client-supplied
# paths or release approval. Candidate observations never enter DATA.
from . import canonical_runtime as _canonical_runtime

@app.get("/v1/research/broker-windows")
def recovered_broker_windows(request: Request, window: str = "1M"):
    principal(request)
    from .p346_broker_runtime import WINDOWS, window_report
    from fastapi.responses import JSONResponse
    if window not in WINDOWS:
        raise HTTPException(422, "Unsupported broker window")
    return JSONResponse(window_report(window), headers={"Cache-Control": "private, no-store"})


@app.get("/v1/research/broker-overview")
def broker_overview(request: Request, window: str = "1M", limit: int = 25):
    """P346 market-wide broker overview: totals, concentration, top
    buyers/sellers, coverage and restrictions. Descriptive only."""
    principal(request)
    from . import broker_api
    from fastapi.responses import JSONResponse
    if window not in broker_api.WINDOWS:
        raise HTTPException(422, "Unsupported broker window")
    return JSONResponse(broker_api.overview(window, max(1, min(limit, 100))),
                        headers={"Cache-Control": "private, no-store"})


@app.get("/v1/research/broker-flows")
def broker_flows(request: Request, window: str = "1M", limit: int = 25):
    """P346 top net buyers/sellers for one window. Descriptive only."""
    principal(request)
    from . import broker_api
    from fastapi.responses import JSONResponse
    if window not in broker_api.WINDOWS:
        raise HTTPException(422, "Unsupported broker window")
    return JSONResponse(broker_api.flows(window, max(1, min(limit, 100))),
                        headers={"Cache-Control": "private, no-store"})


@app.get("/v1/research/broker-symbol/{symbol}")
def broker_symbol(symbol: str, request: Request, window: str = "1M"):
    """Symbol-level broker aggregates from the admitted generation's
    broker_aggregates dataset. Fail-closed while the dataset is
    BLOCKED/undeclared; never estimated."""
    principal(request)
    from . import broker_api
    from fastapi.responses import JSONResponse
    if window not in broker_api.WINDOWS:
        raise HTTPException(422, "Unsupported broker window")
    return JSONResponse(broker_api.symbol_report(symbol, window),
                        headers={"Cache-Control": "private, no-store"})


@app.get("/v1/research/canonical-history/status")
def canonical_history_status(request: Request):
    principal(request)
    response = _canonical_runtime.status()
    from fastapi.responses import JSONResponse
    return JSONResponse(response, headers={"Cache-Control": "private, no-store"})

@app.get("/v1/research/candidate-history/{symbol}")
def candidate_history(symbol: str, request: Request):
    principal(request)
    from fastapi.responses import JSONResponse
    symbol = symbol.upper()
    # Security ID is server-owned, not taken from the request.
    import csv
    try:
        with _UNIVERSE_PATH.open(newline="", encoding="utf-8-sig") as fh:
            ids = {r["security_id"] for r in csv.DictReader(fh)
                   if r.get("symbol") == symbol and r.get("security_id")}
    except (OSError, ValueError, KeyError, csv.Error) as exc:
        raise HTTPException(503, "Candidate identity source unavailable") from exc
    if len(ids) != 1:
        raise HTTPException(404, "Candidate identity unavailable")
    response = _canonical_runtime.research_history(symbol, next(iter(ids)))
    return JSONResponse(response, headers={"Cache-Control": "private, no-store"})

@app.get("/v1/research/historical/{symbol}")
def research_historical(symbol: str, request: Request,
                        decision_cutoff: str,
                        start: str | None = None,
                        end: str | None = None,
                        generation_id: str | None = None,
                        release_id: str | None = None):
    """Typed generation-scoped daily OHLCV reader (Agent-6 T03/T04,
    GPT-P0-04).

    decision_cutoff is REQUIRED: an explicit ISO date/datetime PIT
    bound; rows with available_at or observation date after the
    cutoff are withheld. generation_id/release_id bind typed-store
    reads; mismatched or unknown bindings return explicit
    UNAVAILABLE. Research-only; never certified.
    """
    principal(request)
    from fastapi.responses import JSONResponse
    from . import historical_reader
    from datetime import date as _date, datetime as _dt
    try:
        _dt.fromisoformat(str(decision_cutoff).replace("Z", "+00:00"))
    except (ValueError, TypeError) as exc:
        raise HTTPException(422, "Invalid or missing decision_cutoff") from exc
    for label, v in (("start", start), ("end", end)):
        if v is not None:
            try:
                _date.fromisoformat(v)
            except ValueError as exc:
                raise HTTPException(422, f"Invalid {label} date") from exc
    symbol = symbol.upper()
    response = historical_reader.read_daily(
        symbol, start=start, end=end,
        generation_id=generation_id, release_id=release_id,
        decision_cutoff=decision_cutoff)
    if response["status"] == "UNAVAILABLE" and not response["rows"]:
        return JSONResponse(response, status_code=404,
                            headers={"Cache-Control": "private, no-store"})
    return JSONResponse(response,
                        headers={"Cache-Control": "private, no-store"})

@app.get("/v1/research/intraday/{symbol}")
def candidate_intraday(symbol: str, request: Request, session_date: str = "2026-11-27", interval: str = "5m", source: str = "yonepse_tail"):
    principal(request)
    from fastapi.responses import JSONResponse
    symbol = symbol.upper()
    # Security ID is server-owned, not taken from the request.
    import csv
    try:
        with _UNIVERSE_PATH.open(newline="", encoding="utf-8-sig") as fh:
            ids = {r["security_id"] for r in csv.DictReader(fh)
                   if r.get("symbol") == symbol and r.get("security_id")}
    except (OSError, ValueError, KeyError, csv.Error) as exc:
        raise HTTPException(503, "Candidate identity source unavailable") from exc
    if len(ids) != 1:
        raise HTTPException(404, "Candidate identity unavailable")
    from . import agent7_candle_runtime
    response = agent7_candle_runtime.report(symbol, next(iter(ids)), session_date, interval, source)
    return JSONResponse(response, headers={"Cache-Control": "private, no-store"})

@app.post("/v1/research/canonical-history/backtest")
def canonical_history_backtest(request: Request, decision_cutoff: str | None = None):
    import os
    from fastapi.responses import JSONResponse
    owner = principal(request)
    admins = {s.strip() for s in os.getenv("NEPSE_ADMIN_SUBJECTS", "").split(",") if s.strip()}
    if owner not in admins:
        raise HTTPException(403, "Administrator required")
    response = _canonical_runtime.run_backtest(decision_cutoff)
    return JSONResponse(response, headers={"Cache-Control": "private, no-store"})

# Mount only the built public frontend, never the repository or raw data.
from fastapi.staticfiles import StaticFiles
import os
_public_frontend = Path(os.environ.get("NEPSE_PUBLIC_FRONTEND", str(Path(__file__).resolve().parents[2] / "frontend" / "public-build")))
if (_public_frontend / "index.html").is_file():
    app.mount("/terminal", StaticFiles(directory=str(_public_frontend), html=True), name="terminal")


# Private portfolio accounting remains separate from market-data and signal routes.
from . import portfolio_routes as _portfolio_routes
app.add_api_route("/v1/portfolios", _portfolio_routes.portfolios, methods=["GET"], tags=["private-portfolios"])
app.add_api_route("/v1/portfolios", _portfolio_routes.create_portfolio, methods=["POST"], status_code=201, tags=["private-portfolios"])
# Literal diagnostics path must precede /{portfolio_id} to avoid being
# captured as a portfolio identifier.
from . import evidence_runtime_config as _evidence_runtime_config
from .private_accounts import principal as _principal
from fastapi import Request as _Request

def _evidence_runtime_status(request: _Request):
    _principal(request)
    return _evidence_runtime_config.diagnose()

app.add_api_route("/v1/portfolios/evidence-runtime", _evidence_runtime_status,
                  methods=["GET"], tags=["private-portfolios"])


@app.on_event("startup")
def _log_evidence_runtime_status():
    """Log fail-closed evidence dependency statuses at startup.

    Reports configuration health only — never secrets, paths contents or
    record data. Unconfigured dependencies stay fail-closed at request
    time; startup never aborts on missing evidence configuration.
    """
    import logging
    report = _evidence_runtime_config.diagnose()
    logging.getLogger("nepse.evidence").info(
        "evidence-runtime diagnostics: %s",
        {name: check["status"] for name, check in report.items()
         if isinstance(check, dict) and "status" in check})
app.add_api_route("/v1/portfolios/{portfolio_id}", _portfolio_routes.get_portfolio, methods=["GET"], tags=["private-portfolios"])
app.add_api_route("/v1/portfolios/{portfolio_id}", _portfolio_routes.update_portfolio, methods=["PATCH"], tags=["private-portfolios"])
app.add_api_route("/v1/portfolios/{portfolio_id}", _portfolio_routes.delete_portfolio, methods=["DELETE"], status_code=204, tags=["private-portfolios"])
app.add_api_route("/v1/portfolios/{portfolio_id}/positions", _portfolio_routes.positions, methods=["GET"], tags=["private-portfolios"])
app.add_api_route("/v1/portfolios/{portfolio_id}/transactions", _portfolio_routes.transactions, methods=["GET"], tags=["private-portfolios"])
app.add_api_route("/v1/portfolios/{portfolio_id}/transactions", _portfolio_routes.add_transaction, methods=["POST"], status_code=201, tags=["private-portfolios"])
app.add_api_route("/v1/portfolios/{portfolio_id}/preferences", _portfolio_routes.holding_preferences, methods=["GET"], tags=["private-portfolios"])
app.add_api_route("/v1/portfolios/{portfolio_id}/preferences/{symbol}", _portfolio_routes.update_holding_preference, methods=["PUT"], tags=["private-portfolios"])
from . import portfolio_analytics_routes as _portfolio_analytics_routes
for _route in _portfolio_analytics_routes.router.routes:
    if _route.path == "/v1/portfolios/evidence-runtime":
        continue  # registered above, before /{portfolio_id}
    app.add_api_route(_route.path, _route.endpoint, methods=sorted(_route.methods),
                      status_code=_route.status_code, tags=_route.tags,
                      name=_route.name)
