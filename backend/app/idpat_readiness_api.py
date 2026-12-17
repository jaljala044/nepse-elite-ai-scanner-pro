"""Authenticated, read-only market-wide IDPAT readiness diagnostics."""
from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from .idpat_deployment_readiness import load_deployment_idpat_gate_readiness
from .private_accounts import principal

router = APIRouter()


class IDPATGateReadinessRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision_date: date
    decision_time: str = Field(min_length=20, max_length=64)


@router.post("/v1/research/idpat/gate-readiness", dependencies=[Depends(principal)])
def idpat_gate_readiness(request: IDPATGateReadinessRequest):
    """Diagnostic only: never attaches readiness to client-provided symbol data."""
    try:
        result = load_deployment_idpat_gate_readiness(
            decision_date=request.decision_date.isoformat(),
            decision_time=request.decision_time,
        )
    except (ValueError, TypeError, OverflowError) as exc:
        raise HTTPException(422, "Invalid decision cutoff") from exc
    return dict(result, research_only=True, production_enabled=False,
                scope="market_wide_readiness_only", symbol_qualified=False)
