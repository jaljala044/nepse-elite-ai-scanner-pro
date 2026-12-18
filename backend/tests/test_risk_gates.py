"""Original synthetic risk-gate regression subset from PR #542.
Trusted labels here are test fixtures, not proof of actual authentication.
"""
import unittest
from decimal import Decimal
from app.risk_gates import evaluate_risk_gates

AS_OF = "2026-01-10T12:00:00+00:00"
FRESH = "2026-01-09"


class _Ev:
    @staticmethod
    def item(status="verified", trust="caller_attested", **kw):
        base = {"status": status, "trust_tier": trust,
                "source_ids": ["src-1"], "coverage": "1.0",
                "available_at": "2026-01-09T00:00:00+00:00",
                "session_date": FRESH}
        base.update(kw)
        return base


class RiskGateTests(unittest.TestCase):
    def _clear_evidence(self, **overrides):
        evidence = {
            "market_regime": _Ev.item(value="bull"),
            "sector_participation": _Ev.item(
                value="leading_or_improving", excess_return="0.05"),
            "candidate_classification": _Ev.item(
                value="early_accumulation_candidate"),
            "late_stage_advance": _Ev.item(value=False),
            "false_breakout": _Ev.item(value=False),
            "relative_strength": _Ev.item(value="0.03"),
            "reward_risk": _Ev.item(value="2.5"),
            "position_concentration_pct": _Ev.item(value="5"),
            "corporate_action_status": _Ev.item(value="clear"),
            "data_freshness": _Ev.item(value=FRESH),
            "chronology_status": _Ev.item(value="verified"),
            "quarantine_status": _Ev.item(value="clean"),
            "broker_identity_status": _Ev.item(value="verified"),
            "execution_constraints": _Ev.item(value="clear"),
            "liquidity": _Ev.item(value={"turnover": "5000000",
                                         "spread_pct": "1.0"}),
        }
        evidence.update(overrides)
        return evidence

    def _eval(self, evidence, horizon="swing", **kw):
        cutoff = kw.pop("as_of", AS_OF)
        return evaluate_risk_gates(evidence, horizon=horizon, as_of=cutoff,
                                   **kw)

    def test_all_clear_is_eligible_but_not_trusted(self):
        result = self._eval(self._clear_evidence())
        self.assertTrue(result["eligible"])
        self.assertFalse(result["trusted_eligible"])
        self.assertEqual(result["hard_blocks"], [])
        self.assertTrue(result["research_only"])

    def test_zero_spread_is_a_valid_nonnegative_observation(self):
        evidence = self._clear_evidence(
            liquidity=_Ev.item(value={"turnover": "5000000", "spread_pct": "0"})
        )
        result = self._eval(evidence)
        self.assertEqual(result["gates"]["illiquidity"]["status"], "pass")
        self.assertTrue(result["eligible"])

    def test_negative_spread_and_zero_turnover_remain_invalid(self):
        for liquidity in (
            {"turnover": "5000000", "spread_pct": "-0.01"},
            {"turnover": "0", "spread_pct": "0"},
        ):
            with self.subTest(liquidity=liquidity):
                result = self._eval(self._clear_evidence(
                    liquidity=_Ev.item(value=liquidity)
                ))
                self.assertEqual(result["gates"]["illiquidity"]["status"], "unavailable")

    def test_authenticated_tier_enables_trusted_eligible(self):
        evidence = self._clear_evidence(
            **{k: _Ev.item(trust="authenticated_store",
                           **{kk: vv for kk, vv in v.items()
                              if kk not in ("status", "trust_tier",
                                            "source_ids", "coverage",
                                            "available_at")})
               for k, v in self._clear_evidence().items()})
        result = self._eval(evidence)
        self.assertTrue(result["eligible"])
        self.assertTrue(result["trusted_eligible"])

    def test_require_authenticated_rejects_caller_labels(self):
        result = self._eval(self._clear_evidence(),
                            require_authenticated=True)
        self.assertFalse(result["eligible"])
        self.assertIn("caller_attested_not_trusted",
                      result["gates"]["market_regime"]["detail"])

    def test_future_evidence_rejected(self):
        evidence = self._clear_evidence(
            market_regime=_Ev.item(value="bull",
                                   available_at="2027-01-01T00:00:00+00:00"))
        result = self._eval(evidence)
        self.assertFalse(result["eligible"])
        self.assertIn("market_regime", result["hard_blocks"])

    def test_missing_as_of_makes_freshness_unavailable(self):
        result = evaluate_risk_gates(self._clear_evidence(),
                                     horizon="swing")
        self.assertFalse(result["eligible"])
        self.assertEqual(result["gates"]["stale_or_invalid_data"]
                         ["status"], "unavailable")

    def test_stale_source_session_blocks_each_gate_even_when_capture_is_recent(self):
        stale_item = _Ev.item(value="bull", session_date="2025-11-01")
        for horizon, expected in (("t_plus_2", False), ("swing", False),
                                  ("positional", False), ("investment", True)):
            with self.subTest(horizon=horizon):
                evidence = self._clear_evidence(market_regime=stale_item)
                if horizon == "investment":
                    evidence["fundamental_evidence"] = _Ev.item(
                        metrics={"pe_ratio": "10"})
                result = self._eval(evidence, horizon=horizon)
                self.assertEqual(result["eligible"], expected)
                if not expected:
                    self.assertIn("market_regime_evidence_stale",
                                  result["gates"]["market_regime"]["detail"])

    def test_horizon_specific_freshness(self):
        # ~100 days before the cutoff: inside investment window, outside
        # all technical-horizon windows.
        stale = _Ev.item(value="2025-10-02")
        for horizon, expect_block in (("t_plus_2", True), ("swing", True),
                                      ("positional", True),
                                      ("investment", False)):
            with self.subTest(horizon=horizon):
                evidence = self._clear_evidence(data_freshness=stale)
                if horizon == "investment":
                    evidence["fundamental_evidence"] = _Ev.item(
                        metrics={"pe": "10"})
                result = self._eval(evidence, horizon=horizon)
                gate = result["gates"]["stale_or_invalid_data"]
                self.assertEqual(gate["status"],
                                 "block" if expect_block else "warn")

    def test_typed_values_required(self):
        # String "false" must not satisfy a boolean gate.
        evidence = self._clear_evidence(
            late_stage_advance=_Ev.item(value="false"))
        result = self._eval(evidence)
        self.assertFalse(result["eligible"])
        self.assertEqual(result["gates"]["late_stage_advance"]["status"],
                         "unavailable")
        # Non-string regime value rejected.
        evidence = self._clear_evidence(
            market_regime=_Ev.item(value=123))
        result = self._eval(evidence)
        self.assertFalse(result["eligible"])

    def test_broker_dependent_requires_verified_identity(self):
        evidence = self._clear_evidence(
            broker_identity_status=_Ev.item(value="unverified_map"))
        result = self._eval(evidence)
        self.assertTrue(result["eligible"])  # warn only by default
        self.assertIn("unsupported_broker_identity",
                      result["warnings"])
        result = self._eval(evidence, requires_broker_evidence=True)
        self.assertFalse(result["eligible"])
        self.assertIn("unsupported_broker_identity",
                      result["hard_blocks"])

    def test_each_blocking_condition(self):
        cases = [
            ("market_regime", _Ev.item(value="distribution")),
            ("sector_participation", _Ev.item(value="lagging")),
            ("candidate_classification",
             _Ev.item(value="distribution_risk_candidate")),
            ("false_breakout", _Ev.item(value=True)),
            ("relative_strength", _Ev.item(value="-0.01")),
            ("reward_risk", _Ev.item(value="1.5")),
            ("position_concentration_pct", _Ev.item(value="25")),
            ("corporate_action_status", _Ev.item(value="unresolved")),
            ("chronology_status", _Ev.item(value="file_order_only")),
            ("quarantine_status", _Ev.item(value="quarantined")),
            ("execution_constraints", _Ev.item(value="restricted")),
            ("liquidity", _Ev.item(
                value={"turnover": "10000", "spread_pct": "5"})),
        ]
        gate_names = {
            "candidate_classification": "distribution_risk",
            "position_concentration_pct": "position_concentration",
            "corporate_action_status": "corporate_action_uncertainty",
            "data_freshness": "stale_or_invalid_data",
            "chronology_status": "unresolved_chronology",
            "quarantine_status": "quarantined_records",
            "broker_identity_status": "unsupported_broker_identity",
            "execution_constraints": "execution_settlement",
            "liquidity": "illiquidity",
        }
        for name, item in cases:
            with self.subTest(gate=name):
                evidence = self._clear_evidence(**{name: item})
                result = self._eval(evidence, horizon="positional")
                self.assertFalse(result["eligible"])
                self.assertIn(gate_names.get(name, name),
                              result["hard_blocks"])

    def test_investment_requires_fundamental_metrics(self):
        result = self._eval(self._clear_evidence(), horizon="investment")
        self.assertFalse(result["eligible"])
        evidence = self._clear_evidence(
            fundamental_evidence=_Ev.item(metrics={}))
        result = self._eval(evidence, horizon="investment")
        self.assertFalse(result["eligible"])
        evidence = self._clear_evidence(
            fundamental_evidence=_Ev.item(metrics={"pe_ratio": "10"}))
        result = self._eval(evidence, horizon="investment")
        self.assertTrue(result["eligible"])

    def test_bad_inputs_rejected(self):
        with self.assertRaises(ValueError):
            evaluate_risk_gates({}, horizon="bogus")
        with self.assertRaises(ValueError):
            evaluate_risk_gates({}, horizon="swing",
                                minimum_reward_risk=Decimal("1"))
        with self.assertRaises(ValueError):
            evaluate_risk_gates({}, horizon="swing", as_of="not-a-date")

    def test_missing_timestamp_denied(self):
        evidence = self._clear_evidence()
        del evidence["market_regime"]["available_at"]
        self.assertIn("market_regime", self._eval(evidence)["hard_blocks"])

    def test_malformed_timestamp_denied(self):
        for stamp in ("invalid", "", None, 123, "2026-01-09"):
            with self.subTest(stamp=stamp):
                result = self._eval(self._clear_evidence(
                    market_regime=_Ev.item(value="bull", available_at=stamp)))
                self.assertIn("market_regime", result["hard_blocks"])

    def test_secondary_future_timestamp_denied(self):
        for key in ("as_of", "decision_time"):
            with self.subTest(key=key):
                evidence = self._clear_evidence(market_regime=_Ev.item(
                    value="bull", **{key: "2027-01-01T00:00:00Z"}))
                self.assertIn("market_regime", self._eval(evidence)["hard_blocks"])

    def test_secondary_malformed_timestamp_denied(self):
        evidence = self._clear_evidence(market_regime=_Ev.item(
            value="bull", as_of="garbage"))
        self.assertIn("market_regime", self._eval(evidence)["hard_blocks"])

    def test_future_session_denied(self):
        evidence = self._clear_evidence(market_regime=_Ev.item(
            value="bull", session_date="2027-01-01"))
        self.assertIn("market_regime", self._eval(evidence)["hard_blocks"])

    def test_invalid_session_type_denied(self):
        evidence = self._clear_evidence(market_regime=_Ev.item(
            value="bull", session_date=[]))
        self.assertIn("market_regime", self._eval(evidence)["hard_blocks"])

    def test_invalid_trust_type_denied(self):
        evidence = self._clear_evidence(market_regime=_Ev.item(
            value="bull", trust=[]))
        self.assertIn("market_regime", self._eval(evidence)["hard_blocks"])

    def test_invalid_status_type_denied(self):
        evidence = self._clear_evidence(market_regime=_Ev.item(
            value="bull", status=[]))
        self.assertIn("market_regime", self._eval(evidence)["hard_blocks"])

    def test_equal_cutoff_is_allowed(self):
        evidence = self._clear_evidence(market_regime=_Ev.item(
            value="bull", available_at=AS_OF))
        self.assertEqual(self._eval(evidence)["gates"]["market_regime"]["status"], "pass")

    def test_timezone_equivalent_cutoff(self):
        evidence = self._clear_evidence(market_regime=_Ev.item(
            value="bull", available_at="2026-01-10T17:45:00+05:45"))
        self.assertEqual(self._eval(evidence)["gates"]["market_regime"]["status"], "pass")

    def test_invalid_sector_excess_blocks_trusted_eligibility(self):
        for value in ("invalid", "NaN", "Infinity", True, [], {}):
            with self.subTest(value=value):
                evidence = self._clear_evidence()
                for item in evidence.values():
                    item["trust_tier"] = "authenticated_store"
                evidence["sector_participation"]["excess_return"] = value
                result = self._eval(evidence, require_authenticated=True)
                self.assertEqual(result["gates"]["sector_participation"]["status"], "unavailable")
                self.assertFalse(result["eligible"])
                self.assertFalse(result["trusted_eligible"])

    def test_valid_nonpositive_sector_excess_remains_warning(self):
        for value in ("0", "-0.05"):
            evidence = self._clear_evidence()
            evidence["sector_participation"]["excess_return"] = value
            result = self._eval(evidence)
            self.assertEqual(result["gates"]["sector_participation"]["status"], "warn")
            self.assertTrue(result["eligible"])

    def test_invalid_fundamental_metrics_block_trusted_eligibility(self):
        for value in (True, False, "NaN", "Infinity", "-Infinity", "garbage", "", [], {}, None):
            with self.subTest(value=value):
                evidence = self._clear_evidence(
                    fundamental_evidence=_Ev.item(metrics={"pe_ratio": value}))
                for item in evidence.values():
                    item["trust_tier"] = "authenticated_store"
                result = self._eval(evidence, horizon="investment", require_authenticated=True)
                self.assertEqual(result["gates"]["fundamental_valuation_evidence"]["status"], "unavailable")
                self.assertFalse(result["eligible"])
                self.assertFalse(result["trusted_eligible"])

    def test_finite_fundamental_metrics_still_pass(self):
        for value in ("10", 10, 10.5, Decimal("10.5")):
            with self.subTest(value=value):
                evidence = self._clear_evidence(
                    fundamental_evidence=_Ev.item(metrics={"pe_ratio": value}))
                result = self._eval(evidence, horizon="investment")
                self.assertTrue(result["eligible"])
                self.assertEqual(result["gates"]["fundamental_valuation_evidence"]["status"], "pass")

    def test_nepal_local_calendar_date_for_equivalent_cutoffs(self):
        evidence = self._clear_evidence(
            market_regime=_Ev.item(value="bull", session_date="2026-01-11"),
            data_freshness=_Ev.item(value="2026-01-11"))
        result = self._eval(evidence, as_of="2026-01-10T19:00:00Z")
        self.assertEqual(result["gates"]["market_regime"]["status"], "pass")
        self.assertEqual(result["gates"]["stale_or_invalid_data"]["status"], "pass")

    def test_explicit_malformed_sector_and_liquidity_values_do_not_fallback(self):
        evidence = self._clear_evidence(
            sector_participation=_Ev.item(value=False, alignment="leading",
                                          excess_return="0.05"),
            liquidity=_Ev.item(value=[], turnover="5000000", spread_pct="1"))
        result = self._eval(evidence)
        self.assertEqual(result["gates"]["sector_participation"]["status"], "unavailable")
        self.assertEqual(result["gates"]["illiquidity"]["status"], "unavailable")

    def test_freshness_timestamp_is_fully_parsed_and_cutoff_checked(self):
        for value in ("2026-01-10T23:00:00Z", "2026-01-10-invalid",
                      "2026-01-10T11:00:00"):
            with self.subTest(value=value):
                evidence = self._clear_evidence(
                    data_freshness=_Ev.item(value=value))
                result = self._eval(evidence, as_of="2026-01-10T12:00:00Z")
                expected = "block" if value.startswith("2026-01-10T23") else "unavailable"
                self.assertEqual(result["gates"]["stale_or_invalid_data"]["status"], expected)
