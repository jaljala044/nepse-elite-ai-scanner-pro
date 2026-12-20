"""Authenticated HTTP routes for private portfolio accounting."""
from decimal import Decimal
import hashlib
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field, StrictBool

from .private_accounts import principal
from . import portfolio_service as service

router = APIRouter(prefix="/v1/portfolios", tags=["private-portfolios"])


class PortfolioCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)


class PortfolioUpdate(BaseModel):
    name: str = Field(min_length=1, max_length=100)


class PortfolioTransactionRecovery(BaseModel):
    idempotency_key: str = Field(min_length=1, max_length=200)


class PortfolioTransactionCreate(BaseModel):
    symbol: str = Field(min_length=1, max_length=20)
    side: str
    quantity: Decimal = Field(gt=0)
    price: Decimal = Field(gt=0)
    fees: Decimal = Field(default=Decimal("0"), ge=0)
    trade_date: str
    idempotency_key: str | None = Field(default=None, max_length=200)


def _owner(request: Request) -> str:
    return principal(request)


@router.get("")
def portfolios(request: Request):
    owner = _owner(request)
    # Opaque stable account scope lets the browser isolate pending retry keys
    # across account switches without exposing the authenticated subject.
    account_scope = hashlib.sha256(owner.encode("utf-8")).hexdigest()
    return {"account_scope": account_scope,
            "portfolios": service.list_portfolios(owner)}


@router.post("", status_code=201)
def create_portfolio(payload: PortfolioCreate, request: Request):
    try:
        return service.create_portfolio(_owner(request), payload.name)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/transactions/reconcile")
def transaction_by_idempotency_key_body(payload: PortfolioTransactionRecovery, request: Request):
    """Resolve an uncertain write without placing its opaque key in access-log URLs."""
    try:
        result = service.transaction_by_idempotency_key(_owner(request), payload.idempotency_key)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    if result is None:
        raise HTTPException(404, "Transaction not found")
    return result


@router.post("/transactions/reconcile-ledger")
def transaction_reconciliation_by_idempotency_key_body(
    payload: PortfolioTransactionRecovery, request: Request
):
    """Verify the owner's exact ledger snapshot without logging the retry key in a URL."""
    try:
        result = service.transaction_reconciliation_by_idempotency_key(
            _owner(request), payload.idempotency_key
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    if result is None:
        raise HTTPException(404, "Transaction not found")
    return result


@router.get("/archived")
def archived_portfolios(request: Request):
    return {"portfolios": service.list_archived_portfolios(_owner(request))}


@router.get("/{portfolio_id}")
def get_portfolio(portfolio_id: str, request: Request):
    result = service.get_portfolio(_owner(request), portfolio_id)
    if result is None:
        raise HTTPException(404, "Portfolio not found")
    return result


@router.patch("/{portfolio_id}")
def update_portfolio(portfolio_id: str, payload: PortfolioUpdate, request: Request):
    try:
        result = service.update_portfolio(_owner(request), portfolio_id, payload.name)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    if result is None:
        raise HTTPException(404, "Portfolio not found")
    return result


@router.delete("/{portfolio_id}", status_code=204)
def delete_portfolio(portfolio_id: str, request: Request):
    if not service.delete_portfolio(_owner(request), portfolio_id):
        raise HTTPException(404, "Portfolio not found")
    return None


@router.get("/{portfolio_id}/positions")
def positions(portfolio_id: str, request: Request):
    result = service.portfolio_positions(_owner(request), portfolio_id)
    if result is None:
        raise HTTPException(404, "Portfolio not found")
    return {
        "portfolio_id": portfolio_id,
        "positions": result,
        "valuation_note": "Market value and unrealized P&L remain UNKNOWN until an eligible, timestamped price source is connected.",
    }


@router.get("/{portfolio_id}/transactions")
def transactions(portfolio_id: str, request: Request):
    result = service.portfolio_transactions(_owner(request), portfolio_id)
    if result is None:
        raise HTTPException(404, "Portfolio not found")
    return {"portfolio_id": portfolio_id, "transactions": result}


@router.post("/{portfolio_id}/transactions", status_code=201)
def add_transaction(portfolio_id: str, payload: PortfolioTransactionCreate, request: Request):
    try:
        return service.add_transaction(
            _owner(request), portfolio_id, symbol=payload.symbol, side=payload.side,
            quantity=payload.quantity, price=payload.price, fees=payload.fees,
            trade_date=payload.trade_date,
            idempotency_key=payload.idempotency_key,
        )
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc



class HoldingPreferenceUpdate(BaseModel):
    horizon: str
    risk_preference: str


class PortfolioAlertRuleCreate(BaseModel):
    model_config = {"extra": "forbid"}
    symbol: str = Field(min_length=1, max_length=20)
    rule_type: str
    config: dict
    enabled: StrictBool = False
    idempotency_key: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")


class PortfolioAlertRuleEnabled(BaseModel):
    model_config = {"extra": "forbid"}
    enabled: StrictBool


@router.get("/{portfolio_id}/preferences")
def holding_preferences(portfolio_id: str, request: Request):
    result = service.list_holding_preferences(_owner(request), portfolio_id)
    if result is None:
        raise HTTPException(404, "Portfolio not found")
    return {"portfolio_id": portfolio_id, "preferences": result}


@router.put("/{portfolio_id}/preferences/{symbol}")
def update_holding_preference(portfolio_id: str, symbol: str,
                              payload: HoldingPreferenceUpdate, request: Request):
    try:
        return service.set_holding_preference(
            _owner(request), portfolio_id, symbol=symbol,
            horizon=payload.horizon, risk_preference=payload.risk_preference,
        )
    except LookupError as exc:
        raise HTTPException(404, "Portfolio not found") from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc



@router.get("/{portfolio_id}/alerts")
def list_alert_rules(portfolio_id: str, request: Request):
    result = service.list_alert_rules(_owner(request), portfolio_id)
    if result is None:
        raise HTTPException(404, "Portfolio not found")
    return {
        "portfolio_id": portfolio_id,
        "rules": result,
        "evaluation_status": "disabled_until_verified_market_feed",
        "notification_delivery_enabled": False,
    }


@router.post("/{portfolio_id}/alerts", status_code=201)
def create_alert_rule(portfolio_id: str, payload: PortfolioAlertRuleCreate,
                      request: Request):
    try:
        result = service.create_alert_rule(
            _owner(request), portfolio_id, symbol=payload.symbol,
            rule_type=payload.rule_type, config=payload.config,
            enabled=payload.enabled, idempotency_key=payload.idempotency_key,
        )
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {
        **result,
        "evaluation_status": "disabled_until_verified_market_feed",
        "notification_delivery_enabled": False,
    }


@router.patch("/{portfolio_id}/alerts/{rule_id}")
def update_alert_rule_enabled(portfolio_id: str, rule_id: str,
                              payload: PortfolioAlertRuleEnabled,
                              request: Request):
    try:
        result = service.set_alert_rule_enabled(
            _owner(request), portfolio_id, rule_id, payload.enabled,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    if result is None:
        raise HTTPException(404, "Alert rule not found")
    return {
        **result,
        "evaluation_status": "disabled_until_verified_market_feed",
        "notification_delivery_enabled": False,
    }


@router.delete("/{portfolio_id}/alerts/{rule_id}", status_code=204)
def delete_alert_rule(portfolio_id: str, rule_id: str, request: Request):
    if not service.delete_alert_rule(_owner(request), portfolio_id, rule_id):
        raise HTTPException(404, "Alert rule not found")
    return None
