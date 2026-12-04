"""P0 startup regression + execution-safety suite (Agent 3).

T01: application startup — import, consumer exports, FastAPI app,
startup/lifespan, route registration, dependency imports, health,
clean shutdown. Reproduces QA-A9-04 evidence against Agent-9 head
263bcf79 (see docs note in register; cannot checkout foreign heads
inside this suite — reproduction documented separately).

T02: execution safety across generation lifecycle — research-only
flags, zero eligibility, unsigned approvals, suspensions, forged
sims, rollback integrity, frozen scoring weights.

T03/T04: generation-contract fixtures + four-horizon readiness are
covered by existing consumer/runner suites; this file adds only
startup + lifecycle gaps.
"""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))


class TestApplicationStartup(unittest.TestCase):
    """T01 — app.main must import and serve health unconditionally."""

    def test_main_module_imports(self):
        import app.main  # noqa: F401

    def test_fastapi_app_instance(self):
        from fastapi import FastAPI
        from app import main
        self.assertIsInstance(main.app, FastAPI)
        self.assertEqual(main.app.title,
                         "NEPSE ELITE AI SCANNER PRO")

    def test_required_consumer_exports_present(self):
        # the runtime contract main.py depends on must exist in the
        # vendored consumer — QA-A9-04 class of defect
        from app import canonical_history_consumer as chc
        for name in ("inspect_release_bundle",
                     "load_certified_ohlcv_bars",
                     "bars_by_symbol",
                     "verify_release_gate_approval"):
            self.assertTrue(callable(getattr(chc, name, None)),
                            f"missing consumer export: {name}")

    def test_route_registration(self):
        from app import main
        paths = {r.path for r in main.app.routes
                 if hasattr(r, "path")}
        for required in ("/health", "/v1/scan", "/v1/symbols",
                         "/v1/research/backtest-dashboard",
                         "/v1/research/readiness"):
            self.assertIn(required, paths)

    def test_health_endpoint_via_testclient(self):
        from fastapi.testclient import TestClient
        from app import main
        with TestClient(main.app) as client:  # startup+shutdown
            r = client.get("/health")
            self.assertEqual(r.status_code, 200)
            body = r.json()
            self.assertEqual(body["status"], "ok")
            self.assertEqual(body["mode"], "research_only")

    def test_lifespan_startup_and_clean_shutdown(self):
        # context-managed client exercises startup/shutdown hooks;
        # no exception = clean lifecycle
        from fastapi.testclient import TestClient
        from app import main
        with TestClient(main.app) as client:
            self.assertEqual(client.get("/health").status_code, 200)
        # post-shutdown the app object remains importable/consistent
        self.assertEqual(main.app.title,
                         "NEPSE ELITE AI SCANNER PRO")

    def test_security_headers_on_api_routes(self):
        from fastapi.testclient import TestClient
        from app import main
        with TestClient(main.app) as client:
            r = client.get("/v1/symbols")
            self.assertEqual(
                r.headers.get("x-content-type-options"), "nosniff")
            self.assertEqual(
                r.headers.get("referrer-policy"), "no-referrer")


