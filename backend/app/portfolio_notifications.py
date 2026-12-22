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
import smtplib
import socket
import urllib.request
import urllib.parse
import urllib.error
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from uuid import uuid4

from . import portfolio_service as service

CHANNELS = {"email", "sms", "push"}
MAX_ATTEMPTS = 5
_BASE_BACKOFF_SECONDS = 60
CLAIM_LEASE_SECONDS = 120
MAX_PENDING_PER_DESTINATION = 500

# Coarse lifecycle statuses. ``delivery_state`` carries the finer-grained
# A14 semantics include claimed, provider_pending and recovery_required.
_OUTBOX_STATUSES = "('pending','processing','sent','simulated','failed','dead','cancelled')"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _create_outbox(con, table):
    # Callers supply only the two fixed outbox table names.
    con.execute(f"""
        CREATE TABLE {table} (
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
            recovery_scope TEXT,
            claimed_by TEXT,
            claimed_until TEXT,
            recovery_due_at TEXT,
            created_at TEXT NOT NULL,
            sent_at TEXT,
            UNIQUE(alert_event_id, channel, destination)
        )
    """)


def _ensure_schema(con) -> None:
    """Commit an upgrade atomically without committing caller-owned writes."""
    nested = con.in_transaction
    con.execute("SAVEPOINT notification_schema" if nested else "BEGIN IMMEDIATE")
    try:
        _initialize_outbox(con)
    except BaseException:
        if nested:
            con.execute("ROLLBACK TO notification_schema")
            con.execute("RELEASE notification_schema")
        else:
            con.rollback()
        raise
    if nested:
        con.execute("RELEASE notification_schema")
    else:
        con.commit()


def _initialize_outbox(con):
    con.execute("""
        CREATE TABLE IF NOT EXISTS notification_preferences (
            owner TEXT NOT NULL,
            portfolio_id TEXT NOT NULL REFERENCES portfolios(id) ON DELETE CASCADE,
            channel TEXT NOT NULL CHECK(channel IN ('email','sms','push')),
            destination TEXT NOT NULL,
            enabled INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            PRIMARY KEY(owner, portfolio_id, channel, destination)
        )
    """)
    _migrate_outbox(con)
    con.execute("CREATE INDEX IF NOT EXISTS idx_notification_outbox_pending "
                "ON notification_outbox(status, next_retry_at)")
    con.execute("CREATE INDEX IF NOT EXISTS idx_notification_outbox_claim "
                "ON notification_outbox(status, claimed_until)")
    con.execute("CREATE INDEX IF NOT EXISTS idx_notification_outbox_owner "
                "ON notification_outbox(owner, portfolio_id, status)")


