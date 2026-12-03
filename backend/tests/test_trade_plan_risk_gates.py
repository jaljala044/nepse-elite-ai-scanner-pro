"""Trade-plan, risk-gate, investment-horizon and orchestrator tests.

Covers the V3.1 hardening contract: trust tiers, explicit PIT cutoffs,
typed gate values, worst-entry reward/risk, cost validation, sizing
caps, plan completeness, fundamental evidence and end-to-end screening.
"""
import unittest
from datetime import date
from decimal import Decimal

from app.trade_plan import build_trade_plan
from app.risk_gates import evaluate_risk_gates
from app.investment_horizon import generate_investment_review
from app.v31_orchestrator import build_horizon_screen, evaluate_candidate
from app.fundamental_evidence import validate_fundamental_item

AS_OF = "2026-01-10T12:00:00+00:00"
FRESH = "2026-01-09"  # one day before the evaluation cutoff


def _plan(**overrides):
    plan = {
        "entry_zone": {"low": "100", "high": "102"},
        "structural_stop": "95",
        "targets": [{"price": "130", "kind": "resistance"},
                    {"price": "140", "kind": "resistance"},
                    {"price": "150", "kind": "resistance"}],
        "add_on_zone": {"low": "103", "high": "105"},
        "exit_zone": {"low": "128", "high": "132"},
        "support_levels": ["90"],
        "resistance_levels": ["115", "130"],
        "buy_side_liquidity": ["120", "135"],
        "sell_side_liquidity": ["95", "85"],
        "invalidation_conditions": ["close_below_stop"],
        "rationale": "synthetic fixture",
        "evidence": {"level_status": "inferred_chart_level",
                     "evidence_dates": ["2026-01-08", "2026-01-09"]},
    }
    plan.update(overrides)
    return plan


