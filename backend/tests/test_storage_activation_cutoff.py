import json
import os
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from app import storage
from app.database import connect


class StorageActivationCutoffTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "activation.duckdb"
        self.env = patch.dict(os.environ, {"NEPSE_API_DATABASE": str(self.db)})
        self.env.start()
        storage.GENERATION_DATA.clear()
        con = connect()
        try:
            storage._ensure_generation_tables(con)
            now = datetime(2026, 12, 21, 10, 0, tzinfo=timezone.utc)
            rows = [
                ("NEPSE:AAA:1", "2026-12-21",
                 {"available_at": "2026-12-21T10:30:00Z"}),
                ("NEPSE:BBB:2", "2026-12-21",
                 {"available_at": "2026-12-21T11:30:00Z"}),
                ("NEPSE:CCC:3", "2026-12-21",
                 {"retrieved_at_utc": "2026-12-21T09:00:00Z"}),
            ]
            for security_id, day, provenance in rows:
                con.execute("""
                    INSERT INTO gen_historical_ohlcv (
                        security_id, trading_date, open, high, low, close,
                        volume, generation_id, schema_version,
                        source_provenance, created_at_utc,
                        eligibility_status, restriction_flags)
                    VALUES (?, ?, 10, 11, 9, 10, 100, 'gen-cutoff',
                            '1.0.0', ?, ?, 'ELIGIBLE', '[]')
                """, [security_id, day, json.dumps(provenance), now])
            con.execute("""
                INSERT INTO generation_state (
                    generation_id, release_id, status, created_at)
                VALUES ('gen-cutoff', 'rel-cutoff', 'imported', ?)
            """, [now])
        finally:
            con.close()

    def tearDown(self):
        storage.GENERATION_DATA.clear()
        self.env.stop()
        self.tmp.cleanup()

    def test_exact_utc_availability_and_persisted_cold_read_cutoff(self):
        # 16:45 Nepal = 11:00 UTC. Only AAA is available by that instant.
        result = storage.activate_generation(
            "rel-cutoff", "gen-cutoff",
            decision_cutoff="2026-12-21T16:45:00+05:45")
        self.assertEqual(result["status"], "activated")
        self.assertEqual(result["pit_withheld_rows"], 2)
        self.assertEqual(result["symbols"], 3)
        self.assertEqual(result["records"], 3)
        con = connect()
        try:
            stored = con.execute("""
                SELECT decision_cutoff_utc FROM generation_state
                WHERE generation_id='gen-cutoff'
            """).fetchone()[0]
        finally:
            con.close()
        self.assertEqual(stored, datetime(2026, 12, 21, 11, 0,
                                          tzinfo=timezone.utc))

        # Simulate process restart: cache is empty; cold read must apply the
        # persisted exact cutoff, not load all three rows.
        storage.GENERATION_DATA.pop("gen-cutoff", None)
        data = storage.get_generation_data("gen-cutoff")
        self.assertEqual(data["status"], "ok")
        self.assertEqual(data["symbols"], ["AAA"])
        self.assertEqual(data["record_count"], 1)

    def test_earlier_cutoff_does_not_commit_activation_when_all_rows_unavailable(self):
        result = storage.activate_generation(
            "rel-cutoff", "gen-cutoff",
            decision_cutoff="2026-12-21T09:00:00+00:00")
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(result["reason"],
                         "no_rows_available_at_decision_cutoff")
        con = connect()
        try:
            status = con.execute("""
                SELECT status FROM generation_state
                WHERE generation_id='gen-cutoff'
            """).fetchone()[0]
        finally:
            con.close()
        self.assertEqual(status, "imported")


if __name__ == "__main__":
    unittest.main()
