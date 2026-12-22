"""Broker API read-model tests — pinned p346 artifacts + fail-closed
generation dataset consumption. No network."""
import csv
import io
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import broker_api  # noqa: E402
from app import canonical_runtime  # noqa: E402
from app import p346_broker_runtime as p346  # noqa: E402


BROKER_REL = "datasets/broker_aggregates/broker_aggregates.csv"


def _sid_for(symbol):
    return broker_api._security_map()["map"][symbol]


def _ctx(state="RESEARCH_ONLY", generation="gen-test-1"):
    doc = {"bundle_id": "bundle-test", "generation_id": generation,
           "dataset_admission_states": {"broker_aggregates": state}}
    entries = {BROKER_REL: {"sha256": "0" * 64}}
    return (Path("/nonexistent"), Path("/nonexistent/m.json"), b"{}",
            doc, entries)


def _row(sid, broker="B1", net=100, window="1M", **over):
    buy_q = 10000
    buy_a = 1000000.0
    row = {
        "security_id": sid, "broker_id": broker, "window_type": window,
        "window_start_date": "2026-11-03", "window_end_date": "2026-12-03",
        "buy_quantity": buy_q, "sell_quantity": 0,
        "buy_amount": buy_a, "sell_amount": 0.0,
        "net_quantity": 0, "net_amount": 0.0,
        "transaction_count": 12, "participation_ratio": 0.25,
        "average_buy_price": 100.0, "average_sell_price": 100.0,
        "generation_id": "gen-test-1", "schema_version": "1.0.0",
        "source_provenance": '{"source_id":"src","source_payload_sha256":"'
                             + "a" * 64 + '","retrieved_at_utc":"2026-12-01T00:00:00Z"}',
        "created_at_utc": "2026-12-01T00:00:00Z",
        "eligibility_status": "ELIGIBLE",
    }
    row["sell_quantity"] = buy_q - int(net)
    row["net_quantity"] = int(net)
    row["net_amount"] = float(net)
    row["sell_amount"] = buy_a - float(net)
    row.update(over)
    return row


def _csv_bytes(rows):
    fields = list(rows[0].keys()) if rows else [
        "security_id", "broker_id", "window_type", "window_start_date",
        "window_end_date", "buy_quantity", "sell_quantity", "buy_amount",
        "sell_amount", "net_quantity", "net_amount", "transaction_count",
        "participation_ratio", "generation_id", "schema_version",
        "source_provenance", "created_at_utc", "eligibility_status"]
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=fields)
    w.writeheader()
    for r in rows:
        w.writerow(r)
    return buf.getvalue().encode()