def _migrate_outbox(con) -> None:
    """Run inside the schema transaction, before creating indexes."""
    row = con.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='notification_outbox'"
    ).fetchone()
    if row is None:
        _create_outbox(con, "notification_outbox")
        return
    sql = row[0]
    existing = {r[1] for r in con.execute("PRAGMA table_info(notification_outbox)")}
    lease_columns = ("claim_token", "recovery_scope", "claimed_by", "claimed_until", "recovery_due_at")
    needs_rebuild = ("delivery_state" not in existing
                     or any(status not in sql for status in ("'processing'", "'simulated'", "'cancelled'")))
    if needs_rebuild:
        _create_outbox(con, "notification_outbox_new")
        state = "delivery_state" if "delivery_state" in existing else """CASE status
            WHEN 'sent' THEN 'provider_accepted' WHEN 'dead' THEN 'dead_lettered'
            WHEN 'failed' THEN 'failed' WHEN 'simulated' THEN 'simulated'
            WHEN 'cancelled' THEN 'cancelled' ELSE 'queued' END"""
        lease_values = ", ".join(name if name in existing else "NULL" for name in lease_columns)
        con.execute(f"""
            INSERT INTO notification_outbox_new
                (id,owner,portfolio_id,alert_event_id,alert_id,channel,destination,
                 payload,status,delivery_state,attempts,next_retry_at,last_error,receipt,
                 claim_token,recovery_scope,claimed_by,claimed_until,recovery_due_at,created_at,sent_at)
            SELECT id,owner,portfolio_id,alert_event_id,alert_id,channel,destination,
                   payload,status,
                   {state},
                   attempts,next_retry_at,last_error,receipt,{lease_values},created_at,sent_at
            FROM notification_outbox
        """)
        con.execute("DROP TABLE notification_outbox")
        con.execute("ALTER TABLE notification_outbox_new RENAME TO notification_outbox")
    else:
        for column in lease_columns:
            if column not in existing:
                con.execute(f"ALTER TABLE notification_outbox ADD COLUMN {column} TEXT")

    # Older dispatchers interpreted claimed_until as permission to resend.
    # Move scoped pending recovery to its own lease and fence prior holders.
    con.execute("""UPDATE notification_outbox
        SET recovery_due_at=COALESCE(recovery_due_at, claimed_until), claimed_until=NULL,
            claim_token=NULL, claimed_by=NULL
        WHERE status='processing' AND delivery_state='provider_pending'
            AND claimed_until IS NOT NULL""")
    # Legacy in-flight states and attempted retries cannot establish that
    # the provider rejected the request. Only the corrected protocol records
    # retry_confirmed on a definite rejection.
    con.execute("""UPDATE notification_outbox
        SET status='processing', delivery_state='recovery_required',
            claim_token=NULL, claimed_by=NULL, claimed_until=NULL, recovery_due_at=NULL
        WHERE (status='pending' AND delivery_state!='retry_confirmed'
                 AND (attempts>0 OR delivery_state='retry_scheduled'))
           OR (status='processing' AND (
                delivery_state NOT IN ('claimed','provider_pending','recovery_required')
                OR (delivery_state='claimed' AND (claimed_until IS NULL OR claim_token IS NULL))
                OR (delivery_state='provider_pending' AND recovery_due_at IS NULL)
                OR (delivery_state='recovery_required' AND (claim_token IS NOT NULL
                     OR claimed_by IS NOT NULL OR claimed_until IS NOT NULL OR recovery_due_at IS NOT NULL))))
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
    with service._session() as con:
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
                    claim_token=NULL, claimed_by=NULL, claimed_until=NULL, recovery_due_at=NULL
                WHERE owner=? AND portfolio_id=? AND channel=? AND destination=?
                  AND status IN ('pending','processing')
                  AND COALESCE(delivery_state,'') NOT IN
                      ('provider_pending','recovery_required')""",
                (owner, portfolio_id, kind, dest))
        row = con.execute(
            "SELECT channel,destination,enabled,created_at,updated_at "
            "FROM notification_preferences WHERE owner=? AND portfolio_id=? AND channel=? AND destination=?",
            (owner, portfolio_id, kind, dest)).fetchone()
    return {"channel": row["channel"], "destination": row["destination"],
            "enabled": bool(row["enabled"]), "created_at": row["created_at"],
            "updated_at": row["updated_at"]}


def list_notification_preferences(owner: str, portfolio_id: str) -> list[dict] | None:
    with service._session() as con:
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
            # Terminal recovery holds retain evidence but cannot be dispatched.
            # Keep the global active-delivery cap, including live recovery leases.
            "WHERE channel=? AND destination=? AND status IN ('pending','processing') "
            "AND NOT (status='processing' AND delivery_state='recovery_required' "
            "AND claim_token IS NULL AND claimed_until IS NULL AND recovery_due_at IS NULL)",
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


def _bounded_timeout(cfg: dict, default: int = 10) -> float:
    try:
        value = float(cfg.get("timeout_seconds", default))
    except (TypeError, ValueError):
        return float(default)
    return min(max(value, 1.0), 60.0)


