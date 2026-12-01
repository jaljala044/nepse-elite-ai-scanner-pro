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
CLAIM_LEASE_SECONDS = 120
MAX_PENDING_PER_DESTINATION = 500

# Coarse lifecycle statuses. ``delivery_state`` carries the finer-grained
# A14 semantics: queued, processing, simulated, provider_accepted,
# delivered, retry_scheduled, failed, dead_lettered, cancelled.
_OUTBOX_STATUSES = "('pending','processing','sent','simulated','failed','dead','cancelled')"
_DELIVERY_STATES = ("queued", "processing", "simulated", "provider_accepted",
                    "delivered", "retry_scheduled", "failed",
                    "dead_lettered", "cancelled")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _ensure_schema(con) -> None:
    con.executescript(f"""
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
                CHECK(status IN {_OUTBOX_STATUSES}),
            delivery_state TEXT NOT NULL DEFAULT 'queued',
            attempts INTEGER NOT NULL DEFAULT 0,
            next_retry_at TEXT,
            last_error TEXT,
            receipt TEXT,
            claim_token TEXT,
            claimed_by TEXT,
            claimed_until TEXT,
            created_at TEXT NOT NULL,
            sent_at TEXT,
            UNIQUE(alert_event_id, channel, destination)
        );
        CREATE INDEX IF NOT EXISTS idx_notification_outbox_pending
            ON notification_outbox(status, next_retry_at);
        CREATE INDEX IF NOT EXISTS idx_notification_outbox_claim
            ON notification_outbox(status, claimed_until);
    """)
    _migrate_outbox(con)