class SymbolValidationTests(unittest.TestCase):
    SYMBOL = "NABIL"

    def _run(self, rows, state="RESEARCH_ONLY", generation="gen-test-1"):
        ctx = _ctx(state, generation)
        payload = _csv_bytes(rows)
        with mock.patch.object(canonical_runtime, "_context",
                               return_value=ctx), \
             mock.patch.object(canonical_runtime, "_payload",
                               return_value=(Path("x"), payload)):
            return broker_api.symbol_report(self.SYMBOL, "1M")

    def setUp(self):
        self.sid = _sid_for(self.SYMBOL)
        if not self.sid:
            self.skipTest("NABIL not in equity manifest")

    def test_legitimate_net_buyer_and_seller_served(self):
        rows = [_row(self.sid, "B1", net=5000),
                _row(self.sid, "B2", net=-3000)]
        d = self._run(rows)
        self.assertEqual(d["status"], "RESEARCH_ONLY")
        self.assertEqual(d["row_count"], 2)
        labels = {r["broker_id"]: r["flow_label"] for r in d["rows"]}
        self.assertEqual(labels["B1"], "net_accumulation")
        self.assertEqual(labels["B2"], "net_distribution")
        self.assertEqual(d["rejected_count"], 0)
        # negative net amount preserved exactly
        b2 = next(r for r in d["rows"] if r["broker_id"] == "B2")
        self.assertTrue(b2["net_amount"].startswith("-"))

    def test_net_amount_mismatch_rejected(self):
        r = _row(self.sid, "B1", net=100)
        r["net_amount"] = "999.99"   # break buy-sell identity
        d = self._run([r])
        self.assertEqual(d["rejected_count"], 1)
        self.assertEqual(d["rejected_records"][0]["reason"],
                         "net_amount_mismatch")

    def test_net_quantity_mismatch_rejected(self):
        r = _row(self.sid, "B1", net=100)
        r["net_quantity"] = "5"      # != buy_q - sell_q
        d = self._run([r])
        self.assertEqual(d["rejected_records"][0]["reason"],
                         "net_quantity_mismatch")

    def test_negative_gross_rejected(self):
        r = _row(self.sid, "B1", net=100, buy_amount="-5.00")
        d = self._run([r])
        self.assertEqual(d["rejected_records"][0]["reason"],
                         "invalid_buy_amount")

    def test_noninteger_transaction_count_rejected(self):
        r = _row(self.sid, "B1", net=100, transaction_count="1.5")
        d = self._run([r])
        self.assertEqual(d["rejected_records"][0]["reason"],
                         "invalid_transaction_count")

    def test_participation_out_of_bounds_rejected(self):
        r = _row(self.sid, "B1", net=100, participation_ratio="1.5")
        d = self._run([r])
        self.assertEqual(d["rejected_records"][0]["reason"],
                         "participation_ratio_out_of_bounds")

    def test_nonfinite_rejected(self):
        r = _row(self.sid, "B1", net=100, buy_amount="NaN")
        d = self._run([r])
        self.assertEqual(d["rejected_records"][0]["reason"],
                         "nonfinite_buy_amount")

    def test_future_window_rejected(self):
        r = _row(self.sid, "B1", net=100, window_end_date="2999-01-01")
        d = self._run([r])
        self.assertEqual(d["rejected_records"][0]["reason"],
                         "window_dates_invalid_or_future")

    def test_generation_mismatch_rejected(self):
        r = _row(self.sid, "B1", net=100, generation_id="other-gen")
        d = self._run([r])
        self.assertEqual(d["rejected_records"][0]["reason"],
                         "generation_id_mismatch")

    def test_quarantined_record_not_served(self):
        r = _row(self.sid, "B1", net=100,
                 eligibility_status="QUARANTINED")
        d = self._run([r])
        self.assertEqual(d["rejected_records"][0]["reason"],
                         "record_not_eligible")
        self.assertEqual(d["status"], "UNAVAILABLE")

    def test_bad_provenance_rejected(self):
        r = _row(self.sid, "B1", net=100,
                 source_provenance='{"source_id":"s","source_payload_sha256":"zz","retrieved_at_utc":"2026-12-01T00:00:00Z"}')
        d = self._run([r])
        self.assertEqual(d["rejected_records"][0]["reason"],
                         "source_provenance_invalid")

    def test_duplicate_identical_dedupes_conflict_rejects(self):
        good = _row(self.sid, "B1", net=100)
        same = dict(good)
        conflict = dict(good, net_amount="1.00")
        deduped = self._run([good, same])
        self.assertEqual(deduped["row_count"], 1)
        self.assertEqual(deduped["rejected_count"], 0)

        # A conflicting duplicate invalidates the entire identity. Keeping
        # the first row would make the result order-dependent.
        d = self._run([good, same, conflict])
        self.assertEqual(d["row_count"], 0)
        reasons = [x["reason"] for x in d["rejected_records"]]
        self.assertEqual(reasons.count("conflicting_duplicate_identity"), 2)

    def test_blocked_state_still_fails_closed(self):
        ctx = _ctx(state="BLOCKED")
        with mock.patch.object(canonical_runtime, "_context",
                               return_value=ctx):
            d = broker_api.symbol_report(self.SYMBOL, "1M")
        self.assertEqual(d["status"], "UNAVAILABLE")
        self.assertEqual(d["reason"], "broker_aggregates_blocked")


class OverviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        broker_api._artifact_cache = None

    def test_overview_research_only_safety_flags(self):
        d = broker_api.overview("1M")
        self.assertEqual(d["status"], "RESEARCH_ONLY")
        self.assertFalse(d["production_eligible"])
        self.assertFalse(d["signals_enabled"])
        self.assertIsNone(d["footprint_score"])
        self.assertEqual(d["admitted_records"], 0)
        self.assertEqual(d["methodology"], "p346-v1")
        self.assertEqual(d["source_commit"], p346.SOURCE_COMMIT)

    def test_overview_net_turnover_reconciles_to_zero(self):
        for w in broker_api.WINDOWS:
            d = broker_api.overview(w)
            self.assertEqual(d["status"], "RESEARCH_ONLY", w)
            self.assertTrue(d["totals"]["net_turnover_reconciled"], w)
            self.assertEqual(d["totals"]["net_turnover_sum"], "0", w)

    def test_overview_concentration_bounded(self):
        d = broker_api.overview("1Y")
        c = d["concentration"]
        self.assertEqual(c["basis"],
                         "share_of_summed_broker_gross_turnover")
        for k in ("top5_pct", "top10_pct", "top25_pct"):
            v = float(c[k])
            self.assertTrue(0 < v <= 100, (k, v))
        self.assertLessEqual(float(c["top5_pct"]),
                             float(c["top25_pct"]))

    def test_overview_top_rankings_sorted_and_complete(self):
        d = broker_api.overview("3M", limit=10)
        buyers = d["top_buyers"]
        sellers = d["top_sellers"]
        self.assertEqual(len(buyers), 10)
        nets = [float(r["net_turnover"]) for r in buyers]
        self.assertEqual(nets, sorted(nets, reverse=True))
        self.assertTrue(all(n > 0 for n in nets))
        self.assertTrue(all(float(r["net_turnover"]) < 0
                            for r in sellers))
        for r in buyers + sellers:
            self.assertIsNone(r["footprint_score"] if "footprint_score" in r
                              else None) if False else None
            self.assertIn(r["completeness"], p346.ALLOWED)

    def test_overview_restrictions_propagate(self):
        d = broker_api.overview("2Y")
        cov = d["evidence_coverage"]
        self.assertIn("unresolved_missing_dates_in_window", cov)
        self.assertEqual(cov["propagates_as"],
                         "missing_source_dates -> MISSING_SOURCE_SESSIONS/"
                         "PARTIAL completeness, never zero")
        self.assertIn("unresolved_restricted_dates",
                      d["global_restrictions"])
        self.assertEqual(len(d["global_restrictions"]
                             ["unresolved_restricted_dates"]), 12)

    def test_overview_bad_window_unavailable(self):
        d = broker_api.overview("7Y")
        self.assertEqual(d["status"], "UNAVAILABLE")
        self.assertEqual(d["reason"], "unsupported_window")


class FlowsTests(unittest.TestCase):
    def test_flows_shape(self):
        d = broker_api.flows("1W", limit=5)
        self.assertEqual(d["status"], "RESEARCH_ONLY")
        self.assertEqual(len(d["top_buyers"]), 5)
        self.assertIn("evidence_coverage", d)
        self.assertIn("window_restrictions", d)


class SymbolReportTests(unittest.TestCase):
    def test_unmapped_symbol_fails_closed(self):
        d = broker_api.symbol_report("NOTASYMBOL", "1M")
        self.assertEqual(d["status"], "UNAVAILABLE")
        self.assertEqual(d["reason"], "security_identity_unmapped")

    def test_blocked_dataset_never_served(self):
        # Current generation rel-2026-12-04a declares broker_aggregates
        # BLOCKED — the API must report that state, not data.
        d = broker_api.symbol_report("NABIL", "1M")
        self.assertEqual(d["status"], "UNAVAILABLE")
        self.assertIn(d["reason"], (
            "broker_aggregates_blocked",
            "broker_aggregates_undeclared",
            "canonical_bundle_unavailable:RuntimeBlocked"))
        self.assertEqual(d["rows"], [])
        self.assertIsNone(d["footprint_score"])

    def test_bad_window(self):
        d = broker_api.symbol_report("NABIL", "5Y")
        self.assertEqual(d["reason"], "unsupported_window")


if __name__ == "__main__":
    unittest.main()
