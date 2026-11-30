import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app import portfolio_service as service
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
        return {"ok": False, "error": "provider_down"}


class PortfolioNotificationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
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


if __name__ == "__main__":
    unittest.main()
