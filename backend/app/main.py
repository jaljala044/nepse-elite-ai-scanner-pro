import duckdb
import os
from datetime import date, datetime, timezone, time
from pathlib import Path
from zoneinfo import ZoneInfo
from fastapi import FastAPI, File, Header, HTTPException, UploadFile, Request
from fastapi.exceptions import RequestValidationError
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.responses import JSONResponse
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
from .market_scan import run_market_scan
from .decision_engine import evaluate_all_horizons
from .structure_timeframes import evaluate_timeframes
from .smc_confluence import evaluate_confluence
from .idpat_v3 import evaluate_idpat_v3, evaluate_provisional
from .scanner_eligibility import assess, REVIEWED_ROWS
from .equity_universe_manifest import load_equity_universe_manifest
from .storage import DATA, IMPORTS, store_rows, snapshot
from .early_entry_exit_signals import generate_early_entry_exit_signals
from .broker_pattern_detector import detect_broker_patterns
from .index_intelligence import build_verified_index_intelligence
from .verified_sector_rotation import build_verified_sector_rotation
from .sector_intelligence_confluence import build_sector_intelligence_confluence
from .restricted_candidate_ingestion import integrity_report as restricted_integrity_report

from .horizon_research_api import router as horizon_research_router
from .chart_preferences_api import router as chart_preferences_router
from .chart_preferences_security import ChartPreferencesSecurity
from .reviewed_risk_provider import load_reviewed_risk_provider
import logging
import csv

app = FastAPI(title="NEPSE ELITE AI SCANNER PRO", version="0.1.0",
              description="Research-only NEPSE analytics API. No trade execution.")

@app.middleware("http")
async def horizon_private_response_headers(request: Request, call_next):
    response = await call_next(request)
    if request.url.path in {"/v1/research/horizon-screen", "/v1/chart-preferences", "/v1/research/idpat/gate-readiness"}:
        response.headers["Cache-Control"] = "private, no-store, max-age=0"
        response.headers["Pragma"] = "no-cache"
    return response


@app.exception_handler(RequestValidationError)
async def horizon_validation_errors(request: Request, exc: RequestValidationError):
    if request.url.path not in {"/v1/research/horizon-screen", "/v1/chart-preferences", "/v1/research/idpat/gate-readiness"}:
        return await request_validation_exception_handler(request, exc)
    details = [{
        "loc": [str(part) for part in error.get("loc", ())],
        "msg": str(error.get("msg", "Invalid request")),
        "type": str(error.get("type", "value_error")),
    } for error in exc.errors()]
    return JSONResponse(status_code=422, content={"detail": details},
        headers={"Cache-Control": "private, no-store, max-age=0", "Pragma": "no-cache"})


app.add_middleware(BrokerResearchSecurity)
app.add_middleware(ChartPreferencesSecurity)
app.include_router(horizon_research_router)
app.include_router(chart_preferences_router)

# Install only an explicitly pinned, operator-provisioned evidence configuration.
# Missing/invalid configuration leaves the authenticated research route NO_TRADE.
try:
    app.state.reviewed_risk_provider = load_reviewed_risk_provider()
except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError, RecursionError, csv.Error):
    app.state.reviewed_risk_provider = None
    logging.getLogger(__name__).error("Reviewed-risk provider disabled: deployment trust configuration invalid")

from .scoped_history_api import router as scoped_history_router
from .idpat_readiness_api import router as idpat_readiness_router
app.include_router(scoped_history_router)
app.include_router(idpat_readiness_router)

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
    model_config = ConfigDict(extra="forbid")
    as_of_date: date
    as_of_timestamp: str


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

class EarlySignalRequest(BaseModel):
    as_of_date: date
    as_of_timestamp: str
    snapshot: dict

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