class TradePlanTests(unittest.TestCase):
    def test_plan_ready_worst_entry_rr_and_costs(self):
        # worst entry = add_on.high = 105, risk = 10, T1=130 -> RR 2.5
        result = build_trade_plan(
            _plan(), horizon="swing", eligible=True, as_of=AS_OF,
            cost_model={"commission_pct": "0.1", "slippage_pct": "0.2"},
            sizing={"equity": "1000000", "risk_pct": "1"})
        self.assertEqual(result["status"], "plan_ready")
        plan = result["plan"]
        self.assertEqual(plan["worst_case_entry_price"], "105")
        self.assertEqual(len(plan["objectives"]), 3)
        self.assertAlmostEqual(
            float(plan["gross_reward_risk_first_target_at_worst_entry"]),
            2.5, places=2)
        self.assertIsNotNone(plan["cost_adjusted_reward_risk_first_target"])
        self.assertEqual(plan["position_sizing"]["status"], "computed")
        self.assertFalse(result["actionable"])
        self.assertFalse(result["production_eligible"])

    def test_rr_fails_at_worst_entry_even_if_mid_would_pass(self):
        # entry 100-102 no add-on: worst=102, stop=95 risk=7; T1=110 -> 1.14
        tight = _plan(add_on_zone=None, targets=[{"price": "110"}])
        self.assertEqual(build_trade_plan(
            tight, horizon="swing", eligible=True)["status"],
            "insufficient_reward_risk")

    def test_invalid_and_negative_costs_rejected(self):
        for bad in ({"commission_pct": "-0.1", "slippage_pct": "0.2"},
                    {"commission_pct": "0.1", "slippage_pct": "nan"},
                    {"commission_pct": "50", "slippage_pct": "0.2"},
                    {"commission_pct": "0.1"}):
            with self.subTest(costs=bad):
                result = build_trade_plan(
                    _plan(), horizon="swing", eligible=True,
                    cost_model=bad)
                self.assertEqual(result["status"], "unavailable")

    def test_sizing_caps_and_unavailable(self):
        # Tiny equity -> qty floors to zero or small; caps enforced.
        result = build_trade_plan(
            _plan(), horizon="swing", eligible=True,
            sizing={"equity": "1000", "risk_pct": "1",
                    "max_position_pct": "10"})
        self.assertEqual(result["status"], "plan_ready")
        sizing = result["plan"]["position_sizing"]
        self.assertEqual(sizing["status"], "computed")
        self.assertFalse(sizing["actionable"])
        # Unsupported sizing input -> unavailable, never actionable.
        bad = build_trade_plan(
            _plan(), horizon="swing", eligible=True,
            sizing={"equity": "abc", "risk_pct": "1"})
        self.assertEqual(bad["plan"]["position_sizing"]["status"],
                         "unavailable")
        self.assertFalse(bad["plan"]["position_sizing"]["actionable"])

    def test_malformed_optional_levels_dropped_not_fatal(self):
        result = build_trade_plan(
            _plan(support_levels=["90", "bad", {"no_price": 1}, None],
                  resistance_levels="notalist",
                  buy_side_liquidity=[{"price": "-5"}]),
            horizon="swing", eligible=True)
        self.assertEqual(result["status"], "plan_ready")
        dropped = result["plan"]["dropped_malformed_optional_levels"]
        self.assertGreaterEqual(sum(dropped.values()), 3)

    def test_required_level_malformed_still_unavailable(self):
        self.assertEqual(build_trade_plan(
            _plan(targets=[{"no_price": 1}]), horizon="swing",
            eligible=True)["status"], "unavailable")

    def test_duplicate_and_unordered_targets_rejected(self):
        self.assertEqual(build_trade_plan(
            _plan(targets=[{"price": "130"}, {"price": "130"}]),
            horizon="swing", eligible=True)["status"], "unavailable")

    def test_future_evidence_dates_rejected(self):
        future = _plan(evidence={
            "level_status": "inferred_chart_level",
            "evidence_dates": ["2027-01-01"]})
        self.assertEqual(build_trade_plan(
            future, horizon="swing", eligible=True,
            as_of=AS_OF)["status"], "unavailable")

    def test_investment_plan_requires_fundamental_evidence(self):
        result = build_trade_plan(
            _plan(), horizon="investment", eligible=True)
        self.assertEqual(result["status"], "unavailable")
        ok = _plan(fundamental_valuation_evidence={
            "status": "verified", "metrics": {"pe_ratio": "12"}},
            risk_evidence={"status": "verified"})
        self.assertEqual(build_trade_plan(
            ok, horizon="investment", eligible=True)["status"],
            "plan_ready")

    def test_ineligible_and_missing_inputs(self):
        self.assertEqual(build_trade_plan(
            _plan(), horizon="swing", eligible=False)["status"],
            "eligibility_unverified")
        self.assertEqual(build_trade_plan(
            {}, horizon="swing", eligible=True)["status"], "unavailable")
        self.assertEqual(build_trade_plan(
            _plan(), horizon="bogus", eligible=True)["status"],
            "unavailable")


class _Ev:
    @staticmethod
    def item(status="verified", trust="caller_attested", **kw):
        base = {"status": status, "trust_tier": trust,
                "source_ids": ["src-1"], "coverage": "1.0",
                "available_at": "2026-01-09T00:00:00+00:00"}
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
        return evaluate_risk_gates(evidence, horizon=horizon, as_of=AS_OF,
                                   **kw)

    def test_all_clear_is_eligible_but_not_trusted(self):
        result = self._eval(self._clear_evidence())
        self.assertTrue(result["eligible"])
        self.assertFalse(result["trusted_eligible"])
        self.assertEqual(result["hard_blocks"], [])
        self.assertTrue(result["research_only"])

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


