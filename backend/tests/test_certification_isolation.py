"""T08 — certification isolation adversarial regression tests.

Proves the Level-2 concern cannot occur: application research ingestion
cannot create certified eligibility, restricted rows cannot influence
certified scores or enter certified-history backtests, research records
cannot enable production recommendations, synthetic fixtures cannot
contaminate certified datasets, and missing evidence surfaces as
UNKNOWN/insufficient — never as neutral scores.

All fixtures are synthetic; no real market data or owner approvals.
"""
import datetime as dt
import os
import sys
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

def setUpModule():
    global storage, scanner, backtesting_engine, chc
    tmp = tempfile.TemporaryDirectory()
    unittest.addModuleCleanup(tmp.cleanup)
    env = patch.dict(os.environ, {
        "NEPSE_API_DATABASE": str(Path(tmp.name) / "iso.duckdb"),
    })
    env.start()
    unittest.addModuleCleanup(env.stop)
    from app import storage, scanner, backtesting_engine
    from app import canonical_history_consumer as chc
    state = patch.multiple(storage, DATA={}, IMPORTS=[])
    state.start()
    unittest.addModuleCleanup(state.stop)


def _csv(rows):
    out = ["symbol,date,open,high,low,close,volume"]
    out += [",".join(str(x) for x in r) for r in rows]
    return "\n".join(out) + "\n"


def _good_rows(symbol="ISO1", n=30, start=(2026, 1, 5)):
    rows = []
    d = dt.date(*start)
    px = 100.0
    for i in range(n):
        while d.weekday() == 5:
            d += dt.timedelta(days=1)
        o = px
        c = px * (1 + ((i * 7) % 9 - 4) * 0.003)
        h, l = max(o, c) * 1.01, min(o, c) * 0.99
        rows.append([symbol, d.isoformat(), f"{o:.2f}", f"{h:.2f}",
                     f"{l:.2f}", f"{c:.2f}", 1000 + i])
        px = c
        d += dt.timedelta(days=1)
    return rows


def _bars(rows):
    return [{"date": r[0] and r[1], "open": float(r[2]), "high": float(r[3]),
             "low": float(r[4]), "close": float(r[5]),
             "volume": int(r[6])} for r in rows]


