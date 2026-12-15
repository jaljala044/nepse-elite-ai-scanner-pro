"""Regression fixtures from Agent 11 checkpoint 5863cf36."""
import os
import sqlite3
import unittest
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import Mock, patch

from app import portfolio_notifications as notifications
from tests.private_store_fixtures import private_temp_directory


class OutboxUpgradeTests(unittest.TestCase):
    def setUp(self):
        self.con = sqlite3.connect(":memory:")
        self.addCleanup(self.con.close)

    def insert(self, row_id, *, status="pending", **fields):
        row = {"id": row_id, "owner": "owner", "portfolio_id": "p", "alert_event_id": row_id,
               "alert_id": "a", "channel": "email", "destination": "fixture@example.invalid",
               "payload": "{}", "status": status, "created_at": "2026-01-01T00:00:00+00:00",
               **fields}
        placeholders = ", ".join("?" for _ in row)
        self.con.execute(f"INSERT INTO notification_outbox ({', '.join(row)}) VALUES ({placeholders})",
                         tuple(row.values()))

    def test_prelease_preserves_rows_and_builds_claim_index_after_migration(self):
        self.con.executescript(PRE_LEASE)
        self.insert("queued")
        self.insert("sent", status="sent", receipt="published")
        self.insert("uncertain", attempts=1, last_error="timeout")
        self.con.commit()
        notifications._ensure_schema(self.con)
        notifications._ensure_schema(self.con)
        self.assertEqual(self.con.execute(
            "SELECT id,status,delivery_state,receipt FROM notification_outbox ORDER BY id").fetchall(),
            [("queued", "pending", "queued", None), ("sent", "sent", "provider_accepted", "published"),
             ("uncertain", "processing", "recovery_required", None)])
        self.assertEqual([r[2] for r in self.con.execute("PRAGMA index_info(idx_notification_outbox_claim)")],
                         ["status", "claimed_until"])

    def test_lease_era_fences_in_flight_and_quarantines_attempted_retry(self):
        self.con.executescript(LEASE_ERA)
        self.insert("queued")
        self.insert("inflight", status="processing", delivery_state="processing",
                    claim_token="stale", claimed_by="old-worker", claimed_until="2026-01-02")
        self.insert("retry", attempts=2, delivery_state="retry_scheduled")
        self.con.commit()
        notifications._ensure_schema(self.con)
        rows = self.con.execute(
            """SELECT id,delivery_state,attempts,claim_token,claimed_by,claimed_until,
                      recovery_scope,recovery_due_at FROM notification_outbox ORDER BY id""").fetchall()
        self.assertEqual(rows, [
            ("inflight", "recovery_required", 0, None, None, None, None, None),
            ("queued", "queued", 0, None, None, None, None, None),
            ("retry", "recovery_required", 2, None, None, None, None, None)])

    def test_upgrade_error_rolls_back_rebuild_and_additive_upgrade(self):
        for schema in (PRE_LEASE, LEASE_ERA):
            with self.subTest(schema="pre-lease" if schema == PRE_LEASE else "lease-era"):
                self.con.execute("DROP TABLE IF EXISTS notification_outbox")
                self.con.executescript(schema)
                self.insert("original")
                self.con.commit()
                before = list(self.con.iterdump())

                def fail_at_index(action, index, *_):
                    if action == sqlite3.SQLITE_CREATE_INDEX and index == "idx_notification_outbox_claim":
                        return sqlite3.SQLITE_DENY
                    return sqlite3.SQLITE_OK

                self.con.set_authorizer(fail_at_index)
                try:
                    with self.assertRaises(sqlite3.DatabaseError):
                        notifications._ensure_schema(self.con)
                finally:
                    self.con.set_authorizer(None)
                self.assertFalse(self.con.in_transaction)
                self.assertEqual(list(self.con.iterdump()), before)
                notifications._ensure_schema(self.con)

    def test_upgrade_participates_in_caller_transaction(self):
        self.con.executescript(PRE_LEASE)
        self.insert("uncommitted")
        notifications._ensure_schema(self.con)
        self.assertTrue(self.con.in_transaction)
        self.con.rollback()
        self.assertEqual(self.con.execute("SELECT id FROM notification_outbox").fetchall(), [])
        self.assertNotIn("claimed_until", {r[1] for r in self.con.execute("PRAGMA table_info(notification_outbox)")})

    def test_dispatch_commits_interrupted_portfolio_schema_repair_before_claiming(self):
        service = notifications.service
        with private_temp_directory() as root, patch.dict(os.environ, {
                "NEPSE_PORTFOLIO_DB": str(Path(root) / "portfolios.sqlite3")}):
            pid = service.create_portfolio("owner", "fixture")["id"]
            with service._session() as con:
                con.execute("""INSERT INTO portfolio_transactions
                    (id,owner,portfolio_id,symbol,side,quantity,price,fees,trade_date,created_at)
                    VALUES ('legacy','owner',?,'NABIL','BUY','1','5','0','2026-01-01','2026-01-01')""",
                    (pid,))
            self.assertEqual(notifications.dispatch_pending()["processed"], 0)
            with service._session() as con:
                self.assertEqual(con.execute("SELECT ledger_sequence FROM portfolio_transactions").fetchone()[0], 1)

    def test_current_recovery_preserves_scope_lease_and_original_provider_key(self):
        self.con.row_factory = sqlite3.Row
        self.con.execute("CREATE TABLE portfolios (id TEXT PRIMARY KEY, owner TEXT, deleted_at TEXT)")
        self.con.execute("INSERT INTO portfolios VALUES ('p','owner',NULL)")
        self.con.commit()
        notifications._ensure_schema(self.con)
        self.insert("original-key", status="processing", delivery_state="provider_pending",
                    recovery_scope="provider/account", recovery_due_at="2026-01-02T00:00:00+00:00")
        self.con.commit()
        notifications._ensure_schema(self.con)
        self.assertEqual(tuple(self.con.execute(
            "SELECT recovery_scope,recovery_due_at,claimed_until FROM notification_outbox").fetchone()),
            ("provider/account", "2026-01-02T00:00:00+00:00", None))
        adapter = Mock(recovery_scope="provider/account")
        adapter.recover.return_value = {"ok": True, "receipt": "confirmed"}

        @contextmanager
        def bound_session(**kwargs):
            with self.con:
                yield self.con, "test-store"

        with patch.object(notifications.service, "_bound_session", bound_session), patch.dict(
                notifications._ADAPTERS, {"email": adapter}):
            result = notifications.dispatch_pending(now=datetime(2026, 1, 3, tzinfo=timezone.utc))
        self.assertEqual(result["sent"], 1)
        self.assertEqual(adapter.recover.call_args.args[0]["idempotency_key"], "original-key")
        adapter.send.assert_not_called()

PRE_LEASE = """
CREATE TABLE notification_outbox (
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
    UNIQUE(alert_event_id, channel, destination));
"""

LEASE_ERA = """
CREATE TABLE notification_outbox (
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
    UNIQUE(alert_event_id, channel, destination));
"""
