"""Adversarial tests for the portfolio evidence-trust boundary."""
import os
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from app import portfolio_evidence as evidence
from app import temporal_registry


def _master(symbol="NABIL"):
    return [temporal_registry.SecurityMasterRecord(
        security_id=f"SEC-{symbol}", symbol=symbol, instrument_type="equity",
        status="active", valid_from=date(2020, 1, 1), valid_to=None,
        evidence_id="master-ev", evidence_tier="primary_nepse_notice",
        stable_id_verified=True, effective_date_verified=True)]


def _record(**overrides):
    record = {
        "record_id": "rec-1", "record_type": "ohlcv", "symbol": "NABIL",
        "session_date": "2026-11-28", "close": "250",
        "available_at": "2026-11-28T10:00:00+00:00",
        "source_validation_status": "verified", "finality_status": "final",
        "source_id": "src-1", "fetch_id": "f-1",
        "source_payload_sha256": "a" * 64,
        "rights_status": "approved",
    }
    record.update(overrides)
    return record


def _resolve(eid, symbol="NABIL", record=None, **kwargs):
    provider = lambda key: {eid: record if record is not None else _record()}.get(key)
    # These synthetic records are dated 2026-11-28. Pin the default analysis
    # cutoff to the next session so the fixture does not age out as wall time
    # advances; tests for stale records pass their own explicit cutoff inputs.
    kwargs.setdefault("as_of", "2026-11-29")
    kwargs.setdefault("quarantine_keys", None)
    kwargs.setdefault("security_master", _master(str(symbol).strip().upper()))
    return evidence.resolve_price_mark(eid, symbol, record_provider=provider, **kwargs)


class ResolvePriceMarkAdversarialTests(unittest.TestCase):
    def provider(self, mapping):
        return lambda eid: mapping.get(eid)

    def _prov(self, eid, symbol="NABIL", **kwargs):
        # Keep the fixed 2026-11-28 synthetic record inside its test cutoff.
        # Individual point-in-time tests override this with explicit dates.
        kwargs.setdefault("as_of", "2026-11-29")
        kwargs.setdefault("quarantine_keys", None)
        kwargs.setdefault("security_master", _master(symbol))
        return evidence.resolve_price_mark(eid, symbol,
                                           record_provider=self.provider({eid: kwargs.pop("record")}),
                                           **kwargs)

    def test_forged_flags_and_invented_ids_never_resolve(self):
        r = self._prov("nonexistent", record=None)
        self.assertEqual(r["status"], "unavailable")
        self.assertEqual(r["reason"], "unknown_evidence_id")
        r = self._prov("", record=_record())
        self.assertEqual(r["reason"], "invalid_evidence_id")
        r = self._prov("x" * 201, record=_record())
        self.assertEqual(r["reason"], "invalid_evidence_id")

    def test_wrong_security_and_wrong_type_rejected(self):
        r = self._prov("e1", record=_record(symbol="OTHER"))
        self.assertEqual(r["reason"], "symbol_mismatch")
        r = self._prov("e1", record=_record(record_type="floorsheet"))
        self.assertEqual(r["reason"], "wrong_record_type")

    def test_provisional_and_quarantined_statuses_rejected(self):
        for status, finality in (("review_required", "provisional"),
                                 ("verified", "provisional"),
                                 ("review_required", "final")):
            r = self._prov("e1", record=_record(
                source_validation_status=status, finality_status=finality))
            self.assertEqual(r["status"], "unavailable", (status, finality))
            self.assertEqual(r["reason"], "record_not_admitted")
        r = self._prov("e1", record=_record(quarantined=True))
        self.assertEqual(r["reason"], "quarantined_record")
        r = self._prov("e1", record=_record(row_status="QUARANTINED_REVIEW"))
        self.assertEqual(r["reason"], "quarantined_record")

    def test_future_dated_and_stale_rejected(self):
        future = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
        r = self._prov("e1", record=_record(available_at=future),
                       as_of=datetime.now(timezone.utc))
        self.assertEqual(r["reason"], "future_dated_record")
        old = (datetime.now(timezone.utc) - timedelta(days=30)).date().isoformat()
        r = self._prov("e1", record=_record(session_date=old),
                       as_of=datetime.now(timezone.utc))
        self.assertEqual(r["reason"], "stale_record")
        future_day = (datetime.now(timezone.utc) + timedelta(days=2)).date().isoformat()
        r = self._prov("e1", record=_record(session_date=future_day),
                       as_of=datetime.now(timezone.utc))
        self.assertEqual(r["reason"], "future_session")

    def test_invalid_price_and_missing_availability_rejected(self):
        for close in ("0", "-5", "abc", "NaN"):
            r = self._prov("e1", record=_record(close=close))
            self.assertEqual(r["reason"], "invalid_price", close)
        r = self._prov("e1", record=_record(available_at=None))
        self.assertEqual(r["reason"], "missing_available_at")
        r = self._prov("e1", record=_record(session_date=None))
        self.assertEqual(r["reason"], "missing_session_date")

    def test_valid_record_resolves_with_full_binding(self):
        r = _resolve("e1", "nabil")
        self.assertEqual(r["status"], "resolved")
        self.assertEqual(r["price"], "250")
        self.assertEqual(r["session_date"], "2026-11-28")
        self.assertEqual(r["source_id"], "src-1")
        self.assertEqual(r["record_id"], "rec-1")
        self.assertEqual(r["security_id"], "SEC-NABIL")