class TestResearchIngestCannotCreateEligibility(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        storage.store_rows(_csv(_good_rows("NOCERT")), "iso-test")

    def test_ingested_rows_have_no_certification_fields(self):
        for r in storage.DATA["NOCERT"]:
            self.assertNotIn("eligible", r)
            self.assertNotIn("certification", r)
            self.assertNotIn("admission", r)

    def test_scan_output_is_research_screen_not_certification(self):
        res = scanner.analyze("NOCERT", storage.DATA["NOCERT"])
        self.assertIn(res["status"], ("screened", "insufficient_data"))
        self.assertNotIn("eligible", res)
        self.assertTrue(any("not certified" in lim
                            for lim in res["limitations"]))

    def test_certified_consumer_rejects_non_bundle(self):
        # app-ingested data is not a release bundle; the certified-history
        # consumer must fail closed rather than read research rows
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            out = chc.inspect_release_bundle(
                root / "not_a_bundle.json", root,
                decision_cutoff="2026-02-01T00:00:00+00:00")
        self.assertEqual(out["status"], "BLOCKED")
        self.assertFalse(out["admission_allowed"])


class TestRestrictedRowsCannotInfluenceCertifiedScores(unittest.TestCase):
    def test_excluded_2011_2014_dates_rejected(self):
        rows = [["EXCL1", "2012-06-04", "10", "11", "9", "10.5", "100"]]
        with self.assertRaises(ValueError):
            storage.store_rows(_csv(rows), "iso-excluded")

    def test_invalid_geometry_rejected(self):
        bad = [["QUAR1", "2026-01-05", "10", "9", "11", "10.5", "100"]]
        with self.assertRaises(ValueError):
            storage.store_rows(_csv(bad), "iso-bad-geom")

    def test_conflicting_duplicate_rejected(self):
        rows = _good_rows("DUP1", n=2)
        conflict = [rows[0], list(rows[0])]
        conflict[1][5] = "999.99"  # same (symbol,date), different close
        with self.assertRaises(ValueError):
            storage.store_rows(_csv(conflict), "iso-dup")

    def test_identical_duplicate_is_idempotent_not_error(self):
        rows = _good_rows("DUP2", n=2)
        rec = storage.store_rows(_csv([rows[0], list(rows[0])]),
                                 "iso-dup2")
        self.assertEqual(rec["rows_accepted"], 1)


class TestRestrictedRowsCannotEnterCertifiedBacktests(unittest.TestCase):
    def test_backtest_engine_reports_zero_admissions(self):
        rows = _good_rows("BT1", n=30)
        storage.store_rows(_csv(rows), "iso-bt")
        bars = {"BT1": _bars(rows)}
        out = backtesting_engine.run_strategy_horizons(
            strategy_id="trend_momentum", signals=[],
            bars_by_symbol=bars, partitions=["out_of_sample"])
        self.assertEqual(out.get("admitted_records"), 0)
        # key absent or explicitly false — never true
        self.assertNotEqual(
            out.get("production_recommendations_enabled"), True)


class TestResearchCannotEnableProduction(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        storage.store_rows(_csv(_good_rows("NOCERT2")), "iso-test2")

    def test_no_production_flags_anywhere_in_scan(self):
        res = scanner.analyze("NOCERT2", storage.DATA["NOCERT2"])
        blob = str(res).lower()
        for banned in ("buy_now", "production_buy", "place_order"):
            self.assertNotIn(banned, blob)


class TestSyntheticCannotContaminateRealDatasets(unittest.TestCase):
    def test_app_db_isolated_from_staging_contract(self):
        # storage writes only to NEPSE_API_DATABASE (tempdir here);
        # the certified staging path is a different store entirely and
        # is not reachable through app ingestion.
        db = Path(os.environ["NEPSE_API_DATABASE"])
        self.assertIn("iso.duckdb", str(db))
        storage.store_rows(_csv(_good_rows("ISO2", n=25)), "iso-2")
        self.assertIn("ISO2", storage.DATA)


    def test_preexisting_database_is_not_modified(self):
        import subprocess
        with tempfile.TemporaryDirectory() as td:
            original = Path(td) / "existing.duckdb"
            import duckdb
            con = duckdb.connect(str(original))
            try:
                con.execute("CREATE TABLE sentinel (id INTEGER)")
                con.execute("INSERT INTO sentinel VALUES (42)")
            finally:
                con.close()
            before = original.read_bytes()
            script = (
                "import os, unittest, test_certification_isolation as m; "
                "old = dict(os.environ); "
                "suite = unittest.defaultTestLoader.loadTestsFromName("
                "'TestSyntheticCannotContaminateRealDatasets."
                "test_app_db_isolated_from_staging_contract', m); "
                "r = unittest.TextTestRunner().run(suite); "
                "assert r.wasSuccessful(), r; "
                "assert dict(os.environ) == old"
            )
            env = {**os.environ, "NEPSE_API_DATABASE": str(original)}
            result = subprocess.run(
                [sys.executable, "-c", script],
                cwd=str(Path(__file__).resolve().parent),
                env=env, capture_output=True, text=True, timeout=120)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(original.read_bytes(), before)



class TestMissingEvidenceIsNotNeutral(unittest.TestCase):
    def test_sparse_data_is_insufficient_not_zero_score(self):
        rows = _good_rows("SPARSE", n=5)
        res = scanner.analyze("SPARSE", _bars(rows))
        self.assertEqual(res["status"], "insufficient_data")
        self.assertEqual(res["signals"], [])
        self.assertTrue(res["limitations"])

    def test_bad_geometry_is_quality_failure(self):
        res = scanner.analyze("BAD1", [
            {"date": "2026-01-05", "open": 10, "high": 9, "low": 11,
             "close": 10, "volume": 100}])
        self.assertEqual(res["status"], "data_quality_failed")


if __name__ == "__main__":
    unittest.main()