class _NoProviderRedirect(urllib.request.HTTPRedirectHandler):
    """Never use a redirected request as evidence of POST submission."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _post_json(url: str, payload: dict, *, headers: dict | None = None,
               timeout: float = 10.0) -> dict:
    """Bounded JSON POST. Returns {ok, status, receipt?, error?}. Never
    raises; provider bodies are truncated and never echoed into errors."""
    if not isinstance(url, str):
        return {"ok": False, "definite_rejection": True, "error": "invalid_api_base"}
    try:
        parsed_url = urllib.parse.urlsplit(url)
        valid_url = (parsed_url.scheme in ("http", "https")
                     and bool(parsed_url.hostname))
    except ValueError:
        valid_url = False
    if not valid_url:
        return {"ok": False, "definite_rejection": True, "error": "invalid_api_base"}
    body = json.dumps(payload, sort_keys=True).encode()
    request = urllib.request.Request(url, data=body, method="POST",
                                     headers={"Content-Type": "application/json",
                                              **(headers or {})})
    try:
        with urllib.request.build_opener(_NoProviderRedirect()).open(request, timeout=timeout) as resp:
            # A successful status proves provider acceptance. The unused body
            # must not turn a 202 into an ambiguous timeout; acceptance is not
            # delivery confirmation.
            status = resp.status
    except urllib.error.HTTPError as exc:
        return {"ok": False, "definite_rejection": 400 <= exc.code < 500
                and exc.code not in (408, 409, 425), "error": f"provider_http_{exc.code}"}
    except (urllib.error.URLError, socket.timeout, TimeoutError, OSError) as exc:
        reason = getattr(exc, "reason", exc)
        return {"ok": False,
                "definite_rejection": isinstance(reason, ConnectionRefusedError),
                "error": f"provider_unreachable:{type(reason).__name__}"}
    if 200 <= status < 300:
        return {"ok": True, "receipt": f"http:{status}", "delivered": False}
    return {"ok": False, "error": f"provider_http_{status}"}


def _smtp_send(cfg: dict, notification: dict) -> dict:
    """Real SMTP submission with bounded timeout. Credentials come only from
    environment configuration and are never logged or returned."""
    host = cfg.get("host")
    try:
        port = int(cfg.get("port", 25))
    except (TypeError, ValueError):
        return {"ok": False, "definite_rejection": True, "error": "invalid_smtp_port"}
    if not (1 <= port <= 65535):
        return {"ok": False, "definite_rejection": True, "error": "invalid_smtp_port"}
    timeout = _bounded_timeout(cfg)
    msg = EmailMessage()
    msg["From"] = cfg["from_address"]
    msg["To"] = notification["destination"]
    msg["Subject"] = f"NEPSE portfolio alert: {notification['payload'].get('alert_type', 'alert')}"
    msg.set_content(json.dumps(notification["payload"], indent=2, sort_keys=True))
    sending = accepted = False
    submission_failure = None
    try:
        if cfg.get("use_ssl"):
            server = smtplib.SMTP_SSL(host, port, timeout=timeout)
        else:
            server = smtplib.SMTP(host, port, timeout=timeout)
        with server:
            if cfg.get("use_starttls") and not cfg.get("use_ssl"):
                server.starttls()
            if cfg.get("username"):
                server.login(str(cfg["username"]), str(cfg.get("password", "")))
            sending = True
            try:
                server.send_message(msg)
            except (smtplib.SMTPException, TimeoutError, OSError) as exc:
                # Capture the original submission outcome before QUIT can
                # replace the exception. Unknown outcomes remain ambiguous.
                submission_failure = {
                    "ok": False,
                    "definite_rejection": isinstance(exc, (
                        smtplib.SMTPHeloError, smtplib.SMTPRecipientsRefused,
                        smtplib.SMTPSenderRefused, smtplib.SMTPDataError,
                        smtplib.SMTPNotSupportedError)),
                    "error": f"smtp_failed:{type(exc).__name__}"}
            else:
                accepted = True
    except (smtplib.SMTPException, TimeoutError, OSError) as exc:
        if submission_failure is not None:
            return submission_failure
        if not accepted:
            return {"ok": False, "definite_rejection": not sending,
                    "error": f"smtp_failed:{type(exc).__name__}"}
    if submission_failure is not None:
        return submission_failure
    return {"ok": True, "receipt": f"smtp:{host}:{port}", "delivered": False}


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
            return {"ok": False, "definite_rejection": True, "error": "adapter_not_configured"}
        cfg = _env_json("NEPSE_SMTP_CONFIG")
        transport = cfg.get("transport", "smtp")
        if transport == "log":
            return {"ok": True, "simulated": True,
                    "receipt": f"simulated:{notification['id']}",
                    "adapter": "email/log"}
        if transport == "smtp":
            result = _smtp_send(cfg, notification)
            result["adapter"] = "email/smtp"
            return result
        return {"ok": False, "definite_rejection": True, "error": "email_transport_unavailable",
                "adapter": "email"}


class SmsAdapter(_Adapter):
    channel = "sms"

    def configured(self) -> bool:
        cfg = _env_json("NEPSE_SMS_CONFIG")
        return bool(cfg.get("provider") and cfg.get("api_base"))

    def send(self, notification: dict) -> dict:
        if not self.configured():
            return {"ok": False, "definite_rejection": True, "error": "adapter_not_configured"}
        cfg = _env_json("NEPSE_SMS_CONFIG")
        transport = cfg.get("transport", "webhook")
        if transport == "log":
            return {"ok": True, "simulated": True,
                    "receipt": f"simulated:{notification['id']}",
                    "adapter": "sms/log"}
        if transport == "webhook":
            headers = {}
            if cfg.get("api_token"):
                headers["Authorization"] = f"Bearer {cfg['api_token']}"
            result = _post_json(cfg["api_base"], {
                "channel": "sms", "destination": notification["destination"],
                "idempotency_key": notification["id"],
                "payload": notification["payload"]},
                headers=headers, timeout=_bounded_timeout(cfg))
            result["adapter"] = "sms/webhook"
            return result
        return {"ok": False, "definite_rejection": True, "error": "sms_transport_unavailable",
                "adapter": "sms"}


class PushAdapter(_Adapter):
    channel = "push"

    def configured(self) -> bool:
        cfg = _env_json("NEPSE_PUSH_CONFIG")
        return bool(cfg.get("provider") and cfg.get("api_base"))

    def send(self, notification: dict) -> dict:
        if not self.configured():
            return {"ok": False, "definite_rejection": True, "error": "adapter_not_configured"}
        cfg = _env_json("NEPSE_PUSH_CONFIG")
        transport = cfg.get("transport", "webhook")
        if transport == "log":
            return {"ok": True, "simulated": True,
                    "receipt": f"simulated:{notification['id']}",
                    "adapter": "push/log"}
        if transport == "webhook":
            headers = {}
            if cfg.get("api_token"):
                headers["Authorization"] = f"Bearer {cfg['api_token']}"
            result = _post_json(cfg["api_base"], {
                "channel": "push", "destination": notification["destination"],
                "idempotency_key": notification["id"],
                "payload": notification["payload"]},
                headers=headers, timeout=_bounded_timeout(cfg))
            result["adapter"] = "push/webhook"
            return result
        return {"ok": False, "definite_rejection": True, "error": "push_transport_unavailable",
                "adapter": "push"}


_ADAPTERS = {"email": EmailAdapter(), "sms": SmsAdapter(), "push": PushAdapter()}


def register_adapter(channel: str, adapter) -> None:
    """Register an adapter. Ambiguous outcomes may be recovered only by an
    adapter with a stable recovery_scope and recover(notification) contract.
    The scope identifies the original provider/account and deduplication domain.
    The recover method must reconcile or safely replay using idempotency_key.
    A send failure is ambiguous unless it explicitly returns
    definite_rejection=True for a confirmed rejection or a pre-send failure.
    """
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


# Only the current protocol reads recovery_due_at. Legacy dispatchers see no
# claimable lease once a send may have reached a provider.
_DUE_OUTBOX = """((status='pending' AND (next_retry_at IS NULL OR next_retry_at <= ?))
                  OR (status='processing' AND delivery_state!='recovery_required'
                      AND coalesce(recovery_due_at, claimed_until) < ?))"""


def dispatch_pending(*, limit: int = 100, owner: str | None = None,
                     portfolio_id: str | None = None,
                     now: datetime | None = None,
                     worker_id: str | None = None,
                     lease_seconds: int = CLAIM_LEASE_SECONDS) -> dict:
    """Claim and deliver due outbox rows with worker leases.

    Phase 1 claims rows atomically under a write lock (``BEGIN IMMEDIATE``)
    and commits before any network I/O, so no database lock is held during
    provider calls. Each claim carries a unique ``claim_token``; results are
    recorded only while the claim is still held. A durable provider_pending
    marker distinguishes an ambiguous send from a claim that never started.
    After the lease expires, only the original recovery scope may use the
    existing outbox idempotency key to reconcile the outcome.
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
    with service._bound_session() as (con, store):
        _ensure_schema(con)
        # This session owns any preceding portfolio schema repairs and the
        # outbox upgrade. Finish them before opening the claim transaction.
        con.commit()
        con.execute("BEGIN IMMEDIATE")
        # Soft-deleted portfolios and disabled destinations must stop ordinary
        # sends. Provider-pending recovery remains eligible for reconciliation.
        con.execute("""UPDATE notification_outbox
            SET status='cancelled', delivery_state='cancelled',
                claim_token=NULL, claimed_by=NULL, claimed_until=NULL, recovery_due_at=NULL
            WHERE status IN ('pending','processing')
              AND COALESCE(delivery_state,'') NOT IN
                  ('provider_pending','recovery_required')
              AND (NOT EXISTS (
                SELECT 1 FROM portfolios p
                WHERE p.id = notification_outbox.portfolio_id
                  AND p.owner = notification_outbox.owner
                  AND p.deleted_at IS NULL)
                OR NOT EXISTS (
                SELECT 1 FROM notification_preferences n
                WHERE n.owner = notification_outbox.owner
                  AND n.portfolio_id = notification_outbox.portfolio_id
                  AND n.channel = notification_outbox.channel
                  AND n.destination = notification_outbox.destination
                  AND n.enabled = 1))""")
        clauses = [_DUE_OUTBOX]
        params: list = [moment_iso, moment_iso]
        if owner is not None:
            clauses.append("owner=?")
            params.append(owner)
        if portfolio_id is not None:
            clauses.append("portfolio_id=?")
            params.append(portfolio_id)
        candidates = con.execute(
            "SELECT id,channel,status,delivery_state,recovery_scope,attempts FROM notification_outbox WHERE " +
            " AND ".join(clauses) + " ORDER BY created_at,id LIMIT ?",
            params + [limit]).fetchall()
        for cand in candidates:
            adapter = _ADAPTERS.get(cand["channel"])
            recover = cand["status"] == "processing" and cand["delivery_state"] != "claimed"
            scope = getattr(adapter, "recovery_scope", None)
            if not isinstance(scope, str):
                scope = None
            if recover and (cand["attempts"] >= MAX_ATTEMPTS
                            or not scope or scope != cand["recovery_scope"]
                            or not callable(getattr(adapter, "recover", None))):
                con.execute("""UPDATE notification_outbox
                    SET delivery_state='recovery_required', claimed_until=NULL,
                        recovery_due_at=NULL, claim_token=NULL, claimed_by=NULL, last_error='provider_result_unconfirmed'
                    WHERE id=?""", (cand["id"],))
                continue
            token = str(uuid4())
            # Atomic claim: only one worker can flip a due row to processing.
            cur = con.execute(f"""UPDATE notification_outbox
                SET status='processing', delivery_state=?,
                    claim_token=?, claimed_by=?, claimed_until=?, recovery_due_at=?
                WHERE id=? AND {_DUE_OUTBOX}""",
                ("provider_pending" if recover else "claimed",
                 token, worker, None if recover else lease_until, lease_until if recover else None,
                 cand["id"], moment_iso, moment_iso))
            if cur.rowcount == 1:
                claimed.append({"id": cand["id"], "claim_token": token, "adapter": adapter,
                                "recover": recover, "scope": cand["recovery_scope"] if recover else scope})
        con.commit()

    # Deliver outside any database transaction/lock.
    for item in claimed:
        adapter = item["adapter"]
        scope = item["scope"] if callable(getattr(adapter, "recover", None)) else None
        send_moment = now or _now()
        send_lease = (send_moment + timedelta(seconds=lease_seconds)).isoformat()
        with service._bound_session(expected_store=store, initialize=False) as (con, _):
            # Update authorization immediately before each send; cancellation
            # and a replacement claim both leave this row untouched.
            row = con.execute("""UPDATE notification_outbox
                SET delivery_state='provider_pending', recovery_scope=?,
                    claimed_until=NULL, recovery_due_at=?, attempts=attempts+1
                WHERE id=? AND claim_token=? AND status='processing'
                RETURNING *""",
                (scope, send_lease, item["id"], item["claim_token"])).fetchone()
        if row is None:
            skipped += 1
            continue
        notification = {"id": row["id"], "idempotency_key": row["id"],
                        "channel": row["channel"], "destination": row["destination"],
                        "payload": json.loads(row["payload"]),
                        "alert_event_id": row["alert_event_id"]}
        if adapter is None:
            outcome = {"ok": False, "definite_rejection": True, "error": "no_adapter_registered"}
        else:
            try:
                deliver = adapter.recover if item["recover"] else adapter.send
                outcome = deliver(notification)
                if not isinstance(outcome, dict):
                    outcome = {"ok": False, "error": "invalid_provider_result"}
            except Exception as exc:  # delivery must never crash the worker
                outcome = {"ok": False,
                           "error": f"adapter_exception:{type(exc).__name__}"}
        # Commit this provider result before authorizing another send.
        with service._bound_session(expected_store=store, initialize=False) as (con, _):
            # The attempt was committed before provider invocation, including
            # when a worker dies before it can record the provider result.
            attempts = row["attempts"]
            # Serialize the preference check and outcome update against disable/archive.
            con.execute("BEGIN IMMEDIATE")
            if outcome.get("ok") and outcome.get("simulated"):
                # Log/simulation transports are never reported as delivery.
                fields = ("simulated", "simulated", attempts, None,
                          None, str(outcome.get("receipt"))[:500], None)
                status = "simulated"
            elif outcome.get("ok"):
                delivered = outcome.get("delivered") is True
                fields = ("sent",
                          "delivered" if delivered else "provider_accepted",
                          attempts, None, None,
                          str(outcome.get("receipt"))[:500], moment_iso)
                status = "sent"
            elif item["recover"] or outcome.get("definite_rejection") is not True:
                # A failed lookup or safe replay still leaves delivery
                # ambiguous. Never transition it into an ordinary resend.
                retry_after = None
                status = "recovery_required"
                if scope and attempts < MAX_ATTEMPTS:
                    delay = _BASE_BACKOFF_SECONDS * (2 ** (attempts - 1))
                    retry_after = ((now or _now()) + timedelta(seconds=delay)).isoformat()
                    status = "provider_pending"
                cur = con.execute("""UPDATE notification_outbox
                    SET delivery_state=?, attempts=?, last_error='provider_result_unconfirmed',
                        recovery_due_at=?, claimed_until=NULL, claim_token=NULL, claimed_by=NULL
                    WHERE id=? AND claim_token=? AND status='processing'""",
                    (status, attempts, retry_after, item["id"], item["claim_token"]))
                if cur.rowcount:
                    results.append({"id": item["id"], "status": status})
                else:
                    skipped += 1
                continue
            elif con.execute("""SELECT 1 FROM notification_preferences n
                    JOIN portfolios p ON p.id=n.portfolio_id AND p.owner=n.owner
                    WHERE n.owner=? AND n.portfolio_id=? AND n.channel=?
                      AND n.destination=? AND n.enabled=1 AND p.deleted_at IS NULL""",
                    (row["owner"], row["portfolio_id"], row["channel"],
                     row["destination"])).fetchone() is None:
                # Definite rejection ends ambiguity. Never turn a disabled
                # destination (or archived portfolio) into an ordinary retry.
                fields = ("cancelled", "cancelled", attempts, None,
                          _sanitize_error(outcome.get("error"), notification), None, None)
                status = "cancelled"
            elif attempts >= MAX_ATTEMPTS:
                fields = ("dead", "dead_lettered", attempts, None,
                          _sanitize_error(outcome.get("error"), notification),
                          None, None)
                status = "dead"
            else:
                delay = _BASE_BACKOFF_SECONDS * (2 ** (attempts - 1))
                retry_at = (moment + timedelta(seconds=delay)).isoformat()
                fields = ("pending", "retry_confirmed", attempts, retry_at,
                          _sanitize_error(outcome.get("error"), notification),
                          None, None)
                status = "retry_scheduled"
            cur = con.execute("""UPDATE notification_outbox
                SET status=?, delivery_state=?, attempts=?, next_retry_at=?,
                    last_error=?, receipt=?, sent_at=?,
                    claim_token=NULL, claimed_by=NULL, claimed_until=NULL, recovery_due_at=NULL, recovery_scope=NULL
                WHERE id=? AND claim_token=? AND status='processing'""",
                (*fields, item["id"], item["claim_token"]))
            if cur.rowcount == 1:
                results.append({"id": item["id"], "status": status})
                simulated += status == "simulated"
                sent += status == "sent"
                dead += status == "dead"
                failed += status == "retry_scheduled"
            else:
                skipped += 1
    return _dispatch_result(results, sent, simulated, failed, dead, skipped, worker)