@app.get("/v1/market-health")
def market_health():
    """Expose readiness without fabricating a live market regime.

    The integrated calculator is not connected to a trusted persistent store
    for index, market-summary, mature-equity and sector evidence.
    """
    return {
        "status": "insufficient_evidence",
        "decision_session": None,
        "market_health_score": None,
        "regime": "unknown",
        "trading_posture": "preserve_capital",
        "confidence": "LOW",
        "coverage_pct": 0.0,
        "coverage_status": "insufficient",
        "component_scores": {
            "trend": None, "breadth": None, "turnover": None,
            "sector_participation": None, "volatility": None,
        },
        "missing_components": [
            "trend", "breadth", "turnover", "sector_participation", "volatility"
        ],
        "readiness": {
            "calculator_integrated": True,
            "production_source_store_connected": False,
            "canonical_session_calendar": "unavailable_to_market_health",
            "verified_nepse_index_ohlcv": "not_connected",
            "verified_market_summary_turnover": "not_connected",
            "verified_mature_equity_ohlcv": "not_connected",
            "verified_sector_membership": "not_authoritatively_verified",
            "verified_sector_price_evidence": "not_connected",
        },
        "probability": None,
        "action": "PRESERVE_CAPITAL",
        "note": (
            "No live market-health score is published. Existing CSV imports "
            "do not retain the complete record-level source, finality, "
            "availability and payload-hash evidence required by the market "
            "adapters. The secondary candidate universe is not authoritative "
            "sector membership evidence."
        ),
    }

@app.post("/v1/research/broker-dashboard")
def broker_dashboard(request: BrokerDashboardRequest):
    """Build a read-only dashboard from server-side broker evidence only.

    Caller-supplied profile, manifest, price, membership and sector artifacts
    are deliberately not accepted. Missing deployment evidence stays UNKNOWN.
    """
    try:
        windows = {
            name: ledger_profiles(
                as_of_date=request.as_of_date.isoformat(),
                decision_time=request.as_of_timestamp,
                window=name,
            )
            for name in ("weekly", "monthly", "yearly")
        }
    except OSError as exc:
        raise HTTPException(503, "Server broker evidence unavailable") from exc
    except (ValueError, TypeError, KeyError, ArithmeticError) as exc:
        raise HTTPException(422, "Invalid broker dashboard cutoff") from exc

    broker_evidence = {}
    for name, artifact in windows.items():
        expected = artifact.get("expected_sessions")
        complete = artifact.get("complete_sessions")
        coverage = None
        if isinstance(expected, list) and expected and isinstance(complete, int):
            coverage = complete / len(expected)
        broker_evidence[name] = {
            "status": artifact.get("status", "unavailable"),
            "reason": artifact.get("reason"),
            "expected_sessions": len(expected) if isinstance(expected, list) else None,
            "complete_sessions": complete,
            "coverage_ratio": coverage,
            "observation_count": artifact.get("observation_count"),
            "profile_count": artifact.get("profile_count"),
            "lifecycle_exclusion_counts": artifact.get("lifecycle_exclusion_counts", {}),
            "quarantine_blocked_profiles": artifact.get("quarantine_blocked_profiles"),
            "identity_unmapped_profiles": artifact.get("identity_unmapped_profiles"),
            "manifest_hashes": artifact.get("manifest_hashes", {}),
            "source_authentication_performed": artifact.get("source_authentication_performed", False),
        }

    return {
        "status": "insufficient_evidence",
        "as_of_date": request.as_of_date.isoformat(),
        "as_of_timestamp": request.as_of_timestamp,
        "data_quality": "LOW_CONFIDENCE",
        "brokers": [],
        "broker_profile_evidence": broker_evidence,
        "price_volume_context": {
            "status": "unavailable",
            "reason": "trusted_point_in_time_price_volume_artifact_not_connected",
            "coverage_ratio": None,
        },
        "sector_context": {
            "status": "unavailable",
            "reason": "verified_effective_dated_sector_membership_not_connected",
            "coverage_ratio": None,
        },
        "sector_rotation": {
            name: {"status": "unavailable", "brokers": [], "reason": "trusted_sector_artifact_not_connected"}
            for name in ("daily", "weekly", "monthly", "yearly")
        },
        "market_candidates": [],
        "source_authentication_performed": False,
        "production_eligible": False,
        "signals_enabled": False,
        "action": "NO_TRADE",
        "limitations": [
            "Broker-code profiles remain withheld until historical identity and quarantine joins are certified.",
            "Price and volume context requires server-owned, point-in-time verified OHLCV/index artifacts.",
            "Sector context requires independently verified effective-dated sector membership.",
            "Caller-supplied evidence is not accepted as a trust or provenance attestation.",
        ],
    }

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