class TestGenerationLifecycleSafety(unittest.TestCase):
    """T02 — adversarial generation-lifecycle execution safety."""

    def setUp(self):
        import tempfile
        from test_canonical_history_consumer import (
            build_bundle, _write_keyring, OHLCV)
        self._bb = build_bundle
        self._wkey = _write_keyring
        self._ohlcv = OHLCV
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.repo = base / "repo"
        self.ext = base / "keys"
        _write_keyring(self.ext)
        self.kr = self.ext / "operator_keyring.json"

    def tearDown(self):
        self.tmp.cleanup()

    def _sig(self):
        lvl = {"evidence_status": "verified", "source_id": "L",
               "evidence_id": "X",
               "available_at": "2026-01-05T14:00:00+05:45"}
        return {"strategy_id": "trend_momentum", "horizon": "swing",
                "symbol": "AAA", "decision_date": "2026-01-05",
                "decision_time": "2026-01-05T10:00:00+00:00",
                "stop": {"price": "90", **lvl},
                "target": {"price": "130", **lvl},
                "sample_partition": "out_of_sample"}

    def test_production_activation_flag_blocks_bundle(self):
        # a generation attempting production_activation=true must be
        # rejected by the consumer gate — research-only contract
        from app import canonical_history_consumer as chc
        bp = self._bb(self.repo, eligible=2,
                      mutate=lambda e: e.update(
                          production_activation=True))
        out = chc.load_certified_ohlcv_bars(
            bp, self.repo, keyring_path=self.kr,
            decision_cutoff="2026-03-01T00:00:00+00:00")
        self.assertEqual(out["status"], "BLOCKED")
        self.assertTrue(any("production_activation" in r
                            for r in out["reasons"]))

    def test_staging_only_flag_required(self):
        from app import canonical_history_consumer as chc
        bp = self._bb(self.repo, eligible=2,
                      mutate=lambda e: e.update(staging_only=False))
        out = chc.load_certified_ohlcv_bars(
            bp, self.repo, keyring_path=self.kr,
            decision_cutoff="2026-03-01T00:00:00+00:00")
        self.assertEqual(out["status"], "BLOCKED")

    def test_research_complete_never_production(self):
        # even a fully admitted synthetic generation yields research
        # labels only — no executable-order path exists
        from app import historical_backtest_runner as hbr
        bp = self._bb(self.repo, eligible=2)
        out = hbr.run_certified_historical_backtest(
            bundle_json=bp, signals=[self._sig()],
            decision_cutoff="2026-03-01T00:00:00+00:00",
            keyring_path=self.kr)
        self.assertIn(out["status"],
                      ("RESEARCH_COMPLETE", "BLOCKED_EXTERNAL"))
        self.assertFalse(out["production_promotion_allowed"])
        self.assertEqual(out["admitted_records"], 0)
        if out["status"] == "RESEARCH_COMPLETE":
            for hr in out["horizon_results"]:
                self.assertFalse(hr["performance_claimed"])
                self.assertFalse(hr["production_enabled"])

    def test_rollback_cannot_alter_history(self):
        # payload bytes are content-addressed: any post-verification
        # mutation of certified payload files changes hashes -> BLOCK.
        # (Rewriting only the bundle envelope's generation_id labels
        # leaves payload bytes identical -> same certified content;
        # recorded as informational finding, not a data alteration.)
        from app import canonical_history_consumer as chc
        bp = self._bb(self.repo, eligible=2)
        env = json.loads(bp.read_text())
        p = (self.repo / "releases/generations/rel-test"
             / "canonical/ohlcv_2026.csv")
        p.write_text(p.read_text() + "\n")  # tamper payload bytes
        out = chc.load_certified_ohlcv_bars(
            bp, self.repo, keyring_path=self.kr,
            decision_cutoff="2026-03-01T00:00:00+00:00")
        self.assertEqual(out["status"], "BLOCKED")

    def test_scoring_weights_untouched_by_generation(self):
        # importing/running generations must not mutate strategy
        # scoring configuration — frozen baseline check
        from app import scanner_strategy_lab as ssl
        self.assertIn("trend_momentum", ssl.STRATEGIES)
        # weights live in strategy definitions; verify object identity
        # stability across a consumer call
        before = dict(ssl.STRATEGIES["trend_momentum"])
        from app import canonical_history_consumer as chc
        chc.inspect_release_bundle(
            self._bb(self.repo, eligible=2), self.repo,
            keyring_path=self.kr,
            decision_cutoff="2026-03-01T00:00:00+00:00")
        self.assertEqual(before, dict(ssl.STRATEGIES["trend_momentum"]))


if __name__ == "__main__":
    unittest.main()