def _dispatch_result(results, sent, simulated, failed, dead, skipped, worker):
    return {"processed": len(results), "sent": sent, "simulated": simulated,
            "retry_scheduled": failed, "dead": dead, "skipped": skipped,
            "worker_id": worker, "results": results,
            "note": "Ambiguous sends require reconciliation using the original "
                    "provider and notification idempotency key. "
                    "Simulated transports are reported as simulated, never "
                    "as delivered. Unconfigured adapters report "
                    "adapter_not_configured; credentials remain an external "
                    "deployment dependency."}


def cancel_pending_notifications(owner: str, portfolio_id: str) -> int:
    """Cancel queued/in-flight deliveries for a portfolio (e.g. on delete)."""
    with service._session() as con:
        _ensure_schema(con)
        cur = con.execute("""UPDATE notification_outbox
            SET status='cancelled', delivery_state='cancelled',
                claim_token=NULL, claimed_by=NULL, claimed_until=NULL, recovery_due_at=NULL
            WHERE owner=? AND portfolio_id=? AND status IN ('pending','processing')
              AND COALESCE(delivery_state,'') NOT IN
                  ('provider_pending','recovery_required')""",
            (owner, portfolio_id))
        return cur.rowcount


def outbox_status(owner: str, portfolio_id: str) -> dict | None:
    with service._session() as con:
        _ensure_schema(con)
        exists = con.execute(
            "SELECT 1 FROM portfolios WHERE id=? AND owner=? AND deleted_at IS NULL",
            (portfolio_id, owner)).fetchone()
        if exists is None:
            return None
        rows = con.execute(
            "SELECT status, COUNT(*) AS n, "
            "SUM(delivery_state='recovery_required') AS recovery_required "
            "FROM notification_outbox WHERE owner=? AND portfolio_id=? GROUP BY status",
            (owner, portfolio_id)).fetchall()
        recovery_required = sum(r["recovery_required"] for r in rows)
        pending = next((r["n"] for r in rows if r["status"] == "pending"), 0)
    return {"by_status": {r["status"]: r["n"] for r in rows},
            "pending": pending, "recovery_required": recovery_required}