@app.get("/v1/research/readiness")
def research_readiness():
    """Read-only UI contract. Never exposes uploaded data or authorizes recommendations."""
    return {
        "mode": "research_only",
        "candidate_equities": len(EQUITY_UNIVERSE["symbols"]) if EQUITY_UNIVERSE else None,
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

@app.get("/v1/research/restricted-candidates/status")
def restricted_candidate_status(request: Request):
    """Report restricted staging integrity without exposing candidate records.

    Candidates are never admitted, certified or production-eligible, so this
    endpoint intentionally returns counts and checks only, never price rows or
    candidate payloads.
    """
    headers = {"Cache-Control": "private, no-store, max-age=0", "Pragma": "no-cache"}
    try:
        owner = principal(request)
    except HTTPException as exc:
        raise HTTPException(exc.status_code, exc.detail, headers=headers) from exc
    admins = {s.strip() for s in os.getenv("NEPSE_ADMIN_SUBJECTS", "").split(",") if s.strip()}
    if owner not in admins:
        raise HTTPException(403, "Administrator required", headers=headers)
    path = Path(os.getenv(
        "NEPSE_RESTRICTED_CANDIDATE_DB",
        str(Path(__file__).resolve().parents[1] / "data" / "nepse-restricted-candidates.duckdb"),
    )).expanduser()
    try:
        report = restricted_integrity_report(path)
    except (OSError, ValueError, duckdb.Error) as exc:
        raise HTTPException(503, "Restricted candidate staging unavailable", headers=headers) from exc
    return JSONResponse(headers=headers, content={
        "schema_version": 1,
        "mode": "restricted_staging_only",
        "production": "HOLD",
        "ai_buy": "DISABLED",
        "production_eligible": False,
        "records_exposed": 0,
        "rows_on_disk": report["rows_on_disk"],
        "distinct_symbols": report["distinct_symbols"],
        "certified": report["certified"],
        "admitted": report["admitted"],
        "checks": report["checks"],
        "ok": report["ok"],
    })

@app.get("/v1/symbols")
def symbols():
    candidate_symbols = set(EQUITY_UNIVERSE["symbols"]) if EQUITY_UNIVERSE else set()
    loaded = sorted(set(DATA.keys()) & candidate_symbols)
    return {
        "symbols": loaded,
        "count": len(loaded),
        "candidate_universe_count": len(candidate_symbols),
        "universe_status": "secondary_candidate_manifest_validated" if EQUITY_UNIVERSE else "unavailable",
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

@app.post("/v1/ingest/csv")
async def ingest_csv(file: UploadFile = File(...), x_source_label: str = Header(default="user_upload")):
    if not file.filename or not file.filename.lower().endswith(".csv"):
        raise HTTPException(400, "Upload a .csv file")
    raw = await file.read()
    if len(raw) > 15 * 1024 * 1024:
        raise HTTPException(413, "CSV exceeds 15 MiB limit")
    try:
        result = store_rows(raw.decode("utf-8-sig"), x_source_label[:100])
    except (ValueError, UnicodeDecodeError) as exc:
        raise HTTPException(422, str(exc)) from exc
    return result

@app.post("/v1/scan/market-wide")
def scan_market_wide(request: ScanRequest):
    """Run the 3A.01 candidate-universe pass without authorizing rankings."""
    if EQUITY_UNIVERSE is None:
        raise HTTPException(503, "Equity candidate universe unavailable; scanner is fail-closed")
    selected = request.symbols or EQUITY_UNIVERSE["symbols"]
    candidate_symbols = set(EQUITY_UNIVERSE["symbols"])
    if len(set(selected)) != len(selected):
        raise HTTPException(422, "Duplicate symbols are not allowed")
    invalid_symbols = sorted(set(selected) - candidate_symbols)
    if invalid_symbols:
        raise HTTPException(422, "Symbols outside the candidate equity universe: " + ", ".join(invalid_symbols))

    now_nepal = datetime.now(ZoneInfo("Asia/Kathmandu"))
    today_nepal = now_nepal.date()
    effective_as_of = min(request.as_of or today_nepal, today_nepal)
    cutoff = datetime.now(timezone.utc)
    if request.as_of and request.as_of <= today_nepal:
        cutoff = min(cutoff, datetime.combine(effective_as_of, time.max, ZoneInfo("Asia/Kathmandu")))

    def scan_one(symbol, rows, as_of):
        result = analyze(symbol, rows)
        errors = assess(symbol, rows, cutoff.isoformat(), REVIEWED_ROWS)
        result["eligibility"] = {"eligible": not errors, "reasons": errors}
        if errors:
            if result.get("status") != "data_quality_failed":
                result["status"] = "eligibility_unverified"
            result["signals"] = []
            result["metrics"] = {}
            result["ranking_eligible"] = False
            result["buy_list_eligible"] = False
            result["result_bucket"] = "unknown_results"
            result["limitations"] = list(result.get("limitations", [])) + errors
        else:
            result["result_bucket"] = "research_only"
            result["ranking_eligible"] = False
            result["buy_list_eligible"] = False
        return result

    payload = run_market_scan(selected, DATA, as_of=effective_as_of, scan_symbol=scan_one)
    payload["candidate_universe_provenance"] = {
        "record_count": EQUITY_UNIVERSE.get("record_count", len(candidate_symbols)),
        "observed_on": EQUITY_UNIVERSE.get("observed_on"),
        "source": EQUITY_UNIVERSE.get("source"),
        "source_snapshot_sha256": EQUITY_UNIVERSE.get("source_snapshot_sha256"),
        "evidence_tier": EQUITY_UNIVERSE.get("evidence_tier", "unverified"),
        "membership_authoritatively_verified": False,
        "promotion_allowed": False,
        "warning": (
            "Candidate set only: secondary-provider snapshot. It is not an "
            "authoritative or point-in-time NEPSE active-equity universe."
        ),
    }
    return payload


@app.post("/v1/scan")
def scan(request: ScanRequest):
    selected = request.symbols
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
        } for symbol in (selected or sorted(DATA.keys()))]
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
    selected = selected or sorted(candidate_symbols)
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
        rows = DATA.get(symbol.upper(), [])
        if request.as_of:
            rows = [r for r in rows if r["date"] <= request.as_of]
        result = analyze(symbol.upper(), rows)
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

        # Stage 3 is a separate, fail-closed research preview. It must not
        # alter the top-level UNKNOWN / ranking / BUY-list eligibility policy.
        reviewed_for_stage3 = [
            REVIEWED_ROWS[(symbol.upper(), str(row["date"]))]
            for row in rows if not errors
        ]
        stage3_evidence_refs = [
            f'{item["source_id"]}:{item["evidence_id"]}'
            for item in reviewed_for_stage3
            if item.get("source_id") and item.get("evidence_id")
        ]
        stage1_stage3 = {
            "eligible": not errors,
            "data_quality": "LOW",
            "identity_valid": not errors,
            "session_valid": not errors,
            "source_valid": not errors,
            "corporate_actions_clear": not errors,
            "point_in_time_valid": not errors,
            "liquidity_pass": False,
            "market_tradeable": False,
            "stage2_calibration_approved": False,
        }
        stage2_stage3 = {"components": {}, "structure": {}}
        result["stage3_decisions"] = evaluate_all_horizons(
            symbol.upper(), stage1_stage3, stage2_stage3, {},
            evidence_refs=stage3_evidence_refs,
        )
        result["stage3_status"] = "fail_closed_preview"
        result["stage3_limitations"] = [
            "Stage 3 preview is not a production signal or order authorization.",
            "All eight weighted Stage 2 components are not integrated or calibrated.",
            "Execution-liquidity and market-regime gates remain unapproved.",
            "No evidence-backed horizon entry, stop or target plans are supplied.",
        ]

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

