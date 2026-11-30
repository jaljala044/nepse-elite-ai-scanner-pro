"""Notification outbox, delivery adapters and preferences for portfolio alerts.

Delivery is gateway-independent: adapters read configuration from the
environment and return structured results. Missing provider credentials never
block enqueueing or testing — unconfigured adapters report
``adapter_not_configured`` and deliveries retry on a bounded schedule.
"""
from __future__ import annotations

import json
import os
import re
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from . import portfolio_service as service

CHANNELS = {"email", "sms", "push"}
MAX_ATTEMPTS = 5
_BASE_BACKOFF_SECONDS = 60


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _ensure_schema(con) -> None:
    con.executescript("""
        CREATE TABLE IF NOT EXISTS notification_preferences (
            owner TEXT NOT NULL,
            portfolio_id TEXT NOT NULL REFERENCES portfolios(id) ON DELETE CASCADE,
            channel TEXT NOT NULL CHECK(channel IN ('email','sms','push')),
            destination TEXT NOT NULL,
            enabled INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            PRIMARY KEY(owner, portfolio_id, channel, destination)
        );
        CREATE TABLE IF NOT EXISTS notification_outbox (
            id TEXT PRIMARY KEY,
            owner TEXT NOT NULL,
            portfolio_id TEXT NOT NULL,
            alert_event_id TEXT NOT NULL,
            alert_id TEXT NOT NULL,
            channel TEXT NOT NULL,
            destination TEXT NOT NULL,
            payload TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending'
                CHECK(status IN ('pending','sent','failed','dead')),
            attempts INTEGER NOT NULL DEFAULT 0,
            next_retry_at TEXT,
            last_error TEXT,
            receipt TEXT,
            created_at TEXT NOT NULL,
            sent_at TEXT,
            UNIQUE(alert_event_id, channel, destination)
        );
        CREATE INDEX IF NOT EXISTS idx_notification_outbox_pending
            ON notification_outbox(status, next_retry_at);
    """)


def _valid_destination(channel: str, destination: str) -> bool:
    value = str(destination).strip()
    if not value or len(value) > 320:
        return False
    if channel == "email":
        return re.fullmatch(r"[^@\s]{1,64}@[^@\s]{1,255}", value) is not None
    if channel == "sms":
        return re.fullmatch(r"\+?[0-9]{7,15}", value) is not None
    return re.fullmatch(r"[A-Za-z0-9_:\-.@]{1,200}", value) is not None


def set_notification_preference(owner: str, portfolio_id: str, *, channel: str,
                                destination: str, enabled: bool = True) -> dict:
    kind = str(channel).strip().lower()
    if kind not in CHANNELS:
        raise ValueError(f"channel must be one of {sorted(CHANNELS)}")
    dest = str(destination).strip()
    if not _valid_destination(kind, dest):
        raise ValueError("invalid notification destination for channel")
    now = _now().isoformat()
    with service._connect() as con:
        _ensure_schema(con)
        exists = con.execute(
            "SELECT 1 FROM portfolios WHERE id=? AND owner=? AND deleted_at IS NULL",
            (portfolio_id, owner)).fetchone()
        if exists is None:
            raise LookupError("portfolio not found")
        con.execute("""INSERT INTO notification_preferences
            (owner,portfolio_id,channel,destination,enabled,created_at,updated_at)
            VALUES (?,?,?,?,?,?,?)
            ON CONFLICT(owner,portfolio_id,channel,destination) DO UPDATE SET
            enabled=excluded.enabled,updated_at=excluded.updated_at""",
            (owner, portfolio_id, kind, dest, 1 if enabled else 0, now, now))
        row = con.execute(
            "SELECT channel,destination,enabled,created_at,updated_at "
            "FROM notification_preferences WHERE owner=? AND portfolio_id=? AND channel=? AND destination=?",
            (owner, portfolio_id, kind, dest)).fetchone()
    return {"channel": row["channel"], "destination": row["destination"],
            "enabled": bool(row["enabled"]), "created_at": row["created_at"],
            "updated_at": row["updated_at"]}


