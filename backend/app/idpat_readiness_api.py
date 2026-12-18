"""Authenticated, read-only market-wide IDPAT readiness diagnostics."""
from collections import deque
from datetime import date
from math import ceil
from threading import Lock
import time

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.routing import APIRoute
from pydantic import BaseModel, ConfigDict, Field

from .idpat_deployment_readiness import load_deployment_idpat_gate_readiness
from .private_accounts import principal

MAX_READINESS_BODY_BYTES = 4096
_NO_STORE = {"Cache-Control": "private, no-store, max-age=0", "Pragma": "no-cache"}


class BoundedReadinessRoute(APIRoute):
    """Authenticate and bound the stream before FastAPI decodes JSON."""

    def get_route_handler(self):
        handler = super().get_route_handler()

        async def bounded(request: Request):
            principal(request)
            lengths = request.headers.getlist("content-length")
            declared = None
            if lengths:
                if len(lengths) != 1 or not lengths[0].isascii() or not lengths[0].isdigit():
                    raise HTTPException(400, "Invalid content length", headers=_NO_STORE)
                # Avoid parsing arbitrarily long integers.
                digits = lengths[0].lstrip("0") or "0"
                if len(digits) > 4 or int(digits) > MAX_READINESS_BODY_BYTES:
                    raise HTTPException(413, "Readiness body too large", headers=_NO_STORE)
                declared = int(digits)
            body = bytearray()
            async for chunk in request.stream():
                if len(chunk) > MAX_READINESS_BODY_BYTES - len(body):
                    raise HTTPException(413, "Readiness body too large", headers=_NO_STORE)
                body.extend(chunk)
            if declared is not None and declared != len(body):
                raise HTTPException(400, "Invalid content length", headers=_NO_STORE)
            sent = False

            async def replay():
                nonlocal sent
                if not sent:
                    sent = True
                    return {"type": "http.request", "body": bytes(body), "more_body": False}
                return await request.receive()

            return await handler(Request(request.scope, receive=replay))

        return bounded


router = APIRouter(route_class=BoundedReadinessRoute)


class ReadinessBudget:
    """Process-local shared rate and concurrency limits for artifact validation.

    Deliberately shared across authenticated subjects so rotating identities
    cannot multiply the backend's hashing workload. Other routes are unaffected.
    """

    def __init__(self, *, limit=30, window=60, clock=time.monotonic):
        self.limit = limit
        self.window = window
        self.clock = clock
        self.lock = Lock()
        self.requests = deque()
        self.active = False

    def claim(self):
        with self.lock:
            now = self.clock()
            while self.requests and self.requests[0] <= now - self.window:
                self.requests.popleft()
            if len(self.requests) >= self.limit:
                return max(1, ceil(self.requests[0] + self.window - now))
            if self.active:
                return 1
            self.requests.append(now)
            self.active = True
            return None

    def release(self):
        with self.lock:
            self.active = False


_budget = ReadinessBudget()


class IDPATGateReadinessRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision_date: date
    decision_time: str = Field(min_length=20, max_length=64)


@router.post("/v1/research/idpat/gate-readiness", dependencies=[Depends(principal)])
def idpat_gate_readiness(request: IDPATGateReadinessRequest):
    """Diagnostic only: never attaches readiness to client-provided symbol data."""
    retry_after = _budget.claim()
    if retry_after is not None:
        raise HTTPException(429, "Readiness request limit exceeded", headers={
            "Retry-After": str(retry_after),
            "Cache-Control": "private, no-store, max-age=0",
            "Pragma": "no-cache",
        })
    try:
        result = load_deployment_idpat_gate_readiness(
            decision_date=request.decision_date.isoformat(),
            decision_time=request.decision_time,
        )
    except (ValueError, TypeError, OverflowError) as exc:
        raise HTTPException(422, "Invalid decision cutoff") from exc
    finally:
        _budget.release()
    return dict(result, research_only=True, production_enabled=False,
                scope="market_wide_readiness_only", symbol_qualified=False)
