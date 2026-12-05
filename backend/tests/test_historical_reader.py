"""Agent-6 T05: historical reader integrity tests.

Covers duplicate dates, impossible OHLC, nonpositive prices, wrong
security IDs, future observations, calendar gaps, missing provenance
and restricted instruments. No synthetic gap filling anywhere.
"""
import unittest
from datetime import date, timedelta

from app import historical_reader as hr

# A small synthetic open calendar: 5 consecutive weekdays.
BASE = date(2024, 1, 1)  # Monday
CAL = {}
d = BASE
while len(CAL) < 7:
    if d.weekday() < 5:
        CAL[d] = "verified_open"
    else:
        CAL[d] = "verified_closed"
    d += timedelta(days=1)
DATES = sorted(k for k, v in CAL.items() if v == "verified_open")

MASTER = {"instrument_class": "EQUITY", "lifecycle_class": "ACTIVE",
          "snapshot_active_status": "A", "listing_date": "2015-01-01",
          "security_id": "100"}


def bar(day, o="100", h="110", l="90", c="105", v="1000",
        sid="100", prov=True):
    r = {"trade_date": day.isoformat(), "open": o, "high": h,
         "low": l, "close": c, "volume": v, "security_id": sid}
    if prov:
        r["provenance"] = {"source_id": "test_src",
                           "sha256": "ab" * 32}
    return r


class AssembleIntegrityTests(unittest.TestCase):
    def rows(self, n=3):
        return [bar(DATES[i]) for i in range(n)]

    def test_clean_rows_sorted_and_typed(self):
        out = hr.assemble("TEST", "100", self.rows(), CAL, MASTER)
        self.assertEqual(out["status"], "RESEARCH_ONLY")
        self.assertEqual(out["row_count"], 3)
        self.assertEqual([r["date"] for r in out["rows"]],
                         sorted(r["date"] for r in out["rows"]))
        self.assertFalse(out["certified"])
        self.assertEqual(out["admitted_records"], 0)
        self.assertFalse(out["production_promotion_allowed"])
        self.assertEqual(out["rows"][0]["eligibility_status"],
                         "RESEARCH_ONLY")

    def test_duplicate_dates_withheld_not_merged(self):
        rows = self.rows(2) + [bar(DATES[1], c="999")]
        out = hr.assemble("TEST", "100", rows, CAL, MASTER)
        self.assertEqual(out["row_count"], 2)
        self.assertEqual(out["withheld_by_reason"].get("invalid_bar"), 1)
        closes = {r["date"]: r["close"] for r in out["rows"]}
        self.assertEqual(closes[DATES[1].isoformat()], "105")

    def test_impossible_ohlc_withheld(self):
        bad = bar(DATES[0], o="200", h="110", l="90", c="105")
        out = hr.assemble("TEST", "100", [bad] + self.rows(3)[1:], CAL,
                          MASTER)
        self.assertEqual(out["row_count"], 2)
        self.assertEqual(out["withheld_by_reason"]["invalid_bar"], 1)

    def test_nonpositive_prices_withheld(self):
        for kwargs in ({"o": "0"}, {"l": "-5"}, {"c": "0"},
                       {"v": "-1"}, {"o": "abc"}):
            with self.subTest(**kwargs):
                bad = bar(DATES[0], **kwargs)
                out = hr.assemble("TEST", "100", [bad], CAL, MASTER)
                self.assertEqual(out["row_count"], 0)

    def test_wrong_security_id_withheld(self):
        rows = [bar(DATES[0], sid="999")] + self.rows(3)[1:]
        out = hr.assemble("TEST", "100", rows, CAL, MASTER)
        self.assertEqual(out["row_count"], 2)
        self.assertEqual(
            out["withheld_by_reason"].get("identity_mismatch"), 1)

    def test_future_observations_withheld(self):
        fut = bar(date.today() + timedelta(days=10))
        fut["trade_date"] = (date.today()
                             + timedelta(days=10)).isoformat()
        # force calendar entry so only the future check rejects it
        CAL[date.today() + timedelta(days=10)] = "verified_open"
        try:
            out = hr.assemble("TEST", "100", [fut], CAL, MASTER)
            self.assertEqual(out["row_count"], 0)
            self.assertEqual(out["withheld_by_reason"]["future"], 1)
        finally:
            del CAL[date.today() + timedelta(days=10)]

    def test_calendar_gaps_reported_not_filled(self):
        # only first and third open days -> middle session missing
        rows = [bar(DATES[0]), bar(DATES[2])]
        out = hr.assemble("TEST", "100", rows, CAL, MASTER)
        self.assertEqual(out["row_count"], 2)
        self.assertIn(DATES[1].isoformat(),
                      out["missing_sessions_in_observed_span"])
        self.assertEqual(out["missing_session_count"], 1)
        self.assertNotIn(DATES[1].isoformat(),
                         [r["date"] for r in out["rows"]])

    def test_missing_provenance_still_served_but_flagged(self):
        r = bar(DATES[0], prov=False)
        out = hr.assemble("TEST", "100", [r], CAL, MASTER)
        self.assertEqual(out["row_count"], 1)
        self.assertIsNone(
            out["rows"][0]["provenance"]["source_payload_sha256"])

    def test_non_open_calendar_day_withheld(self):
        closed = sorted(k for k, v in CAL.items() if v != "verified_open")[0]
        # add a CLOSED day inside observed span by extending CAL
        CAL[closed] = "verified_closed"
        r = bar(closed)
        out = hr.assemble("TEST", "100", [r], CAL, MASTER)
        self.assertEqual(out["row_count"], 0)
        self.assertEqual(
            out["withheld_by_reason"]["calendar_not_open"], 1)

    def test_restricted_lifecycle_flagged(self):
        susp = dict(MASTER, lifecycle_class="SUSPENDED_SNAPSHOT",
                    snapshot_active_status="I")
        out = hr.assemble("TEST", "100", self.rows(2), CAL, susp)
        self.assertTrue(any("lifecycle" in x
                            for x in out["restrictions"]))
        self.assertTrue(any("snapshot" in x
                            for x in out["restrictions"]))

    def test_non_equity_flagged(self):
        m = dict(MASTER, instrument_class="DEBENTURE")
        out = hr.assemble("TEST", "100", self.rows(1), CAL, m)
        self.assertIn("instrument_not_equity", out["restrictions"])

    def test_empty_is_unavailable(self):
        out = hr.assemble("NOPE", "100", [], CAL, {})
        self.assertEqual(out["status"], "UNAVAILABLE")
        self.assertEqual(out["rows"], [])


class ValidBarUnitTests(unittest.TestCase):
    def test_geometry_boundaries(self):
        self.assertTrue(hr.valid_bar(
            {"open": "100", "high": "110", "low": "90", "close": "105",
             "volume": "5"}))
        self.assertTrue(hr.valid_bar(
            {"open": "100", "high": "100", "low": "100", "close": "100",
             "volume": "0"}))
        self.assertFalse(hr.valid_bar(
            {"open": "100", "high": "100", "low": "100",
             "close": "100", "volume": "1.5"}))
        self.assertFalse(hr.valid_bar(
            {"open": "NaN", "high": "NaN", "low": "NaN",
             "close": "NaN", "volume": "1"}))


if __name__ == "__main__":
    unittest.main()