def list_notification_preferences(owner: str, portfolio_id: str) -> list[dict] | None:
    with service._connect() as con:
        _ensure_schema(con)
        exists = con.execute(
            "SELECT 1 FROM portfolios WHERE id=? AND owner=? AND deleted_at IS NULL",
            (portfolio_id, owner)).fetchone()
        if exists is None:
            return None
        rows = con.execute(
            "SELECT channel,destination,enabled,created_at,updated_at "
            "FROM notification_preferences WHERE owner=? AND portfolio_id=? "
            "ORDER BY channel,destination", (owner, portfolio_id)).fetchall()
    return [{"channel": r["channel"], "destination": r["destination"],
             "enabled": bool(r["enabled"]), "created_at": r["created_at"],
             "updated_at": r["updated_at"]} for r in rows]


def enqueue_alert_notification(con, *, owner: str, portfolio_id: str,
                               alert_event_id: str, alert_id: str,
                               alert_type: str, symbol, payload: dict) -> int:
    """Enqueue one outbox row per enabled preference for the alert's portfolio.
    Runs inside the caller's transaction; idempotent via UNIQUE constraint."""
    _ensure_schema(con)
    prefs = con.execute(
        "SELECT channel,destination FROM notification_preferences "
        "WHERE owner=? AND portfolio_id=? AND enabled=1", (owner, portfolio_id)).fetchall()
    now = _now().isoformat()
    body = json.dumps({"alert_type": alert_type, "symbol": symbol,
                       "evaluation": payload}, sort_keys=True)
    queued = 0
    for pref in prefs:
        cur = con.execute("""INSERT OR IGNORE INTO notification_outbox
            (id,owner,portfolio_id,alert_event_id,alert_id,channel,destination,
             payload,status,attempts,next_retry_at,created_at)
            VALUES (?,?,?,?,?,?,?,?,'pending',0,?,?)""",
            (str(uuid4()), owner, portfolio_id, alert_event_id, alert_id,
             pref["channel"], pref["destination"], body, now, now))
        queued += cur.rowcount
    return queued


# ---------- delivery adapters (gateway-independent) ----------

def _env_json(name: str) -> dict:
    raw = os.getenv(name, "")
    if not raw:
        return {}
    try:
        value = json.loads(raw)
        return value if isinstance(value, dict) else {}
    except ValueError:
        return {}


class _Adapter:
    channel = "abstract"

    def configured(self) -> bool:
        raise NotImplementedError

    def send(self, notification: dict) -> dict:
        raise NotImplementedError


class EmailAdapter(_Adapter):
    channel = "email"

    def configured(self) -> bool:
        cfg = _env_json("NEPSE_SMTP_CONFIG")
        return bool(cfg.get("host") and cfg.get("from_address"))

    def send(self, notification: dict) -> dict:
        if not self.configured():
            return {"ok": False, "error": "adapter_not_configured"}
        cfg = _env_json("NEPSE_SMTP_CONFIG")
        # Gateway-independent handoff: a configured deployment supplies an
        # injectable transport; without one we record a structured refusal
        # rather than pretending delivery.
        transport = cfg.get("transport")
        if transport == "log":
            return {"ok": True, "receipt": f"log:{notification['id']}",
                    "adapter": "email/log"}
        return {"ok": False, "error": "email_transport_unavailable",
                "adapter": "email"}


class SmsAdapter(_Adapter):
    channel = "sms"

    def configured(self) -> bool:
        cfg = _env_json("NEPSE_SMS_CONFIG")
        return bool(cfg.get("provider") and cfg.get("api_base"))

    def send(self, notification: dict) -> dict:
        if not self.configured():
            return {"ok": False, "error": "adapter_not_configured"}
        cfg = _env_json("NEPSE_SMS_CONFIG")
        if cfg.get("transport") == "log":
            return {"ok": True, "receipt": f"log:{notification['id']}",
                    "adapter": "sms/log"}
        return {"ok": False, "error": "sms_transport_unavailable",
                "adapter": "sms"}


class PushAdapter(_Adapter):
    channel = "push"

    def configured(self) -> bool:
        cfg = _env_json("NEPSE_PUSH_CONFIG")
        return bool(cfg.get("provider") and cfg.get("api_base"))

    def send(self, notification: dict) -> dict:
        if not self.configured():
            return {"ok": False, "error": "adapter_not_configured"}
        cfg = _env_json("NEPSE_PUSH_CONFIG")
        if cfg.get("transport") == "log":
            return {"ok": True, "receipt": f"log:{notification['id']}",
                    "adapter": "push/log"}
        return {"ok": False, "error": "push_transport_unavailable",
                "adapter": "push"}


_ADAPTERS = {"email": EmailAdapter(), "sms": SmsAdapter(), "push": PushAdapter()}


