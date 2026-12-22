import sqlite3
import tempfile
from decimal import Decimal
import unittest
from datetime import datetime, timezone
from uuid import UUID
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from pathlib import Path
from unittest.mock import patch

from app import portfolio_service as service


class PortfolioServiceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = patch.dict("os.environ", {
            "NEPSE_PORTFOLIO_DB": str(Path(self.tmp.name) / "portfolio.sqlite3")
        })
        self.env.start()
        self.owner = "user-a"
        self.portfolio = service.create_portfolio(self.owner, "Core")

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def tx(self, side, qty, price, fees, day, key=None):
        return service.add_transaction(
            self.owner, self.portfolio["id"], symbol="CFCL", side=side,
            quantity=qty, price=price, fees=fees, trade_date=day,
            idempotency_key=key,
        )

    def test_weighted_average_cost_and_realized_pnl(self):
        self.tx("BUY", "10", "100", "10", "2026-01-01")
        self.tx("BUY", "10", "120", "10", "2026-01-02")
        self.tx("SELL", "5", "130", "5", "2026-01-03")
        position = service.portfolio_positions(self.owner, self.portfolio["id"])[0]
        self.assertEqual(position["quantity"], "15")
        self.assertEqual(position["cost_basis"], "1665")
        self.assertEqual(position["average_cost"], "111")
        self.assertEqual(position["realized_pnl"], "90")
        self.assertIsNone(position["market_value"])
        self.assertEqual(position["valuation_status"], "price_not_supplied")

    def test_user_supplied_cfcl_acceptance_fixture(self):
        self.tx("BUY", "2500", "593", "0", "2026-01-01")
        position = service.portfolio_positions(self.owner, self.portfolio["id"])[0]
        self.assertEqual(position["cost_basis"], "1482500")
        self.assertEqual(position["average_cost"], "593")
        reference_price = 561
        self.assertEqual(2500 * reference_price - 1482500, -80000)
        self.assertAlmostEqual((-80000 / 1482500) * 100, -5.39629, places=4)

    def test_partial_sale_keeps_existing_money_precision(self):
        self.tx("BUY", "3", "100", "1", "2026-01-01")
        self.tx("SELL", "1", "100", "0", "2026-01-02")
        position = service.portfolio_positions(self.owner, self.portfolio["id"])[0]
        self.assertEqual(position["quantity"], "2")
        self.assertEqual(position["cost_basis"], "200.6666666666666666666666666")
        self.assertEqual(position["realized_pnl"], "-0.3333333333333333333333333")

    def test_fractional_share_quantities_are_rejected(self):
        for quantity in ("0.5", "1.25", "10.0001"):
            with self.subTest(quantity=quantity):
                with self.assertRaisesRegex(ValueError, "whole share count"):
                    self.tx("BUY", quantity, "100", "0", "2026-01-01")
        self.assertEqual(service.portfolio_transactions(self.owner, self.portfolio["id"]), [])

    def test_oversized_whole_share_quantity_is_rejected_before_write(self):
        with self.assertRaisesRegex(ValueError, "supported whole share limit"):
            self.tx("BUY", "1E+1000000", "1", "0", "2026-01-01")
        self.assertEqual(service.portfolio_transactions(self.owner, self.portfolio["id"]), [])

    def _insert_legacy_transaction(self, quantity, key=None):
        with service._connect() as con:
            con.execute(
                """INSERT INTO portfolio_transactions
                   (id,owner,portfolio_id,symbol,side,quantity,price,fees,trade_date,
                    idempotency_key,created_at,ledger_sequence)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                ("legacy-tx", self.owner, self.portfolio["id"], "CFCL", "BUY",
                 quantity, "1", "0", "2026-01-01", key,
                 "2026-01-01T00:00:00+00:00", 1),
            )
            con.commit()

    def test_legacy_extreme_quantity_does_not_break_database_access(self):
        self._insert_legacy_transaction("1E+5000")
        with service._connect() as con:
            con.execute("DELETE FROM portfolio_metadata WHERE key='position_balances_v1'")
            con.execute("DELETE FROM portfolio_position_balances")
            con.commit()
        positions = service.portfolio_positions(self.owner, self.portfolio["id"])
        self.assertEqual(Decimal(positions[0]["quantity"]), Decimal("1E+5000"))
        # Allocation consumes cost_basis as plain decimal digits, even for
        # legacy magnitudes that Decimal would otherwise stringify as 1E+5000.
        self.assertEqual(positions[0]["cost_basis"], "1" + ("0" * 5000))
        self.assertNotIn("E", positions[0]["cost_basis"].upper())
        self.assertEqual(self.tx("BUY", "5", "1", "0", "2026-01-02")["quantity"], "5")

    def test_exact_replay_of_pre_cap_oversized_transaction_is_preserved(self):
        self._insert_legacy_transaction("1E+100", key="legacy-replay")
        replay = self.tx("BUY", "1E+100", "1", "0", "2026-01-01", key="legacy-replay")
        self.assertEqual(replay["id"], "legacy-tx")
        with self.assertRaisesRegex(ValueError, "supported whole share limit"):
            self.tx("BUY", "1E+100", "1", "0", "2026-01-01", key="new-oversized")

    def test_holding_preferences_are_owner_scoped_and_updatable(self):
        self.tx("BUY", "5", "100", "0", "2026-01-01")
        saved = service.set_holding_preference(
            self.owner, self.portfolio["id"], symbol="cfcl",
            horizon="one_to_three_months", risk_preference="capital_protection",
        )
        self.assertEqual(saved["symbol"], "CFCL")
        self.assertEqual(saved["horizon"], "one_to_three_months")
        self.assertEqual(service.list_holding_preferences(self.owner, self.portfolio["id"])[0]["risk_preference"], "capital_protection")
        self.assertEqual(service.list_holding_preferences("user-b", self.portfolio["id"]), None)
        updated = service.set_holding_preference(
            self.owner, self.portfolio["id"], symbol="CFCL",
            horizon="long_term", risk_preference="balanced",
        )
        self.assertEqual(updated["horizon"], "long_term")
        self.assertEqual(len(service.list_holding_preferences(self.owner, self.portfolio["id"])), 1)

    def test_preference_requires_a_recorded_holding(self):
        with self.assertRaisesRegex(LookupError, "holding not found"):
            service.set_holding_preference(
                self.owner, self.portfolio["id"], symbol="CFCL",
                horizon="long_term", risk_preference="balanced",
            )

    def test_invalid_holding_preferences_and_foreign_portfolio_fail_closed(self):
        for horizon, risk in (("tomorrow", "balanced"), ("long_term", "YOLO")):
            with self.subTest(horizon=horizon, risk=risk):
                with self.assertRaises(ValueError):
                    service.set_holding_preference(
                        self.owner, self.portfolio["id"], symbol="CFCL",
                        horizon=horizon, risk_preference=risk,
                    )
        with self.assertRaises(LookupError):
            service.set_holding_preference(
                "user-b", self.portfolio["id"], symbol="CFCL",
                horizon="long_term", risk_preference="balanced",
            )

    def test_oversell_is_rejected(self):
        self.tx("BUY", "5", "100", "0", "2026-01-01")
        with self.assertRaisesRegex(ValueError, "exceeds available"):
            self.tx("SELL", "6", "110", "0", "2026-01-02")

    def test_backdated_sell_cannot_precede_acquisition(self):
        self.tx("BUY", "5", "100", "0", "2026-01-02")
        with self.assertRaisesRegex(ValueError, "historical sells exceed buys"):
            self.tx("SELL", "2", "110", "0", "2026-01-01")
        position = service.portfolio_positions(self.owner, self.portfolio["id"])[0]
        self.assertEqual(position["quantity"], "5")

    def test_trade_date_requires_canonical_iso_format(self):
        for invalid in ("20260102", "2026/01/02", "2026-02-30"):
            with self.subTest(trade_date=invalid):
                with self.assertRaisesRegex(ValueError, "trade_date must be YYYY-MM-DD"):
                    self.tx("BUY", "1", "100", "0", invalid)

    def test_concurrent_idempotent_replays_create_one_transaction(self):
        barrier = Barrier(2)

        def submit():
            barrier.wait()
            return self.tx("BUY", "2", "100", "0", "2026-01-01", "parallel-capture")

        with ThreadPoolExecutor(max_workers=2) as pool:
            first, second = list(pool.map(lambda _: submit(), range(2)))

        self.assertEqual(first["id"], second["id"])
        transactions = service.portfolio_transactions(self.owner, self.portfolio["id"])
        self.assertEqual(len(transactions), 1)
        self.assertEqual(transactions[0]["id"], first["id"])

    def test_idempotent_replay_accepts_equivalent_decimal_formatting(self):
        first = self.tx("BUY", "2.00", "100.50", "0.0", "2026-01-01", "decimal-replay")
        replay = self.tx("BUY", "2", "100.5", "0", "2026-01-01", "decimal-replay")
        self.assertEqual(first, replay)
        self.assertEqual(len(service.portfolio_transactions(self.owner, self.portfolio["id"])), 1)
        with self.assertRaisesRegex(ValueError, "different transaction"):
            self.tx("BUY", "2", "100.51", "0", "2026-01-01", "decimal-replay")

    def test_idempotent_replay_and_conflict(self):
        first = self.tx("BUY", "2", "100", "0", "2026-01-01", "capture-1")
        replay = self.tx("BUY", "2", "100", "0", "2026-01-01", "capture-1")
        self.assertEqual(first["id"], replay["id"])
        with self.assertRaisesRegex(ValueError, "different transaction"):
            self.tx("BUY", "3", "100", "0", "2026-01-01", "capture-1")

    def test_database_and_parent_directory_permissions_are_private(self):
        db_path = Path(self.tmp.name) / "portfolio.sqlite3"
        self.assertEqual(db_path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(db_path.parent.stat().st_mode & 0o777, 0o700)

    def test_owner_isolation_and_soft_delete_retains_transaction_ledger(self):
        self.tx("BUY", "2", "100", "0", "2026-01-01")
        portfolio_id = self.portfolio["id"]
        self.assertEqual(service.list_portfolios("user-b"), [])
        self.assertIsNone(service.portfolio_positions("user-b", portfolio_id))
        self.assertTrue(service.delete_portfolio(self.owner, portfolio_id))
        self.assertFalse(service.delete_portfolio(self.owner, portfolio_id))
        self.assertEqual(service.list_portfolios(self.owner), [])
        self.assertIsNone(service.get_portfolio(self.owner, portfolio_id))
        self.assertIsNone(service.portfolio_positions(self.owner, portfolio_id))
        self.assertIsNone(service.portfolio_transactions(self.owner, portfolio_id))
        self.assertIsNone(service.get_portfolio("user-b", portfolio_id))

        con = service._connect()
        try:
            portfolio = con.execute(
                "SELECT deleted_at FROM portfolios WHERE id=? AND owner=?",
                (portfolio_id, self.owner),
            ).fetchone()
            self.assertIsNotNone(portfolio["deleted_at"])
            self.assertEqual(
                con.execute(
                    "SELECT COUNT(*) FROM portfolio_transactions WHERE portfolio_id=?",
                    (portfolio_id,),
                ).fetchone()[0],
                1,
            )
        finally:
            con.close()


    def test_archived_portfolio_allows_only_exact_committed_idempotent_replay(self):
        original = self.tx("BUY", "2", "100", "0", "2026-01-01", "archive-replay")
        self.assertTrue(service.delete_portfolio(self.owner, self.portfolio["id"]))
        replay = self.tx("BUY", "2", "100", "0", "2026-01-01", "archive-replay")
        self.assertEqual(replay["id"], original["id"])
        with self.assertRaisesRegex(LookupError, "portfolio not found"):
            self.tx("BUY", "1", "100", "0", "2026-01-02", "new-after-archive")
        with self.assertRaisesRegex(ValueError, "different transaction"):
            self.tx("BUY", "3", "100", "0", "2026-01-01", "archive-replay")

    def test_same_day_transactions_follow_ledger_insertion_order(self):
        fixed_time = datetime(2026, 1, 1, tzinfo=timezone.utc)

        class FixedDateTime:
            @classmethod
            def now(cls, tz=None):
                return fixed_time

        # Deliberately reverse lexical UUID order: insertion order, not random
        # identifier ordering, must decide same-day ledger chronology.
        with patch.object(service, "datetime", FixedDateTime), patch.object(
            service, "uuid4",
            side_effect=[UUID("00000000-0000-0000-0000-0000000000ff"),
                         UUID("00000000-0000-0000-0000-000000000001")],
        ):
            self.tx("BUY", "5", "100", "0", "2026-01-01")
            self.tx("SELL", "2", "110", "0", "2026-01-01")

        position = service.portfolio_positions(self.owner, self.portfolio["id"])[0]
        self.assertEqual(position["quantity"], "3")
        transactions = service.portfolio_transactions(self.owner, self.portfolio["id"])
        self.assertEqual([row["side"] for row in transactions], ["BUY", "SELL"])

    def test_idempotency_keys_are_scoped_to_authenticated_owner(self):
        other_portfolio = service.create_portfolio("user-b", "Other")
        first = self.tx("BUY", "2", "100", "0", "2026-01-01", "same-key")
        second = service.add_transaction(
            "user-b", other_portfolio["id"], symbol="CFCL", side="BUY",
            quantity="3", price="90", fees="0", trade_date="2026-01-01",
            idempotency_key="same-key",
        )
        self.assertNotEqual(first["id"], second["id"])
        self.assertEqual(len(service.portfolio_transactions(self.owner, self.portfolio["id"])), 1)
        self.assertEqual(len(service.portfolio_transactions("user-b", other_portfolio["id"])), 1)

    def test_non_finite_and_negative_transaction_values_are_rejected(self):
        for field, value in (("quantity", "NaN"), ("quantity", "Infinity"),
                             ("price", "-Infinity"), ("fees", "NaN"), ("fees", "-1")):
            kwargs = {"quantity": "1", "price": "100", "fees": "0"}
            kwargs[field] = value
            with self.subTest(field=field, value=value):
                with self.assertRaises(ValueError):
                    service.add_transaction(
                        self.owner, self.portfolio["id"], symbol="CFCL", side="BUY",
                        trade_date="2026-01-01", **kwargs,
                    )

    def test_failed_backdated_write_rolls_back_transaction_row(self):
        self.tx("BUY", "5", "100", "0", "2026-01-02")
        before = len(service.portfolio_transactions(self.owner, self.portfolio["id"]))
        with self.assertRaisesRegex(ValueError, "historical sells exceed buys"):
            self.tx("SELL", "2", "110", "0", "2026-01-01")
        after = service.portfolio_transactions(self.owner, self.portfolio["id"])
        self.assertEqual(len(after), before)
        self.assertEqual([row["side"] for row in after], ["BUY"])

    def test_invalid_values_and_symbols_rejected(self):
        with self.assertRaises(ValueError):
            self.tx("BUY", "0", "100", "0", "2026-01-01")
        with self.assertRaises(ValueError):
            service.add_transaction(self.owner, self.portfolio["id"], symbol="bad symbol",
                                    side="BUY", quantity=1, price=1, trade_date="2026-01-01")
        with self.assertRaisesRegex(ValueError, "quantity exceeds supported whole share limit"):
            service.add_transaction(
                self.owner, self.portfolio["id"], symbol="CFCL", side="BUY",
                quantity="1E+1000000", price="100", fees="0", trade_date="2026-01-01",
            )



    def test_alert_rules_are_owner_scoped_disabled_by_default_and_user_toggleable(self):
        self.tx("BUY", "5", "100", "0", "2026-01-01")
        created = service.create_alert_rule(
            self.owner, self.portfolio["id"], symbol="cfcl",
            rule_type="price_above", config={"threshold": "125.50"},
        )
        self.assertEqual(created["symbol"], "CFCL")
        self.assertEqual(created["config"], {"threshold": "125.50"})
        self.assertIs(created["enabled"], False)
        self.assertEqual(service.list_alert_rules(self.owner, self.portfolio["id"]), [created])
        self.assertIsNone(service.list_alert_rules("user-b", self.portfolio["id"]))
        self.assertIsNone(service.set_alert_rule_enabled(
            "user-b", self.portfolio["id"], created["id"], True,
        ))
        enabled = service.set_alert_rule_enabled(
            self.owner, self.portfolio["id"], created["id"], True,
        )
        self.assertIs(enabled["enabled"], True)
        self.assertTrue(service.delete_alert_rule(
            self.owner, self.portfolio["id"], created["id"],
        ))
        self.assertEqual(service.list_alert_rules(self.owner, self.portfolio["id"]), [])

    def test_alert_rules_require_an_existing_holding_and_active_owned_portfolio(self):
        with self.assertRaisesRegex(LookupError, "holding not found"):
            service.create_alert_rule(
                self.owner, self.portfolio["id"], symbol="CFCL",
                rule_type="price_above", config={"threshold": "100"},
            )
        self.tx("BUY", "1", "100", "0", "2026-01-01")
        self.assertIsNone(service.list_alert_rules("user-b", self.portfolio["id"]))
        self.assertTrue(service.delete_portfolio(self.owner, self.portfolio["id"]))
        with self.assertRaisesRegex(LookupError, "portfolio not found"):
            service.create_alert_rule(
                self.owner, self.portfolio["id"], symbol="CFCL",
                rule_type="price_above", config={"threshold": "100"},
            )

    def test_alert_rule_requires_positive_open_quantity_not_only_historical_ledger(self):
        self.tx("BUY", "2", "100", "0", "2026-01-01")
        self.tx("SELL", "2", "110", "0", "2026-01-02")
        with self.assertRaisesRegex(LookupError, "open holding not found"):
            service.create_alert_rule(
                self.owner, self.portfolio["id"], symbol="CFCL",
                rule_type="price_above", config={"threshold": "120"},
            )

    def test_closed_holding_preference_remains_supported_and_reopened_alert_is_allowed(self):
        self.tx("BUY", "2", "100", "0", "2026-01-01")
        self.tx("SELL", "2", "110", "0", "2026-01-02")
        preference = service.set_holding_preference(
            self.owner, self.portfolio["id"], symbol="CFCL",
            horizon="short_term", risk_preference="balanced",
        )
        self.assertEqual(preference["symbol"], "CFCL")
        self.assertEqual(service.list_alert_rules(self.owner, self.portfolio["id"]), [])
        self.tx("BUY", "3", "105", "0", "2026-01-03")
        self.tx("SELL", "1", "110", "0", "2026-01-04")
        created = service.create_alert_rule(
            self.owner, self.portfolio["id"], symbol="CFCL",
            rule_type="price_above", config={"threshold": "120"},
        )
        self.assertFalse(created["enabled"])

    def test_alert_rule_configuration_is_strict_and_typed(self):
        self.tx("BUY", "1", "100", "0", "2026-01-01")
        cases = [
            ("price_above", {"threshold": "0"}),
            ("price_below", {"threshold": "-1"}),
            ("volume_above", {"minimum_volume": "1.5"}),
            ("indicator_cross", {"indicator": "RSI", "period": 0,
                                 "direction": "cross_above", "threshold": "50"}),
            ("indicator_cross", {"indicator": "UNSUPPORTED", "period": 14,
                                 "direction": "cross_above", "threshold": "50"}),
            ("level_touch", {"level": "100", "direction": "up"}),
            ("price_above", {"threshold": "100", "unexpected": True}),
        ]
        for rule_type, config in cases:
            with self.subTest(rule_type=rule_type, config=config):
                with self.assertRaises(ValueError):
                    service.create_alert_rule(
                        self.owner, self.portfolio["id"], symbol="CFCL",
                        rule_type=rule_type, config=config,
                    )
        with self.assertRaises(ValueError):
            service.set_alert_rule_enabled(
                self.owner, self.portfolio["id"], "missing", 1,
            )


    def test_alert_open_holding_check_rejects_corrupt_chronological_ledger(self):
        # Recreate a pre-backfill legacy database with a corrupt chronological
        # ledger. Use sqlite3 directly so service._connect does not run the
        # migration before the legacy fixture is fully assembled.
        database = Path(self.tmp.name) / "portfolio.sqlite3"
        with sqlite3.connect(database) as con:
            con.execute(
                "DELETE FROM portfolio_metadata WHERE key='position_balances_v1'"
            )
            con.execute("DELETE FROM portfolio_position_balances")
            con.executemany(
                """INSERT INTO portfolio_transactions
                   (id,owner,portfolio_id,symbol,side,quantity,price,fees,trade_date,
                    idempotency_key,created_at,ledger_sequence)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                [
                    ("corrupt-alert-sell", self.owner, self.portfolio["id"],
                     "CFCL", "SELL", "2", "100", "0", "2026-01-01",
                     None, "2026-01-01T00:00:00+00:00", 1),
                    ("corrupt-alert-buy", self.owner, self.portfolio["id"],
                     "CFCL", "BUY", "3", "100", "0", "2026-01-02",
                     None, "2026-01-02T00:00:00+00:00", 2),
                ],
            )
        with self.assertRaisesRegex(ValueError, "historical sells exceed buys for CFCL"):
            service.create_alert_rule(
                self.owner, self.portfolio["id"], symbol="CFCL",
                rule_type="price_above", config={"threshold": "125"},
            )

    def test_whole_share_decimal_format_updates_exact_position_balance(self):
        self.tx("BUY", "2.0", "100", "0", "2026-01-01")
        position = service.portfolio_positions(self.owner, self.portfolio["id"])
        self.assertEqual(position[0]["quantity"], "2")
        with service._connect() as con:
            balance = con.execute(
                """SELECT quantity FROM portfolio_position_balances
                   WHERE owner=? AND portfolio_id=? AND symbol='CFCL'""",
                (self.owner, self.portfolio["id"]),
            ).fetchone()
        self.assertEqual(balance["quantity"], "2")

    def test_alert_open_holding_check_preserves_large_decimal_share_quantities(self):
        huge = "999999999999999"
        remaining = "1"
        sold = str(int(huge) - int(remaining))
        # Keep every write within the existing cap, while the accumulated
        # odd holding exceeds binary64's exact integer range.
        for _ in range(11):
            self.tx("BUY", huge, "100", "0", "2026-01-01")
        total = 11 * int(huge)
        self.assertGreater(total, 2 ** 53)
        self.assertEqual(
            service.portfolio_positions(self.owner, self.portfolio["id"])[0]["quantity"],
            str(total),
        )
        with service._connect() as con:
            balance = con.execute(
                """SELECT quantity FROM portfolio_position_balances
                   WHERE owner=? AND portfolio_id=? AND symbol='CFCL'""",
                (self.owner, self.portfolio["id"]),
            ).fetchone()
        self.assertEqual(balance["quantity"], str(total))
        for _ in range(10):
            self.tx("SELL", huge, "100", "0", "2026-01-02")
        self.tx("SELL", sold, "100", "0", "2026-01-02")
        created = service.create_alert_rule(
            self.owner, self.portfolio["id"], symbol="CFCL",
            rule_type="price_above", config={"threshold": "125"},
        )
        self.assertEqual(created["symbol"], "CFCL")
        position = service.portfolio_positions(self.owner, self.portfolio["id"])
        self.assertEqual(position[0]["quantity"], remaining)
        with service._connect() as con:
            balance = con.execute(
                """SELECT quantity FROM portfolio_position_balances
                   WHERE owner=? AND portfolio_id=? AND symbol='CFCL'""",
                (self.owner, self.portfolio["id"]),
            ).fetchone()
        self.assertEqual(balance["quantity"], remaining)

    def test_archived_portfolio_alerts_remain_owner_readable_and_deletable(self):
        self.tx("BUY", "2", "100", "0", "2026-01-01")
        created = service.create_alert_rule(
            self.owner, self.portfolio["id"], symbol="CFCL",
            rule_type="price_above", config={"threshold": "125"},
        )
        self.assertTrue(service.delete_portfolio(self.owner, self.portfolio["id"]))
        self.assertEqual(
            service.list_alert_rules(self.owner, self.portfolio["id"]),
            [created],
        )
        self.assertIsNone(service.list_alert_rules("other-owner", self.portfolio["id"]))
        self.assertTrue(service.delete_alert_rule(
            self.owner, self.portfolio["id"], created["id"],
        ))
        self.assertEqual(service.list_alert_rules(self.owner, self.portfolio["id"]), [])

    def test_alert_rule_capacity_is_bounded_per_portfolio(self):
        now = "2026-01-01T00:00:00+00:00"
        with service._connect() as con:
            con.executemany(
                """INSERT INTO portfolio_alert_rules
                   (id,owner,portfolio_id,symbol,rule_type,config_json,enabled,created_at,updated_at)
                   VALUES (?,?,?,?,?,?,?,?,?)""",
                [
                    (f"portfolio-cap-{i}", self.owner, self.portfolio["id"],
                     "CFCL", "price_above", '{"threshold":"100"}', 0, now, now)
                    for i in range(service.ALERT_RULES_PER_PORTFOLIO_LIMIT)
                ],
            )
        with self.assertRaisesRegex(ValueError, "portfolio alert rule limit reached"):
            service.create_alert_rule(
                self.owner, self.portfolio["id"], symbol="CFCL",
                rule_type="price_above", config={"threshold": "125"},
            )

    def test_alert_rule_capacity_is_bounded_across_owner_portfolios(self):
        now = "2026-01-01T00:00:00+00:00"
        portfolios = [
            service.create_portfolio(self.owner, f"Capacity portfolio {i}")
            for i in range(4)
        ]
        with service._connect() as con:
            con.executemany(
                """INSERT INTO portfolio_alert_rules
                   (id,owner,portfolio_id,symbol,rule_type,config_json,enabled,created_at,updated_at)
                   VALUES (?,?,?,?,?,?,?,?,?)""",
                [
                    (f"owner-cap-{portfolio_index}-{rule_index}", self.owner,
                     portfolio["id"], "CFCL", "price_above",
                     '{"threshold":"100"}', 0, now, now)
                    for portfolio_index, portfolio in enumerate(portfolios)
                    for rule_index in range(
                        service.ALERT_RULES_PER_PORTFOLIO_LIMIT
                    )
                ],
            )
        self.assertEqual(
            service.ALERT_RULES_PER_OWNER_LIMIT,
            service.ALERT_RULES_PER_PORTFOLIO_LIMIT * len(portfolios),
        )
        with self.assertRaisesRegex(ValueError, "owner alert rule limit reached"):
            service.create_alert_rule(
                self.owner, self.portfolio["id"], symbol="CFCL",
                rule_type="price_above", config={"threshold": "125"},
            )

if __name__ == "__main__":
    unittest.main()
