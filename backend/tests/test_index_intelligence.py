import hashlib
import unittest
from datetime import date,timedelta
from app.index_intelligence import index_intelligence
class IndexIntelligenceTests(unittest.TestCase):
    def verified_calendar_manifest(self, days):
        return {
            "manifest_id": "calendar-manifest-v1", "status": "verified_complete",
            "source_id": "nepse-primary-calendar-manifest", "source_payload_sha256": "a" * 64,
            "evidence_tier": "primary_exchange", "reviewed": True,
            "expected_session_count": len(days), "session_dates_sha256": hashlib.sha256("\n".join(days).encode("utf-8")).hexdigest(),
            "first_session_date": days[0],
            "last_session_date": days[-1], "available_at": "2026-11-26T15:00:00+05:45",
        }

    def verified_calendar_evidence(self, days):
        return [{
            "date": day, "status": "verified", "session_status": "confirmed_open",
            "evidence_id": "session-" + day, "source_id": "nepse-primary-calendar",
            "source_payload_sha256": "a" * 64, "evidence_tier": "primary_exchange",
            "reviewed": True, "available_at": "2026-11-26T15:00:00+05:45",
        } for day in days]
    def fixture(self):
        days=[str(date(2025,1,1)+timedelta(days=i)) for i in range(65)]
        rows=[dict(index=k,date=d,close=100+i*m,reviewed=True,evidence_id="fixture") for k,m in [("NEPSE",1),("BANK",2)] for i,d in enumerate(days)]
        return rows,dict(sessions=days,benchmark="NEPSE",expected_indices=["NEPSE","BANK"],calendar_verified=True,
                         session_calendar_evidence=self.verified_calendar_evidence(days),
                         session_calendar_manifest=self.verified_calendar_manifest(days),
                         decision_time="2026-11-26T15:30:00+05:45")
    def test_trend_rotation(self):
        rows,kw=self.fixture()
        r=index_intelligence(rows,**kw)
        self.assertEqual(r["indices"]["NEPSE"]["trend"],"bullish")
        self.assertGreater(r["indices"]["BANK"]["rotation_trail"][-1]["relative_return_pct"],0)
        self.assertIsNone(r["production_score"])
    def test_missing_session(self):
        rows,kw=self.fixture()
        r=index_intelligence(rows[:-1],**kw)
        self.assertEqual(r["indices"]["BANK"]["status"],"unavailable")
    def test_duplicate(self):
        rows,kw=self.fixture()
        self.assertEqual(index_intelligence(rows+[rows[0]],**kw)["reason"],"duplicate_or_out_of_scope")
    def test_calendar_evidence_gate(self):
        rows, kw = self.fixture()
        kw.pop("session_calendar_evidence")
        kw.pop("session_calendar_manifest")
        self.assertEqual(index_intelligence(rows, **kw)["reason"], "verified_calendar_evidence_missing")

    def test_calendar_gate(self):
        rows,kw=self.fixture()
        kw["calendar_verified"]=False
        self.assertEqual(index_intelligence(rows,**kw)["status"],"unavailable")


    def verified_rows(self, count=253):
        rows = []
        start = date(2025, 1, 1)
        for i in range(count):
            rows.append({
                "record_type": "index_ohlcv",
                "index_code": "NEPSE",
                "session_date": (start + timedelta(days=i)).isoformat(),
                "close": 100 + i * 0.5,
                "source_validation_status": "verified",
                "finality_status": "final",
                "source_id": "nepse-index-source-v1",
                "source_payload_sha256": "a" * 64,
                "available_at": "2026-11-26T15:00:00+05:45",
            })
        return rows

    def test_verified_index_metrics_and_trend(self):
        from app.index_intelligence import build_verified_index_intelligence
        days = [r["session_date"] for r in self.verified_rows()]
        result = build_verified_index_intelligence(
            self.verified_rows(), verified_session_dates=days,
            session_calendar_evidence=self.verified_calendar_evidence(days),
            session_calendar_manifest=self.verified_calendar_manifest(days),
            decision_time="2026-11-26T15:30:00+05:45"
        )
        self.assertEqual(result["status"], "observed")
        self.assertEqual(result["regime"], "strong_uptrend")
        self.assertEqual(result["history_sessions"], 253)
        self.assertIsNotNone(result["metrics"]["return_6m_pct"])
        self.assertTrue(result["metrics"]["sma_200_rising"])
        self.assertIsNone(result["production_score"])
        self.assertEqual(result["action"], "NOT_EVALUATED")

    def test_short_history_exposes_partial_metrics_without_full_status(self):
        from app.index_intelligence import build_verified_index_intelligence
        days = [r["session_date"] for r in self.verified_rows(225)]
        result = build_verified_index_intelligence(
            self.verified_rows(225), verified_session_dates=days,
            session_calendar_evidence=self.verified_calendar_evidence(days),
            session_calendar_manifest=self.verified_calendar_manifest(days),
            decision_time="2026-11-26T15:30:00+05:45"
        )
        self.assertEqual(result["status"], "insufficient_evidence")
        self.assertIsNotNone(result["metrics"]["return_6m_pct"])
        self.assertIsNone(result["metrics"]["high_52w"])
        self.assertIn("52w_high", result["missing_metrics"])

    def test_future_available_and_unverified_rows_are_excluded(self):
        from app.index_intelligence import build_verified_index_intelligence
        rows = self.verified_rows()
        rows[0]["available_at"] = "2026-11-26T15:31:00+05:45"
        rows[1]["source_validation_status"] = "provisional"
        days = [r["session_date"] for r in self.verified_rows()]
        result = build_verified_index_intelligence(
            rows, verified_session_dates=days,
            session_calendar_evidence=self.verified_calendar_evidence(days),
            session_calendar_manifest=self.verified_calendar_manifest(days),
            decision_time="2026-11-26T15:30:00+05:45"
        )
        self.assertEqual(result["excluded_rows"]["not_available_by_cutoff"], 1)
        self.assertEqual(result["excluded_rows"]["unverified_or_nonfinal"], 1)
        self.assertEqual(result["status"], "insufficient_evidence")

    def test_duplicate_verified_index_session_is_rejected(self):
        from app.index_intelligence import build_verified_index_intelligence
        rows = self.verified_rows()
        rows.append(dict(rows[-1]))
        with self.assertRaisesRegex(ValueError, "duplicate_index_session"):
            days = [r["session_date"] for r in self.verified_rows()]
            build_verified_index_intelligence(
                rows, verified_session_dates=days,
                session_calendar_evidence=self.verified_calendar_evidence(days),
                session_calendar_manifest=self.verified_calendar_manifest(days),
                decision_time="2026-11-26T15:30:00+05:45"
            )

    def test_missing_calendar_evidence_is_rejected(self):
        from app.index_intelligence import build_verified_index_intelligence
        rows = self.verified_rows()
        with self.assertRaisesRegex(ValueError, "verified_session_calendar_evidence_invalid"):
            build_verified_index_intelligence(
                rows, verified_session_dates=[r["session_date"] for r in rows],
                session_calendar_evidence=[], session_calendar_manifest={}, decision_time="2026-11-26T15:30:00+05:45"
            )

    def test_incomplete_calendar_manifest_is_rejected(self):
        from app.index_intelligence import build_verified_index_intelligence
        rows = self.verified_rows()
        days = [r["session_date"] for r in rows]
        manifest = self.verified_calendar_manifest(days)
        manifest["expected_session_count"] -= 1
        with self.assertRaisesRegex(ValueError, "verified_session_calendar_evidence_invalid"):
            build_verified_index_intelligence(
                rows, verified_session_dates=days,
                session_calendar_evidence=self.verified_calendar_evidence(days),
                session_calendar_manifest=manifest, decision_time="2026-11-26T15:30:00+05:45"
            )

    def test_invalid_ohlc_not_applicable_close_only_but_bad_close_rejected(self):
        from app.index_intelligence import build_verified_index_intelligence
        rows = self.verified_rows()
        rows[0]["close"] = True
        with self.assertRaisesRegex(ValueError, "invalid_session_or_close"):
            days = [r["session_date"] for r in self.verified_rows()]
            build_verified_index_intelligence(
                rows, verified_session_dates=days,
                session_calendar_evidence=self.verified_calendar_evidence(days),
                session_calendar_manifest=self.verified_calendar_manifest(days),
                decision_time="2026-11-26T15:30:00+05:45"
            )