@app.get("/v1/data/{symbol}")
def history(symbol: str):
    rows = DATA.get(symbol.upper())
    if rows is None:
        raise HTTPException(404, "Symbol not found")
    return {"symbol": symbol.upper(), "rows": rows}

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


from fastapi import Request, Depends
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

_DEVELOPMENT_DEPLOYMENT_MODES = frozenset({"development", "dev", "local", "test"})
ALLOW_UNAUTHENTICATED_DEVELOPMENT_ENV = "NEPSE_ALLOW_UNAUTHENTICATED_DEVELOPMENT"
_ENVIRONMENT_KEYS = ("NEPSE_ENVIRONMENT", "NEPSE_ENV", "APP_ENV", "ENVIRONMENT")
_NON_DEVELOPMENT_ENVIRONMENT_VALUES = frozenset({
    "production", "prod", "live", "staging", "stage", "preprod",
    "pre-production", "qa", "uat",
})


def _environment_flag(name: str) -> bool:
    return os.getenv(name, "").strip().lower() in {"1", "true", "yes", "on"}


def _non_development_environment_declared() -> bool:
    if _environment_flag("NEPSE_PRODUCTION"):
        return True
    return any(
        os.getenv(key, "").strip().lower() in _NON_DEVELOPMENT_ENVIRONMENT_VALUES
        for key in _ENVIRONMENT_KEYS
    )