def _migrate_outbox(con) -> None:
    """Upgrade pre-lease outbox tables in place; never lose queued rows."""
    row = con.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='notification_outbox'"
    ).fetchone()
    if row is None:
        return
    sql = row[0] or ""
    needs_rebuild = "'processing'" not in sql or "'simulated'" not in sql \
        or "'cancelled'" not in sql or "claim_token" not in sql \
        or "delivery_state" not in sql
    if needs_rebuild:
        con.executescript("""
            CREATE TABLE notification_outbox_new (
                id TEXT PRIMARY KEY,
                owner TEXT NOT NULL,
                portfolio_id TEXT NOT NULL,
                alert_event_id TEXT NOT NULL,
                alert_id TEXT NOT NULL,
                channel TEXT NOT NULL,
                destination TEXT NOT NULL,
                payload TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending'
                    CHECK(status IN ('pending','processing','sent','simulated','failed','dead','cancelled')),
                delivery_state TEXT NOT NULL DEFAULT 'queued',
                attempts INTEGER NOT NULL DEFAULT 0,
                next_retry_at TEXT,
                last_error TEXT,
                receipt TEXT,
                claim_token TEXT,
                claimed_by TEXT,
                claimed_until TEXT,
                created_at TEXT NOT NULL,
                sent_at TEXT,
                UNIQUE(alert_event_id, channel, destination)
            );
            INSERT INTO notification_outbox_new
                (id,owner,portfolio_id,alert_event_id,alert_id,channel,destination,
                 payload,status,delivery_state,attempts,next_retry_at,last_error,receipt,
                 created_at,sent_at)
            SELECT id,owner,portfolio_id,alert_event_id,alert_id,channel,destination,
                   payload,status,
                   CASE status WHEN 'sent' THEN 'provider_accepted'
                               WHEN 'dead' THEN 'dead_lettered'
                               WHEN 'failed' THEN 'failed'
                               ELSE 'queued' END,
                   attempts,next_retry_at,last_error,receipt,created_at,sent_at
            FROM notification_outbox;
            DROP TABLE notification_outbox;
            ALTER TABLE notification_outbox_new RENAME TO notification_outbox;
            CREATE INDEX IF NOT EXISTS idx_notification_outbox_pending
                ON notification_outbox(status, next_retry_at);
            CREATE INDEX IF NOT EXISTS idx_notification_outbox_claim
                ON notification_outbox(status, claimed_until);
        """)
        return
    # Columns may be missing individually on partially migrated tables.
    existing = {r[1] for r in con.execute("PRAGMA table_info(notification_outbox)")}
    for column, ddl in (("delivery_state", "TEXT NOT NULL DEFAULT 'queued'"),
                        ("claim_token", "TEXT"), ("claimed_by", "TEXT"),
                        ("claimed_until", "TEXT")):
        if column not in existing:
            con.execute(f"ALTER TABLE notification_outbox ADD COLUMN {column} {ddl}")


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
        if not enabled:
            # Disabled destinations must stop producing notifications:
            # cancel anything still queued or in-flight for this destination.
            con.execute("""UPDATE notification_outbox
                SET status='cancelled', delivery_state='cancelled',
                    claim_token=NULL, claimed_by=NULL, claimed_until=NULL
                WHERE owner=? AND portfolio_id=? AND channel=? AND destination=?
                  AND status IN ('pending','processing')""",
                (owner, portfolio_id, kind, dest))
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
        pending = con.execute(
            "SELECT COUNT(*) AS n FROM notification_outbox "
            "WHERE channel=? AND destination=? AND status IN ('pending','processing')",
            (pref["channel"], pref["destination"])).fetchone()["n"]
        if pending >= MAX_PENDING_PER_DESTINATION:
            continue  # abuse/rate guard: drop rather than grow unboundedly
        cur = con.execute("""INSERT OR IGNORE INTO notification_outbox
            (id,owner,portfolio_id,alert_event_id,alert_id,channel,destination,
             payload,status,delivery_state,attempts,next_retry_at,created_at)
            VALUES (?,?,?,?,?,?,?,?,'pending','queued',0,?,?)""",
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
            return {"ok": True, "simulated": True,
                    "receipt": f"simulated:{notification['id']}",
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
            return {"ok": True, "simulated": True,
                    "receipt": f"simulated:{notification['id']}",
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
            return {"ok": True, "simulated": True,
                    "receipt": f"simulated:{notification['id']}",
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


def _sanitize_error(error: Any, notification: dict) -> str:
    """Bound and sanitize provider errors; never persist destinations,
    payloads or credentials in last_error."""
    text = str(error)
    for secret in (notification.get("destination"),):
        if secret:
            text = text.replace(str(secret), "[destination]")
    return text[:500]


def dispatch_pending(*, limit: int = 100, owner: str | None = None,
                     portfolio_id: str | None = None,
                     now: datetime | None = None,
                     worker_id: str | None = None,
                     lease_seconds: int = CLAIM_LEASE_SECONDS) -> dict:
    """Claim and deliver due outbox rows with worker leases.

    Phase 1 claims rows atomically under a write lock (``BEGIN IMMEDIATE``)
    and commits before any network I/O, so no database lock is held during
    provider calls. Each claim carries a unique ``claim_token``; results are
    recorded only while the claim is still held. A worker that crashes
    mid-send leaves an expired lease that another worker reclaims —
    delivery is at-least-once; providers without idempotency support may
    observe duplicates, and ``notification['id']`` is the idempotency key
    adapters must forward.
    """
    if limit < 1 or limit > 1000:
        raise ValueError("limit must be between 1 and 1000")
    if lease_seconds < 1 or lease_seconds > 3600:
        raise ValueError("lease_seconds must be between 1 and 3600")
    moment = now or _now()
    worker = worker_id or f"worker-{uuid4().hex[:12]}"
    lease_until = (moment + timedelta(seconds=lease_seconds)).isoformat()
    moment_iso = moment.isoformat()
    sent = failed = dead = simulated = skipped = 0
    results = []

    claimed = []
    with service._connect() as con:
        _ensure_schema(con)
        con.execute("BEGIN IMMEDIATE")
        # Soft-deleted portfolios must stop producing notifications.
        con.execute("""UPDATE notification_outbox
            SET status='cancelled', delivery_state='cancelled',
                claim_token=NULL, claimed_by=NULL, claimed_until=NULL
            WHERE status IN ('pending','processing') AND NOT EXISTS (
                SELECT 1 FROM portfolios p
                WHERE p.id = notification_outbox.portfolio_id
                  AND p.owner = notification_outbox.owner
                  AND p.deleted_at IS NULL)""")
        clauses = ["""(status='pending' AND (next_retry_at IS NULL OR next_retry_at <= ?))
                      OR (status='processing' AND claimed_until IS NOT NULL AND claimed_until < ?)"""]
        params: list = [moment_iso, moment_iso]
        if owner is not None:
            clauses.append("owner=?")
            params.append(owner)
        if portfolio_id is not None:
            clauses.append("portfolio_id=?")
            params.append(portfolio_id)
        candidates = con.execute(
            "SELECT id,channel FROM notification_outbox WHERE " +
            " AND ".join(clauses) + " ORDER BY created_at,id LIMIT ?",
            params + [limit]).fetchall()
        for cand in candidates:
            token = str(uuid4())
            # Atomic claim: only one worker can flip a due row to processing.
            cur = con.execute("""UPDATE notification_outbox
                SET status='processing', delivery_state='processing',
                    claim_token=?, claimed_by=?, claimed_until=?
                WHERE id=? AND (
                    (status='pending' AND (next_retry_at IS NULL OR next_retry_at <= ?))
                    OR (status='processing' AND claimed_until IS NOT NULL AND claimed_until < ?)
                )""",
                (token, worker, lease_until, cand["id"], moment_iso, moment_iso))
            if cur.rowcount == 1:
                claimed.append({"id": cand["id"], "channel": cand["channel"],
                                "claim_token": token})
        con.commit()

    # Deliver outside any database transaction/lock.
    outcomes = []
    for item in claimed:
        with service._connect() as con:
            _ensure_schema(con)
            row = con.execute("SELECT * FROM notification_outbox WHERE id=?",
                              (item["id"],)).fetchone()
        if row is None or row["claim_token"] != item["claim_token"]:
            skipped += 1
            continue
        adapter = _ADAPTERS.get(row["channel"])
        notification = {"id": row["id"], "idempotency_key": row["id"],
                        "channel": row["channel"], "destination": row["destination"],
                        "payload": json.loads(row["payload"]),
                        "alert_event_id": row["alert_event_id"]}
        if adapter is None:
            outcome = {"ok": False, "error": "no_adapter_registered"}
        else:
            try:
                outcome = adapter.send(notification)
            except Exception as exc:  # delivery must never crash the worker
                outcome = {"ok": False,
                           "error": f"adapter_exception:{type(exc).__name__}"}
        outcomes.append((item, row, notification, outcome))

    with service._connect() as con:
        _ensure_schema(con)
        con.execute("BEGIN IMMEDIATE")
        for item, row, notification, outcome in outcomes:
            attempts = row["attempts"] + 1
            if outcome.get("ok") and outcome.get("simulated"):
                # Log/simulation transports are never reported as delivery.
                fields = ("simulated", "simulated", attempts, None,
                          None, str(outcome.get("receipt"))[:500], None)
                status = "simulated"
                simulated += 1
            elif outcome.get("ok"):
                delivered = outcome.get("delivered") is True
                fields = ("sent",
                          "delivered" if delivered else "provider_accepted",
                          attempts, None, None,
                          str(outcome.get("receipt"))[:500], moment_iso)
                status = "sent"
                sent += 1
            elif attempts >= MAX_ATTEMPTS:
                fields = ("dead", "dead_lettered", attempts, None,
                          _sanitize_error(outcome.get("error"), notification),
                          None, None)
                status = "dead"
                dead += 1
            else:
                delay = _BASE_BACKOFF_SECONDS * (2 ** (attempts - 1))
                retry_at = (moment + timedelta(seconds=delay)).isoformat()
                fields = ("pending", "retry_scheduled", attempts, retry_at,
                          _sanitize_error(outcome.get("error"), notification),
                          None, None)
                status = "retry_scheduled"
                failed += 1
            cur = con.execute("""UPDATE notification_outbox
                SET status=?, delivery_state=?, attempts=?, next_retry_at=?,
                    last_error=?, receipt=?, sent_at=?,
                    claim_token=NULL, claimed_by=NULL, claimed_until=NULL
                WHERE id=? AND claim_token=? AND status='processing'""",
                (*fields, item["id"], item["claim_token"]))
            if cur.rowcount == 1:
                results.append({"id": item["id"], "status": status})
            else:
                skipped += 1
        con.commit()
    return {"processed": len(results), "sent": sent, "simulated": simulated,
            "retry_scheduled": failed, "dead": dead, "skipped": skipped,
            "worker_id": worker, "results": results,
            "note": "Delivery is at-least-once; adapters must forward "
                    "notification.id as the provider idempotency key. "
                    "Simulated transports are reported as simulated, never "
                    "as delivered. Unconfigured adapters report "
                    "adapter_not_configured; credentials remain an external "
                    "deployment dependency."}


def cancel_pending_notifications(owner: str, portfolio_id: str) -> int:
    """Cancel queued/in-flight deliveries for a portfolio (e.g. on delete)."""
    with service._connect() as con:
        _ensure_schema(con)
        cur = con.execute("""UPDATE notification_outbox
            SET status='cancelled', delivery_state='cancelled',
                claim_token=NULL, claimed_by=NULL, claimed_until=NULL
            WHERE owner=? AND portfolio_id=? AND status IN ('pending','processing')""",
            (owner, portfolio_id))
        return cur.rowcount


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