class PointInTimeCutoffTests(unittest.TestCase):
    """A01: historical analysis cutoffs must prevent look-ahead bias."""

    def test_available_after_cutoff_rejected(self):
        # Evidence received 2026-11-29 cannot value a 2026-11-28 analysis.
        r = _resolve("e1", record=_record(
            session_date="2026-11-28",
            available_at="2026-11-29T00:30:00+00:00"),
            as_of="2026-11-28")
        self.assertEqual(r["status"], "unavailable")
        self.assertEqual(r["reason"], "available_after_analysis_cutoff")

    def test_observed_after_cutoff_rejected(self):
        r = _resolve("e1", record=_record(observed_at="2026-11-30T00:00:00+00:00"),
                     as_of="2026-11-28")
        self.assertEqual(r["reason"], "observed_after_analysis_cutoff")

    def test_cutoff_date_uses_nepal_day_boundary(self):
        # 2026-11-28 end-of-day NPT = 2026-11-28T18:15:00Z. A record available
        # at 2026-11-28T20:00Z is already 2026-11-29 in Kathmandu and must not
        # resolve for a 2026-11-28 cutoff.
        r = _resolve("e1", record=_record(
            available_at="2026-11-28T20:00:00+00:00"), as_of="2026-11-28")
        self.assertEqual(r["reason"], "available_after_analysis_cutoff")
        # Same record is fine for the 2026-11-29 cutoff.
        r = _resolve("e1", record=_record(
            available_at="2026-11-28T20:00:00+00:00"), as_of="2026-11-29")
        self.assertEqual(r["status"], "resolved")

    def test_future_analysis_date_clamped_to_now(self):
        r = _resolve("e1", record=_record(
            available_at=(datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()),
            as_of="2099-01-01")
        self.assertEqual(r["reason"], "future_dated_record")

    def test_invalid_cutoff_rejected(self):
        r = _resolve("e1", as_of="not-a-date")
        self.assertEqual(r["reason"], "invalid_analysis_cutoff")


class RightsEnforcementTests(unittest.TestCase):
    """A02: only explicitly authorized rights permit verified valuation."""

    def test_unknown_missing_and_non_approved_rights_rejected(self):
        for rights in ("unknown", "licensed", "review_required", "denied",
                       "revoked", "expired", "", None):
            r = _resolve("e1", record=_record(rights_status=rights))
            self.assertEqual(r["status"], "unavailable", rights)
            self.assertEqual(r["reason"], "source_rights_not_authorized", rights)


class QuarantineFailClosedTests(unittest.TestCase):
    """A03: missing or invalid quarantine state must not authorize value."""

    def test_unconfigured_registry_blocks_verified_mark(self):
        # Default seam consults the runtime registry; with no pinned ledger
        # configured the mark cannot be authorized. Scrub any leaked
        # NEPSE_QUARANTINE_* environment so the "unconfigured" precondition
        # holds regardless of test ordering or CI env (T07).
        from unittest.mock import patch
        provider = lambda eid: {"e1": _record()}.get(eid)
        scrub = {k: v for k, v in os.environ.items()
                 if not k.startswith("NEPSE_QUARANTINE")}
        with patch.dict(os.environ, scrub, clear=True):
            r = evidence.resolve_price_mark(
                "e1", "NABIL", record_provider=provider,
                security_master=_master(), as_of="2026-11-29")
        self.assertEqual(r["status"], "unavailable")
        self.assertEqual(r["reason"], "quarantine_registry_unavailable")

    def test_pinned_ledger_blocks_listed_session(self):
        keys = frozenset({("NABIL", "2026-11-28")})
        r = _resolve("e1", record=_record(), quarantine_keys=keys)
        self.assertEqual(r["reason"], "quarantined_record")

    def test_explicit_empty_set_is_test_opt_out(self):
        r = _resolve("e1", record=_record(), quarantine_keys=frozenset())
        self.assertEqual(r["status"], "resolved")


class IdentityVerificationTests(unittest.TestCase):
    """A04: permanent identity resolution, not ticker-string matching."""

    def test_missing_master_rejects(self):
        r = _resolve("e1", record=_record(), security_master=None)
        self.assertEqual(r["reason"], "security_master_not_configured")

    def test_ambiguous_identity_rejected(self):
        master = _master() + [temporal_registry.SecurityMasterRecord(
            security_id="SEC-OTHER", symbol="NABIL", instrument_type="equity",
            status="active", valid_from=date(2021, 1, 1), valid_to=None,
            evidence_id="master-ev2", evidence_tier="primary_nepse_notice",
            stable_id_verified=True, effective_date_verified=True)]
        # Two overlapping distinct security_ids for one symbol -> ambiguous.
        # temporal_registry.security_as_of returns ambiguous only when
        # identities differ; construct via provider path.
        provider = lambda eid: {"e1": _record()}.get(eid)
        r = evidence.resolve_price_mark("e1", "NABIL", record_provider=provider,
                                        quarantine_keys=None, security_master=master,
                                        as_of="2026-11-29")
        self.assertIn(r["reason"], {"ambiguous_security_identity",
                                    "security_identity_mismatch",
                                    "security_identity_unverified"})

    def test_unverified_identity_tier_rejected(self):
        weak = [temporal_registry.SecurityMasterRecord(
            security_id="SEC-NABIL", symbol="NABIL", instrument_type="equity",
            status="active", valid_from=date(2020, 1, 1), valid_to=None,
            evidence_id="master-ev", evidence_tier="current_snapshot_only")]
        r = _resolve("e1", record=_record(), security_master=weak)
        self.assertEqual(r["reason"], "security_identity_unverified")

    def test_symbol_not_in_master_rejected(self):
        r = _resolve("e1", symbol="UNKNOWN", record=_record(symbol="UNKNOWN"),
                     security_master=_master("NABIL"))
        self.assertEqual(r["reason"], "security_not_in_master")

    def test_record_security_id_mismatch_rejected(self):
        r = _resolve("e1", record=_record(security_id="SEC-DIFFERENT"))
        self.assertEqual(r["reason"], "security_identity_mismatch")

    def test_symbol_reuse_resolves_effective_dated_identity(self):
        # Ticker reuse: SEC-OLD held NABIL until 2025-12-31; SEC-NEW from
        # 2026-01-01. Evidence must bind to the identity effective at the
        # record's session date, not the ticker string.
        master = [
            temporal_registry.SecurityMasterRecord(
                security_id="SEC-OLD", symbol="NABIL", instrument_type="equity",
                status="delisted", valid_from=date(2010, 1, 1),
                valid_to=date(2025, 12, 31), evidence_id="m-old",
                evidence_tier="primary_nepse_notice",
                stable_id_verified=True, effective_date_verified=True),
            temporal_registry.SecurityMasterRecord(
                security_id="SEC-NEW", symbol="NABIL", instrument_type="equity",
                status="active", valid_from=date(2026, 1, 1), valid_to=None,
                evidence_id="m-new", evidence_tier="primary_nepse_notice",
                stable_id_verified=True, effective_date_verified=True)]
        old_record = _record(session_date="2025-06-02",
                             available_at="2025-06-02T10:00:00+00:00")
        r = _resolve("e1", record=old_record, security_master=master,
                     as_of="2025-06-10")
        self.assertEqual(r["status"], "resolved")
        self.assertEqual(r["security_id"], "SEC-OLD")
        # A record claiming the successor identity on the old session is
        # rejected as a mismatch.
        r = _resolve("e1", record=dict(old_record, security_id="SEC-NEW"),
                     security_master=master, as_of="2025-06-10")
        self.assertEqual(r["reason"], "security_identity_mismatch")


class CorporateActionBoundaryTests(unittest.TestCase):
    """A10/C: corporate actions are reported, never auto-applied."""

    def _action(self, **overrides):
        record = {"action_id": "ca-1", "security_id": "SEC-NABIL",
                  "action_type": "bonus", "ex_date": "2026-06-01",
                  "announced_at": "2026-05-20T00:00:00+00:00",
                  "available_at": "2026-05-21T00:00:00+00:00",
                  "factor": 0.5, "evidence_id": "ca-ev",
                  "evidence_tier": "primary_nepse_notice",
                  "verification_status": "verified_primary",
                  "adjustment_factor_verified": True}
        record.update(overrides)
        return record

    def test_verified_primary_action_reported_review_only(self):
        status = evidence.corporate_action_status(
            "NABIL", as_of="2026-11-30",
            security_master=_master(),
            corporate_actions=[self._action()])
        self.assertEqual(status["status"], "verified_adjustments_available_review_only")
        self.assertFalse(status["quantity_adjusted"])
        self.assertFalse(status["cost_basis_adjusted"])
        self.assertEqual(status["adjustment_eligible_count"], 1)

    def test_unverified_action_never_adjusts(self):
        status = evidence.corporate_action_status(
            "NABIL", as_of="2026-11-30",
            security_master=_master(),
            corporate_actions=[self._action(verification_status="unverified",
                                            evidence_tier="unverified",
                                            adjustment_factor_verified=False)])
        self.assertEqual(status["status"], "unverified_actions_present")
        self.assertEqual(status["adjustment_eligible_count"], 0)

    def test_late_action_excluded_by_point_in_time(self):
        # announced/available after the decision time -> not counted.
        late = self._action(available_at="2999-01-01T00:00:00+00:00")
        status = evidence.corporate_action_status(
            "NABIL", as_of="2026-11-30",
            security_master=_master(),
            corporate_actions=[late])
        self.assertEqual(status["status"], "no_known_actions")
        self.assertEqual(status["late_action_count"], 1)

    def test_unconfigured_sources_stay_unavailable(self):
        status = evidence.corporate_action_status(
            "NABIL", security_master=None, corporate_actions=[])
        self.assertEqual(status["status"], "unavailable")


class SectorMembershipAdversarialTests(unittest.TestCase):
    def _membership(self, **overrides):
        record = {"record_id": "m1", "record_type": "sector_membership",
                  "symbol": "NABIL", "sector": "Banking",
                  "effective_from": "2024-01-01", "effective_to": None,
                  "available_at": "2024-01-02T00:00:00+00:00",
                  "source_validation_status": "verified", "finality_status": "final",
                  "source_id": "src-1", "rights_status": "approved"}
        record.update(overrides)
        return record

    def _resolve_sector(self, records, as_of="2026-11-30", **kwargs):
        kwargs.setdefault("quarantine_keys", None)
        kwargs.setdefault("security_master", _master())
        return evidence.resolve_sector_membership(
            "NABIL", as_of=as_of, record_provider=lambda sym: records, **kwargs)

    def test_membership_requires_verified_final_and_effective_dates(self):
        good = self._membership()
        m = self._resolve_sector([good])
        self.assertEqual(m["sector"], "Banking")
        # outside effective window
        self.assertIsNone(self._resolve_sector([good], as_of="2020-06-01"))
        # provisional rejected
        self.assertIsNone(self._resolve_sector(
            [self._membership(finality_status="provisional")]))
        # missing provenance rejected
        self.assertIsNone(self._resolve_sector(
            [self._membership(source_id=None)]))
        # available after cutoff rejected (look-ahead)
        self.assertIsNone(self._resolve_sector(
            [self._membership(available_at="2026-12-01T00:00:00+00:00")],
            as_of="2026-11-30"))

    def test_conflicting_same_boundary_membership_fails_closed(self):
        records = [self._membership(sector="Banking"),
                   self._membership(record_id="m2", sector="Hydro")]
        self.assertIsNone(self._resolve_sector(records))

    def test_later_effective_boundary_resolves_membership_change(self):
        records = [self._membership(record_id="m1", sector="Banking",
                                    effective_from="2024-01-01",
                                    effective_to="2025-12-31"),
                   self._membership(record_id="m2", sector="Hydro",
                                    effective_from="2026-01-01")]
        m = self._resolve_sector(records, as_of="2026-11-30")
        self.assertEqual(m["sector"], "Hydro")
        m = self._resolve_sector(records, as_of="2025-06-30")
        self.assertEqual(m["sector"], "Banking")

    def test_quarantined_membership_rejected(self):
        self.assertIsNone(self._resolve_sector(
            [self._membership(quarantined=True)]))


class ExportInjectionTests(unittest.TestCase):
    def test_csv_export_neutralizes_formula_injection(self):
        os.environ["NEPSE_PORTFOLIO_DB"] = str(
            Path(tempfile.mkdtemp()) / "p.sqlite3")
        try:
            from app import portfolio_service as service
            from app import portfolio_analytics as analytics
            owner = "csv-owner"
            p = service.create_portfolio(owner, "CSV")
            pid = p["id"]
            service.add_transaction(owner, pid, symbol="NABIL", side="BUY",
                                    quantity=1, price="10", fees="0",
                                    trade_date="2026-01-01")
            out = analytics.export_transactions_csv(owner, pid)
            self.assertIn("NABIL", out)
            self.assertFalse(any(line.startswith("=") or line.startswith("+")
                                 or line.startswith("-") or line.startswith("@")
                                 for line in out.splitlines()))
        finally:
            os.environ["NEPSE_PORTFOLIO_DB"] = ""

    def test_csv_safe_prefixes_dangerous_cells(self):
        from app import portfolio_analytics as analytics
        self.assertEqual(analytics._csv_safe("=cmd|'/c calc'!A1"),
                         "'=cmd|'/c calc'!A1")
        self.assertEqual(analytics._csv_safe("+1+1"), "'+1+1")
        self.assertEqual(analytics._csv_safe("-2"), "'-2")
        self.assertEqual(analytics._csv_safe("@SUM(1)"), "'@SUM(1)")
        self.assertEqual(analytics._csv_safe("NABIL"), "NABIL")
        self.assertEqual(analytics._csv_safe(None), "")


if __name__ == "__main__":
    unittest.main()
