"""Authenticated HTTP routes for portfolio analytics, plans, alerts and export."""
import csv
import io
import json
import os
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field

from .private_accounts import principal
from . import portfolio_analytics as analytics

router = APIRouter(prefix="/v1/portfolios", tags=["private-portfolio-analytics"])


def _owner(request: Request) -> str:
    return principal(request)


def _sector_map() -> dict | None:
    """Optional verified sector membership manifest. Absent or invalid input
    leaves sector exposure explicitly unavailable; it is never guessed."""
    path = os.getenv("NEPSE_PORTFOLIO_SECTOR_MAP")
    if not path:
        return None
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(raw, dict):
        return None
    return raw


def _marks(payload) -> dict | None:
    if payload is None:
        return None
    marks = getattr(payload, "marks", None)
    return marks if isinstance(marks, dict) else None


class EvidencePayload(BaseModel):
    marks: dict | None = None
    sector_map: dict | None = None


class AlertCreate(BaseModel):
    alert_type: str
    symbol: str | None = Field(default=None, max_length=20)
    params: dict | None = None


class AlertStateUpdate(BaseModel):
    state: str


class PlanUpdate(BaseModel):
    plan: dict


class PositionSizingRequest(BaseModel):
    target_weight: str
    price: str | None = None
    evidence_id: str | None = Field(default=None, max_length=200)


@router.get("/{portfolio_id}/dashboard")
def dashboard(portfolio_id: str, request: Request):
    result = analytics.portfolio_dashboard(
        _owner(request), portfolio_id, sector_map=_sector_map())
    if result is None:
        raise HTTPException(404, "Portfolio not found")
    return result


@router.get("/{portfolio_id}/holdings/{symbol}")
def holding(portfolio_id: str, symbol: str, request: Request):
    try:
        result = analytics.holding_analysis(
            _owner(request), portfolio_id, symbol, sector_map=_sector_map())
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    if result is None:
        raise HTTPException(404, "Portfolio not found")
    return result


@router.post("/{portfolio_id}/positions/{symbol}/sizing")
def sizing(portfolio_id: str, symbol: str, payload: PositionSizingRequest, request: Request):
    try:
        result = analytics.position_sizing(
            _owner(request), portfolio_id, symbol,
            target_weight=payload.target_weight, price=payload.price,
            evidence_id=payload.evidence_id)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    if result is None:
        raise HTTPException(404, "Portfolio not found")
    return result


@router.put("/{portfolio_id}/holdings/{symbol}/plan")
def set_plan(portfolio_id: str, symbol: str, payload: PlanUpdate, request: Request):
    try:
        return analytics.set_holding_plan(
            _owner(request), portfolio_id, symbol, payload.plan)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/{portfolio_id}/holdings/{symbol}/plan")
def get_plan(portfolio_id: str, symbol: str, request: Request):
    result = analytics.get_holding_plan(_owner(request), portfolio_id, symbol)
    if result is None:
        raise HTTPException(404, "Holding plan not found")
    return result


@router.post("/{portfolio_id}/alerts", status_code=201)
def create_alert(portfolio_id: str, payload: AlertCreate, request: Request):
    try:
        return analytics.create_alert(
            _owner(request), portfolio_id, alert_type=payload.alert_type,
            symbol=payload.symbol, params=payload.params)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/{portfolio_id}/alerts")
def list_alerts(portfolio_id: str, request: Request, state: str | None = None):
    result = analytics.list_alerts(_owner(request), portfolio_id, state=state)
    if result is None:
        raise HTTPException(404, "Portfolio not found")
    return {"portfolio_id": portfolio_id, "alerts": result}


@router.post("/{portfolio_id}/alerts/evaluate")
def evaluate(portfolio_id: str, request: Request, payload: EvidencePayload | None = None):
    result = analytics.evaluate_alerts(
        _owner(request), portfolio_id, marks=_marks(payload))
    if result is None:
        raise HTTPException(404, "Portfolio not found")
    return result


@router.patch("/alerts/{alert_id}")
def update_alert(alert_id: str, payload: AlertStateUpdate, request: Request):
    try:
        result = analytics.set_alert_state(_owner(request), alert_id, payload.state)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    if result is None:
        raise HTTPException(404, "Alert not found")
    return result


@router.post("/alerts/events/{event_id}/acknowledge")
def acknowledge(event_id: str, request: Request):
    result = analytics.acknowledge_event(_owner(request), event_id)
    if result is None:
        raise HTTPException(404, "Alert event not found")
    return result


@router.get("/{portfolio_id}/alerts/history")
def history(portfolio_id: str, request: Request, alert_id: str | None = None):
    result = analytics.alert_history(
        _owner(request), portfolio_id, alert_id=alert_id)
    if result is None:
        raise HTTPException(404, "Portfolio not found")
    return {"portfolio_id": portfolio_id, "events": result}


@router.get("/{portfolio_id}/export/transactions")
def export_transactions(portfolio_id: str, request: Request):
    result = analytics.export_transactions_csv(_owner(request), portfolio_id)
    if result is None:
        raise HTTPException(404, "Portfolio not found")
    return PlainTextResponse(result, media_type="text/csv",
                             headers={"Content-Disposition":
                                      f'attachment; filename="portfolio-{portfolio_id}-transactions.csv"'})


@router.get("/{portfolio_id}/export/positions")
def export_positions(portfolio_id: str, request: Request):
    result = analytics.export_positions_csv(_owner(request), portfolio_id,
                                            sector_map=_sector_map())
    if result is None:
        raise HTTPException(404, "Portfolio not found")
    return PlainTextResponse(result, media_type="text/csv",
                             headers={"Content-Disposition":
                                      f'attachment; filename="portfolio-{portfolio_id}-positions.csv"'})


@router.get("/{portfolio_id}/report")
def report(portfolio_id: str, request: Request):
    result = analytics.portfolio_report(
        _owner(request), portfolio_id, sector_map=_sector_map())
    if result is None:
        raise HTTPException(404, "Portfolio not found")
    return result