def _deployment_mode_requires_auth() -> bool:
    """Only an explicit, opted-in development process may skip authentication."""
    if _non_development_environment_declared():
        return True
    mode = os.getenv("NEPSE_DEPLOYMENT_MODE", "").strip().lower()
    if mode not in _DEVELOPMENT_DEPLOYMENT_MODES:
        return True
    return not _environment_flag(ALLOW_UNAUTHENTICATED_DEVELOPMENT_ENV)


def _is_public_shell_asset(request: Request) -> bool:
    """Allow only real, contained static PWA shell files through the auth perimeter."""
    if request.method not in ("GET", "HEAD"):
        return False
    prefix = "/terminal/"
    path = request.url.path
    if not path.startswith(prefix):
        return False
    rel = path[len(prefix):] or "index.html"
    if ".." in rel.split("/"):
        return False
    try:
        root = Path(os.environ.get(
            "NEPSE_PUBLIC_FRONTEND",
            str(Path(__file__).resolve().parents[2] / "frontend" / "public-build"),
        )).resolve()
        target = (root / rel).resolve()
        target.relative_to(root)
        return target.is_file()
    except (OSError, ValueError):
        return False


@app.middleware("http")
async def private_deployment_gate(request: Request, call_next):
    private_path = (
        request.url.path.startswith(("/v1/account/", "/v1/portfolios", "/v1/data/"))
        or request.url.path in {
            "/v1/chart-preferences",
            "/v1/research/restricted-candidates/status",
        }
    )

    def protect_private_response(response):
        if private_path:
            response.headers["Cache-Control"] = "private, no-store, max-age=0"
            response.headers["Pragma"] = "no-cache"
        return response

    # Protect private account/history routes and privileged ingestion only.
    # Public market/research/news endpoints remain publicly readable.
    protected_path = private_path or request.url.path in {"/v1/ingest/csv", "/v1/imports"}

    # Every deployed or unknown environment authenticates protected routes.
    # Only explicitly opted-in local development and verified static shell
    # files are exempt from this route-scoped perimeter.
    if (_deployment_mode_requires_auth()
            and protected_path
            and request.url.path != "/health"
            and not _is_public_shell_asset(request)):
        try:
            owner = principal(request)
            if request.url.path in {"/v1/ingest/csv", "/v1/imports"}:
                admins = {
                    item.strip()
                    for item in os.getenv("NEPSE_ADMIN_SUBJECTS", "").split(",")
                    if item.strip()
                }
                if owner not in admins:
                    from fastapi.responses import JSONResponse
                    return protect_private_response(JSONResponse(
                        {"detail": "Administrator required"}, status_code=403
                    ))
        except HTTPException:
            from fastapi.responses import JSONResponse
            return protect_private_response(JSONResponse(
                {"detail": "Authentication required"}, status_code=401
            ))
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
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
app.add_api_route("/v1/portfolios/archived", _portfolio_routes.archived_portfolios, methods=["GET"], tags=["private-portfolios"])
app.add_api_route("/v1/portfolios/{portfolio_id}", _portfolio_routes.get_portfolio, methods=["GET"], tags=["private-portfolios"])
app.add_api_route("/v1/portfolios/{portfolio_id}", _portfolio_routes.update_portfolio, methods=["PATCH"], tags=["private-portfolios"])
app.add_api_route("/v1/portfolios/{portfolio_id}", _portfolio_routes.delete_portfolio, methods=["DELETE"], status_code=204, tags=["private-portfolios"])
app.add_api_route("/v1/portfolios/{portfolio_id}/positions", _portfolio_routes.positions, methods=["GET"], tags=["private-portfolios"])
app.add_api_route("/v1/portfolios/{portfolio_id}/transactions", _portfolio_routes.transactions, methods=["GET"], tags=["private-portfolios"])
app.add_api_route("/v1/portfolios/{portfolio_id}/transactions", _portfolio_routes.add_transaction, methods=["POST"], status_code=201, tags=["private-portfolios"])
app.add_api_route("/v1/portfolios/transactions/reconcile", _portfolio_routes.transaction_by_idempotency_key_body, methods=["POST"], tags=["private-portfolios"])
app.add_api_route("/v1/portfolios/transactions/reconcile-ledger", _portfolio_routes.transaction_reconciliation_by_idempotency_key_body, methods=["POST"], tags=["private-portfolios"])
app.add_api_route("/v1/portfolios/{portfolio_id}/preferences", _portfolio_routes.holding_preferences, methods=["GET"], tags=["private-portfolios"])
app.add_api_route("/v1/portfolios/{portfolio_id}/preferences/{symbol}", _portfolio_routes.update_holding_preference, methods=["PUT"], tags=["private-portfolios"])

app.add_api_route("/v1/portfolios/{portfolio_id}/alerts", _portfolio_routes.list_alert_rules, methods=["GET"], tags=["private-portfolios"])
app.add_api_route("/v1/portfolios/{portfolio_id}/alerts", _portfolio_routes.create_alert_rule, methods=["POST"], status_code=201, tags=["private-portfolios"])
app.add_api_route("/v1/portfolios/{portfolio_id}/alerts/{rule_id}", _portfolio_routes.update_alert_rule_enabled, methods=["PATCH"], tags=["private-portfolios"])
app.add_api_route("/v1/portfolios/{portfolio_id}/alerts/{rule_id}", _portfolio_routes.delete_alert_rule, methods=["DELETE"], status_code=204, tags=["private-portfolios"])

# CH09 publisher-linked headline feed; public metadata only, no article-body storage.
from .news_feed import router as news_router
for _news_route in news_router.routes:
    app.add_api_route(
        _news_route.path, _news_route.endpoint,
        methods=sorted(_news_route.methods),
        status_code=_news_route.status_code,
        tags=_news_route.tags,
        name=_news_route.name,
    )