def register_adapter(channel: str, adapter) -> None:
    """Test/deployment seam: register a custom delivery adapter."""
    kind = str(channel).strip().lower()
    if kind not in CHANNELS:
        raise ValueError("unsupported channel")
    _ADAPTERS[kind] = adapter


def dispatch_pending(*, limit: int = 100, owner: str | None = None,
                     portfolio_id: str | None = None,
                     now: datetime | None = None) -> dict:
    """Attempt delivery for due outbox rows. Failed sends reschedule with
    bounded exponential backoff; exhausted rows become 'dead'. Never raises
    for individual delivery failures."""
    if limit < 1 or limit > 1000:
        raise ValueError("limit must be between 1 and 1000")
    moment = now or _now()
    sent = failed = dead = skipped = 0
    results = []
    with service._connect() as con:
        _ensure_schema(con)
        clauses = ["status='pending'", "(next_retry_at IS NULL OR next_retry_at <= ?)"]
        params: list = [moment.isoformat()]
        if owner is not None:
            clauses.append("owner=?")
            params.append(owner)
        if portfolio_id is not None:
            clauses.append("portfolio_id=?")
            params.append(portfolio_id)
        rows = con.execute(
            "SELECT * FROM notification_outbox WHERE " + " AND ".join(clauses) +
            " ORDER BY created_at,id LIMIT ?", params + [limit]).fetchall()
        for row in rows:
            adapter = _ADAPTERS.get(row["channel"])
            notification = {"id": row["id"], "channel": row["channel"],
                            "destination": row["destination"],
                            "payload": json.loads(row["payload"]),
                            "alert_event_id": row["alert_event_id"]}
            if adapter is None:
                outcome = {"ok": False, "error": "no_adapter_registered"}
            else:
                try:
                    outcome = adapter.send(notification)
                except Exception as exc:  # delivery must never crash the worker
                    outcome = {"ok": False, "error": f"adapter_exception:{type(exc).__name__}"}
            attempts = row["attempts"] + 1
            if outcome.get("ok"):
                con.execute("""UPDATE notification_outbox SET status='sent',attempts=?,
                    receipt=?,sent_at=?,last_error=NULL WHERE id=?""",
                    (attempts, str(outcome.get("receipt"))[:500],
                     moment.isoformat(), row["id"]))
                sent += 1
                results.append({"id": row["id"], "status": "sent"})
            elif attempts >= MAX_ATTEMPTS:
                con.execute("""UPDATE notification_outbox SET status='dead',attempts=?,
                    last_error=? WHERE id=?""",
                    (attempts, str(outcome.get("error"))[:500], row["id"]))
                dead += 1
                results.append({"id": row["id"], "status": "dead"})
            else:
                delay = _BASE_BACKOFF_SECONDS * (2 ** (attempts - 1))
                retry_at = (moment + timedelta(seconds=delay)).isoformat()
                con.execute("""UPDATE notification_outbox SET status='pending',attempts=?,
                    next_retry_at=?,last_error=? WHERE id=?""",
                    (attempts, retry_at, str(outcome.get("error"))[:500], row["id"]))
                failed += 1
                results.append({"id": row["id"], "status": "retry_scheduled",
                                "next_retry_at": retry_at})
    return {"processed": len(results), "sent": sent, "retry_scheduled": failed,
            "dead": dead, "skipped": skipped, "results": results,
            "note": "Unconfigured adapters report adapter_not_configured; "
                    "credentials remain an external deployment dependency."}


def outbox_status(owner: str, portfolio_id: str) -> dict | None:
    with service._connect() as con:
        _ensure_schema(con)
        exists = con.execute(
            "SELECT 1 FROM portfolios WHERE id=? AND owner=? AND deleted_at IS NULL",
            (portfolio_id, owner)).fetchone()
        if exists is None:
            return None
        rows = con.execute(
            "SELECT status, COUNT(*) AS n FROM notification_outbox "
            "WHERE owner=? AND portfolio_id=? GROUP BY status",
            (owner, portfolio_id)).fetchall()
        pending = con.execute(
            "SELECT COUNT(*) AS n FROM notification_outbox "
            "WHERE owner=? AND portfolio_id=? AND status='pending'",
            (owner, portfolio_id)).fetchone()["n"]
    return {"by_status": {r["status"]: r["n"] for r in rows},
            "pending": pending}
