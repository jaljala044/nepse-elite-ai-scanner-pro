import os
import unittest
from unittest.mock import patch

from app import agent7_short_term_reader as reader


class Agent7ShortTermReaderTest(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(
            os.environ,
            {k: v for k, v in os.environ.items()
             if k != "NEPSE_T17_EVIDENCE_ROOT"}, clear=True)
        self.env.start()
        self.addCleanup(self.env.stop)

    def test_session_and_window(self):
        r = reader.session_candles("NABIL", "131", interval="15m")
        self.assertEqual(r["status"], "RESEARCH_ONLY")
        self.assertTrue(r["session_totals_reconciled"])
        w = reader.candle_window("NABIL", "131",
                                 ["2026-11-27", "2020-01-01"], interval="15m")
        self.assertEqual(len(w["sessions"]), 2)
        self.assertEqual(w["sessions"][0]["status"], "RESEARCH_ONLY")
        self.assertTrue(w["sessions"][0]["rows"])
        # missing partition stays UNAVAILABLE, never zero-filled
        self.assertEqual(w["sessions"][1]["status"], "UNAVAILABLE")
        self.assertEqual(w["sessions"][1]["reasons"],
                         ["session_source_not_in_manifest"])
        self.assertEqual(w["sessions"][1]["rows"], [])
        for k in ("research_only", "certified",
                  "production_promotion_allowed", "admitted_records"):
            self.assertIn(k, w)
        self.assertFalse(w["certified"])
        self.assertEqual(w["admitted_records"], 0)

    def test_reader_inherits_gates(self):
        self.assertEqual(
            reader.session_candles("NABIL", "131", interval="1m")["reasons"],
            ["unsupported_interval"])
        self.assertEqual(
            reader.session_candles("SLBBL", "545")["rows"], [])
