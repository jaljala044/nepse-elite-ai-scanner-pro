from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json
import sqlite3
import tempfile
from threading import Barrier
import unittest
from unittest.mock import patch

from app import chart_preferences as cp


def snapshot():
    return {"schema_version": 1, "settings": cp.factory_settings(), "layouts": []}


def layout():
    s = cp.factory_settings()
    return {"id": "layout-1", "name": "Daily", "layout": {
        "version": 1, "frame": "daily", "count": 80,
        "periods": s["periods"], "colors": s["colors"],
        "checks": {key.removeprefix("chart-"): value for key, value in s["visibility"].items()},
        "multiplier": 2, "supertrendMultiplier": 3, "smoothing": "SMMA",
        "step": .02, "max": .2, "width": 1.7, "style": "solid", "opacity": 1,
        "height": 125, "panelOrder": list(s["panelOrder"]),
        "panelHeights": dict(s["panelHeights"]),
    }}


class ChartPreferenceContractTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "accounts.sqlite3"
        self.con = sqlite3.connect(self.path)
        cp.initialize(self.con)

    def tearDown(self):
        self.con.close()
        self.temp.cleanup()

    def test_default_read_is_not_a_write_and_defaults_are_independent(self):
        value = cp.read(self.con, "alice")
        self.assertEqual(value["revision"], 0)
        self.assertEqual(value["settings"]["periods"]["supertrend"], 10)
        self.assertEqual(value["settings"]["supertrendMultiplier"], 3)
        self.assertTrue(value["settings"]["visibility"]["chart-price-markers"])
        self.assertTrue(value["settings"]["visibility"]["chart-rsi"])
        value["settings"]["periods"]["rsi"] = 99
        value["settings"]["panelOrder"].reverse()
        value["settings"]["panelHeights"]["rsi"] = 200
        reread = cp.read(self.con, "alice")["settings"]
        self.assertEqual(reread["periods"]["rsi"], 14)
        self.assertEqual(reread["panelOrder"], ["rsi", "macd", "atr", "rvol", "obv", "mfi", "adx"])
        self.assertEqual(reread["panelHeights"]["rsi"], 125)
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM chart_preferences").fetchone()[0], 0)

    def test_legacy_v1_panel_preferences_upgrade_to_defaults(self):
        legacy = snapshot()
        legacy["settings"].pop("panelOrder")
        legacy["settings"].pop("panelHeights")
        legacy["layouts"] = [layout()]
        legacy["layouts"][0]["layout"].pop("panelOrder")
        legacy["layouts"][0]["layout"].pop("panelHeights")
        upgraded = cp.validate_snapshot(legacy)
        self.assertEqual(upgraded["settings"]["panelOrder"],
                         ["rsi", "macd", "atr", "rvol", "obv", "mfi", "adx"])
        self.assertEqual(upgraded["settings"]["panelHeights"]["rsi"], 125)
        self.assertEqual(upgraded["layouts"][0]["layout"]["panelHeights"]["adx"], 125)

    def test_replay_conflict_and_owner_isolation(self):
        s = snapshot()
        s["settings"]["periods"]["supertrend"] = 17
        s["settings"]["supertrendMultiplier"] = 2.4
        s["settings"]["visibility"]["chart-vwap"] = True
        s["settings"]["colors"]["vwap"] = "#123456"
        s["layouts"] = [layout()]
        new = cp.replace(self.con, "alice", 0, s)
        self.assertEqual(new["revision"], 1)
        self.assertEqual(new["settings"], s["settings"])
        self.assertEqual(new["settings"]["visibility"]["chart-vwap"], True)
        self.assertEqual(new["settings"]["colors"]["vwap"], "#123456")
        self.assertEqual(new["layouts"], s["layouts"])
        self.assertEqual(cp.read(self.con, "bob")["revision"], 0)
        cp.replace(self.con, "bob", 0, snapshot())
        with self.assertRaises(cp.RevisionConflict) as ctx:
            cp.replace(self.con, "alice", 0, snapshot())
        self.assertEqual(ctx.exception.current, new)
        self.assertEqual(cp.read(self.con, "alice"), new)
        self.assertEqual(cp.replace(self.con, "alice", 1, snapshot())["revision"], 2)
        with sqlite3.connect(self.path) as other:
            self.assertEqual(cp.read(other, "alice")["revision"], 2)
            self.assertEqual(cp.read(other, "bob")["revision"], 1)

    def test_invalid_snapshots_are_rejected_without_mutation(self):
        current = cp.replace(self.con, "alice", 0, snapshot())
        cases = []
        for key, value in [("schema_version", True), ("schema_version", 2), ("owner", "bob"),
                           ("layouts", [layout()] * 21)]:
            s = snapshot()
            s[key] = value
            cases.append(s)
        for key, value in [("supertrendMultiplier", 0), ("supertrendMultiplier", float("nan")),
                           ("lineWidth", True), ("panelHeight", 250.0), ("psarMax", .001),
                           ("rsiSmoothing", "unknown"), ("panelOrder", ["rsi"] * 7),
                           ("panelHeights", {"rsi": 99}), ("secret", "unwanted")]:
            s = snapshot()
            s["settings"][key] = value
            cases.append(s)
        for key, value in [("rsi", True), ("supertrend", 1001), ("macd-fast", 26)]:
            s = snapshot()
            s["settings"]["periods"][key] = value
            cases.append(s)
        for extra in ("owner", "drawings", "portfolio"):
            s = snapshot()
            s["layouts"] = [layout()]
            s["layouts"][0][extra] = "unwanted"
            cases.append(s)
        for second in (layout(), {**layout(), "id": "layout-2"},
                       {**layout(), "name": "Different"}):
            s = snapshot()
            s["layouts"] = [layout(), second]
            cases.append(s)
        s = snapshot()
        s["layouts"] = [layout()]
        s["layouts"][0]["layout"]["checks"]["rsi"] = 1
        cases.append(s)
        for s in cases:
            with self.subTest(snapshot=s):
                with self.assertRaises(ValueError):
                    cp.replace(self.con, "alice", 1, s)
                self.assertEqual(cp.read(self.con, "alice"), current)

    def test_legacy_v1_snapshot_reads_with_new_vwap_defaults(self):
        legacy = snapshot()
        legacy["settings"]["colors"].pop("vwap")
        legacy["settings"]["visibility"].pop("chart-vwap")
        legacy["layouts"] = [layout()]
        legacy["layouts"][0]["layout"]["colors"].pop("vwap")
        legacy["layouts"][0]["layout"]["checks"].pop("vwap")
        encoded = json.dumps(legacy, sort_keys=True, separators=(",", ":"))
        self.con.execute(
            "INSERT INTO chart_preferences(owner,revision,snapshot,updated_at) VALUES (?,?,?,?)",
            ("alice", 1, encoded, "2026-12-22T00:00:00+00:00"),
        )
        self.con.commit()
        current = cp.read(self.con, "alice")
        self.assertEqual(current["revision"], 1)
        self.assertEqual(current["settings"]["colors"]["vwap"], "#22d3ee")
        self.assertFalse(current["settings"]["visibility"]["chart-vwap"])
        self.assertEqual(current["layouts"][0]["layout"]["colors"]["vwap"], "#22d3ee")
        self.assertFalse(current["layouts"][0]["layout"]["checks"]["vwap"])

    def test_remote_layout_names_reject_control_characters_atomically(self):
        current = cp.replace(self.con, "alice", 0, snapshot())
        invalid = snapshot()
        invalid["layouts"] = [layout()]
        invalid["layouts"][0]["name"] = "Swing\tprivate"
        with self.assertRaises(ValueError):
            cp.replace(self.con, "alice", 1, invalid)
        self.assertEqual(cp.read(self.con, "alice"), current)

    def test_revision_type_and_subject_validation(self):
        for revision in (True, -1, 0.0, cp.MAX_REVISION):
            with self.assertRaises(ValueError):
                cp.replace(self.con, "alice", revision, snapshot())
        for subject in ("", "../other", 42):
            with self.assertRaises(ValueError):
                cp.read(self.con, subject)
        self.assertEqual(cp.read(self.con, "alice")["revision"], 0)

    def test_simultaneous_writes_allow_one_winner(self):
        barrier = Barrier(2)

        def write(period):
            s = snapshot()
            s["settings"]["periods"]["rsi"] = period
            with sqlite3.connect(self.path) as con:
                barrier.wait()
                try:
                    return ("accepted", cp.replace(con, "alice", 0, s))
                except cp.RevisionConflict as exc:
                    return ("conflict", exc.current)
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(write, (11, 22)))
        self.assertEqual(sorted(status for status, _ in results), ["accepted", "conflict"])
        self.assertEqual(results[0][1], results[1][1])
        self.assertEqual(cp.read(self.con, "alice"), results[0][1])

    def test_readback_failure_rolls_back(self):
        # Simulate a database trigger that corrupts the accepted revision.
        self.con.execute("""
            CREATE TRIGGER corrupt AFTER INSERT ON chart_preferences
            BEGIN UPDATE chart_preferences SET revision=2 WHERE owner=NEW.owner; END
        """)
        with self.assertRaisesRegex(ValueError, "readback mismatch"):
            cp.replace(self.con, "alice", 0, snapshot())
        self.assertEqual(cp.read(self.con, "alice")["revision"], 0)

    def test_active_transaction_rejected_without_committing_caller_work(self):
        self.con.execute("CREATE TABLE unrelated (value TEXT)")
        self.con.execute("INSERT INTO unrelated VALUES ('pending')")
        with self.assertRaises(ValueError):
            cp.replace(self.con, "alice", 0, snapshot())
        self.con.rollback()
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM unrelated").fetchone()[0], 0)

    def test_encoded_size_budget(self):
        s = snapshot()
        with patch.object(cp, "MAX_BYTES", 1):
            with self.assertRaisesRegex(ValueError, "exceeds limit"):
                cp.replace(self.con, "alice", 0, s)
        self.assertEqual(cp.read(self.con, "alice")["revision"], 0)


if __name__ == "__main__":
    unittest.main()