class FundamentalEvidenceTests(unittest.TestCase):
    def _item(self, **kw):
        from datetime import datetime, timezone
        base = {
            "status": "verified", "trust_tier": "authenticated_store",
            "source_ids": ["src-f1"], "coverage": "0.9",
            "reporting_period": "FY2025",
            "available_at": "2026-01-05T00:00:00+00:00",
            "source_payload_sha256": "a" * 64,
            "metrics": {"pe_ratio": "12.5", "roe": "0.18"},
        }
        base.update(kw)
        return base

    def _cutoff(self):
        from datetime import datetime
        return datetime.fromisoformat("2026-01-10T00:00:00+00:00")

    def test_valid_fundamentals_and_valuation(self):
        self.assertEqual(validate_fundamental_item(
            self._item(), kind="fundamentals", cutoff=self._cutoff()), [])
        self.assertEqual(validate_fundamental_item(
            self._item(), kind="valuation", cutoff=self._cutoff()), [])

    def test_empty_metrics_container_insufficient(self):
        reasons = validate_fundamental_item(
            self._item(metrics={}), kind="fundamentals",
            cutoff=self._cutoff())
        self.assertIn("fundamentals_metrics_missing_or_empty", reasons)
        reasons = validate_fundamental_item(
            self._item(metrics={"note": "no numbers"}),
            kind="fundamentals", cutoff=self._cutoff())
        self.assertIn("fundamentals_metrics_contain_no_numeric_values",
                      reasons)

    def test_missing_period_future_and_provenance(self):
        reasons = validate_fundamental_item(
            self._item(reporting_period=None), kind="fundamentals",
            cutoff=self._cutoff())
        self.assertIn("fundamentals_reporting_period_missing_or_invalid",
                      reasons)
        reasons = validate_fundamental_item(
            self._item(available_at="2027-01-01T00:00:00+00:00"),
            kind="fundamentals", cutoff=self._cutoff())
        self.assertIn("fundamentals_published_after_cutoff", reasons)
        reasons = validate_fundamental_item(
            self._item(source_payload_sha256=None,
                       payload_sha256=None, content_sha256=None),
            kind="fundamentals", cutoff=self._cutoff())
        self.assertIn("fundamentals_payload_provenance_missing", reasons)

    def test_valuation_requires_recognized_multiple(self):
        reasons = validate_fundamental_item(
            self._item(metrics={"custom_ratio": "1.2"}),
            kind="valuation", cutoff=self._cutoff())
        self.assertIn("valuation_metrics_missing_recognized_multiple",
                      reasons)


class InvestmentReviewTests(unittest.TestCase):
    def _snapshot(self, **overrides):
        snap = {
            "symbol": "NABIL", "as_of_date": "2026-01-09",
            "fundamentals": {
                "status": "verified", "trust_tier": "authenticated_store",
                "source_ids": ["src-f1"], "coverage": "0.9",
                "reporting_period": "FY2025",
                "available_at": "2026-01-05T00:00:00+00:00",
                "source_payload_sha256": "b" * 64,
                "metrics": {"pe_ratio": "12.5", "roe": "0.18"}},
            "valuation": {
                "status": "verified", "trust_tier": "authenticated_store",
                "source_ids": ["src-v1"], "coverage": "0.8",
                "reporting_period": "FY2025",
                "available_at": "2026-01-05T00:00:00+00:00",
                "source_payload_sha256": "c" * 64,
                "metrics": {"pe_ratio": "12.5", "pb_ratio": "1.8"}},
        }
        snap.update(overrides)
        return snap

    def test_missing_fundamentals_withheld(self):
        result = generate_investment_review(
            {"symbol": "NABIL"}, as_of_date="2026-01-10",
            as_of_timestamp=AS_OF)
        self.assertEqual(result["status"], "withheld")
        self.assertEqual(result["action"], "NO_TRADE")
        self.assertFalse(result["actionable"])

    def test_empty_metadata_container_not_sufficient(self):
        result = generate_investment_review(
            self._snapshot(fundamentals={"status": "verified",
                                        "source_ids": ["x"],
                                        "metrics": {}}),
            as_of_date="2026-01-10", as_of_timestamp=AS_OF)
        self.assertEqual(result["status"], "withheld")

    def test_verified_evidence_research_review_only(self):
        result = generate_investment_review(
            self._snapshot(), as_of_date="2026-01-10",
            as_of_timestamp=AS_OF)
        self.assertEqual(result["status"], "review_candidate")
        self.assertEqual(result["action"], "RESEARCH_REVIEW_ONLY")
        self.assertNotEqual(result["action"], "BUY")
        self.assertTrue(result["research_only"])
        self.assertFalse(result["production_eligible"])

    def test_technical_momentum_alone_insufficient(self):
        result = generate_investment_review(
            {"symbol": "NABIL", "as_of_date": "2026-01-09",
             "technical": {"status": "verified", "metrics": {"rsi": "70"}}},
            as_of_date="2026-01-10", as_of_timestamp=AS_OF)
        self.assertEqual(result["status"], "withheld")


