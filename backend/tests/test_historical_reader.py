"""Agent-6 T05: historical reader integrity tests.

Covers duplicate dates, impossible OHLC, nonpositive prices, wrong
security IDs, future observations, calendar gaps, missing provenance
and restricted instruments. No synthetic gap filling anywhere.
"""
import unittest
import os
from unittest.mock import patch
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
        sid="100", prov=True, avail="2024-01-01T00:00:00Z",
        basis="raw", adjusted=False):
    r = {"trade_date": day.isoformat(), "open": o, "high": h,
         "low": l, "close": c, "volume": v, "security_id": sid,
         "available_at": avail, "price_basis": basis,
         "adjusted": adjusted}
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
            self.assertEqual(out["withheld_by_reason"]["future_observation"], 1)
        finally:
            del CAL[date.today() + timedelta(days=10)]

    def test_calendar_gaps_reported_not_filled(self):
        # only first and third open days -> middle session missing
        rows = [bar(DATES[0]), bar(DATES[2])]
        out = hr.assemble("TEST", "100", rows, CAL, MASTER)
        self.assertEqual(out["row_count"], 2)
        self.assertIn(DATES[1].isoformat(),
                      out["missing_sessions_in_range"])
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


class ConflictAndPitTests(unittest.TestCase):
    """T09-T13 adversarial regressions."""

    def test_conflicting_duplicates_withheld_both_orders(self):
        a = bar(DATES[0], c="105")
        b = bar(DATES[0], c="108")
        for rows in ([a, b], [b, a]):
            out = hr.assemble("TEST", "100", rows + self_ok(), CAL,
                              MASTER)
            self.assertEqual(out["row_count"], 3)
            self.assertEqual(
                out["withheld_by_reason"].get(
                    "conflicting_observations"), 1)
            # neither conflicting value survives
            d0 = [r for r in out["rows"] if r["date"]
                  == DATES[0].isoformat()]
            self.assertEqual(d0, [])

    def test_identical_duplicates_collapse_counted(self):
        a = bar(DATES[0])
        out = hr.assemble("TEST", "100", [a, dict(a)], CAL, MASTER)
        self.assertEqual(out["row_count"], 1)
        self.assertEqual(
            out["withheld_by_reason"].get(
                "exact_duplicate_collapsed"), 1)

    def test_cutoff_withholds_late_availability(self):
        late = bar(DATES[0], avail="2025-06-01T00:00:00Z")
        out = hr.assemble("TEST", "100", [late], CAL, MASTER,
                          cutoff="2024-12-31")
        self.assertEqual(out["row_count"], 0)
        self.assertEqual(
            out["withheld_by_reason"]["available_after_cutoff"], 1)

    def test_cutoff_withholds_future_observation_date(self):
        fut = bar(DATES[3])
        out = hr.assemble("TEST", "100", [fut], CAL, MASTER,
                          cutoff=DATES[1].isoformat())
        # DATES[3] > cutoff day -> withheld even though available_at ok
        self.assertNotIn(DATES[3].isoformat(),
                         [r["date"] for r in out["rows"]])

    def test_no_cutoff_still_rejects_future(self):
        fut = bar(date.today() + timedelta(days=30),
                  avail="2020-01-01T00:00:00Z")
        CAL[date.today() + timedelta(days=30)] = "verified_open"
        try:
            out = hr.assemble("TEST", "100", [fut], CAL, MASTER)
            self.assertEqual(out["row_count"], 0)
            self.assertEqual(
                out["withheld_by_reason"]["future_observation"], 1)
            self.assertFalse(out["pit_bounded"])
        finally:
            del CAL[date.today() + timedelta(days=30)]

    def test_adjusted_basis_rejected_raw_kept(self):
        adj = bar(DATES[0], basis="adjusted", adjusted=True)
        raw = bar(DATES[1])
        out = hr.assemble("TEST", "100", [adj, raw], CAL, MASTER)
        self.assertEqual(out["row_count"], 1)
        self.assertEqual(
            out["withheld_by_reason"]["adjusted_price_basis"], 1)
        self.assertEqual(out["rows"][0]["price_basis"], "raw")

    def test_rejected_row_does_not_hide_missing_session(self):
        # DATES[1] has only an invalid bar -> session must stay missing
        bad = bar(DATES[1], o="999", h="100", l="90", c="95")
        good = [bar(DATES[0]), bar(DATES[2])]
        out = hr.assemble("TEST", "100", good + [bad], CAL, MASTER)
        self.assertEqual(out["row_count"], 2)
        self.assertIn(DATES[1].isoformat(),
                      out["missing_sessions_in_range"])
        self.assertEqual(out["rejected_observation_count"], 1)

    def test_requested_range_drives_gap_accounting(self):
        rows = [bar(DATES[0]), bar(DATES[2])]
        out = hr.assemble("TEST", "100", rows, CAL, MASTER,
                          start=DATES[0].isoformat(),
                          end=DATES[4].isoformat())
        # open days in [DATES0,DATES4]: DATES0..4 minus weekend days
        expected_open = [d for d in DATES]
        missing = set(out["missing_sessions_in_range"])
        for d in expected_open:
            if d not in (DATES[0], DATES[2]):
                self.assertIn(d.isoformat(), missing)

    def test_missing_availability_withheld(self):
        r = bar(DATES[0]); del r["available_at"]
        out = hr.assemble("TEST", "100", [r], CAL, MASTER)
        self.assertEqual(out["row_count"], 0)
        self.assertEqual(
            out["withheld_by_reason"]["availability_unknown"], 1)

    def test_corporate_action_flags_preserved(self):
        r = bar(DATES[0])
        r["restriction_flags"] = ["CORPORATE_ACTION_PENDING"]
        out = hr.assemble("TEST", "100", [r], CAL, MASTER)
        self.assertIn("CORPORATE_ACTION_PENDING",
                      out["rows"][0]["restriction_flags"])
        self.assertIn("pit_lifecycle_snapshot_only",
                      out["restrictions"])


