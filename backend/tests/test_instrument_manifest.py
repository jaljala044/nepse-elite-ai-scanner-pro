import unittest
from app.instrument_manifest import validate_instrument_manifest


def row(i, kind="equity"):
    return {"security_id": f"SEC{i}", "symbol": f"SYM{i}", "instrument_type": kind,
            "status": "active", "valid_from": "2020-01-01", "valid_to": None,
            "evidence_id": f"E{i}", "source_id": "official-register",
            "source_tier": "primary", "source_record_id": f"R{i}"}


class InstrumentManifestTests(unittest.TestCase):
    def test_empty_manifest_does_not_pass_target_counts(self):
        result = validate_instrument_manifest([], as_of="2026-11-25")
        self.assertFalse(result["manifest_verified"])
        self.assertFalse(result["promotion_allowed"])
        self.assertEqual(result["active_counts_by_type"], {})

    def test_target_counts_and_primary_evidence_pass(self):
        records = [row(i) for i in range(281)] + [row(1000+i, "mutual_fund") for i in range(47)]
        result = validate_instrument_manifest(records, as_of="2026-11-25")
        self.assertTrue(result["manifest_verified"])
        self.assertEqual(result["active_target_rows"], 328)

    def test_suspended_and_delisted_not_counted_active(self):
        r = row(1)
        r["status"] = "suspended"
        result = validate_instrument_manifest([r], as_of="2026-11-25")
        self.assertEqual(result["active_target_rows"], 0)

    def test_duplicate_active_symbol_rejected(self):
        a, b = row(1), row(2)
        b["symbol"] = a["symbol"]
        result = validate_instrument_manifest([a, b], as_of="2026-11-25",
                                              require_primary_evidence=False)
        self.assertTrue(result["duplicate_active_symbols"])

    def test_non_primary_evidence_allows_identity_but_not_promotion(self):
        records = [row(i) for i in range(281)] + [
            row(1000+i, "mutual_fund") for i in range(47)]
        records[0]["source_tier"] = "credible_alternative"
        result = validate_instrument_manifest(records, as_of="2026-11-25")
        self.assertTrue(result["manifest_verified"])
        self.assertTrue(result["identity_lookup_allowed"])
        self.assertFalse(result["promotion_allowed"])
        self.assertEqual(result["identity_source_tiers"], ["credible_alternative", "primary"])

    def test_secondary_identity_source_tier_is_rejected(self):
        r = row(1)
        r["source_tier"] = "secondary"
        result = validate_instrument_manifest([r], as_of="2026-11-25")
        self.assertIn("unsupported_identity_source_tier",
                      [e["error"] for e in result["errors"]])
        self.assertFalse(result["identity_lookup_allowed"])
        self.assertFalse(result["promotion_allowed"])

    def test_primary_only_mode_remains_available_when_explicitly_required(self):
        records = [row(i) for i in range(281)] + [
            row(1000+i, "mutual_fund") for i in range(47)]
        records[0]["source_tier"] = "owner_provided"
        result = validate_instrument_manifest(
            records, as_of="2026-11-25", require_primary_evidence=True)
        self.assertFalse(result["identity_lookup_allowed"])
        self.assertFalse(result["promotion_allowed"])
        self.assertIn("active_rows_lack_primary_source_tier",
                      [e["error"] for e in result["errors"]])

    def test_padded_source_record_locator_is_rejected(self):
        r = row(1)
        r["source_record_id"] = " R1 "
        result = validate_instrument_manifest([r], as_of="2026-11-25")
        self.assertIn("identity_evidence_locator_has_surrounding_whitespace",
                      [e["error"] for e in result["errors"]])

    def test_missing_source_record_locator_is_rejected(self):
        r = row(1)
        del r["source_record_id"]
        result = validate_instrument_manifest([r], as_of="2026-11-25")
        self.assertIn("missing_or_invalid_required_fields",
                      [e["error"] for e in result["errors"]])

    def test_unknown_identity_source_tier_is_rejected(self):
        r = row(1)
        r["source_tier"] = "unverified_guess"
        result = validate_instrument_manifest([r], as_of="2026-11-25")
        self.assertIn("unsupported_identity_source_tier",
                      [e["error"] for e in result["errors"]])

    def test_promoter_share_is_retained_but_excluded_from_equity_targets(self):
        r = row(900, "promoter_share")
        r["symbol"] = "HIDCLP"
        result = validate_instrument_manifest([r], as_of="2026-11-25")
        self.assertEqual(result["valid_lifecycle_rows"], 1)
        self.assertEqual(result["active_target_rows"], 0)
        self.assertEqual(result["active_counts_by_type"], {})
        self.assertFalse(result["promotion_allowed"])

    def test_overlapping_historical_security_id_is_rejected_even_if_not_active(self):
        old = row(1)
        old["valid_to"] = "2024-12-31"
        new = row(1)
        new["valid_from"] = "2024-12-01"
        result = validate_instrument_manifest([old, new], as_of="2026-11-25",
                                              require_primary_evidence=False)
        self.assertIn("overlapping_lifecycle_identity_intervals",
                      [e["error"] for e in result["errors"]])
        self.assertFalse(result["promotion_allowed"])

    def test_overlapping_historical_symbol_with_different_ids_is_rejected(self):
        old, new = row(1), row(2)
        old["valid_to"] = "2024-12-31"
        new["symbol"] = old["symbol"]
        new["valid_from"] = "2024-12-01"
        result = validate_instrument_manifest([old, new], as_of="2026-11-25",
                                              require_primary_evidence=False)
        self.assertIn("overlapping_lifecycle_identity_intervals",
                      [e["error"] for e in result["errors"]])

    def test_adjacent_nonoverlapping_lifecycle_intervals_are_allowed(self):
        old = row(1)
        old["valid_to"] = "2024-12-31"
        new = row(1)
        new["valid_from"] = "2025-01-01"
        result = validate_instrument_manifest([old, new], as_of="2026-11-25",
                                              require_primary_evidence=False)
        self.assertEqual(result["overlapping_lifecycle_identity_intervals"], [])
        self.assertNotIn("overlapping_lifecycle_identity_intervals",
                         [e["error"] for e in result["errors"]])

    def test_non_object_record_is_reported_without_crashing(self):
        result = validate_instrument_manifest([None], as_of="2026-11-25")
        self.assertEqual(result["errors"][0]["error"], "record_must_be_object")

    def test_non_string_status_is_reported_without_crashing(self):
        r = row(1)
        r["status"] = 1
        result = validate_instrument_manifest([r], as_of="2026-11-25")
        self.assertIn("missing_or_invalid_required_fields", [e["error"] for e in result["errors"]])

    def test_non_iso_effective_date_rejected(self):
        r = row(1)
        r["valid_from"] = "20260101"
        result = validate_instrument_manifest([r], as_of="2026-11-25")
        self.assertIn("invalid_effective_date", [e["error"] for e in result["errors"]])

    def test_non_iso_as_of_date_rejected(self):
        with self.assertRaisesRegex(ValueError, "YYYY-MM-DD"):
            validate_instrument_manifest([], as_of="20261125")

    def test_future_instrument_not_active_as_of(self):
        r = row(1)
        r["valid_from"] = "2027-01-01"
        result = validate_instrument_manifest([r], as_of="2026-11-25")
        self.assertEqual(result["active_target_rows"], 0)


