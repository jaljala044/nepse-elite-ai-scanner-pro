import unittest
from datetime import datetime, timezone, timedelta, date
from unittest.mock import patch

from app import live_market as live


class LiveMarketValidationTests(unittest.TestCase):
    def test_quote_timestamp_selection_ignores_malformed_types(self):
        rows = [
            {"last_updated": 12345},
            None,
            {"last_updated": "not-a-date"},
            {"last_updated": "2026-12-21T10:00:00+05:45"},
            {"last_updated": "2026-12-21T10:01:00+05:45"},
        ]
        self.assertEqual(
            live._latest_quote_ts(rows),
            "2026-12-21T10:01:00+05:45")

    def test_freshness_recomputes_age_for_same_cached_rows(self):
        rows = [{"last_updated": "2026-12-21T10:00:00+05:45"}]
        live._freshness_memo.update({"rows": None, "timestamps": None})
        first = datetime(2026, 12, 21, 10, 14, 59,
                         tzinfo=timezone(timedelta(hours=5, minutes=45)))
        second = datetime(2026, 12, 21, 10, 15, 1,
                          tzinfo=timezone(timedelta(hours=5, minutes=45)))
        with patch.object(live, "_npt_now", return_value=first):
            before = live._feed_freshness(rows)
        with patch.object(live, "_npt_now", return_value=second):
            after = live._feed_freshness(rows)
        self.assertEqual(before["newest_age_seconds"], 899)
        self.assertEqual(after["newest_age_seconds"], 901)
        self.assertEqual(after["stale_symbols_gt_15min"], 1)

    def test_invalid_sector_date_index_is_withheld(self):
        payload = {"status": "ok", "data": [{
            "indexCode": "BANK", "indexName": "Banking",
            "sectorMaster": {"sectorDescription": "Banks"}}]}
        monthly = {"series": {"BANK": [[-1, 100, 99, 101, 98, 10, 5, 2]]},
                   "dates": ["2026-12-20", "2026-12-21"]}
        row = live._sector_values(payload, monthly)[0]
        self.assertIsNone(row["value"])
        self.assertIsNone(row["as_of"])
        self.assertEqual(row["value_status"], "invalid_date_index")

    def test_live_history_normalizes_date_objects_and_withholds_old_quote(self):
        npt = timezone(timedelta(hours=5, minutes=45))
        now = datetime(2026, 12, 21, 11, 0, tzinfo=npt)
        with patch.object(live, "floorsheet_dates",
                          return_value=["2026-12-20"]), \
             patch.object(live, "session_bars", return_value={
                 "AAA": {"open": 10, "high": 11, "low": 9, "close": 10,
                         "volume": 100, "amount": 1000, "trades": 1}}), \
             patch.object(live, "_payload", return_value={
                 "status": "ok", "data": [{
                     "symbol": "AAA", "ltp": 10, "last_updated":
                     "2026-12-20T14:00:00+05:45"}]}), \
             patch.object(live, "_npt_now", return_value=now):
            result = live.live_history(
                "AAA", [{"date": date(2026, 12, 20), "close": 10}])
        self.assertEqual(result["provisional_rows"], [])
        self.assertIsNone(result["intraday_bar"])

    def test_assembly_snapshot_rejects_payload_key_race(self):
        payload = {"status": "ok", "data": {"value": "old"}}
        live._cache["market/summary.json"] = (1.0, {"value": "new"})
        try:
            self.assertFalse(live._inputs_match_cache(
                (payload, {"status": "unavailable"}, {"status": "unavailable"},
                 {"status": "unavailable"}, {"status": "unavailable"},
                 {"status": "unavailable"}), None))
        finally:
            live._cache.pop("market/summary.json", None)

    def test_serialized_body_is_not_reused_for_different_payload(self):
        stale_payload = {"generation": "old"}
        current_payload = {"generation": "new"}
        old_entry = dict(live._live_assembly)
        try:
            live._live_assembly.update({
                "key": ("new-key",), "payload": current_payload,
                "body": b'{"generation":"new"}'})
            with patch.object(live, "live_market", return_value=stale_payload):
                result = live.live_market_response()
            self.assertIs(result, stale_payload)
        finally:
            live._live_assembly.update(old_entry)

    def test_floorsheet_error_does_not_mark_fresh_quote_status_stale(self):
        npt = timezone(timedelta(hours=5, minutes=45))
        now = datetime(2026, 12, 21, 16, 0, tzinfo=npt)
        payloads = {
            "status.json": {"status": "ok", "data": {"is_open": False}},
            "live.json": {"status": "ok", "data": [{
                "symbol": "AAA", "last_updated": "2026-12-21T15:00:00+05:45"}]},
        }
        with patch.object(live, "_payload",
                          side_effect=lambda name: payloads[name]), \
             patch.object(live, "market_schedule",
                          return_value={"phase": "AFTER_CLOSE",
                                        "scheduled_session": "CLOSED"}), \
             patch.object(live, "_npt_now", return_value=now), \
             patch.dict(live._errors, {
                 "floor_sheet/daily/2026-12-21.json": "upstream timeout"},
                        clear=True):
            result = live.live_status()
        self.assertFalse(result["stale"])
        self.assertIn("source_errors", result)
        self.assertIn("floor_sheet/daily/2026-12-21.json",
                      result["source_errors"])

    def test_floorsheet_rejects_fractional_quantity_nonfinite_amount_and_bad_time(self):
        payload = {"transactions": [
            (1, 2, 3, 4, "1.5", "10", "15", "10:00:00"),
            (2, 2, 3, 4, "1", "10", "NaN", "10:00:00"),
            (3, 2, 3, 4, "1", "10", "10", "25:00:00"),
            (4, 2, 3, 4, "2", "10", "20", "10:00:00"),
        ]}
        rows, stats = live._valid_transactions(payload)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["contract_id"], 4)
        self.assertEqual(stats["total"], 3)
        self.assertEqual(stats["reasons"].get("malformed_row"), 1)
        self.assertEqual(stats["reasons"].get("amount_mismatch"), 1)
        self.assertEqual(stats["reasons"].get("invalid_time"), 1)


if __name__ == "__main__":
    unittest.main()