def self_ok():
    return [bar(DATES[i]) for i in range(1, 4)]


class GenerationIsolationTests(unittest.TestCase):
    """T09: generation binding behavior with absent/present store."""

    def test_unknown_generation_explicit_unavailable(self):
        out = hr.read_daily("NABIL", generation_id="gen-does-not-exist",
                            release_id="rel-x")
        self.assertEqual(out["status"], "UNAVAILABLE")
        self.assertTrue(out["reasons"])
        self.assertIn(out["reasons"][0].split(":")[0],
                      {"unknown_generation",
                       "generation_store_schema_absent",
                       "generation_store_unavailable",
                       "generation_binding_unreadable"})
        self.assertEqual(out["row_count"], 0)

    def test_generation_read_never_mixes_pinned(self):
        # even for a pinned-cohort symbol, a generation-scoped read
        # must not return pinned rows
        out = hr.read_daily("NABIL", generation_id="gen-does-not-exist")
        self.assertEqual(out.get("generation_scoped"), True)
        self.assertEqual(out["rows"], [])


if __name__ == "__main__":
    unittest.main()


class GenerationPositiveReadbackTests(unittest.TestCase):
    """T09: positive typed readback + binding rejection on a real
    temporary DuckDB store."""

    def _mkdb(self, path):
        import duckdb, json as _j
        con = duckdb.connect(str(path))
        con.execute("""CREATE TABLE generation_imports (
            batch_id VARCHAR PRIMARY KEY, release_id VARCHAR NOT NULL,
            generation_id VARCHAR NOT NULL, records_count BIGINT NOT NULL,
            imported_at TIMESTAMPTZ NOT NULL, payload_hash VARCHAR NOT NULL,
            schema_version VARCHAR NOT NULL)""")
        con.execute("""CREATE TABLE gen_historical_ohlcv (
            security_id VARCHAR NOT NULL, trading_date DATE NOT NULL,
            open DECIMAL(18,2) NOT NULL, high DECIMAL(18,2) NOT NULL,
            low DECIMAL(18,2) NOT NULL, close DECIMAL(18,2) NOT NULL,
            volume BIGINT NOT NULL, adjusted_close DECIMAL(18,2),
            turnover DECIMAL(18,2), trades_count BIGINT,
            generation_id VARCHAR NOT NULL, schema_version VARCHAR NOT NULL,
            source_provenance JSON NOT NULL, created_at_utc TIMESTAMPTZ NOT NULL,
            eligibility_status VARCHAR NOT NULL, restriction_flags JSON,
            PRIMARY KEY (security_id, trading_date, generation_id))""")
        con.execute("INSERT INTO generation_imports VALUES "
                    "('b1','rel-2026-12-04a','gen-a',1,now(),'h','1.0.0')")
        con.execute("INSERT INTO gen_historical_ohlcv (security_id,"
                    " trading_date, open, high, low, close, volume,"
                    " generation_id, schema_version, source_provenance,"
                    " created_at_utc, eligibility_status, restriction_flags)"
                    " VALUES ('NEPSE:NABIL:100','2024-01-02',100,110,90,105,1000,"
                    "'gen-a','1.0.0',?,now(),'RESEARCH_ONLY',?)",
                    [_j.dumps({"source_id":"t","source_payload_sha256":"ab"*32,
                               "retrieved_at_utc":"2024-01-03T00:00:00Z",
                               "available_at":"2024-01-02T16:00:00Z"}),
                     _j.dumps([])])
        con.close()

    def test_positive_typed_readback_and_binding(self):
        import tempfile, os
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as td:
            db = os.path.join(td, "g.duckdb")
            self._mkdb(db)
            with patch.dict(os.environ,
                            {"NEPSE_API_DATABASE": db}):
                rows, err = hr._generation_rows(
                    "NABIL", "100", "gen-a", "rel-2026-12-04a")
                self.assertIsNone(err)
                self.assertEqual(len(rows), 1)
                self.assertEqual(rows[0]["trade_date"], "2024-01-02")
                self.assertEqual(rows[0]["close"], "105.00")
                # wrong release binding rejected
                rows2, err2 = hr._generation_rows(
                    "NABIL", "100", "gen-a", "rel-WRONG")
                self.assertEqual(rows2, [])
                self.assertEqual(err2, "release_generation_mismatch")
                # unknown generation rejected
                rows3, err3 = hr._generation_rows(
                    "NABIL", "100", "gen-nope", None)
                self.assertEqual(err3, "unknown_generation")