class PinnedIdentityLookupTests(unittest.TestCase):
    """Synthetic fixtures plus a review-only historical snapshot; no production certification."""

    def test_retrospective_328_snapshot_reconciles_but_cannot_authorize_point_in_time_lookup(self):
        import hashlib
        import json
        from pathlib import Path
        from app.instrument_manifest import (
            load_pinned_security_lookup, validate_instrument_manifest,
        )

        manifest_path = (
            Path(__file__).resolve().parents[2]
            / "data/reference/instrument_manifest_review_only_2026-11-26.json"
        )
        raw = manifest_path.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        manifest = json.loads(raw)

        report = validate_instrument_manifest(
            manifest["records"], as_of=manifest["as_of"],
        )
        self.assertTrue(report["manifest_verified"])
        self.assertEqual(report["active_target_rows"], 328)
        self.assertEqual(report["active_counts_by_type"],
                         {"equity": 281, "mutual_fund": 47})
        self.assertTrue(report["identity_lookup_allowed"])
        self.assertFalse(report["promotion_allowed"])
        self.assertEqual(report["identity_source_tiers"],
                         ["credible_alternative", "primary"])

        # The manifest was compiled on 2026-12-19. Its 2026-11-26 source
        # snapshot is useful for retrospective reconciliation, but the pinned
        # loader must reject it for a decision cutoff before publication.
        historical_cutoff = load_pinned_security_lookup(
            manifest_path, trusted_sha256=digest,
            decision_cutoff="2026-11-26T16:15:00Z",
        )
        self.assertIsNone(historical_cutoff("ADBL"))

        # It must also reject it for the current date because as_of is exact.
        current_cutoff = load_pinned_security_lookup(
            manifest_path, trusted_sha256=digest,
            decision_cutoff="2026-12-19T12:00:00Z",
        )
        self.assertIsNone(current_cutoff("ADBL"))

    def setUp(self):
        import tempfile
        from pathlib import Path
        from datetime import datetime, timezone, timedelta
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name) / "manifest.json"
        cutoff = datetime.now(timezone.utc) - timedelta(minutes=1)
        self.cutoff = cutoff.isoformat()
        self.manifest = {
            "schema_version": 1,
            "as_of": cutoff.astimezone(timezone(timedelta(hours=5, minutes=45))).date().isoformat(),
            "published_at": (cutoff - timedelta(minutes=1)).isoformat(),
            "records": [row(i) for i in range(281)] + [
                row(1000+i, "mutual_fund") for i in range(47)],
        }

    def lookup(self, *, digest=None, cutoff=None):
        import hashlib
        import json
        from app.instrument_manifest import load_pinned_security_lookup
        snapshot = json.dumps(self.manifest).encode()
        self.path.write_bytes(snapshot)
        return load_pinned_security_lookup(
            self.path, trusted_sha256=digest if digest is not None else hashlib.sha256(snapshot).hexdigest(),
            decision_cutoff=cutoff if cutoff is not None else self.cutoff)

    def test_pinned_manifest_resolves_immutable_identity(self):
        lookup = self.lookup()
        identity = lookup("SYM1")
        self.assertEqual(identity["security_id"], "SEC1")
        self.assertTrue(identity["identity_lookup_allowed"])
        # The identity resolver never authorizes market-data promotion.
        self.assertFalse(identity["promotion_allowed"])
        self.assertIsNone(lookup("UNKNOWN"))
        with self.assertRaises(TypeError):
            lookup("SYM1")["security_id"] = "forged"

    def test_digest_mismatch_denies_identity(self):
        self.assertIsNone(self.lookup(digest="0"*64)("SYM1"))

    def test_empty_pin_denies_identity(self):
        self.assertIsNone(self.lookup(digest="")("SYM1"))

    def test_secondary_evidence_denies_entire_snapshot(self):
        self.manifest["records"][0]["source_tier"] = "secondary"
        self.assertIsNone(self.lookup()("SYM0"))

    def test_owner_provided_identity_is_accepted_when_manifest_is_pinned(self):
        self.manifest["records"][0]["source_tier"] = "owner_provided"
        identity = self.lookup()("SYM0")
        self.assertEqual(identity["source_tier"], "owner_provided")
        self.assertTrue(identity["identity_lookup_allowed"])
        self.assertFalse(identity["promotion_allowed"])
        self.assertTrue(identity["source_record_id"])

    def test_credible_alternative_identity_is_accepted_when_manifest_is_pinned(self):
        self.manifest["records"][0]["source_tier"] = "credible_alternative"
        identity = self.lookup()("SYM0")
        self.assertEqual(identity["source_tier"], "credible_alternative")
        self.assertTrue(identity["identity_lookup_allowed"])
        self.assertFalse(identity["promotion_allowed"])

    def test_wrong_decision_date_denies_identity(self):
        self.manifest["as_of"] = "2000-01-01"
        self.assertIsNone(self.lookup()("SYM1"))

    def test_post_cutoff_publication_denies_identity(self):
        self.manifest["published_at"] = "2099-01-01T00:00:00Z"
        self.assertIsNone(self.lookup()("SYM1"))

    def test_incomplete_manifest_denies_identity(self):
        self.manifest["records"].pop()
        self.assertIsNone(self.lookup()("SYM1"))

    def test_overlapping_identity_denies_snapshot(self):
        self.manifest["records"][1]["security_id"] = "SEC0"
        self.assertIsNone(self.lookup()("SYM1"))

    def test_future_decision_denied(self):
        # Match the future cutoff's market date and publish before it, so
        # only the explicit future-cutoff guard makes this lookup fail.
        self.manifest["as_of"] = "2099-01-01"
        self.manifest["published_at"] = "2098-12-31T00:00:00Z"
        self.assertIsNone(self.lookup(cutoff="2099-01-01T00:00:00Z")("SYM1"))

    def test_manifest_size_limit_denies_lookup(self):
        from unittest.mock import patch
        with patch("app.instrument_manifest._MAX_IDENTITY_MANIFEST_BYTES", 1):
            self.assertIsNone(self.lookup()("SYM1"))

    def test_excessive_json_nesting_denies_lookup(self):
        import hashlib
        import json
        from app.instrument_manifest import load_pinned_security_lookup
        shallow = json.dumps(self.manifest, separators=(",", ":")).encode()
        self.path.write_bytes(shallow)
        shallow_lookup = load_pinned_security_lookup(
            self.path, trusted_sha256=hashlib.sha256(shallow).hexdigest(),
            decision_cutoff=self.cutoff)
        self.assertEqual(shallow_lookup("SYM1")["security_id"], "SEC1")
        raw = shallow[:-1] + b',"nested":' + b'[' * 2000 + b'0' + b']' * 2000 + b'}'
        self.path.write_bytes(raw)
        lookup = load_pinned_security_lookup(
            self.path, trusted_sha256=hashlib.sha256(raw).hexdigest(),
            decision_cutoff=self.cutoff)
        self.assertIsNone(lookup("SYM1"))


    def test_utf16_manifest_uses_decoded_text_for_nesting_scan(self):
        import hashlib
        import json
        from app.instrument_manifest import load_pinned_security_lookup
        manifest_with_unicode = {**self.manifest, "ignored_note": "Ģ"}
        shallow_text = json.dumps(manifest_with_unicode, separators=(",", ":"), ensure_ascii=False)
        shallow = shallow_text.encode("utf-16")
        self.path.write_bytes(shallow)
        shallow_lookup = load_pinned_security_lookup(
            self.path, trusted_sha256=hashlib.sha256(shallow).hexdigest(),
            decision_cutoff=self.cutoff)
        self.assertEqual(shallow_lookup("SYM1")["security_id"], "SEC1")

        nested_text = shallow_text[:-1] + ',"nested":' + "[" * 2000 + "0" + "]" * 2000 + "}"
        nested = nested_text.encode("utf-16")
        self.path.write_bytes(nested)
        nested_lookup = load_pinned_security_lookup(
            self.path, trusted_sha256=hashlib.sha256(nested).hexdigest(),
            decision_cutoff=self.cutoff)
        self.assertIsNone(nested_lookup("SYM1"))

if __name__ == "__main__":
    unittest.main()