class OrchestratorTests(unittest.TestCase):
    def _candidate(self, symbol="AAA", **overrides):
        cand = {
            "feature_bundle": {
                "wyckoff": {"status": "observed", "score": 80},
                "trend": {"status": "observed", "score": 75},
                "relative_strength": {"status": "observed", "score": 70},
                "broker": {"status": "observed", "score": 60},
                "volume": {"status": "observed", "score": 65},
                "liquidity": {"status": "observed", "score": 90},
                "sector": {"status": "observed", "score": 70},
                "smc": {"status": "experimental_only", "score": None},
            },
            "stage1_quality": "HIGH",
            "structure_confirmed": True,
            "liquidity_ok": True,
            "market_tradeable": True,
            "risk_evidence": {
                "market_regime": _Ev.item(value="bull"),
                "sector_participation": _Ev.item(
                    value="leading_or_improving"),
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
            },
            "trade_plan": _plan(),
            "cost_model": {"commission_pct": "0.1", "slippage_pct": "0.2"},
        }
        cand.update(overrides)
        return cand

    def test_full_coverage_can_score_buy_label_research_only(self):
        # SMC excluded -> coverage 95% -> provisional, so BUY blocked.
        result = evaluate_candidate(
            self._candidate(), horizon="swing", decision_time=AS_OF)
        self.assertEqual(result["status"], "scored")
        self.assertIsNotNone(result["score"]["composite_score"])
        self.assertEqual(result["score"]["coverage_status"],
                         "provisional")
        self.assertNotEqual(result["score"]["action"], "BUY")
        self.assertEqual(result["trade_plan"]["status"], "plan_ready")
        self.assertTrue(result["research_only"])

    def test_blocked_gates_withhold_everything(self):
        cand = self._candidate(risk_evidence={})
        for horizon in ("t_plus_2", "swing", "positional", "investment"):
            result = evaluate_candidate(cand, horizon=horizon,
                                        decision_time=AS_OF)
            self.assertEqual(result["status"], "withheld")
            self.assertIsNone(result["score"])
            self.assertTrue(result["risk_gates"]["hard_blocks"])

    def test_investment_horizon_never_buy(self):
        cand = self._candidate(fundamentals={
            "status": "verified", "metrics": {"pe": "10"}},
            valuation={"status": "verified", "metrics": {"pe": "10"}})
        result = evaluate_candidate(cand, horizon="investment",
                                    decision_time=AS_OF)
        # fundamentals lack full contract -> withheld
        self.assertIn(result["status"], ("withheld", "review_candidate"))
        if result["status"] == "review_candidate":
            self.assertNotEqual(result["horizon_action"], "BUY")

    def test_screen_produces_ranked_views(self):
        candidates = {"AAA": self._candidate(),
                      "BBB": self._candidate(risk_evidence={})}
        screen = build_horizon_screen(candidates, decision_time=AS_OF)
        self.assertEqual(screen["symbols_evaluated"], 2)
        self.assertEqual(screen["symbols_withheld"], 1)
        self.assertLessEqual(len(screen["top_20"]), 20)
        self.assertLessEqual(len(screen["top_10_watchlist"]), 10)
        self.assertLessEqual(len(screen["top_5_profiles"]), 5)
        self.assertTrue(screen["per_symbol"]["AAA"]
                        ["independent_horizon_evaluation"])
        self.assertFalse(screen["production_eligible"])
        # BBB withheld everywhere -> no score anywhere
        for h in ("t_plus_2", "swing", "positional", "investment"):
            self.assertIsNone(screen["per_symbol"]["BBB"]["horizons"][h]
                              .get("score"))

    def test_screen_rejects_bad_decision_time(self):
        with self.assertRaises(ValueError):
            build_horizon_screen({}, decision_time="2026-01-10")


if __name__ == "__main__":
    unittest.main()


class TrustBoundaryTests(unittest.TestCase):
    """T01: caller-controlled trust-tier escalation must fail."""

    def test_inline_authenticated_label_is_overwritten(self):
        from app.research_trust import stamp_trust, merge_evidence
        forged = {"status": "verified", "trust_tier": "authenticated_store",
                  "value": "bull"}
        stamped = stamp_trust(forged)
        self.assertEqual(stamped["trust_tier"], "caller_attested")
        merged, _ = merge_evidence({"market_regime": forged})
        self.assertEqual(merged["market_regime"]["trust_tier"],
                         "caller_attested")
        # And the gate evaluation must not call it trusted.
        result = evaluate_risk_gates(
            {"market_regime": merged["market_regime"]},
            horizon="swing", as_of=AS_OF)
        self.assertFalse(result["trusted_eligible"])

    def test_producer_manifest_tier_not_assignable_inline(self):
        from app.research_trust import stamp_trust
        forged = stamp_trust({"status": "verified",
                              "trust_tier": "producer_manifest"},
                             "caller_attested")
        self.assertEqual(forged["trust_tier"], "caller_attested")


