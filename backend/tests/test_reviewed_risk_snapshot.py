"""Physical synthetic end-to-end risk snapshot tests; never authorize trades."""
import copy
import hashlib
import hmac
import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from app.evidence_store import persist_evidence_batch
from app.raw_capture import build_capture_manifest
from app.reviewed_capture_readback import read_bronze_capture, read_reviewed_capture
from app.reviewed_capture_verification import normalized_record_sha256
from app.reviewed_risk_snapshot import (
    evaluate_reviewed_risk_snapshot, _verified_open_session_days,
    _unresolved_open_session_days,
)
from app.source_trust_registry import (
    SourcePolicy, REQUIRED_CHECKS, build_source_registry,
    build_promotion_event, append_promotion_event,
)


class ReviewedRiskSnapshotTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # These synthetic HTTP regressions intentionally exceed the production
        # per-process budget; isolate them from rate-limit acceptance tests.
        cls._research_limit_patch = patch("app.broker_research_security.LIMIT", 1000)
        cls._research_limit_patch.start()
        cls.addClassCleanup(cls._research_limit_patch.stop)
        cls._research_global_limit_patch = patch(
            "app.broker_research_security.GLOBAL_LIMIT", 1000
        )
        cls._research_global_limit_patch.start()
        cls.addClassCleanup(cls._research_global_limit_patch.stop)
        cls._research_global_limit_patch = patch(
            "app.broker_research_security.GLOBAL_LIMIT", 1000
        )
        cls._research_global_limit_patch.start()
        cls.addClassCleanup(cls._research_global_limit_patch.stop)
        cls.tmp = TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        root = Path(cls.tmp.name)
        cls.db = root / "evidence.duckdb"
        cls.captures = root / "captures"
        cls.ledger = root / "ledger.jsonl"
        cls.manifest = root / "manifest.json"
        cls.key = b"synthetic-review-key-not-for-production"
        cutoff = datetime.now(timezone.utc) - timedelta(minutes=1)
        cls.cutoff = cutoff.isoformat().replace("+00:00", "Z")
        available = (cutoff - timedelta(minutes=5)).isoformat().replace("+00:00", "Z")
        requested = (cutoff - timedelta(minutes=6)).isoformat().replace("+00:00", "Z")
        session = cutoff.astimezone(timezone(timedelta(hours=5, minutes=45))).date().isoformat()
        cls.session_date = session
        records = []
        for base, count, kind in ((0, 281, "equity"), (1000, 47, "mutual_fund")):
            for i in range(base, base + count):
                records.append({
                    "security_id": f"SEC{i}", "symbol": f"SYM{i}",
                    "instrument_type": kind, "status": "active",
                    "valid_from": "2020-01-01", "valid_to": None,
                    "evidence_id": f"E{i}", "source_id": "synthetic-source",
                    "source_tier": "primary", "source_record_id": f"R{i}",
                })
        manifest = {"schema_version": 1, "as_of": session,
                    "published_at": requested, "records": records}
        cls.manifest.write_text(json.dumps(manifest))
        cls.manifest_sha = hashlib.sha256(cls.manifest.read_bytes()).hexdigest()
        cls.registry = build_source_registry([SourcePolicy(
            source_id="synthetic-source", publisher_name="Synthetic test",
            trust_tier="exchange_primary", allowed_record_types=("ohlcv",),
            canonical_record_types=("ohlcv",), status="active",
            effective_from="2020-01-01", effective_to=None,
            reviewer="synthetic-reviewer", reviewed_at="2020-01-01T00:00:00Z",
            evidence_refs=("synthetic-only",),
        )])
        cls.registry_sha = cls.registry["registry_sha256"]
        slots = {
            "market_regime": {"value": "bull"},
            "sector_participation": {"value": "leading", "excess_return": "0.05"},
            "candidate_classification": {"value": "early_accumulation_candidate"},
            "late_stage_advance": {"value": False},
            "false_breakout": {"value": False},
            "relative_strength": {"value": "0.03"},
            "reward_risk": {"value": "2.5"},
            "position_concentration_pct": {"value": "5"},
            "corporate_action_status": {"value": "clear"},
            "data_freshness": {"value": cutoff.date().isoformat()},
            "chronology_status": {"value": "verified"},
            "quarantine_status": {"value": "clean"},
            "broker_identity_status": {"value": "verified"},
            "execution_constraints": {"value": "clear"},
            "liquidity": {"value": {"turnover": "5000000", "spread_pct": "1.0"}},
        }
        # This fixture demonstrates binding, NOT an approved mapping from
        # actual OHLCV to every risk slot. All rows and signatures are synthetic.
        history = []
        # Leave one full, pre-cutoff calendar date after the last candle so
        # stale-tail tests can add a newer verified session without losing 252 rows.
        last = cutoff.date() - timedelta(days=2)
        for index in range(252):
            day = last - timedelta(days=251-index)
            close = 100 + index
            history.append({
                "symbol": "SYM1", "security_id": "SEC1",
                "session_date": day.isoformat(), "available_at": day.isoformat()+"T12:00:00Z",
                "completed": True, "open": close-0.5, "high": close+0.1,
                "low": close-1, "close": close,
                "volume": 30000 if index == 251 else 10000,
            })
        payload = json.dumps({"slots": slots, "history": history}, sort_keys=True).encode()
        capture_manifest = build_capture_manifest(
            payload, source_id="synthetic-source", source_url="https://example.invalid",
            request_method="GET", request_metadata={}, requested_at=requested,
            received_at=available, claimed_session_date=session,
            fetch_id="synthetic-fetch", parser_version="test-v1",
        )
        rows = []
        for i, (slot, value) in enumerate(slots.items(), 1):
            rows.append({
                "record_type": "ohlcv", "session_date": session, "source_row_number": i,
                "symbol": "SYM1", "security_id": "SEC1", "horizon": "swing",
                "decision_cutoff": cls.cutoff, "policy_version": "v3.1.1",
                "schema_version": "test-v1", "risk_gate_slot": slot,
                "risk_gate_input": value,
            })
        rows.append({
            **rows[0], "source_row_number": 16, "risk_gate_slot": "price_history",
            "history": history, "reviewed_sessions": [r["session_date"] for r in history],
        })
        persist_evidence_batch(payload, capture_manifest, rows,
                               storage_root=cls.captures, database_path=cls.db)
        raw_sha = capture_manifest["payload_sha256"]
        cls.ids = []
        cls.attestations = {}
        cls.latest_verified_session = history[-1]["session_date"]
        cls.session_calendar = {
            date.fromisoformat(row["session_date"]): {
                "status": "verified_open", "source_id": "synthetic-source",
                "raw_evidence_sha256": "a" * 64,
                "verified_at_utc": cls.cutoff,
            }
            for row in history
        }
        for i, slot in enumerate([*slots, "price_history"], 1):
            rid = hashlib.sha256(
                f"synthetic-fetch:synthetic-source:{raw_sha}:{i}:test-v1".encode()
            ).hexdigest()
            if slot == "price_history":
                cls.history_id = rid
            else:
                cls.ids.append(rid)
            record, raw = read_bronze_capture(rid, database_path=cls.db,
                                              capture_root=cls.captures)
            decision_id = f"synthetic-promotion-{i}"
            validation = {
                **{k: record[k] for k in (
                    "symbol", "security_id", "horizon", "decision_cutoff",
                    "policy_version", "record_id", "source_id", "record_type",
                    "parser_version", "schema_version",
                )},
                "payload_sha256": raw_sha,
                "normalized_record_sha256": normalized_record_sha256(record),
                "registry_sha256": cls.registry_sha, "decision_id": decision_id,
                "validation_id": f"validation-{i}", "reviewer": "synthetic-reviewer",
                "validated_at": cls.cutoff, "risk_gate_slot": slot,
                "risk_gate_input_status": "verified",
                "checks": {k: "passed" for k in REQUIRED_CHECKS["ohlcv"]},
                "evidence_refs": {k: ["synthetic-only"] for k in REQUIRED_CHECKS["ohlcv"]},
            }
            validation["signature"] = hmac.new(
                cls.key, json.dumps(validation, sort_keys=True, separators=(",", ":")).encode(),
                hashlib.sha256,
            ).hexdigest()
            event = build_promotion_event(
                decision_id=decision_id, action="promote", record=record,
                registry=cls.registry, raw_payload_sha256=hashlib.sha256(raw).hexdigest(),
                validation=validation, decision_time=cls.cutoff,
                trusted_registry_sha256=cls.registry_sha,
                reviewer_keys={"synthetic-reviewer": cls.key},
            )
            if not event["accepted"]:
                raise AssertionError(event)
            cls.head = append_promotion_event(cls.ledger, event)["event"]["event_sha256"]
            cls.attestations[rid] = {"decision_id": decision_id, "validation": validation}
        cls.ledger_sha = hashlib.sha256(cls.ledger.read_bytes()).hexdigest()

    def evaluate(self, **overrides):
        args = dict(
            symbol="SYM1", horizon="swing", decision_cutoff=self.cutoff,
            record_ids=list(self.ids), manifest_path=self.manifest,
            manifest_sha256=self.manifest_sha, database_path=self.db,
            capture_root=self.captures, registry=self.registry,
            registry_sha256=self.registry_sha, ledger_path=self.ledger,
            ledger_head=self.head, ledger_sha256=self.ledger_sha,
            reviewer_keys={"synthetic-reviewer": self.key}, attestations=self.attestations,
            session_calendar=self.session_calendar,
        )
        args.update(overrides)
        result = evaluate_reviewed_risk_snapshot(**args)
        self.assertEqual(result["decision"], "NO_TRADE")
        self.assertFalse(result["production_eligible"])
        self.assertFalse(result["buy_authorized"])
        self.assertTrue(result["research_only"])
        return result

    def test_signed_physical_snapshot_reuses_risk_math_but_never_buy(self):
        result = self.evaluate(record_ids=[*self.ids, self.history_id])
        self.assertEqual(result["reason"], "production_gate_mapping_not_qualified")
        self.assertEqual(result["latest_verified_session"], self.latest_verified_session)
        self.assertEqual(result["reviewed_price_features"]["session_coverage_status"], "current")
        self.assertTrue(result["legacy_risk_result"]["trusted_eligible"])
        self.assertEqual(len(result["evidence"]), 16)
        self.assertEqual(
            [item.get("session_date") for item in result["evidence"]],
            [self.session_date] * 16,
            "each reference must retain its own signed session date",
        )
        self.assertEqual(set(result["named_gate_status"].values()), {"unavailable"})

    def test_future_signed_session_date_is_rejected(self):
        from unittest.mock import patch
        from app.reviewed_risk_snapshot import evaluate_reviewed_risk_snapshot
        # A signed row cannot move its session date past the local decision day.
        record_ids = [*self.ids, self.history_id]
        future_day = (date.fromisoformat(self.session_date)
                      + timedelta(days=1)).isoformat()
        with patch("app.reviewed_risk_snapshot.read_reviewed_capture") as read:
            original = read_reviewed_capture
            def capture(record_id, **kwargs):
                record, payload = original(record_id, **kwargs)
                if record_id == record_ids[0]:
                    record = {**record, "session_date": future_day}
                return record, payload
            read.side_effect = capture
            result = self.evaluate(record_ids=record_ids)
        self.assertEqual(result["reason"], "signed_session_date_after_cutoff")

    def test_one_unverified_session_withholds_history_derived_gates(self):
        calendar = copy.deepcopy(self.session_calendar)
        missing_day = date.fromisoformat(self.latest_verified_session) - timedelta(days=30)
        calendar.pop(missing_day, None)
        result = self.evaluate(
            record_ids=[*self.ids, self.history_id],
            session_calendar=calendar,
        )
        features = result["reviewed_price_features"]
        self.assertEqual(features["session_coverage_status"], "stale_or_unverified")
        self.assertIn(missing_day.isoformat(), features["unverified_history_sessions"])
        self.assertEqual(result["named_gate_research"]["trend_structure"]["research_status"],
                         "unavailable")

    def test_session_calendar_verification_after_cutoff_is_not_eligible(self):
        calendar = copy.deepcopy(self.session_calendar)
        latest = date.fromisoformat(self.latest_verified_session)
        calendar[latest]["verified_at_utc"] = "2099-01-01T00:00:00Z"
        result = self.evaluate(
            record_ids=[*self.ids, self.history_id],
            session_calendar=calendar,
        )
        expected_latest = (date.fromisoformat(self.latest_verified_session)
                           - timedelta(days=1)).isoformat()
        self.assertEqual(result["latest_verified_session"], expected_latest)
        self.assertEqual(result["reviewed_price_features"]["session_coverage_status"],
                         "stale_or_unverified")

    def test_invalid_calendar_attestation_after_last_candle_blocks_current_coverage(self):
        calendar = copy.deepcopy(self.session_calendar)
        next_day = date.fromisoformat(self.latest_verified_session) + timedelta(days=1)
        cutoff_day = datetime.fromisoformat(
            self.cutoff.replace("Z", "+00:00")
        ).astimezone(timezone(timedelta(hours=5, minutes=45))).date()
        self.assertLess(next_day, cutoff_day)
        calendar[next_day] = {
            "status": "verified_open",
            "source_id": "calendar-source",
            "raw_evidence_sha256": "not-a-sha256",
            "verified_at_utc": self.cutoff,
        }
        result = self.evaluate(
            record_ids=[*self.ids, self.history_id],
            session_calendar=calendar,
        )
        features = result["reviewed_price_features"]
        self.assertEqual(features["last_session"], self.latest_verified_session)
        self.assertEqual(features["session_coverage_status"], "stale_or_unverified")
        self.assertEqual(features["unresolved_open_sessions"], [next_day.isoformat()])
        self.assertEqual(
            result["named_gate_research"]["data_quality"]["research_status"],
            "unavailable",
        )

    def test_uppercase_calendar_digest_preserves_verified_session_semantics(self):
        cutoff = datetime.fromisoformat(self.cutoff.replace("Z", "+00:00"))
        session_day = date.fromisoformat(self.latest_verified_session)
        calendar = {
            session_day: {
                "status": "verified_open",
                "source_id": "calendar-source",
                "raw_evidence_sha256": "A" * 64,
                "verified_at_utc": self.cutoff,
            }
        }

        self.assertEqual(
            _verified_open_session_days(calendar, cutoff),
            {session_day.isoformat()},
        )
        self.assertEqual(_unresolved_open_session_days(calendar, cutoff), set())

    def test_malformed_open_session_calendar_date_fails_closed(self):
        calendar = copy.deepcopy(self.session_calendar)
        calendar["2026-02-30"] = {
            "status": "verified_open",
            "source_id": "calendar-source",
            "raw_evidence_sha256": "a" * 64,
            "verified_at_utc": self.cutoff,
        }
        result = self.evaluate(
            record_ids=[*self.ids, self.history_id],
            session_calendar=calendar,
        )
        self.assertEqual(result["reason"], "invalid_review_configuration_or_evidence")
        self.assertFalse(result["production_eligible"])
        self.assertFalse(result["buy_authorized"])

    def test_unresolved_open_session_inside_history_window_blocks_current_coverage(self):
        import importlib
        from unittest.mock import patch
        snapshot_module = importlib.import_module("app.reviewed_risk_snapshot")
        record_ids = [*self.ids, self.history_id]
        original = read_reviewed_capture
        missing_day = self.latest_verified_session
        def history_with_gap(record_id, **kwargs):
            record, payload = original(record_id, **kwargs)
            if record_id == self.history_id:
                history = list(record["history"])
                missing_day = history[100]["session_date"]
                history = history[:100] + history[101:]
                record = {
                    **record, "history": history,
                    "reviewed_sessions": [row["session_date"] for row in history],
                }
                history_with_gap.missing_day = missing_day
            return record, payload
        calendar = copy.deepcopy(self.session_calendar)
        with patch.object(snapshot_module, "read_reviewed_capture",
                          side_effect=history_with_gap):
            # The calendar knows this was an open session, but its verification
            # happened after the decision cutoff, so it was unresolved then.
            result = self.evaluate(record_ids=record_ids, session_calendar=calendar)
        unresolved_day = history_with_gap.missing_day
        calendar[date.fromisoformat(unresolved_day)]["verified_at_utc"] = "2099-01-01T00:00:00Z"
        with patch.object(snapshot_module, "read_reviewed_capture",
                          side_effect=history_with_gap):
            result = self.evaluate(record_ids=record_ids, session_calendar=calendar)
        features = result["reviewed_price_features"]
        self.assertEqual(features["last_session"], self.latest_verified_session)
        self.assertEqual(features["latest_verified_session"], self.latest_verified_session)
        self.assertEqual(features["missing_history_sessions"], [])
        self.assertEqual(features["unresolved_open_sessions"], [unresolved_day])
        self.assertEqual(features["session_coverage_status"], "stale_or_unverified")
        self.assertEqual(result["named_gate_research"]["data_quality"]["research_status"],
                         "unavailable")

    def test_evidence_freshness_age_guard_with_matching_cutoff_and_manifest(self):
        cutoff = datetime.fromisoformat(self.cutoff.replace("Z", "+00:00"))
        manifest = json.loads(self.manifest.read_text(encoding="utf-8"))
        nepal_day = cutoff.astimezone(timezone(timedelta(hours=5, minutes=45))).date()
        self.assertEqual(manifest["as_of"], nepal_day.isoformat())
        record_ids = [*self.ids, self.history_id]

        # Same pinned manifest, signed captures and request cutoff: first evaluate
        # just inside the seven-day window, then advance only the server clock.
        with patch("app.reviewed_risk_snapshot._utc_now",
                   return_value=cutoff + timedelta(minutes=1)):
            fresh = self.evaluate(record_ids=record_ids)
        self.assertEqual(len(fresh["evidence"]), 16)
        self.assertEqual(fresh["reason"], "production_gate_mapping_not_qualified")

        with patch("app.reviewed_risk_snapshot._utc_now",
                   return_value=cutoff + timedelta(days=7, seconds=1)):
            stale = self.evaluate(record_ids=record_ids)
        self.assertEqual(stale["reason"], "stale_or_future_gate_input")
        self.assertEqual(stale["evidence"], [])
        self.assertIsNone(stale["legacy_risk_result"])

    def test_stale_history_cannot_pass_price_derived_research_gates(self):
        calendar = copy.deepcopy(self.session_calendar)
        newer_day = (
            date.fromisoformat(self.latest_verified_session) + timedelta(days=1)
        )
        cutoff_local_day = datetime.fromisoformat(
            self.cutoff.replace("Z", "+00:00")
        ).astimezone(timezone(timedelta(hours=5, minutes=45))).date()
        self.assertLess(newer_day, cutoff_local_day)
        calendar[newer_day] = {
            "status": "verified_open", "source_id": "synthetic-source",
            "raw_evidence_sha256": "a" * 64, "verified_at_utc": self.cutoff,
        }
        result = self.evaluate(
            record_ids=[*self.ids, self.history_id],
            session_calendar=calendar,
        )
        features = result["reviewed_price_features"]
        self.assertEqual(features["history_sessions"], 252)
        self.assertEqual(features["last_session"], self.latest_verified_session)
        self.assertEqual(features["latest_verified_session"], newer_day.isoformat())
        self.assertEqual(features["trend"]["status"], "observed")
        self.assertEqual(features["session_coverage_status"], "stale_or_unverified")
        self.assertEqual(features["research_checks"]["data_quality"], "unavailable")
        self.assertEqual(features["research_checks"]["trend_structure"], "unavailable")
        self.assertEqual(features["research_checks"]["volume_confirmation"], "unavailable")
        for name in ("data_quality", "trend_structure", "volume_confirmation"):
            self.assertEqual(result["named_gate_research"][name]["research_status"],
                             "unavailable")

    def test_price_history_slot_rejects_non_ohlcv_record(self):
        from unittest.mock import patch
        from app.reviewed_risk_snapshot import (
            _BASE_SLOTS, evaluate_reviewed_risk_snapshot,
        )

        now = datetime.now(timezone.utc)
        cutoff = (now - timedelta(minutes=1)).isoformat().replace("+00:00", "Z")
        available = (now - timedelta(minutes=2)).isoformat().replace("+00:00", "Z")
        session_date = datetime.fromisoformat(cutoff.replace("Z", "+00:00")).astimezone(
            timezone(timedelta(hours=5, minutes=45))).date().isoformat()
        slots = sorted(_BASE_SLOTS) + ["price_history"]
        record_ids = [f"{index:064x}" for index in range(1, len(slots) + 1)]
        attestations = {}
        captures = []
        for record_id, slot in zip(record_ids, slots):
            decision_id = f"synthetic-{slot}"
            validation = {
                "risk_gate_slot": slot,
                "risk_gate_input_status": "verified",
                "decision_id": decision_id,
                "validation_id": f"validation-{slot}",
                "reviewer": "synthetic-reviewer",
                "validated_at": cutoff,
            }
            attestations[record_id] = {
                "decision_id": decision_id, "validation": validation,
            }
            record = {
                "record_id": record_id, "risk_gate_slot": slot,
                "record_type": "floorsheet" if slot == "price_history" else "ohlcv",
                "symbol": "SYM1", "security_id": "SEC1", "horizon": "swing",
                "decision_cutoff": cutoff, "policy_version": "v3.1.1",
                "source_id": "synthetic-source", "parser_version": "test-v1",
                "schema_version": "test-v1", "source_payload_sha256": "a" * 64,
                "available_at": available, "session_date": session_date,
                "risk_gate_input": {"value": "clear"},
            }
            captures.append((record, b"synthetic-only"))

        with patch(
            "app.reviewed_risk_snapshot.load_pinned_security_lookup",
            return_value=lambda symbol: {"symbol": "SYM1", "security_id": "SEC1"},
        ), patch(
            "app.reviewed_risk_snapshot.load_verified_ledger_snapshot",
            return_value=object(),
        ), patch(
            "app.reviewed_risk_snapshot.read_reviewed_capture",
            side_effect=captures,
        ):
            result = evaluate_reviewed_risk_snapshot(
                symbol="SYM1", horizon="swing", decision_cutoff=cutoff,
                record_ids=record_ids, manifest_path="unused",
                manifest_sha256="a" * 64, database_path="unused",
                capture_root="unused", registry={}, registry_sha256="a" * 64,
                ledger_path="unused", ledger_head="a" * 64,
                ledger_sha256="a" * 64, reviewer_keys={},
                attestations=attestations, session_calendar={},
            )
        self.assertEqual(result["reason"], "price_history_requires_ohlcv_record")
        self.assertFalse(result["buy_authorized"])

    def test_real_envelope_boundary_rejects_reviewed_bronze(self):
        from unittest.mock import patch
        from app.buy_qualification import create_qualification_envelope

        with patch("app.reviewed_risk_snapshot.create_qualification_envelope",
                   wraps=create_qualification_envelope) as issue:
            result = self.evaluate(record_ids=[*self.ids, self.history_id])
        issue.assert_called_once()
        args = issue.call_args.kwargs
        self.assertEqual(args["requested_symbol"], "SYM1")
        self.assertEqual(args["requested_horizon"], "swing")
        self.assertEqual(args["decision_cutoff"], self.cutoff)
        self.assertEqual(args["evidence_record_ids"], [*self.ids, self.history_id])
        for rid in args["evidence_record_ids"]:
            record = args["evidence_record_lookup"](rid)
            self.assertEqual(hashlib.sha256(record["payload_bytes"]).hexdigest(),
                             record["source_payload_sha256"])
            normalized_record = {
                key: value for key, value in record.items()
                if key not in {
                    "payload_bytes", "normalized_record_bytes",
                    "normalized_record_sha256",
                }
            }
            self.assertEqual(
                hashlib.sha256(record["normalized_record_bytes"]).hexdigest(),
                record["normalized_record_sha256"],
            )
            self.assertEqual(json.loads(record["normalized_record_bytes"]),
                             normalized_record)
            self.assertEqual(record["source_validation_status"], "review_required")
            self.assertEqual(record["finality_status"], "provisional")
        self.assertEqual(result["qualification_status"], "withheld")
        self.assertEqual(result["qualification_reason"], "evidence_not_independently_verified_and_final")

    def test_unexpected_envelope_result_still_cannot_authorize(self):
        from unittest.mock import patch

        with patch("app.reviewed_risk_snapshot.create_qualification_envelope",
                   return_value=object()) as issue:
            result = self.evaluate(record_ids=[*self.ids, self.history_id])
        issue.assert_called_once()
        self.assertEqual(result["qualification_status"], "withheld")
        self.assertEqual(result["qualification_reason"], "unexpected_envelope_withheld")
        self.assertFalse(result["buy_authorized"])
        self.assertFalse(result["production_eligible"])

    def test_missing_record(self):
        self.assertEqual(self.evaluate(record_ids=self.ids[:-1])["reason"], "incomplete_gate_inputs")

    def test_duplicate_record(self):
        self.assertEqual(self.evaluate(record_ids=self.ids[:-1]+self.ids[:1])["reason"],
                         "invalid_or_duplicate_record_ids")

    def test_missing_review_attestation(self):
        self.assertEqual(self.evaluate(attestations={})["reason"], "review_attestation_missing")

    def test_forged_slot(self):
        a = copy.deepcopy(self.attestations)
        a[self.ids[0]]["validation"]["risk_gate_slot"] = "reward_risk"
        self.assertIsNone(self.evaluate(attestations=a)["legacy_risk_result"])

    def test_forged_review_status(self):
        a = copy.deepcopy(self.attestations)
        a[self.ids[0]]["validation"]["risk_gate_input_status"] = "unreviewed"
        self.assertIsNone(self.evaluate(attestations=a)["legacy_risk_result"])

    def test_wrong_symbol(self):
        self.assertIsNone(self.evaluate(symbol="SYM2")["legacy_risk_result"])

    def test_wrong_horizon(self):
        self.assertIsNone(self.evaluate(horizon="positional")["legacy_risk_result"])

    def test_wrong_cutoff(self):
        earlier = (datetime.fromisoformat(self.cutoff.replace("Z", "+00:00"))
                   - timedelta(seconds=1)).isoformat()
        self.assertIsNone(self.evaluate(decision_cutoff=earlier)["legacy_risk_result"])

    def test_future_cutoff(self):
        self.assertEqual(self.evaluate(decision_cutoff="2099-01-01T00:00:00Z")["reason"],
                         "future_cutoff")

    def test_wrong_manifest_digest(self):
        self.assertEqual(self.evaluate(manifest_sha256="0"*64)["reason"],
                         "canonical_identity_unavailable")

    def test_wrong_ledger_digest(self):
        self.assertIsNone(self.evaluate(ledger_sha256="0"*64)["legacy_risk_result"])

    def test_wrong_reviewer(self):
        self.assertIsNone(self.evaluate(reviewer_keys={})["legacy_risk_result"])

    def test_investment_needs_additional_slot(self):
        self.assertEqual(self.evaluate(horizon="investment")["reason"],
                         "incomplete_gate_inputs")


    def test_result_binds_review_and_both_evidence_digests(self):
        result = self.evaluate()
        self.assertEqual(result["manifest_sha256"], self.manifest_sha)
        self.assertEqual(result["registry_sha256"], self.registry_sha)
        self.assertEqual(result["ledger_head"], self.head)
        self.assertEqual(result["ledger_sha256"], self.ledger_sha)
        for ref in result["evidence"]:
            validation = self.attestations[ref["record_id"]]["validation"]
            self.assertEqual(ref["raw_sha256"], validation["payload_sha256"])
            self.assertEqual(ref["normalized_sha256"], validation["normalized_record_sha256"])
            self.assertEqual(ref["promotion_decision_id"], validation["decision_id"])
            self.assertEqual(ref["validation_id"], validation["validation_id"])
            self.assertEqual(ref["reviewer"], validation["reviewer"])
            self.assertEqual(ref["validated_at"], validation["validated_at"])
        self.assertEqual(len({r["normalized_sha256"] for r in result["evidence"]}), 15)
        self.assertEqual(len({r["raw_sha256"] for r in result["evidence"]}), 1)

    def test_ledger_change_during_evaluation_denies_snapshot(self):
        from unittest.mock import patch
        from app.risk_gates import evaluate_risk_gates
        original = self.ledger.read_bytes()

        def changed(*args, **kwargs):
            outcome = evaluate_risk_gates(*args, **kwargs)
            self.ledger.write_bytes(original + b" ")
            return outcome

        try:
            with patch("app.reviewed_risk_snapshot.evaluate_risk_gates", side_effect=changed):
                result = self.evaluate()
            self.assertEqual(result["reason"], "promotion_snapshot_changed")
            self.assertIsNone(result["legacy_risk_result"])
        finally:
            self.ledger.write_bytes(original)


    def test_named_research_gate_mapping_never_activates_production(self):
        result = self.evaluate()
        gates = result["named_gate_research"]
        self.assertEqual(len(gates), 10)
        for name in ("data_quality", "trend_structure", "volume_confirmation"):
            self.assertEqual(gates[name]["research_status"], "unavailable")
            self.assertFalse(gates[name]["eligible"])
            self.assertFalse(gates[name]["trusted_eligible"])
        for name in ("market_regime", "sector_strength", "relative_strength",
                     "broker_trust", "liquidity_execution",
                     "corporate_action", "reward_risk"):
            self.assertEqual(gates[name]["research_status"], "pass", name)
            self.assertTrue(gates[name]["eligible"], name)
            self.assertTrue(gates[name]["trusted_eligible"], name)
        for gate in gates.values():
            self.assertEqual(gate["production_status"], "not_activated")

    def test_bound_gate_mapping_requires_exact_source_slots_and_current_history(self):
        from app.buy_qualification import _REQUIRED_GATES
        from app.reviewed_risk_snapshot import (
            _GATE_SOURCE_SLOTS, _map_bound_named_gates,
        )

        legacy_names = (
            "stale_or_invalid_data", "unresolved_chronology",
            "quarantined_records", "market_regime", "sector_participation",
            "relative_strength", "unsupported_broker_identity", "illiquidity",
            "execution_settlement", "corporate_action_uncertainty", "reward_risk",
        )
        legacy = {
            "eligible": True,
            "trusted_eligible": True,
            "gates": {name: {"status": "pass"} for name in legacy_names},
        }
        slots = sorted({slot for values in _GATE_SOURCE_SLOTS.values()
                        for slot in values})
        refs = [
            {
                "slot": slot, "record_id": f"{index:064x}",
                "raw_sha256": "a" * 64, "normalized_sha256": "b" * 64,
            }
            for index, slot in enumerate(slots, 1)
        ]
        features = {
            "session_coverage_status": "current",
            "research_checks": {
                "data_quality": "pass",
                "trend_structure": "pass",
                "volume_confirmation": "pass",
            },
        }

        gates = _map_bound_named_gates(legacy, features, refs)
        self.assertEqual(set(gates), set(_REQUIRED_GATES))
        self.assertTrue(all(gate["eligible"] and gate["trusted_eligible"]
                            for gate in gates.values()))
        self.assertTrue(all(gate["production_status"] == "not_activated"
                            for gate in gates.values()))
        self.assertEqual(
            gates["trend_structure"]["source_record_ids"],
            [next(ref["record_id"] for ref in refs if ref["slot"] == "price_history")],
        )

        # Sector warnings are explicitly tolerated by the existing risk math;
        # absent trend/volume confirmation is not silently promoted.
        legacy["gates"]["sector_participation"]["status"] = "warn"
        features["research_checks"]["trend_structure"] = "warn"
        gates = _map_bound_named_gates(legacy, features, refs)
        self.assertTrue(gates["sector_strength"]["eligible"])
        self.assertFalse(gates["trend_structure"]["eligible"])
        self.assertFalse(gates["trend_structure"]["trusted_eligible"])

        # Any unmapped hard risk block also prevents every named gate from
        # becoming qualification-eligible.
        legacy["eligible"] = False
        gates = _map_bound_named_gates(legacy, features, refs)
        self.assertTrue(all(not gate["eligible"] and not gate["trusted_eligible"]
                            for gate in gates.values()))

        # Missing history reference or non-current coverage withholds all
        # price-derived gates even when legacy inputs otherwise pass.
        legacy["eligible"] = True
        features["research_checks"]["trend_structure"] = "pass"
        no_history = [ref for ref in refs if ref["slot"] != "price_history"]
        gates = _map_bound_named_gates(legacy, features, no_history)
        for name in ("data_quality", "trend_structure", "volume_confirmation"):
            self.assertEqual(gates[name]["research_status"], "unavailable")
            self.assertFalse(gates[name]["trusted_eligible"])
        features["session_coverage_status"] = "stale_or_unverified"
        gates = _map_bound_named_gates(legacy, features, refs)
        for name in ("data_quality", "trend_structure", "volume_confirmation"):
            self.assertEqual(gates[name]["research_status"], "unavailable")
            self.assertFalse(gates[name]["eligible"])
            self.assertFalse(gates[name]["trusted_eligible"])

    def test_named_mapping_preserves_block_warn_and_missing(self):
        from app.reviewed_risk_snapshot import _describe_named_gates
        legacy = {"gates": {
            "stale_or_invalid_data": {"status": "warn"},
            "unresolved_chronology": {"status": "pass"},
            "quarantined_records": {"status": "pass"},
            "illiquidity": {"status": "block"},
            "execution_settlement": {"status": "pass"},
            "market_regime": {"status": "pass"},
        }}
        gates = _describe_named_gates(legacy)
        self.assertEqual(gates["data_quality"]["research_status"], "warn")
        self.assertEqual(gates["liquidity_execution"]["research_status"], "block")
        self.assertEqual(gates["relative_strength"]["research_status"], "unavailable")
        self.assertEqual(gates["market_regime"]["research_status"], "pass")
        self.assertFalse(any(g["eligible"] for g in gates.values()))

    def test_partial_group_cannot_pass(self):
        from app.reviewed_risk_snapshot import _describe_named_gates
        gates = _describe_named_gates({"gates": {"illiquidity": {"status": "pass"}}})
        self.assertEqual(gates["liquidity_execution"]["research_status"], "unavailable")

    def test_extra_legacy_risk_checks_are_not_discarded(self):
        result = self.evaluate()
        for name in ("distribution_risk", "late_stage_advance",
                     "false_breakout", "position_concentration"):
            self.assertEqual(result["unmapped_risk_checks"][name],
                             result["legacy_risk_result"]["gates"][name])

    def test_denied_snapshot_never_reports_research_pass(self):
        result = self.evaluate(attestations={})
        self.assertEqual(set(g["research_status"] for g in
                             result["named_gate_research"].values()), {"unavailable"})
        self.assertEqual(result["unmapped_risk_checks"], {})

    def test_authenticated_http_uses_physical_reviewed_provider(self):
        import os
        from unittest.mock import patch
        from fastapi.testclient import TestClient
        from app.main import app
        from app.reviewed_risk_provider import ReviewedRiskProvider

        provider = ReviewedRiskProvider(
            manifest_path=self.manifest, manifest_sha256=self.manifest_sha,
            database_path=self.db, capture_root=self.captures,
            registry=self.registry, registry_sha256=self.registry_sha,
            ledger_path=self.ledger, ledger_head=self.head,
            ledger_sha256=self.ledger_sha,
            reviewer_keys={"synthetic-reviewer": self.key},
            attestations=self.attestations,
            session_calendar=self.session_calendar,
        )
        secret = "synthetic-http-test-" + "a" * 32
        headers = {"x-nepse-proxy-secret": secret,
                   "x-nepse-subject": "synthetic-user", "Authorization": "Bearer synthetic-broker-test-" + "b"*32}
        payload = {"symbol": "SYM1", "horizon": "swing",
                   "decision_cutoff": self.cutoff,
                   "evidence_record_ids": list(self.ids)}
        with patch.dict(os.environ, {"NEPSE_PROXY_SECRET": secret,
                                     "NEPSE_BROKER_RESEARCH_TOKEN": "synthetic-broker-test-" + "b"*32,
                                     "NEPSE_DEPLOYMENT_MODE": "development"}):
            with patch.object(app.state, "reviewed_risk_provider", provider, create=True):
                with TestClient(app) as client:
                    url = "/v1/research/horizon-screen"
                    response = client.post(url, json=payload, headers=headers)
                    self.assertEqual(response.status_code, 200, response.text)
                    data = response.json()
                    self.assertEqual(data["evidence_count"], 15)
                    self.assertEqual(data["reason"], "production_gate_mapping_not_qualified")
                    self.assertEqual(data["decision"], "NO_TRADE")
                    self.assertFalse(data["buy_authorized"])
                    self.assertFalse(data["production_eligible"])
                    self.assertIn("no-store", response.headers["cache-control"])
                    for forbidden in ("reviewer", "ledger_sha256", "manifest_sha256",
                                      "reviewer_keys", "legacy_risk_result"):
                        self.assertNotIn(forbidden, data)
                    for change in ({"symbol": "SYM2"}, {"horizon": "positional"},
                                   {"evidence_record_ids": self.ids[:-1]},
                                   {"decision_cutoff": "2099-01-01T00:00:00Z"}):
                        with self.subTest(change=change):
                            denied = client.post(url, json={**payload, **change}, headers=headers)
                            self.assertEqual(denied.status_code, 200, denied.text)
                            self.assertFalse(denied.json()["buy_authorized"])
                            self.assertEqual(denied.json().get("evidence_count", 0), 0)
                    self.assertEqual(client.post(url, json=payload).status_code, 401)
                    self.assertEqual(client.post(url, json={**payload, "reviewer_keys": {}},
                                                 headers=headers).status_code, 422)


    def test_signed_history_reaches_all_ten_named_research_gates(self):
        result = self.evaluate(record_ids=[*self.ids, self.history_id])
        self.assertEqual(result["reason"], "production_gate_mapping_not_qualified")
        self.assertEqual(len(result["evidence"]), 16)
        features = result["reviewed_price_features"]
        self.assertEqual(features["history_sessions"], 252)
        self.assertEqual(features["trend"]["status"], "observed")
        self.assertEqual(features["volume"]["status"], "observed")
        self.assertEqual(features["structure"]["status"], "screened")
        self.assertEqual(len(result["named_gate_research"]), 10)
        for name in ("data_quality", "trend_structure", "volume_confirmation"):
            gate = result["named_gate_research"][name]
            self.assertEqual(gate["price_history_record_id"], self.history_id)
            self.assertEqual(gate["research_status"], features["research_checks"][name])
            expected_eligible = features["research_checks"][name] == "pass"
            self.assertEqual(gate["eligible"], expected_eligible)
            self.assertEqual(gate["trusted_eligible"], expected_eligible)
            refs_by_slot = {ref["slot"]: ref for ref in result["evidence"]}
            self.assertEqual(
                gate["source_record_ids"],
                [refs_by_slot[slot]["record_id"] for slot in gate["source_slots"]],
            )
            self.assertEqual(
                gate["source_sha256s"],
                [refs_by_slot[slot]["raw_sha256"] for slot in gate["source_slots"]],
            )
            self.assertEqual(gate["production_status"], "not_activated")
        self.assertFalse(result["buy_authorized"])
        self.assertFalse(result["production_eligible"])

    def test_history_attestation_tamper_denies_entire_snapshot(self):
        attestations = copy.deepcopy(self.attestations)
        attestations[self.history_id]["validation"]["normalized_record_sha256"] = "0"*64
        result = self.evaluate(record_ids=[*self.ids, self.history_id], attestations=attestations)
        self.assertIsNone(result["legacy_risk_result"])
        self.assertEqual(result["evidence"], [])

    def test_real_provider_and_http_path_with_signed_history(self):
        import os
        from unittest.mock import patch
        from fastapi.testclient import TestClient
        from app.main import app
        from app.reviewed_risk_provider import ReviewedRiskProvider
        provider = ReviewedRiskProvider(
            manifest_path=self.manifest, manifest_sha256=self.manifest_sha,
            database_path=self.db, capture_root=self.captures,
            registry=self.registry, registry_sha256=self.registry_sha,
            ledger_path=self.ledger, ledger_head=self.head, ledger_sha256=self.ledger_sha,
            reviewer_keys={"synthetic-reviewer": self.key}, attestations=self.attestations,
            session_calendar=self.session_calendar,
        )
        secret = "synthetic-test-secret-" + "a"*32
        payload = {"symbol": "SYM1", "horizon": "swing", "decision_cutoff": self.cutoff,
                   "evidence_record_ids": [*self.ids, self.history_id]}
        with patch.dict(os.environ, {"NEPSE_PROXY_SECRET": secret,
                                     "NEPSE_BROKER_RESEARCH_TOKEN": "synthetic-broker-test-" + "b"*32, "NEPSE_DEPLOYMENT_MODE": "development"}):
            with patch.object(app.state, "reviewed_risk_provider", provider, create=True):
                with TestClient(app) as client:
                    response = client.post("/v1/research/horizon-screen", json=payload,
                        headers={"x-nepse-proxy-secret": secret, "x-nepse-subject": "synthetic-user", "Authorization": "Bearer synthetic-broker-test-" + "b"*32})
                self.assertEqual(response.status_code, 200, response.text)
                data = response.json()
                self.assertEqual(data["evidence_count"], 16)
                self.assertEqual(data["decision"], "NO_TRADE")
                self.assertFalse(data["buy_authorized"])
                self.assertFalse(data["production_eligible"])
                self.assertEqual(len(data["named_gate_research"]), 10)
                self.assertNotIn("reviewer_keys", data)
                self.assertNotIn("registry_sha256", data)


    def test_ledger_change_during_envelope_check_denies_snapshot(self):
        from unittest.mock import patch
        from app.buy_qualification import create_qualification_envelope
        original = self.ledger.read_bytes()

        def changed(*args, **kwargs):
            try:
                return create_qualification_envelope(*args, **kwargs)
            finally:
                self.ledger.write_bytes(original + b" ")

        try:
            with patch("app.reviewed_risk_snapshot.create_qualification_envelope", side_effect=changed):
                result = self.evaluate(record_ids=[*self.ids, self.history_id])
            self.assertEqual(result["reason"], "promotion_snapshot_changed")
            self.assertIsNone(result["legacy_risk_result"])
            self.assertEqual(result["evidence"], [])
            self.assertTrue(all(g["research_status"] == "unavailable"
                                for g in result["named_gate_research"].values()))
        finally:
            self.ledger.write_bytes(original)

    def test_provider_copies_server_configuration_and_does_not_leak(self):
        from app.reviewed_risk_provider import ReviewedRiskProvider
        attestations = copy.deepcopy(self.attestations)
        keys = {"synthetic-reviewer": self.key}
        provider = ReviewedRiskProvider(
            manifest_path=self.manifest, manifest_sha256=self.manifest_sha,
            database_path=self.db, capture_root=self.captures,
            registry=self.registry, registry_sha256=self.registry_sha,
            ledger_path=self.ledger, ledger_head=self.head, ledger_sha256=self.ledger_sha,
            reviewer_keys=keys, attestations=attestations,
            session_calendar=self.session_calendar,
        )
        attestations.clear()
        keys.clear()
        result = provider.evaluate(symbol="SYM1", horizon="swing",
                                   decision_cutoff=self.cutoff,
                                   record_ids=[*self.ids, self.history_id])
        self.assertEqual(result["evidence_count"], 16)
        self.assertFalse(result["buy_authorized"])
        self.assertEqual(set(result), {"reason", "named_gate_research",
                                       "evidence_count",
                                       "decision", "research_only", "production_eligible",
                                       "buy_authorized", "price_history_last_session",
                                       "latest_verified_session",
                                       "price_history_coverage_status"})

    def _physical_http(self, *, mutate=None, config=None, change=None,
                       expected_reason="reviewed_capture_unavailable"):
        import os
        from unittest.mock import patch
        from fastapi.testclient import TestClient
        from app.main import app
        from app.reviewed_risk_provider import ReviewedRiskProvider
        args = dict(
            manifest_path=self.manifest, manifest_sha256=self.manifest_sha,
            database_path=self.db, capture_root=self.captures,
            registry=self.registry, registry_sha256=self.registry_sha,
            ledger_path=self.ledger, ledger_head=self.head,
            ledger_sha256=self.ledger_sha,
            reviewer_keys={"synthetic-reviewer": self.key},
            attestations=self.attestations, session_calendar=self.session_calendar,
        )
        args.update(config or {})
        provider = ReviewedRiskProvider(**args)
        secret = "synthetic-http-tamper-" + "a"*32
        payload = {"symbol": "SYM1", "horizon": "swing",
                   "decision_cutoff": self.cutoff,
                   "evidence_record_ids": [*self.ids, self.history_id]}
        payload.update(change or {})
        with patch.dict(os.environ, {"NEPSE_PROXY_SECRET": secret,
                                     "NEPSE_BROKER_RESEARCH_TOKEN": "synthetic-broker-test-" + "b"*32,
                                     "NEPSE_DEPLOYMENT_MODE": "development"}):
            with patch.object(app.state, "reviewed_risk_provider", provider, create=True):
                with TestClient(app) as client:
                    if mutate:
                        mutate()
                    response = client.post("/v1/research/horizon-screen", json=payload,
                        headers={"x-nepse-proxy-secret": secret,
                                 "x-nepse-subject": "synthetic-user", "Authorization": "Bearer synthetic-broker-test-" + "b"*32})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertIn("no-store", response.headers["cache-control"])
        data = response.json()
        self.assertEqual(data["decision"], "NO_TRADE")
        self.assertFalse(data["buy_authorized"])
        self.assertFalse(data["production_eligible"])
        self.assertEqual(data["reason"], expected_reason)
        self.assertEqual(data["evidence_count"], 0)
        if expected_reason == "future_cutoff":
            self.assertEqual(data["evidence"], [])
        return data


    def test_http_orchestrated_cross_symbol_replay(self):
        self._physical_http(
            change={"symbol": "SYM2"},
            expected_reason="reviewed_capture_unavailable",
        )

    def test_http_orchestrated_cross_horizon_replay(self):
        self._physical_http(change={"horizon": "positional"})

    def test_http_orchestrated_investment_replay(self):
        self._physical_http(change={"horizon": "investment"})

    def test_http_orchestrated_t_plus_2_replay(self):
        self._physical_http(change={"horizon": "t_plus_2"})

    def test_http_orchestrated_changed_cutoff(self):
        self._physical_http(change={"decision_cutoff": (datetime.fromisoformat(self.cutoff.replace("Z", "+00:00")) - timedelta(seconds=1)).isoformat()})

    def test_http_orchestrated_future_cutoff(self):
        self._physical_http(
            change={"decision_cutoff": "9998-01-01T00:00:00Z"},
            expected_reason="future_cutoff",
        )

    def test_http_orchestrated_stale_cutoff(self):
        self._physical_http(
            change={"decision_cutoff": "2020-01-01T00:00:00Z"},
            expected_reason="canonical_identity_unavailable",
        )

    def test_http_orchestrated_partial_evidence(self):
        self._physical_http(
            change={"evidence_record_ids": self.ids[:1]},
            expected_reason="incomplete_gate_inputs",
        )

    def test_http_orchestrated_history_only(self):
        self._physical_http(
            change={"evidence_record_ids": [self.history_id]},
            expected_reason="incomplete_gate_inputs",
        )

    def test_http_orchestrated_missing_required_slot(self):
        self._physical_http(
            change={"evidence_record_ids": [*self.ids[:-1], self.history_id]},
            expected_reason="incomplete_gate_inputs",
        )

    def test_http_rejects_physically_modified_raw_bytes(self):
        paths = list(self.captures.rglob("payload.bin"))
        self.assertEqual(len(paths), 1)
        path = paths[0]
        original = path.read_bytes()
        try:
            self._physical_http(mutate=lambda: path.write_bytes(
                bytes([original[0] ^ 1]) + original[1:]))
        finally:
            path.write_bytes(original)

    def test_http_rejects_truncated_raw_capture(self):
        path = next(self.captures.rglob("payload.bin"))
        original = path.read_bytes()
        try:
            self._physical_http(mutate=lambda: path.write_bytes(original[:-1]))
        finally:
            path.write_bytes(original)

    def test_http_rejects_missing_raw_capture(self):
        path = next(self.captures.rglob("payload.bin"))
        moved = path.with_name("test-temporary-payload.bin")
        try:
            self._physical_http(mutate=lambda: path.rename(moved))
        finally:
            if moved.exists():
                moved.rename(path)

    def test_http_rejects_changed_ledger_after_provider_initialization(self):
        original = self.ledger.read_bytes()
        try:
            self._physical_http(mutate=lambda: self.ledger.write_bytes(original + b" "))
        finally:
            self.ledger.write_bytes(original)

    def test_http_rejects_changed_manifest_after_provider_initialization(self):
        original = self.manifest.read_bytes()
        try:
            self._physical_http(
                mutate=lambda: self.manifest.write_bytes(original + b" "),
                expected_reason="canonical_identity_unavailable",
            )
        finally:
            self.manifest.write_bytes(original)

    def test_http_rejects_wrong_registry_pin(self):
        self._physical_http(config={"registry_sha256": "0"*64})

    def test_http_rejects_wrong_ledger_head(self):
        self._physical_http(config={"ledger_head": "0"*64})

    def test_http_rejects_wrong_reviewer_key(self):
        self._physical_http(config={"reviewer_keys": {"synthetic-reviewer": b"wrong-key"}})

    def test_http_rejects_wrong_policy_attestation(self):
        attestations = copy.deepcopy(self.attestations)
        attestations[self.history_id]["validation"]["policy_version"] = "v3.0"
        self._physical_http(config={"attestations": attestations})

    def test_http_rejects_unknown_record_selector(self):
        self._physical_http(
            change={"evidence_record_ids": [*self.ids, "0"*64]},
            expected_reason="review_attestation_missing",
        )

    def test_http_rejects_wrong_normalized_digest(self):
        attestations = copy.deepcopy(self.attestations)
        attestations[self.ids[0]]["validation"]["normalized_record_sha256"] = "0"*64
        self._physical_http(config={"attestations": attestations})

    def test_http_rejects_wrong_raw_digest_attestation(self):
        attestations = copy.deepcopy(self.attestations)
        attestations[self.ids[0]]["validation"]["payload_sha256"] = "0"*64
        self._physical_http(config={"attestations": attestations})

    def test_http_rejects_missing_history_attestation(self):
        attestations = copy.deepcopy(self.attestations)
        del attestations[self.history_id]
        self._physical_http(
            config={"attestations": attestations},
            expected_reason="review_attestation_missing",
        )

    def test_http_rejects_forged_promotion_decision_id(self):
        attestations = copy.deepcopy(self.attestations)
        attestations[self.ids[0]]["decision_id"] = "unreviewed-decision"
        self._physical_http(config={"attestations": attestations})

    def test_http_rejects_forged_review_signature(self):
        attestations = copy.deepcopy(self.attestations)
        attestations[self.ids[0]]["validation"]["signature"] = "0"*64
        self._physical_http(config={"attestations": attestations})

    def test_http_rejects_forged_signed_slot(self):
        attestations = copy.deepcopy(self.attestations)
        attestations[self.ids[0]]["validation"]["risk_gate_slot"] = "price_history"
        self._physical_http(config={"attestations": attestations})

    def test_promotion_validation_timestamp_boundary_uses_valid_signatures(self):
        record, raw = read_bronze_capture(
            self.history_id, database_path=self.db, capture_root=self.captures,
        )
        validation = copy.deepcopy(self.attestations[self.history_id]["validation"])
        common = dict(
            decision_id="synthetic-validation-time-boundary",
            action="promote", record=record, registry=self.registry,
            raw_payload_sha256=hashlib.sha256(raw).hexdigest(),
            trusted_registry_sha256=self.registry_sha,
            reviewer_keys={"synthetic-reviewer": self.key},
        )
        at_cutoff = build_promotion_event(
            validation=validation, decision_time=self.cutoff, **common,
        )
        self.assertIs(at_cutoff["accepted"], True)

        later = copy.deepcopy(validation)
        later_time = (
            datetime.fromisoformat(self.cutoff.replace("Z", "+00:00"))
            + timedelta(seconds=1)
        ).isoformat().replace("+00:00", "Z")
        later["validated_at"] = later_time
        unsigned = {k: v for k, v in later.items() if k != "signature"}
        later["signature"] = hmac.new(
            self.key, json.dumps(unsigned, sort_keys=True, separators=(",", ":")).encode(),
            hashlib.sha256,
        ).hexdigest()
        after_cutoff = build_promotion_event(
            validation=later, decision_time=self.cutoff, **common,
        )
        self.assertIs(after_cutoff["accepted"], False)
        self.assertIn("validation_occurs_after_decision_time", after_cutoff["reasons"])

    def test_http_rejects_forged_signed_availability_context(self):
        attestations = copy.deepcopy(self.attestations)
        attestations[self.ids[0]]["validation"]["validated_at"] = "2099-01-01T00:00:00Z"
        self._physical_http(config={"attestations": attestations})

    def test_http_rejects_missing_reviewer_identity(self):
        attestations = copy.deepcopy(self.attestations)
        del attestations[self.ids[0]]["validation"]["reviewer"]
        self._physical_http(config={"attestations": attestations})

    def test_http_rejects_wrong_parser_binding(self):
        attestations = copy.deepcopy(self.attestations)
        attestations[self.ids[0]]["validation"]["parser_version"] = "unreviewed-parser"
        self._physical_http(config={"attestations": attestations})

    def test_http_rejects_wrong_schema_binding(self):
        attestations = copy.deepcopy(self.attestations)
        attestations[self.ids[0]]["validation"]["schema_version"] = "unreviewed-schema"
        self._physical_http(config={"attestations": attestations})

    def test_policy_parser_and_schema_bindings_with_fresh_signatures_and_pinned_event(self):
        record_ids = [*self.ids, self.history_id]
        events = [json.loads(line) for line in self.ledger.read_text().splitlines()]
        pinned = next(event for event in events
                      if event.get("record_id") == self.history_id)
        pinned_body = {
            key: value for key, value in pinned.items()
            if key not in {"event_sha256", "previous_event_sha256"}
        }

        def builder_with_pinned_history(*args, **kwargs):
            record = kwargs.get("record")
            if isinstance(record, dict) and record.get("record_id") == self.history_id:
                return pinned_body
            return build_promotion_event(*args, **kwargs)

        with patch(
            "app.reviewed_capture_verification.build_promotion_event",
            side_effect=builder_with_pinned_history,
        ):
            matching = self.evaluate(record_ids=record_ids)
            self.assertEqual(len(matching["evidence"]), 16)

            for field, altered_value in (
                ("policy_version", "v3.0"),
                ("parser_version", "other-parser"),
                ("schema_version", "other-schema"),
            ):
                with self.subTest(field=field):
                    attestations = copy.deepcopy(self.attestations)
                    validation = attestations[self.history_id]["validation"]
                    validation[field] = altered_value
                    unsigned = {k: v for k, v in validation.items() if k != "signature"}
                    validation["signature"] = hmac.new(
                        self.key,
                        json.dumps(unsigned, sort_keys=True, separators=(",", ":")).encode(),
                        hashlib.sha256,
                    ).hexdigest()

                    # Other records use the real builder; only the history
                    # record is pinned to its stored event for this binding test.
                    result = self.evaluate(
                        record_ids=record_ids, attestations=attestations,
                    )
                    self.assertEqual(result["reason"], "reviewed_capture_unavailable")
                    self.assertEqual(result["evidence"], [])

    def _assert_snapshot_denied(self, result, reason):
        self.assertEqual(result["reason"], reason)
        self.assertIsNone(result["legacy_risk_result"])
        self.assertEqual(result["evidence"], [])
        self.assertTrue(all(g["research_status"] == "unavailable"
                            for g in result["named_gate_research"].values()))

    def test_identity_changed_during_risk_evaluation(self):
        from unittest.mock import patch
        from app.risk_gates import evaluate_risk_gates
        original = self.manifest.read_bytes()
        def changed(*args, **kwargs):
            result = evaluate_risk_gates(*args, **kwargs)
            self.manifest.write_bytes(original + b" ")
            return result
        try:
            with patch("app.reviewed_risk_snapshot.evaluate_risk_gates", side_effect=changed):
                self._assert_snapshot_denied(self.evaluate(), "identity_snapshot_changed")
        finally:
            self.manifest.write_bytes(original)

    def test_identity_changed_during_envelope_evaluation(self):
        from unittest.mock import patch
        from app.buy_qualification import create_qualification_envelope
        original = self.manifest.read_bytes()
        def changed(*args, **kwargs):
            try:
                return create_qualification_envelope(*args, **kwargs)
            finally:
                self.manifest.write_bytes(original + b" ")
        try:
            with patch("app.reviewed_risk_snapshot.create_qualification_envelope",
                       side_effect=changed):
                self._assert_snapshot_denied(
                    self.evaluate(record_ids=[*self.ids, self.history_id]),
                    "identity_snapshot_changed")
        finally:
            self.manifest.write_bytes(original)

    def test_selector_mutated_during_capture_read(self):
        from unittest.mock import patch
        from app.reviewed_capture_readback import read_reviewed_capture
        selected = list(self.ids)
        def changed(*args, **kwargs):
            selected.clear()
            return read_reviewed_capture(*args, **kwargs)
        with patch("app.reviewed_risk_snapshot.read_reviewed_capture", side_effect=changed):
            result = self.evaluate(record_ids=selected)
        self.assertEqual([r["record_id"] for r in result["evidence"]], self.ids)
        self.assertEqual(result["reason"], "production_gate_mapping_not_qualified")

    def test_attestation_map_cleared_during_capture_read(self):
        from unittest.mock import patch
        from app.reviewed_capture_readback import read_reviewed_capture
        attestations = copy.deepcopy(self.attestations)
        def changed(*args, **kwargs):
            attestations.clear()
            return read_reviewed_capture(*args, **kwargs)
        with patch("app.reviewed_risk_snapshot.read_reviewed_capture", side_effect=changed):
            result = self.evaluate(attestations=attestations)
        self.assertEqual(len(result["evidence"]), 15)

    def test_nested_attestation_mutated_during_capture_read(self):
        from unittest.mock import patch
        from app.reviewed_capture_readback import read_reviewed_capture
        attestations = copy.deepcopy(self.attestations)
        def changed(*args, **kwargs):
            attestations[self.ids[-1]]["validation"]["signature"] = "0"*64
            return read_reviewed_capture(*args, **kwargs)
        with patch("app.reviewed_risk_snapshot.read_reviewed_capture", side_effect=changed):
            result = self.evaluate(attestations=attestations)
        self.assertEqual(len(result["evidence"]), 15)

    def test_registry_mutated_during_capture_read(self):
        from unittest.mock import patch
        from app.reviewed_capture_readback import read_reviewed_capture
        registry = copy.deepcopy(self.registry)
        def changed(*args, **kwargs):
            registry.clear()
            return read_reviewed_capture(*args, **kwargs)
        with patch("app.reviewed_risk_snapshot.read_reviewed_capture", side_effect=changed):
            result = self.evaluate(registry=registry)
        self.assertEqual(len(result["evidence"]), 15)

    def test_reviewer_keys_mutated_during_capture_read(self):
        from unittest.mock import patch
        from app.reviewed_capture_readback import read_reviewed_capture
        keys = {"synthetic-reviewer": self.key}
        def changed(*args, **kwargs):
            keys.clear()
            return read_reviewed_capture(*args, **kwargs)
        with patch("app.reviewed_risk_snapshot.read_reviewed_capture", side_effect=changed):
            result = self.evaluate(reviewer_keys=keys)
        self.assertEqual(len(result["evidence"]), 15)

    def test_recursive_attestation_fails_closed(self):
        attestations = copy.deepcopy(self.attestations)
        nested = {}
        for _ in range(2000):
            nested = {"nested": nested}
        attestations[self.ids[0]]["nested"] = nested
        self._assert_snapshot_denied(self.evaluate(attestations=attestations),
                                     "invalid_review_configuration_or_evidence")

    def test_manifest_removed_during_risk_evaluation(self):
        from unittest.mock import patch
        from app.risk_gates import evaluate_risk_gates
        original = self.manifest.read_bytes()
        def changed(*args, **kwargs):
            result = evaluate_risk_gates(*args, **kwargs)
            self.manifest.unlink()
            return result
        try:
            with patch("app.reviewed_risk_snapshot.evaluate_risk_gates", side_effect=changed):
                self._assert_snapshot_denied(self.evaluate(),
                                             "invalid_review_configuration_or_evidence")
        finally:
            self.manifest.write_bytes(original)

    def test_ledger_removed_during_envelope_evaluation(self):
        from unittest.mock import patch
        from app.buy_qualification import create_qualification_envelope
        original = self.ledger.read_bytes()
        def changed(*args, **kwargs):
            try:
                return create_qualification_envelope(*args, **kwargs)
            finally:
                self.ledger.unlink()
        try:
            with patch("app.reviewed_risk_snapshot.create_qualification_envelope",
                       side_effect=changed):
                self._assert_snapshot_denied(self.evaluate(),
                                             "invalid_review_configuration_or_evidence")
        finally:
            self.ledger.write_bytes(original)

    def test_ledger_parsed_once_per_evaluation(self):
        from unittest.mock import patch
        from app.source_trust_registry import verify_promotion_ledger_text
        with patch("app.reviewed_capture_verification.verify_promotion_ledger_text",
                   wraps=verify_promotion_ledger_text) as parser:
            result = self.evaluate()
            self.assertEqual(len(result["evidence"]), 15)
            self.assertEqual(parser.call_count, 1)
            self.assertFalse(result["buy_authorized"])

    def test_ledger_snapshot_not_shared_between_evaluations(self):
        from unittest.mock import patch
        from app.source_trust_registry import verify_promotion_ledger_text
        with patch("app.reviewed_capture_verification.verify_promotion_ledger_text",
                   wraps=verify_promotion_ledger_text) as parser:
            for _ in range(2):
                self.assertEqual(len(self.evaluate()["evidence"]), 15)
            self.assertEqual(parser.call_count, 2)

    def test_ledger_changed_during_first_capture_read(self):
        from unittest.mock import patch
        from app.reviewed_capture_readback import read_reviewed_capture
        original = self.ledger.read_bytes()
        def changed(*args, **kwargs):
            self.ledger.write_bytes(original + b" ")
            return read_reviewed_capture(*args, **kwargs)
        try:
            with patch("app.reviewed_risk_snapshot.read_reviewed_capture", side_effect=changed):
                self._assert_snapshot_denied(self.evaluate(), "promotion_snapshot_changed")
        finally:
            self.ledger.write_bytes(original)

    def test_ledger_index_is_read_only(self):
        from app.reviewed_capture_verification import load_verified_ledger_snapshot
        snapshot = load_verified_ledger_snapshot(
            self.ledger, trusted_ledger_sha256=self.ledger_sha, trusted_ledger_head=self.head)
        with self.assertRaises(TypeError):
            snapshot.latest_by_record[self.ids[0]] = b"{}"
        self.assertIsInstance(snapshot.latest_by_record[self.ids[0]], bytes)
        self.assertEqual(json.loads(snapshot.latest_by_record[self.ids[0]])["record_id"], self.ids[0])

    def test_provider_deepcopies_only_selected_attestations(self):
        from unittest.mock import patch
        from app.reviewed_risk_provider import ReviewedRiskProvider
        provider = object.__new__(ReviewedRiskProvider)
        provider._config = {
            "attestations": {
                "selected": {"reviewer": "trusted"},
                "unrelated": {"reviewer": "not-selected"},
            },
            "registry": {"pinned": True},
        }
        copied = []
        real_deepcopy = copy.deepcopy
        def observed(value):
            copied.append(value)
            return real_deepcopy(value)
        with patch("app.reviewed_risk_provider.deepcopy", side_effect=observed), \
             patch("app.reviewed_risk_provider.evaluate_reviewed_candidate",
                   return_value={"decision": "NO_TRADE"}) as evaluator:
            result = provider.evaluate(
                symbol="SYNTH", horizon="swing", decision_cutoff="2026-01-05T12:00:00Z",
                record_ids=["selected"])
        self.assertEqual(result["decision"], "NO_TRADE")
        self.assertEqual(copied, [{"selected": {"reviewer": "trusted"}}])
        self.assertEqual(evaluator.call_args.kwargs["attestations"],
                         {"selected": {"reviewer": "trusted"}})
        self.assertEqual(evaluator.call_args.kwargs["registry"], {"pinned": True})
