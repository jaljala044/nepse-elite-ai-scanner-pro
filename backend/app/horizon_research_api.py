"""Authenticated, fail-closed horizon research request boundary.

Only selectors are accepted from HTTP. No caller evidence, credentials,
policy versions, booleans, scores or filesystem paths enter the evaluator.
The default server provider is intentionally unavailable until deployment
trust configuration is independently accepted. This route cannot issue BUY.
"""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator

from .private_accounts import principal
from .source_trust_registry import _utc
from .reviewed_risk_provider import ReviewedRiskProvider
from .buy_qualification import _REQUIRED_GATES

router = APIRouter()


def _private_research_principal(request: Request, response: Response):
    """Set private-response headers before auth so 401/422 paths are covered."""
    response.headers["Cache-Control"] = "private, no-store, max-age=0"
    response.headers["Pragma"] = "no-cache"
    try:
        return principal(request)
    except HTTPException as exc:
        # Dependency exceptions create a new response; attach privacy headers
        # to the exception so unauthenticated 401 responses are no-store too.
        raise HTTPException(
            status_code=exc.status_code, detail=exc.detail,
            headers={"Cache-Control": "private, no-store, max-age=0",
                     "Pragma": "no-cache"},
        ) from exc

# Only documented public reason codes may cross the provider boundary.
_PROVIDER_REASONS = frozenset({
    "canonical_identity_unavailable",
    "future_cutoff",
    "gate_slot_not_uniquely_reviewed",
    "identity_snapshot_changed",
    "invalid_signed_session_date",
    "incomplete_gate_inputs",
    "invalid_gate_input_schema",
    "invalid_or_duplicate_record_ids",
    "invalid_review_configuration_or_evidence",
    "invalid_symbol",
    "production_gate_mapping_not_qualified",
    "price_history_requires_ohlcv_record",
    "promotion_snapshot_changed",
    "review_attestation_invalid",
    "review_attestation_missing",
    "reviewed_capture_unavailable",
    "signed_slot_mismatch",
    "signed_session_date_after_cutoff",
    "stale_or_future_gate_input",
    "unsupported_horizon",
})


class HorizonResearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    symbol: str = Field(pattern=r"^[A-Z0-9]{1,20}$")
    horizon: Literal["t_plus_2", "swing", "positional", "investment"]
    decision_cutoff: str = Field(min_length=20, max_length=40)
    evidence_record_ids: list[str] = Field(min_length=1, max_length=17)

    @field_validator("decision_cutoff")
    @classmethod
    def validate_cutoff(cls, value):
        try:
            _utc(value, "decision_cutoff")
        except OverflowError as exc:
            raise ValueError("decision_cutoff_out_of_range") from exc
        return value

    @field_validator("evidence_record_ids")
    @classmethod
    def validate_ids(cls, values):
        import re
        if len(set(values)) != len(values) or any(
            not re.fullmatch(r"[0-9a-f]{64}", value) for value in values
        ):
            raise ValueError("invalid_or_duplicate_evidence_ids")
        return values


@router.post("/v1/research/horizon-screen")
def horizon_screen(payload: HorizonResearchRequest, request: Request, response: Response,
                   owner: str = Depends(_private_research_principal)):
    """Authenticated research boundary; no production provider is configured."""
    from datetime import datetime, timezone
    response.headers["Cache-Control"] = "private, no-store, max-age=0"
    response.headers["Pragma"] = "no-cache"
    cutoff = _utc(payload.decision_cutoff, "decision_cutoff")
    reason = ("future_cutoff" if cutoff > datetime.now(timezone.utc)
              else "trusted_server_evidence_not_configured")
    provider = getattr(request.app.state, "reviewed_risk_provider", None)
    if cutoff <= datetime.now(timezone.utc) and type(provider) is ReviewedRiskProvider:
        try:
            result = provider.evaluate(symbol=payload.symbol, horizon=payload.horizon,
                                       decision_cutoff=payload.decision_cutoff,
                                       record_ids=payload.evidence_record_ids)
            gates = result.get("named_gate_research")
            count = result.get("evidence_count")
            reason_value = result.get("reason")
            last_session = result.get("price_history_last_session")
            latest_verified_session = result.get("latest_verified_session")
            coverage_status = result.get("price_history_coverage_status")
            for stamp in (last_session, latest_verified_session):
                if stamp is not None:
                    from datetime import date
                    parsed = date.fromisoformat(stamp) if isinstance(stamp, str) else None
                    if parsed is None or parsed.isoformat() != stamp:
                        raise ValueError("invalid_price_history_session_metadata")
            if coverage_status not in {None, "current", "stale_or_unverified"}:
                raise ValueError("invalid_price_history_coverage_status")
            if not isinstance(gates, dict) or set(gates) != set(_REQUIRED_GATES):
                raise ValueError("invalid_provider_response")
            allowed_gate_statuses = {"pass", "warn", "block", "unavailable"}
            if all(isinstance(value, str) and value in allowed_gate_statuses
                   for value in gates.values()):
                gate_statuses = dict(gates)
            elif all(
                isinstance(value, dict)
                and isinstance(value.get("research_status"), str)
                and value["research_status"] in allowed_gate_statuses
                for value in gates.values()
            ):
                # Internal provider results carry source bindings and eligibility
                # details. Project only the bounded status enum over HTTP.
                gate_statuses = {
                    name: value["research_status"] for name, value in gates.items()
                }
            else:
                raise ValueError("invalid_provider_response")
            if (type(count) is not int or not 0 <= count <= len(payload.evidence_record_ids)
                    or not isinstance(reason_value, str) or reason_value not in _PROVIDER_REASONS
                    or (count == 0 and any(
                        value != "unavailable" for value in gate_statuses.values()
                    ))):
                raise ValueError("invalid_provider_response")
            return {"reason": reason_value, "named_gate_research": gate_statuses,
                    "evidence_count": count, "price_history_last_session": last_session,
                    "latest_verified_session": latest_verified_session,
                    "price_history_coverage_status": coverage_status,
                    "symbol": payload.symbol, "horizon": payload.horizon,
                    "decision_cutoff": payload.decision_cutoff, "decision": "NO_TRADE",
                    "research_only": True, "production_eligible": False,
                    "buy_authorized": False}
        except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError, RecursionError):
            reason = "trusted_server_evidence_unavailable"
    return {
        "symbol": payload.symbol, "horizon": payload.horizon,
        "decision_cutoff": payload.decision_cutoff,
        "decision": "NO_TRADE", "research_only": True,
        "production_eligible": False, "buy_authorized": False,
        "reason": reason, "evidence": [], "evidence_count": 0,
    }