class FinalFixTests(unittest.TestCase):
    """T02/T03: net R:R, strict booleans, horizon independence."""

    def _gates_clear(self):
        return {
            "market_regime": _Ev.item(value="bull"),
            "sector_participation": _Ev.item(
                value="leading_or_improving"),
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

    def _candidate(self, **overrides):
        cand = {
            "feature_bundle": {
                "wyckoff": {"status": "observed", "score": 80},
                "trend": {"status": "observed", "score": 75},
                "relative_strength": {"status": "observed", "score": 70},
                "broker": {"status": "observed", "score": 60},
                "volume": {"status": "observed", "score": 65},
                "liquidity": {"status": "observed", "score": 90},
                "sector": {"status": "observed", "score": 70},
                "smc": {"status": "experimental_only", "score": None},
            },
            "stage1_quality": "HIGH",
            "structure_confirmed": True,
            "liquidity_ok": True,
            "market_tradeable": True,
            "risk_evidence": self._gates_clear(),
            "trade_plan": _plan(),
        }
        cand.update(overrides)
        return cand

    def test_net_reward_risk_used_when_costs_applied(self):
        # Gross RR 2.5 at worst entry; 0.5%+0.5% costs -> net ~1.89.
        cand = self._candidate(
            cost_model={"commission_pct": "0.5", "slippage_pct": "0.5"})
        result = evaluate_candidate(cand, horizon="swing",
                                    decision_time=AS_OF)
        plan = result["trade_plan"]["plan"]
        self.assertEqual(plan["cost_model_status"], "applied")
        self.assertIsNotNone(result["score"])
        # Score received the cost-adjusted value, not the gross 2.5.
        self.assertAlmostEqual(result["score"]["reward_risk"], 1.888,
                               places=2)
        self.assertNotEqual(result["score"]["reward_risk"], 2.5)

    def test_string_booleans_do_not_confirm_structure(self):
        cand = self._candidate(structure_confirmed="true",
                               liquidity_ok="true",
                               market_tradeable="true")
        result = evaluate_candidate(cand, horizon="swing",
                                    decision_time=AS_OF)
        # String "true" is not True -> gates fail -> blockers present.
        self.assertIn("structure_not_confirmed",
                      result["score"]["buy_blockers"])
        self.assertIn("liquidity_not_verified",
                      result["score"]["buy_blockers"])
        self.assertIn("market_not_tradeable",
                      result["score"]["buy_blockers"])

    def test_horizon_inputs_are_independent(self):
        cand = self._candidate(horizon_inputs={
            "swing": {"stage1_quality": "LOW"},
            "positional": {"trade_plan": None},
        })
        swing = evaluate_candidate(cand, horizon="swing",
                                   decision_time=AS_OF)
        positional = evaluate_candidate(cand, horizon="positional",
                                        decision_time=AS_OF)
        t2 = evaluate_candidate(cand, horizon="t_plus_2",
                                decision_time=AS_OF)
        # swing downgraded via horizon_inputs; positional has no plan.
        self.assertEqual(swing["score"]["stage1_quality"], "LOW")
        self.assertEqual(t2["score"]["stage1_quality"], "HIGH")
        self.assertIn("stage1_quality_low", swing["score"]["buy_blockers"])
        self.assertNotIn("stage1_quality_low", t2["score"]["buy_blockers"])
        # positional without a plan falls back to gate reward_risk
        self.assertIsNone(positional["trade_plan"])

    def test_failed_horizon_evaluation_does_not_crash_screen(self):
        cand = self._candidate(horizon_inputs={
            "swing": {"risk_evidence": "not-a-dict"}})
        screen = build_horizon_screen({"AAA": cand}, decision_time=AS_OF)
        swing = screen["per_symbol"]["AAA"]["horizons"]["swing"]
        self.assertEqual(swing["status"], "withheld")
        self.assertEqual(swing["horizon_action"], "UNKNOWN")
        # Other horizons still evaluated.
        self.assertEqual(screen["per_symbol"]["AAA"]["horizons"]
                         ["t_plus_2"]["status"], "scored")

    def test_market_health_context_fills_missing_regime(self):
        cand = self._candidate()
        del cand["risk_evidence"]["market_regime"]
        screen = build_horizon_screen(
            {"AAA": cand}, decision_time=AS_OF,
            market_health={"market_health": {"regime": "bull", "available_at": AS_OF}})
        gates = screen["per_symbol"]["AAA"]["horizons"]["swing"][
            "risk_gates"]["gates"]["market_regime"]
        self.assertEqual(gates["status"], "pass")
        # Context is caller-attested -> never trusted.
        self.assertFalse(screen["per_symbol"]["AAA"]["horizons"]["swing"]
                         ["risk_gates"]["trusted_eligible"])


class FinancialReportEvidenceTests(unittest.TestCase):
    """T04-T07 consumer contract: provenance-gated report ingestion."""

    def _artifact(self, **kw):
        art = {
            "source_url": "https://www.nepse.com.np/api/filings/123.pdf",
            "sha256": "d" * 64,
            "fetched_at": "2026-01-08T10:00:00+00:00",
            "reporting_period": "FY2025",
            "metrics": {"revenue": "12000000000", "net_income": "1500000000",
                        "eps": "12.5", "roe": "0.18"},
        }
        art.update(kw)
        return art

    def test_valid_artifact_builds_item(self):
        from app.financial_report_evidence import build_fundamental_item
        item, errors = build_fundamental_item(self._artifact(), kind="fundamentals")
        self.assertEqual(errors, [])
        self.assertIsNotNone(item)
        self.assertEqual(item["trust_tier"], "caller_attested")
        self.assertEqual(item["reporting_period"], "FY2025")

    def test_manifest_verified_upgrades_tier(self):
        from app.financial_report_evidence import build_fundamental_item
        item, _ = build_fundamental_item(
            self._artifact(manifest_verified=True), kind="fundamentals")
        self.assertEqual(item["trust_tier"], "producer_manifest")

    def test_bad_host_bad_hash_empty_metrics_rejected(self):
        from app.financial_report_evidence import build_fundamental_item
        for bad in (
            self._artifact(source_url="https://evil.example.com/x.pdf"),
            self._artifact(sha256="nothex"),
            self._artifact(metrics={}),
            self._artifact(reporting_period=None),
            self._artifact(fetched_at=None, available_at=None,
                           published_at=None),
        ):
            with self.subTest(bad=bad):
                item, errors = build_fundamental_item(bad, kind="fundamentals")
                self.assertIsNone(item)
                self.assertTrue(errors)

    def test_payload_hash_mismatch_rejected(self):
        from app.financial_report_evidence import build_fundamental_item
        art = self._artifact(payload_bytes=b"actual content")
        item, errors = build_fundamental_item(art, kind="fundamentals")
        self.assertIsNone(item)
        self.assertIn("payload_sha256_mismatch", errors)

    def test_cutoff_enforces_contract(self):
        from datetime import datetime
        from app.financial_report_evidence import build_fundamental_item
        item, errors = build_fundamental_item(
            self._artifact(), kind="fundamentals",
            cutoff=datetime.fromisoformat("2026-01-10T00:00:00+00:00"))
        # metrics lack a recognized valuation multiple for valuation kind
        item2, errors2 = build_fundamental_item(
            self._artifact(), kind="valuation",
            cutoff=datetime.fromisoformat("2026-01-10T00:00:00+00:00"))
        self.assertIsNone(item2)
        self.assertTrue(errors2)


class ScannerDefectTests(unittest.TestCase):
    """V22-V29: malformed candidates, sector context, crash safety."""

    def _gates_clear(self):
        return {
            "market_regime": _Ev.item(value="bull"),
            "sector_participation": _Ev.item(
                value="leading_or_improving"),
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

    def _candidate(self, **overrides):
        cand = {
            "feature_bundle": {
                "wyckoff": {"status": "observed", "score": 80},
                "trend": {"status": "observed", "score": 75},
                "relative_strength": {"status": "observed", "score": 70},
                "broker": {"status": "observed", "score": 60},
                "volume": {"status": "observed", "score": 65},
                "liquidity": {"status": "observed", "score": 90},
                "sector": {"status": "observed", "score": 70},
                "smc": {"status": "experimental_only", "score": None},
            },
            "stage1_quality": "HIGH",
            "structure_confirmed": True,
            "liquidity_ok": True,
            "market_tradeable": True,
            "risk_evidence": self._gates_clear(),
            "trade_plan": _plan(),
        }
        cand.update(overrides)
        return cand

    def test_non_dict_candidate_does_not_crash_screen(self):
        screen = build_horizon_screen(
            {"AAA": "not-a-dict", "BBB": 42, "CCC": self._candidate()},
            decision_time=AS_OF)
        self.assertEqual(screen["symbols_evaluated"], 3)
        for sym in ("AAA", "BBB"):
            for h in ("t_plus_2", "swing", "positional", "investment"):
                out = screen["per_symbol"][sym]["horizons"][h]
                self.assertEqual(out["status"], "withheld")
                self.assertEqual(out["horizon_action"], "UNKNOWN")
        # Valid candidate still evaluates.
        self.assertEqual(screen["per_symbol"]["CCC"]["horizons"]
                         ["swing"]["status"], "scored")

    def test_sector_rotation_context_fills_missing_gate(self):
        cand = self._candidate(sector="Commercial Bank")
        del cand["risk_evidence"]["sector_participation"]
        rotation = {
            "status": "observed", "as_of_session": "2026-01-09",
            "sectors": {
                "Commercial Bank": {
                    "classification": "Leading",
                    "weighted_excess_return_pct": 4.2},
                "Insurance": {"classification": "Lagging",
                              "weighted_excess_return_pct": -3.1},
            },
        }
        screen = build_horizon_screen(
            {"AAA": cand}, decision_time=AS_OF, sector_rotation=rotation)
        gates = screen["per_symbol"]["AAA"]["horizons"]["swing"][
            "risk_gates"]["gates"]["sector_participation"]
        self.assertEqual(gates["status"], "pass")
        # Context-derived evidence is caller-attested, never trusted.
        self.assertFalse(screen["per_symbol"]["AAA"]["horizons"]["swing"]
                         ["risk_gates"]["trusted_eligible"])

    def test_sector_rotation_lagging_sector_blocks(self):
        cand = self._candidate(sector="Insurance")
        del cand["risk_evidence"]["sector_participation"]
        rotation = {
            "status": "observed", "as_of_session": "2026-01-09",
            "sectors": {"Insurance": {"classification": "Lagging",
                                      "weighted_excess_return_pct": -3.1}},
        }
        screen = build_horizon_screen(
            {"AAA": cand}, decision_time=AS_OF, sector_rotation=rotation)
        out = screen["per_symbol"]["AAA"]["horizons"]["swing"]
        self.assertIn("sector_participation",
                      out["risk_gates"]["hard_blocks"])

    def test_insufficient_sector_evidence_not_imputed(self):
        cand = self._candidate(sector="Commercial Bank")
        del cand["risk_evidence"]["sector_participation"]
        rotation = {"status": "insufficient_evidence", "sectors": {}}
        screen = build_horizon_screen(
            {"AAA": cand}, decision_time=AS_OF, sector_rotation=rotation)
        gate = screen["per_symbol"]["AAA"]["horizons"]["swing"][
            "risk_gates"]["gates"]["sector_participation"]
        self.assertEqual(gate["status"], "unavailable")

    def test_explicit_sector_evidence_not_overwritten(self):
        cand = self._candidate(sector="Commercial Bank")
        # Candidate supplies its own sector evidence; rotation must not
        # replace it.
        cand["risk_evidence"]["sector_participation"] = _Ev.item(
            value="neutral")
        rotation = {
            "status": "observed", "as_of_session": "2026-01-09",
            "sectors": {"Commercial Bank": {
                "classification": "Leading",
                "weighted_excess_return_pct": 4.2}},
        }
        screen = build_horizon_screen(
            {"AAA": cand}, decision_time=AS_OF, sector_rotation=rotation)
        gate = screen["per_symbol"]["AAA"]["horizons"]["swing"][
            "risk_gates"]["gates"]["sector_participation"]
        self.assertIn(gate["detail"], ("sector_alignment_neutral",))
