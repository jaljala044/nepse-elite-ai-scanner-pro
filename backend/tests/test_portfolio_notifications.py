import json
import os
import socket
import threading
import unittest
import urllib.request
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest.mock import patch

from tests.private_store_fixtures import private_temp_directory
from app import portfolio_service as service
from app.private_paths import PrivatePathError
from app import portfolio_analytics as analytics
from app import portfolio_notifications as notifications


class _OkAdapter:
    channel = "email"

    def __init__(self):
        self.sent = []

    def configured(self):
        return True

    def send(self, notification):
        self.sent.append(notification)
        return {"ok": True, "receipt": "synthetic-1"}


class _FailAdapter:
    channel = "sms"

    def send(self, notification):
        return {"ok": False, "definite_rejection": True, "error": "provider_down"}


class PortfolioNotificationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = private_temp_directory()
        os.environ["NEPSE_PORTFOLIO_DB"] = str(Path(self.tmp.name) / "p.sqlite3")
        for var in ("NEPSE_SMTP_CONFIG", "NEPSE_SMS_CONFIG", "NEPSE_PUSH_CONFIG"):
            os.environ.pop(var, None)
        self.owner = "owner-n"
        self.p = service.create_portfolio(self.owner, "N")
        self.pid = self.p["id"]
        service.add_transaction(self.owner, self.pid, symbol="NABIL", side="BUY",
                                quantity=10, price="100", fees="0",
                                trade_date="2026-01-01")
        notifications._ADAPTERS.clear()
        notifications._ADAPTERS.update({"email": notifications.EmailAdapter(),
                                       "sms": notifications.SmsAdapter(),
                                       "push": notifications.PushAdapter()})

    def tearDown(self):
        os.environ["NEPSE_PORTFOLIO_DB"] = ""
        self.tmp.cleanup()

    def _trigger(self):
        analytics.create_alert(self.owner, self.pid, alert_type="data_staleness",
                               params={"max_age_days": 1})
        return analytics.evaluate_alerts(self.owner, self.pid, as_of="2026-11-30")

    def test_preferences_validation_and_isolation(self):
        with self.assertRaises(ValueError):
            notifications.set_notification_preference(
                self.owner, self.pid, channel="carrier_pigeon",
                destination="x")
        with self.assertRaises(ValueError):
            notifications.set_notification_preference(
                self.owner, self.pid, channel="email", destination="not-an-email")
        pref = notifications.set_notification_preference(
            self.owner, self.pid, channel="email", destination="a@example.com")
        self.assertTrue(pref["enabled"])
        prefs = notifications.list_notification_preferences(self.owner, self.pid)
        self.assertEqual(len(prefs), 1)
        self.assertIsNone(notifications.list_notification_preferences("other", self.pid))
        with self.assertRaises(LookupError):
            notifications.set_notification_preference(
                "other", self.pid, channel="sms", destination="+9779812345678")

    def test_trigger_enqueues_and_dispatch_with_unconfigured_adapter(self):
        notifications.set_notification_preference(
            self.owner, self.pid, channel="email", destination="a@example.com")
        result = self._trigger()
        self.assertEqual(result["results"][0]["status"], "triggered")
        status = notifications.outbox_status(self.owner, self.pid)
        self.assertEqual(status["pending"], 1)
        # unconfigured adapter -> retry scheduled, never sent
        dispatch = notifications.dispatch_pending(owner=self.owner)
        self.assertEqual(dispatch["retry_scheduled"], 1)
        status = notifications.outbox_status(self.owner, self.pid)
        self.assertEqual(status["pending"], 1)

    def test_dispatch_with_synthetic_adapter_and_dedupe(self):
        notifications.register_adapter("email", _OkAdapter())
        notifications.set_notification_preference(
            self.owner, self.pid, channel="email", destination="a@example.com")
        notifications.set_notification_preference(
            self.owner, self.pid, channel="email", destination="b@example.com")
        self._trigger()
        dispatch = notifications.dispatch_pending(owner=self.owner)
        self.assertEqual(dispatch["sent"], 2)
        status = notifications.outbox_status(self.owner, self.pid)
        self.assertEqual(status["by_status"].get("sent"), 2)
        # re-dispatch sends nothing new
        again = notifications.dispatch_pending(owner=self.owner)
        self.assertEqual(again["processed"], 0)

    def test_retry_backoff_and_dead_letter(self):
        notifications.register_adapter("sms", _FailAdapter())
        notifications.set_notification_preference(
            self.owner, self.pid, channel="sms", destination="+9779812345678")
        self._trigger()
        t0 = datetime.now(timezone.utc)
        for i in range(5):
            notifications.dispatch_pending(owner=self.owner, now=t0)
            t0 = t0 + timedelta(hours=1)
        status = notifications.outbox_status(self.owner, self.pid)
        self.assertEqual(status["by_status"].get("dead"), 1)

    def test_recovery_holds_do_not_consume_active_destination_capacity(self):
        destination = "shared@example.com"
        other = service.create_portfolio("other-owner", "Other")["id"]
        for owner, pid in ((self.owner, self.pid), ("other-owner", other)):
            notifications.set_notification_preference(
                owner, pid, channel="email", destination=destination)

        def enqueue(con, owner, pid, key):
            return notifications.enqueue_alert_notification(
                con, owner=owner, portfolio_id=pid,
                alert_event_id=key, alert_id="al", alert_type="data_staleness",
                symbol=None, payload={})

        with patch.object(notifications, "MAX_PENDING_PER_DESTINATION", 2):
            with service._session() as con:
                self.assertEqual(enqueue(con, self.owner, self.pid, "held-1"), 1)
                self.assertEqual(enqueue(con, self.owner, self.pid, "held-2"), 1)
                self.assertEqual(enqueue(con, "other-owner", other, "full"), 0)
                con.execute("""UPDATE notification_outbox
                    SET status='processing', delivery_state='recovery_required',
                        attempts=1, claim_token=NULL, claimed_by=NULL,
                        claimed_until=NULL, recovery_due_at=NULL""")
                self.assertEqual(enqueue(con, "other-owner", other, "fresh-1"), 1)
                self.assertEqual(enqueue(con, self.owner, self.pid, "fresh-2"), 1)
                self.assertEqual(enqueue(con, "other-owner", other, "still-full"), 0)
                # A live provider recovery still consumes the active quota.
                con.execute("""UPDATE notification_outbox
                    SET status='processing', delivery_state='provider_pending',
                        recovery_due_at=?, attempts=1, recovery_scope='test'
                    WHERE alert_event_id='fresh-1'""",
                    ((datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(),))
                self.assertEqual(enqueue(con, "other-owner", other, "live-full"), 0)
            adapter = _OkAdapter()
            notifications.register_adapter("email", adapter)
            result = notifications.dispatch_pending(owner=self.owner)
            self.assertEqual(result["sent"], 1)
            self.assertEqual(len(adapter.sent), 1)
            with service._session() as con:
                rows = con.execute("""SELECT alert_event_id,delivery_state,attempts
                    FROM notification_outbox WHERE alert_event_id LIKE 'held-%'
                    ORDER BY alert_event_id""").fetchall()
                self.assertEqual([tuple(row) for row in rows], [
                    ("held-1", "recovery_required", 1),
                    ("held-2", "recovery_required", 1)])

    def test_duplicate_enqueue_is_idempotent(self):
        notifications.set_notification_preference(
            self.owner, self.pid, channel="email", destination="a@example.com")
        alert = analytics.create_alert(self.owner, self.pid,
                                       alert_type="data_staleness",
                                       params={"max_age_days": 1})
        analytics.evaluate_alerts(self.owner, self.pid, as_of="2026-11-30")
        analytics.evaluate_alerts(self.owner, self.pid, as_of="2026-11-30")
        status = notifications.outbox_status(self.owner, self.pid)
        self.assertEqual(status["pending"], 2)  # two distinct events

    def _enqueue_one(self):
        notifications.set_notification_preference(
            self.owner, self.pid, channel="email", destination="a@example.com")
        with service._connect() as con:
            notifications.enqueue_alert_notification(
                con, owner=self.owner, portfolio_id=self.pid,
                alert_event_id="evt-1", alert_id="al-1",
                alert_type="data_staleness", symbol=None, payload={})

    def test_concurrent_workers_claim_each_row_once(self):
        self._enqueue_one()
        adapter = _OkAdapter()
        notifications.register_adapter("email", adapter)
        first = notifications.dispatch_pending(owner=self.owner,
                                                worker_id="w1")
        second = notifications.dispatch_pending(owner=self.owner,
                                                 worker_id="w2")
        self.assertEqual(first["sent"], 1)
        self.assertEqual(second["processed"], 0)
        self.assertEqual(len(adapter.sent), 1)  # exactly-once claim

    def test_expired_lease_is_reclaimed_after_worker_crash(self):
        self._enqueue_one()
        adapter = _OkAdapter()
        notifications.register_adapter("email", adapter)
        # Simulate a crashed worker: row stuck in processing with an
        # already-expired lease.
        with service._connect() as con:
            con.execute("""UPDATE notification_outbox
                SET status='processing', claim_token='dead-worker',
                    claimed_by='w-crashed', claimed_until='2000-01-01T00:00:00+00:00',
                    delivery_state='claimed' WHERE id=(
                    SELECT id FROM notification_outbox LIMIT 1)""")
        dispatch = notifications.dispatch_pending(owner=self.owner)
        self.assertEqual(dispatch["sent"], 1)
        self.assertEqual(len(adapter.sent), 1)

    def test_provider_result_recovers_with_original_key_after_store_refusal(self):
        self._enqueue_one()
        original = Path(os.environ["NEPSE_PORTFOLIO_DB"])
        alias = original.with_suffix(".alias")
        first = datetime.now(timezone.utc) + timedelta(seconds=1)

        class RecoveringAdapter(_OkAdapter):
            recovery_scope = "synthetic/account-1"

            def send(self, notification):
                result = super().send(notification)
                os.link(original, alias)
                return result

            def recover(self, notification):
                recovered.append(notification["idempotency_key"])
                return {"ok": True, "receipt": "existing-provider-receipt"}

        recovered = []
        adapter = RecoveringAdapter()
        notifications.register_adapter("email", adapter)
        try:
            with self.assertRaisesRegex(PrivatePathError, "exactly one hard link"):
                notifications.dispatch_pending(owner=self.owner, now=first)
            with self.assertRaises(PrivatePathError):
                notifications.dispatch_pending(owner=self.owner, now=first + timedelta(minutes=3))
        finally:
            alias.unlink(missing_ok=True)
        # A new worker/adapter instance shares the original provider domain.
        notifications.register_adapter("email", RecoveringAdapter())
        outcome = notifications.dispatch_pending(owner=self.owner, now=first + timedelta(minutes=3))
        self.assertEqual(outcome["sent"], 1)
        self.assertEqual(recovered, [adapter.sent[0]["idempotency_key"]])
        with service._session() as con:
            row = con.execute("SELECT receipt, delivery_state FROM notification_outbox").fetchone()
        self.assertEqual(tuple(row), ("existing-provider-receipt", "provider_accepted"))

    def test_unverified_provider_scope_and_legacy_claim_are_held(self):
        self._enqueue_one()
        adapter = _OkAdapter()
        notifications.register_adapter("email", adapter)
        with service._session() as con:
            con.execute("""UPDATE notification_outbox SET status='processing',
                delivery_state='processing', claim_token='legacy-worker',
                claimed_until='2000-01-01T00:00:00+00:00'""")
        outcome = notifications.dispatch_pending(owner=self.owner)
        self.assertEqual(outcome["processed"], 0)
        self.assertEqual(adapter.sent, [])
        self.assertEqual(notifications.outbox_status(self.owner, self.pid)["recovery_required"], 1)

    def test_scoped_dispatch_leaves_other_owners_pending(self):
        self._enqueue_one()
        other_pid = service.create_portfolio("other", "other")["id"]
        notifications.set_notification_preference(
            "other", other_pid, channel="email", destination="other@example.com")
        with service._session() as con:
            notifications.enqueue_alert_notification(
                con, owner="other", portfolio_id=other_pid,
                alert_event_id="evt-other", alert_id="al-other",
                alert_type="data_staleness", symbol=None, payload={})
        adapter = _OkAdapter()
        notifications.register_adapter("email", adapter)
        outcome = notifications.dispatch_pending(owner=self.owner, portfolio_id=self.pid)
        self.assertEqual(outcome["sent"], 1)
        self.assertEqual([r["destination"] for r in adapter.sent], ["a@example.com"])
        self.assertEqual(notifications.outbox_status("other", other_pid)["pending"], 1)

    def test_first_send_timeout_recovers_with_same_scope_and_key(self):
        self._enqueue_one()
        now = datetime.now(timezone.utc) + timedelta(seconds=1)
        sent, recovered = [], []

        class Adapter:
            recovery_scope = "synthetic/original"

            def send(self, notification):
                sent.append(notification["idempotency_key"])
                raise TimeoutError()

            def recover(self, notification):
                recovered.append(notification["idempotency_key"])
                if len(recovered) == 1:
                    return {"ok": False, "definite_rejection": True}
                return {"ok": True, "receipt": "confirmed"}

        notifications.register_adapter("email", Adapter())
        result = notifications.dispatch_pending(now=now)
        self.assertEqual(result["results"], [{"id": sent[0], "status": "provider_pending"}])
        with service._session() as con:
            row = con.execute("""SELECT recovery_scope, claim_token, claimed_by, claimed_until
                                  FROM notification_outbox""").fetchone()
            self.assertEqual(tuple(row), ("synthetic/original", None, None, None))
            # Both pre-recovery and first-recovery dispatchers use this lease.
            self.assertIsNone(con.execute("""SELECT id FROM notification_outbox WHERE
                 status='pending' OR (status='processing' AND claimed_until < ?)""",
                 ((now + timedelta(days=1)).isoformat(),)).fetchone())
        second = notifications.dispatch_pending(now=now + timedelta(minutes=2))
        self.assertEqual(second["results"][0]["status"], "provider_pending")
        third = notifications.dispatch_pending(now=now + timedelta(minutes=5))
        self.assertEqual(third["sent"], 1)
        self.assertEqual(recovered, sent * 2)

    def test_smtp_helo_rejection_is_retryable(self):
        import smtplib
        from unittest.mock import MagicMock

        server = MagicMock()
        server.__enter__.return_value = server
        server.send_message.side_effect = smtplib.SMTPHeloError(501, b"helo rejected")
        with patch.object(notifications.smtplib, "SMTP", return_value=server):
            result = notifications._smtp_send(
                {"host": "localhost", "from_address": "sender@example.com"},
                {"destination": "a@example.com", "payload": {}})
        self.assertFalse(result["ok"])
        self.assertTrue(result["definite_rejection"])

    def test_recovery_budget_survives_worker_interruptions(self):
        self._enqueue_one()
        now = datetime.now(timezone.utc) + timedelta(seconds=1)
        keys = []

        class WorkerInterrupted(BaseException):
            pass

        class Adapter:
            recovery_scope = "synthetic/crash-budget"

            def send(self, notification):
                keys.append(notification["idempotency_key"])
                raise WorkerInterrupted()

            def recover(self, notification):
                keys.append(notification["idempotency_key"])
                raise WorkerInterrupted()

        notifications.register_adapter("email", Adapter())
        for attempt in range(1, notifications.MAX_ATTEMPTS + 1):
            with self.assertRaises(WorkerInterrupted):
                notifications.dispatch_pending(now=now)
            with service._session() as con:
                row = con.execute("SELECT attempts,delivery_state FROM notification_outbox").fetchone()
            self.assertEqual(tuple(row), (attempt, "provider_pending"))
            now += timedelta(hours=1)
        result = notifications.dispatch_pending(now=now)
        self.assertEqual(result["processed"], 0)
        self.assertEqual(len(keys), notifications.MAX_ATTEMPTS)
        self.assertEqual(len(set(keys)), 1)
        self.assertEqual(notifications.outbox_status(self.owner, self.pid)["recovery_required"], 1)

    def test_recovery_hold_fences_stale_worker_and_preserves_provider_scope(self):
        self._enqueue_one()
        now = datetime.now(timezone.utc) + timedelta(seconds=1)
        wrong_scope = _OkAdapter()
        wrong_scope.recovery_scope = "synthetic/other"
        wrong_scope.recover = wrong_scope.send

        class Adapter:
            recovery_scope = "synthetic/original"

            def send(self, notification):
                notifications.register_adapter("email", wrong_scope)
                notifications.dispatch_pending(now=now + timedelta(minutes=3))
                return {"ok": True, "receipt": "stale"}

            def recover(self, notification):
                raise AssertionError("scope must match")

        notifications.register_adapter("email", Adapter())
        self.assertEqual(notifications.dispatch_pending(now=now)["skipped"], 1)
        with service._session() as con:
            row = con.execute("""SELECT delivery_state,recovery_scope,claim_token,claimed_by,receipt
                                 FROM notification_outbox""").fetchone()
        self.assertEqual(tuple(row), ("recovery_required", "synthetic/original", None, None, None))
        self.assertEqual(wrong_scope.sent, [])

    def test_migration_moves_first_protocol_leases_out_of_legacy_dispatch(self):
        self._enqueue_one()
        now = datetime.now(timezone.utc)
        legacy_due = (now + timedelta(hours=1)).isoformat()
        with service._session() as con:
            con.execute("""UPDATE notification_outbox SET status='processing',
                delivery_state='provider_pending', recovery_scope='original',
                claimed_until=?, claim_token='legacy-token', claimed_by='legacy-worker'""",
                (legacy_due,))
        self.assertEqual(notifications.dispatch_pending(now=now)["processed"], 0)
        with service._session() as con:
            row = con.execute("""SELECT recovery_due_at,claimed_until,claim_token,claimed_by,recovery_scope
                                 FROM notification_outbox""").fetchone()
        self.assertEqual(tuple(row), (legacy_due, None, None, None, "original"))

    def test_each_provider_result_is_committed_before_next_send(self):
        self._enqueue_one()
        with service._session() as con:
            notifications.enqueue_alert_notification(
                con, owner=self.owner, portfolio_id=self.pid,
                alert_event_id="evt-2", alert_id="al-1",
                alert_type="data_staleness", symbol=None, payload={})
        original = Path(os.environ["NEPSE_PORTFOLIO_DB"])
        alias = original.with_suffix(".alias")
        self.addCleanup(alias.unlink, missing_ok=True)
        ids = []

        class Adapter:
            def send(self, notification):
                if ids:
                    os.link(original, alias)
                ids.append(notification["id"])
                return {"ok": True, "receipt": "confirmed"}

        notifications.register_adapter("email", Adapter())
        with self.assertRaises(PrivatePathError):
            notifications.dispatch_pending()
        alias.unlink()
        with service._session() as con:
            states = dict(con.execute("SELECT id,delivery_state FROM notification_outbox"))
        self.assertEqual(len(ids), 2)
        self.assertEqual([states[key] for key in ids], ["provider_accepted", "provider_pending"])

    def test_active_lease_is_not_stolen(self):
        self._enqueue_one()
        future = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
        with service._connect() as con:
            con.execute("""UPDATE notification_outbox
                SET status='processing', claim_token='live-worker',
                    claimed_by='w-live', claimed_until=?,
                    delivery_state='processing' WHERE id=(
                    SELECT id FROM notification_outbox LIMIT 1)""", (future,))
        dispatch = notifications.dispatch_pending(owner=self.owner)
        self.assertEqual(dispatch["processed"], 0)

    def test_simulated_transport_never_reported_as_sent(self):
        os.environ["NEPSE_SMTP_CONFIG"] = json.dumps(
            {"host": "smtp.example", "from_address": "a@example.com",
             "transport": "log"})
        try:
            notifications._ADAPTERS["email"] = notifications.EmailAdapter()
            self._enqueue_one()
            dispatch = notifications.dispatch_pending(owner=self.owner)
            self.assertEqual(dispatch["simulated"], 1)
            self.assertEqual(dispatch["sent"], 0)
            status = notifications.outbox_status(self.owner, self.pid)
            self.assertEqual(status["by_status"].get("simulated"), 1)
            self.assertIsNone(status["by_status"].get("sent"))
        finally:
            os.environ.pop("NEPSE_SMTP_CONFIG", None)

    def test_disable_preference_cancels_pending_notifications(self):
        notifications.set_notification_preference(
            self.owner, self.pid, channel="email", destination="a@example.com")
        self._enqueue_one()
        notifications.set_notification_preference(
            self.owner, self.pid, channel="email", destination="a@example.com",
            enabled=False)
        status = notifications.outbox_status(self.owner, self.pid)
        self.assertEqual(status["by_status"].get("cancelled"), 1)
        dispatch = notifications.dispatch_pending(owner=self.owner)
        self.assertEqual(dispatch["processed"], 0)

    def test_deleted_portfolio_cancels_pending_on_dispatch(self):
        notifications.register_adapter("email", _OkAdapter())
        self._enqueue_one()
        service.delete_portfolio(self.owner, self.pid)
        dispatch = notifications.dispatch_pending()
        self.assertEqual(dispatch["processed"], 0)
        # Row is cancelled, not delivered.
        with service._connect() as con:
            row = con.execute("SELECT status FROM notification_outbox").fetchone()
        self.assertEqual(row["status"], "cancelled")

    def test_provider_error_never_leaks_destination(self):
        class _LeakyAdapter:
            channel = "email"
            def send(self, notification):
                return {"ok": False, "definite_rejection": True,
                        "error": f"smtp rejected {notification['destination']}"}
        notifications.register_adapter("email", _LeakyAdapter())
        self._enqueue_one()
        notifications.dispatch_pending(owner=self.owner)
        with service._connect() as con:
            row = con.execute(
                "SELECT last_error FROM notification_outbox").fetchone()
        self.assertIsNotNone(row["last_error"])
        self.assertNotIn("a@example.com", row["last_error"])


class _SmtpStub:
    """Minimal SMTP server for transport verification (no real delivery)."""

    def __init__(self):
        self.sock = socket.socket()
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(1)
        self.port = self.sock.getsockname()[1]
        self.received = b""
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()

    def _serve(self):
        conn = None
        try:
            conn, _ = self.sock.accept()
            conn.settimeout(10)
            conn.sendall(b"220 stub ESMTP\r\n")
            buf = b""
            data_mode = False
            while True:
                chunk = conn.recv(4096)
                if not chunk:
                    break
                buf += chunk
                while True:
                    if data_mode:
                        idx = buf.find(b"\r\n.\r\n")
                        if idx < 0:
                            break
                        self.received += buf[:idx]
                        buf = buf[idx + 5:]
                        data_mode = False
                        conn.sendall(b"250 OK\r\n")
                        continue
                    line, sep, rest = buf.partition(b"\r\n")
                    if not sep:
                        break
                    buf = rest
                    cmd = line.split(b" ", 1)[0].upper()
                    if cmd in (b"EHLO", b"HELO"):
                        conn.sendall(b"250-stub\r\n250 OK\r\n")
                    elif cmd == b"DATA":
                        conn.sendall(b"354 End data\r\n")
                        data_mode = True
                    elif cmd == b"QUIT":
                        conn.sendall(b"221 Bye\r\n")
                        return
                    else:
                        conn.sendall(b"250 OK\r\n")
        except OSError:
            pass
        finally:
            if conn is not None:
                conn.close()

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass


class _WebhookHandler(BaseHTTPRequestHandler):
    requests = []
    status = 200

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(length)
        type(self).requests.append({
            "path": self.path,
            "authorization": self.headers.get("Authorization"),
            "body": body.decode()})
        self.send_response(type(self).status)
        self.end_headers()

    def log_message(self, *args):
        pass


class _WebhookServer:
    def __init__(self, status=200):
        _WebhookHandler.requests = []
        _WebhookHandler.status = status
        self.httpd = HTTPServer(("127.0.0.1", 0), _WebhookHandler)
        self.port = self.httpd.server_address[1]
        self._thread = threading.Thread(target=self.httpd.serve_forever,
                                        daemon=True)
        self._thread.start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


class RealTransportTests(unittest.TestCase):
    """Part E: verify actual SMTP/webhook transports against controlled
    local test servers — not merely log adapters."""

    def setUp(self):
        self.tmp = private_temp_directory()
        os.environ["NEPSE_PORTFOLIO_DB"] = str(Path(self.tmp.name) / "p.sqlite3")
        self.owner = "owner-t"
        self.p = service.create_portfolio(self.owner, "T")
        self.pid = self.p["id"]
        notifications._ADAPTERS.clear()
        notifications._ADAPTERS.update({"email": notifications.EmailAdapter(),
                                       "sms": notifications.SmsAdapter(),
                                       "push": notifications.PushAdapter()})

    def tearDown(self):
        for var in ("NEPSE_SMTP_CONFIG", "NEPSE_SMS_CONFIG", "NEPSE_PUSH_CONFIG"):
            os.environ.pop(var, None)
        os.environ["NEPSE_PORTFOLIO_DB"] = ""
        self.tmp.cleanup()

    def _enqueue(self, channel="email", destination="a@example.com"):
        notifications.set_notification_preference(
            self.owner, self.pid, channel=channel, destination=destination)
        with service._connect() as con:
            notifications.enqueue_alert_notification(
                con, owner=self.owner, portfolio_id=self.pid,
                alert_event_id="evt-t", alert_id="al-t",
                alert_type="data_staleness", symbol=None, payload={})

    def test_smtp_transport_delivers_to_test_server(self):
        stub = _SmtpStub()
        try:
            os.environ["NEPSE_SMTP_CONFIG"] = json.dumps({
                "host": "127.0.0.1", "port": stub.port,
                "from_address": "bot@example.com", "transport": "smtp"})
            self._enqueue()
            # The local SMTP exchange should not depend on runner hostname DNS.
            with patch.object(socket, "getfqdn", return_value="smtp-client.test"):
                dispatch = notifications.dispatch_pending(owner=self.owner)
            self.assertEqual(dispatch["sent"], 1)
            self.assertIn(b"To: a@example.com", stub.received)
            self.assertIn(b"Subject:", stub.received)
            status = notifications.outbox_status(self.owner, self.pid)
            self.assertEqual(status["by_status"].get("sent"), 1)
        finally:
            stub.close()

    def test_smtp_provider_failure_retries_then_dead_letters(self):
        # Nothing listens on this port -> connection refused.
        os.environ["NEPSE_SMTP_CONFIG"] = json.dumps({
            "host": "127.0.0.1", "port": 1,
            "from_address": "bot@example.com", "transport": "smtp",
            "timeout_seconds": 2})
        self._enqueue()
        t0 = datetime.now(timezone.utc)
        for _ in range(5):
            notifications.dispatch_pending(owner=self.owner, now=t0)
            t0 += timedelta(hours=1)
        status = notifications.outbox_status(self.owner, self.pid)
        self.assertEqual(status["by_status"].get("dead"), 1)

    def test_webhook_transport_posts_idempotency_key(self):
        server = _WebhookServer(status=200)
        try:
            os.environ["NEPSE_SMS_CONFIG"] = json.dumps({
                "provider": "test", "api_base": f"http://127.0.0.1:{server.port}/sms",
                "transport": "webhook", "api_token": "secret-token"})
            self._enqueue(channel="sms", destination="+9779812345678")
            dispatch = notifications.dispatch_pending(owner=self.owner)
            self.assertEqual(dispatch["sent"], 1)
            self.assertEqual(len(_WebhookHandler.requests), 1)
            req = _WebhookHandler.requests[0]
            self.assertEqual(req["path"], "/sms")
            self.assertEqual(req["authorization"], "Bearer secret-token")
            body = json.loads(req["body"])
            self.assertEqual(body["channel"], "sms")
            self.assertEqual(body["destination"], "+9779812345678")
            self.assertTrue(body["idempotency_key"])
        finally:
            server.close()

    def test_webhook_definite_rejection_schedules_retry(self):
        server = _WebhookServer(status=429)
        try:
            os.environ["NEPSE_PUSH_CONFIG"] = json.dumps({
                "provider": "test", "api_base": f"http://127.0.0.1:{server.port}/push",
                "transport": "webhook"})
            self._enqueue(channel="push", destination="device-token-1")
            dispatch = notifications.dispatch_pending(owner=self.owner)
            self.assertEqual(dispatch["retry_scheduled"], 1)
            self.assertEqual(dispatch["sent"], 0)
        finally:
            server.close()



class ProviderSubmissionBoundaryTests(unittest.TestCase):
    def test_redirect_never_follows_or_authorizes_retry(self):
        calls = []

        class RedirectHandler(BaseHTTPRequestHandler):
            def do_POST(self):
                calls.append(("POST", self.path))
                self.send_response(303)
                self.send_header("Location", "/receipt")
                self.end_headers()

            def do_GET(self):
                calls.append(("GET", self.path))
                self.send_response(404)
                self.end_headers()

            def log_message(self, *args):
                pass

        with HTTPServer(("127.0.0.1", 0), RedirectHandler) as server:
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                result = notifications._post_json(
                    f"http://127.0.0.1:{server.server_port}/submit", {})
                self.assertFalse(result["ok"])
                self.assertFalse(result["definite_rejection"])
                self.assertEqual(calls, [("POST", "/submit")])
            finally:
                server.shutdown()
                worker.join(timeout=5)

    def test_connection_refusal_distinguished_from_timeout(self):
        from unittest.mock import MagicMock
        import urllib.error
        opener = MagicMock()
        for reason, expected in ((ConnectionRefusedError(), True),
                                 (TimeoutError(), False)):
            opener.open.side_effect = urllib.error.URLError(reason)
            with patch.object(notifications.urllib.request, "build_opener",
                              return_value=opener):
                result = notifications._post_json("http://example.invalid", {})
            self.assertFalse(result["ok"])
            self.assertIs(result["definite_rejection"], expected)

    def test_smtp_submission_outcome_survives_cleanup_failure(self):
        import smtplib
        from unittest.mock import MagicMock
        cfg = {"host": "example.invalid", "from_address": "a@example.invalid"}
        notification = {"destination": "b@example.invalid", "payload": {}}
        for error, expected in (
            (smtplib.SMTPRecipientsRefused({"b@example.invalid": (450, b"no")}), True),
            (smtplib.SMTPNotSupportedError("SMTPUTF8 unsupported"), True),
            (TimeoutError(), False),
        ):
            with self.subTest(error=type(error).__name__):
                server = MagicMock()
                server.__enter__.return_value = server
                server.__exit__.side_effect = smtplib.SMTPResponseException(421, b"quit failed")
                server.send_message.side_effect = error
                with patch.object(notifications.smtplib, "SMTP", return_value=server):
                    result = notifications._smtp_send(cfg, notification)
                self.assertFalse(result["ok"])
                self.assertIs(result["definite_rejection"], expected)
                self.assertEqual(result["error"], "smtp_failed:" + type(error).__name__)


    def test_cancellation_preserves_ambiguous_provider_outcomes(self):
        destinations = ("pending@example.com", "held@example.com", "claimed@example.com")
        for destination in destinations:
            notifications.set_notification_preference(
                self.owner, self.pid, channel="email", destination=destination)
        with service._session() as con:
            notifications.enqueue_alert_notification(
                con, owner=self.owner, portfolio_id=self.pid,
                alert_event_id="cancel-recovery", alert_id="al-cancel",
                alert_type="data_staleness", symbol=None, payload={})
            future = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
            con.execute("""UPDATE notification_outbox
                SET status='processing', delivery_state=CASE destination
                    WHEN 'pending@example.com' THEN 'provider_pending'
                    WHEN 'held@example.com' THEN 'recovery_required'
                    ELSE 'claimed' END,
                    recovery_due_at=CASE WHEN destination='pending@example.com' THEN ? END,
                    claimed_until=CASE WHEN destination='claimed@example.com' THEN ? END,
                    claim_token=CASE WHEN destination='claimed@example.com' THEN 'worker-token' END,
                    claimed_by=CASE WHEN destination='claimed@example.com' THEN 'worker' END
                WHERE portfolio_id=?""", (future, future, self.pid))

        for destination in destinations:
            notifications.set_notification_preference(
                self.owner, self.pid, channel="email",
                destination=destination, enabled=False)

        with service._session() as con:
            rows = con.execute("""SELECT destination,status,delivery_state
                FROM notification_outbox ORDER BY destination""").fetchall()
        self.assertEqual([tuple(row) for row in rows], [
            ("claimed@example.com", "cancelled", "cancelled"),
            ("held@example.com", "processing", "recovery_required"),
            ("pending@example.com", "processing", "provider_pending"),
        ])

        notifications.cancel_pending_notifications(self.owner, self.pid)
        with service._session() as con:
            rows = con.execute("""SELECT destination,status,delivery_state
                FROM notification_outbox ORDER BY destination""").fetchall()
        self.assertEqual([tuple(row) for row in rows], [
            ("claimed@example.com", "cancelled", "cancelled"),
            ("held@example.com", "processing", "recovery_required"),
            ("pending@example.com", "processing", "provider_pending"),
        ])

if __name__ == "__main__":
    unittest.main()
