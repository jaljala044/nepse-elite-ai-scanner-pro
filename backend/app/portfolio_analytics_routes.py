"""Authenticated HTTP routes for portfolio analytics, plans, alerts and export."""
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field

from .private_accounts import principal
from . import portfolio_analytics as analytics
from . import portfolio_evidence as portfolio_evidence
from . import portfolio_service as service

router = APIRouter(prefix="/v1/portfolios", tags=["private-portfolio-analytics"])


def _owner(request: Request) -> str:
    return principal(request)


def _sector_map(owner: str, portfolio_id: str, as_of: str | None = None) -> dict | None:
    """Resolve sector membership only from verified effective-dated evidence
    records in the trusted store at the analysis cutoff. Unresolvable
    memberships stay absent, so sector exposure remains unavailable."""
    positions = service.portfolio_positions(owner, portfolio_id)
    if not positions:
        return {}
    symbols = [p["symbol"] for p in positions]
    from datetime import date
    return portfolio_evidence.resolve_sector_map(
        symbols, as_of=as_of or date.today().isoformat())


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
    evidence_id: str | None = Field(default=None, max_length=200)
    scenario_price: str | None = None


@router.get("/{portfolio_id}/dashboard")
def dashboard(portfolio_id: str, request: Request, as_of: str | None = None):
    owner = _owner(request)
    result = analytics.portfolio_dashboard(
        owner, portfolio_id, sector_map=_sector_map(owner, portfolio_id, as_of),
        as_of=as_of)
    if result is None:
        raise HTTPException(404, "Portfolio not found")
    return result


@router.post("/{portfolio_id}/dashboard")
def dashboard_with_evidence(portfolio_id: str, request: Request,
                            payload: EvidencePayload | None = None,
                            as_of: str | None = None):
    """Dashboard with caller-supplied evidence identifiers. Ids resolve only
    through the trusted server-side store; verified flags are ignored."""
    owner = _owner(request)
    result = analytics.portfolio_dashboard(
        owner, portfolio_id, marks=_marks(payload),
        sector_map=_sector_map(owner, portfolio_id, as_of), as_of=as_of)
    if result is None:
        raise HTTPException(404, "Portfolio not found")
    return result


@router.get("/{portfolio_id}/holdings/{symbol}")
def holding(portfolio_id: str, symbol: str, request: Request, as_of: str | None = None):
    owner = _owner(request)
    try:
        result = analytics.holding_analysis(
            owner, portfolio_id, symbol, sector_map=_sector_map(owner, portfolio_id, as_of),
            as_of=as_of)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    if result is None:
        raise HTTPException(404, "Portfolio not found")
    return result


@router.post("/{portfolio_id}/holdings/{symbol}")
def holding_with_evidence(portfolio_id: str, symbol: str, request: Request,
                          payload: EvidencePayload | None = None,
                          as_of: str | None = None):
    owner = _owner(request)
    try:
        result = analytics.holding_analysis(
            owner, portfolio_id, symbol, marks=_marks(payload),
            sector_map=_sector_map(owner, portfolio_id, as_of), as_of=as_of)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    if result is None:
        raise HTTPException(404, "Portfolio not found")
    return result


@router.post("/{portfolio_id}/positions/{symbol}/sizing")
def sizing(portfolio_id: str, symbol: str, payload: PositionSizingRequest, request: Request,
           as_of: str | None = None):
    try:
        result = analytics.position_sizing(
            _owner(request), portfolio_id, symbol,
            target_weight=payload.target_weight,
            evidence_id=payload.evidence_id,
            scenario_price=payload.scenario_price, as_of=as_of)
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
def evaluate(portfolio_id: str, request: Request, payload: EvidencePayload | None = None,
             as_of: str | None = None):
    result = analytics.evaluate_alerts(
        _owner(request), portfolio_id, marks=_marks(payload), as_of=as_of)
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
def export_positions(portfolio_id: str, request: Request, as_of: str | None = None):
    owner = _owner(request)
    result = analytics.export_positions_csv(
        owner, portfolio_id, sector_map=_sector_map(owner, portfolio_id, as_of),
        as_of=as_of)
    if result is None:
        raise HTTPException(404, "Portfolio not found")
    return PlainTextResponse(result, media_type="text/csv",
                             headers={"Content-Disposition":
                                      f'attachment; filename="portfolio-{portfolio_id}-positions.csv"'})


@router.post("/{portfolio_id}/export/positions")
def export_positions_with_evidence(portfolio_id: str, request: Request,
                                   payload: EvidencePayload | None = None,
                                   as_of: str | None = None):
    owner = _owner(request)
    result = analytics.export_positions_csv(
        owner, portfolio_id, marks=_marks(payload),
        sector_map=_sector_map(owner, portfolio_id, as_of), as_of=as_of)
    if result is None:
        raise HTTPException(404, "Portfolio not found")
    return PlainTextResponse(result, media_type="text/csv",
                             headers={"Content-Disposition":
                                      f'attachment; filename="portfolio-{portfolio_id}-positions.csv"'})


@router.get("/{portfolio_id}/report")
def report(portfolio_id: str, request: Request, as_of: str | None = None):
    owner = _owner(request)
    result = analytics.portfolio_report(
        owner, portfolio_id, sector_map=_sector_map(owner, portfolio_id, as_of),
        as_of=as_of)
    if result is None:
        raise HTTPException(404, "Portfolio not found")
    return result


@router.post("/{portfolio_id}/report")
def report_with_evidence(portfolio_id: str, request: Request,
                         payload: EvidencePayload | None = None,
                         as_of: str | None = None):
    owner = _owner(request)
    result = analytics.portfolio_report(
        owner, portfolio_id, marks=_marks(payload),
        sector_map=_sector_map(owner, portfolio_id, as_of), as_of=as_of)
    if result is None:
        raise HTTPException(404, "Portfolio not found")
    return result


# ---------- notification preferences and outbox ----------

from . import portfolio_notifications as notifications


class NotificationPreference(BaseModel):
    channel: str
    destination: str
    enabled: bool = True


@router.get("/{portfolio_id}/notification-preferences")
def notification_preferences(portfolio_id: str, request: Request):
    result = notifications.list_notification_preferences(_owner(request), portfolio_id)
    if result is None:
        raise HTTPException(404, "Portfolio not found")
    return {"portfolio_id": portfolio_id, "preferences": result}


@router.put("/{portfolio_id}/notification-preferences")
def set_notification_preference(portfolio_id: str, payload: NotificationPreference,
                                request: Request):
    try:
        return notifications.set_notification_preference(
            _owner(request), portfolio_id, channel=payload.channel,
            destination=payload.destination, enabled=payload.enabled)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/{portfolio_id}/notifications/outbox")
def outbox(portfolio_id: str, request: Request):
    result = notifications.outbox_status(_owner(request), portfolio_id)
    if result is None:
        raise HTTPException(404, "Portfolio not found")
    return {"portfolio_id": portfolio_id, **result}


@router.post("/{portfolio_id}/notifications/dispatch")
def dispatch(portfolio_id: str, request: Request):
    owner = _owner(request)
    # Dispatch is restricted to the owner's own pending rows for this portfolio.
    return notifications.dispatch_pending(owner=owner, portfolio_id=portfolio_id)


@router.get("/evidence-runtime")
def evidence_runtime(request: Request):
    """Authenticated ops diagnostics for fail-closed evidence dependencies.
    Reports configuration health only — never secrets or record data."""
    _owner(request)
    from . import evidence_runtime_config
    return evidence_runtime_config.diagnose()