class RouteContractTests(unittest.TestCase):
    """GPT-P0-04: endpoint-level cutoff/generation enforcement."""

    ENV = {"NEPSE_PROXY_SECRET": "x" * 40,
           "NEPSE_ADMIN_SUBJECTS": "admin",
           "NEPSE_DEPLOYMENT_MODE": "private"}
    AUTH = {"x-nepse-proxy-secret": "x" * 40,
            "x-nepse-subject": "admin"}

    def _client(self):
        from fastapi.testclient import TestClient
        from app.main import app
        return TestClient(app)

    def test_missing_and_invalid_cutoff_rejected(self):
        with patch.dict(os.environ, self.ENV):
            c = self._client()
            self.assertEqual(
                c.get("/v1/research/historical/NABIL").status_code, 401)
            self.assertEqual(
                c.get("/v1/research/historical/NABIL",
                      headers=self.AUTH).status_code, 422)
            self.assertEqual(
                c.get("/v1/research/historical/NABIL"
                      "?decision_cutoff=not-a-date",
                      headers=self.AUTH).status_code, 422)

    def test_valid_cutoff_positive_and_pit_flag(self):
        with patch.dict(os.environ, self.ENV):
            c = self._client()
            r = c.get("/v1/research/historical/NABIL"
                      "?decision_cutoff=2026-12-04", headers=self.AUTH)
            self.assertEqual(r.status_code, 200)
            j = r.json()
            self.assertEqual(j["status"], "RESEARCH_ONLY")
            self.assertEqual(j["row_count"], 1672)
            self.assertTrue(j["pit_bounded"])
            self.assertEqual(j["decision_cutoff"], "2026-12-04")
            self.assertEqual(j["admitted_records"], 0)

    def test_requested_range_filters_returned_rows(self):
        rows = [bar(DATES[i]) for i in range(3)]
        out = hr.assemble(
            "TEST", "100", rows, CAL, MASTER,
            cutoff="2024-01-10T23:59:00+00:00",
            start=DATES[1].isoformat(), end=DATES[1].isoformat())
        self.assertEqual(out["row_count"], 1)
        self.assertEqual(out["rows"][0]["date"], DATES[1].isoformat())

    def test_cutoff_before_data_withholds_all(self):
        with patch.dict(os.environ, self.ENV):
            c = self._client()
            r = c.get("/v1/research/historical/NABIL"
                      "?decision_cutoff=2019-01-01", headers=self.AUTH)
            j = r.json()
            self.assertEqual(j["row_count"], 0)

    def test_release_id_without_generation_is_rejected(self):
        with patch.dict(os.environ, self.ENV):
            c = self._client()
            r = c.get("/v1/research/historical/NABIL"
                      "?decision_cutoff=2026-12-04&release_id=rel-x",
                      headers=self.AUTH)
            self.assertEqual(r.status_code, 404)
            self.assertIn("generation_id_required_for_release_scope",
                          r.json()["reasons"])

    def test_unknown_generation_route_unavailable(self):
        with patch.dict(os.environ, self.ENV):
            c = self._client()
            r = c.get("/v1/research/historical/NABIL"
                      "?decision_cutoff=2026-12-04"
                      "&generation_id=gen-nope&release_id=rel-x",
                      headers=self.AUTH)
            self.assertEqual(r.status_code, 404)
            self.assertEqual(r.json()["rows"], [])

    def test_unknown_source_availability_is_not_replaced_by_import_time(self):
        import tempfile, os, duckdb, json
        with tempfile.TemporaryDirectory() as td:
            db = os.path.join(td, "g.duckdb")
            GenerationPositiveReadbackTests()._mkdb(db)
            con = duckdb.connect(db)
            con.execute("UPDATE gen_historical_ohlcv SET source_provenance=?",
                        [json.dumps({"retrieved_at_utc": "2024-01-03T00:00:00Z"})])
            con.close()
            with patch.dict(os.environ, {"NEPSE_API_DATABASE": db}):
                rows, err = hr._generation_rows(
                    "NABIL", "100", "gen-a", "rel-2026-12-04a")
            self.assertIsNone(err)
            self.assertIsNone(rows[0]["available_at"])
            out = hr.assemble(
                "NABIL", "100", rows, CAL, MASTER,
                cutoff="2024-01-10T23:59:00+00:00")
            self.assertEqual(out["row_count"], 0)
            self.assertGreater(out["withheld_by_reason"].get(
                "unknown_availability", 0), 0)

    def test_same_generation_positive_route(self):
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            db = os.path.join(td, "g.duckdb")
            g = GenerationPositiveReadbackTests()
            g._mkdb(db)
            # rebind fixture row to NABIL's authoritative SID 131
            import duckdb, json as _j
            con = duckdb.connect(db)
            con.execute("UPDATE gen_historical_ohlcv SET security_id='NEPSE:NABIL:131'")
            con.execute("UPDATE generation_imports SET generation_id='gen-a',"
                        " release_id='rel-2026-12-04a'")
            con.close()
            env = {**self.ENV, "NEPSE_API_DATABASE": db}
            with patch.dict(os.environ, env):
                c = self._client()
                r = c.get("/v1/research/historical/NABIL"
                          "?decision_cutoff=2024-12-31"
                          "&generation_id=gen-a"
                          "&release_id=rel-2026-12-04a",
                          headers=self.AUTH)
                j = r.json()
                self.assertEqual(r.status_code, 200)
                self.assertEqual(j["row_count"], 1)
                self.assertEqual(j["rows"][0]["close"], "105.00")
                self.assertTrue(j["generation_scoped"])
                # mismatched release rejected at route level
                r2 = c.get("/v1/research/historical/NABIL"
                           "?decision_cutoff=2024-12-31"
                           "&generation_id=gen-a&release_id=rel-WRONG",
                           headers=self.AUTH)
                self.assertEqual(r2.status_code, 404)
                self.assertIn("release_generation_mismatch",
                              r2.json()["reasons"])
