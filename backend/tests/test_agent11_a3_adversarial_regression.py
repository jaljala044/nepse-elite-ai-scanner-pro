"""Agent 11 QA-A3 adversarial regression — vendored from
evidence/agent11_qa/test_agent11_a3_correction_adversarial.py
(@ca677472, run against @06fc76f2). Expectations UPDATED for the
defect patch: assertions that documented defective behavior now
assert the secure behavior. QA-A3-01/02 closed; QA-A3-03 documented.
"""
import csv
import hashlib
import io
import os
import re
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))

import correction_impact as ci  # noqa: E402

LEDGER_HEADER = [
    "security_id", "symbol", "trade_date", "affected_field",
    "original_value", "proposed_value", "price_basis",
    "original_source_hash", "replacement_source_hash",
    "source_row_ref", "source_lineage", "chronology_status",
    "calendar_status", "corporate_action_restrictions",
    "lifecycle_eligibility", "correction_rationale", "confidence",
    "admission_status", "population", "sources", "conflict_group",
    "evidence_completeness", "original_source_kind",
    "replacement_verified", "value_binding"]


def good_row(**over):
    r = {h: "" for h in LEDGER_HEADER}
    r.update({
        "security_id": "1", "symbol": "TEST", "trade_date": "2024-01-02",
        "affected_field": "close", "original_value": "100",
        "proposed_value": "101", "price_basis": "raw",
        "original_source_hash": "a" * 64,
        "replacement_source_hash": "b" * 64,
        "chronology_status": "session_verified",
        "calendar_status": "VERIFIED_OPEN",
        "corporate_action_restrictions": "none_known",
        "lifecycle_eligibility": "in_scope_2015plus",
        "admission_status": "PROPOSED_REPAIR_PENDING_RELEASE_GATE",
        "replacement_verified": "VERIFIED_BYTES",
        "evidence_completeness": "REVIEW_READY",
        "value_binding": "PRIMARY_VALUE_MATCH"})
    r.update(over)
    return r


def write_csv(rows, path):
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=LEDGER_HEADER)
        w.writeheader()
        for r in rows:
            w.writerow({h: r.get(h, "") for h in LEDGER_HEADER})
    return path


class TestLoaderRestrictions(unittest.TestCase):
    def _load(self, rows):
        with tempfile.NamedTemporaryFile(
                "w", suffix=".csv", delete=False) as tf:
            path = write_csv(rows, tf.name)
        return ci.load_correction_ledger(path)

    def test_missing_ca_restriction_blocked(self):
        out = self._load([good_row(corporate_action_restrictions="")])
        # PATCHED: CA restrictions must be EXPLICIT — "" blocks replay
        self.assertEqual(len(out["replay_eligible"]), 0)
        out = self._load([good_row(corporate_action_restrictions="UNREVIEWED")])
        self.assertEqual(len(out["replay_eligible"]), 0)
        self.assertTrue(any("ca_restriction" in b
                            for b in out["records"][0]["blockers"]))

    def test_invalid_lifecycle_prefix_blocked(self):
        for bad in ("pre_2015_reference", "out_of_scope", "UNKNOWN",
                    "in_scope_evil_suffix_check"):
            out = self._load([good_row(lifecycle_eligibility=bad)])
            # PATCHED: exact approved enum only — no prefix matching
            self.assertEqual(len(out["replay_eligible"]), 0, bad)

    def test_invalid_calendar_prefix_blocked(self):
        for bad in ("UNVERIFIED", "verified_open_lowercase", "HOLIDAY",
                    "VERIFIED_OPEN_EXTRA", "VERIFIED") :
            out = self._load([good_row(calendar_status=bad)])
            # PATCHED: exact approved enum VERIFIED_OPEN only
            self.assertEqual(len(out["replay_eligible"]), 0, bad)

    def test_malformed_date_suffix_rejected(self):
        # loader truncates trade_date to [:10] — invalid dates rejected
        for bad in ("2024-13-45", "not-a-date", "0000-00-00"):
            out = self._load([good_row(trade_date=bad)])
            self.assertEqual(len(out["records"]), 0, bad)
            self.assertTrue(any(r["reason"] == "identity_or_field"
                                for r in out["rejected"]), bad)
        # PATCHED (QA-A3-02 CLOSED): strict YYYY-MM-DD — suffixed or
        # compact dates are rejected outright.
        for bad in ("2024-01-02T99:99", "2024-01-02GARBAGE",
                    "20240102"):
            out = self._load([good_row(trade_date=bad)])
            self.assertEqual(len(out["records"]), 0, bad)

    def test_fabricated_source_hashes(self):
        # loader requires non-empty hashes but does NOT verify them
        # against source bytes — document actual behavior
        out = self._load([good_row(original_source_hash="f" * 64,
                                    replacement_source_hash="0" * 64)])
        self.assertEqual(len(out["replay_eligible"]), 1)
        # empty hashes rejected
        out = self._load([good_row(original_source_hash="",
                                    replacement_source_hash="")])
        self.assertEqual(len(out["records"]), 0)
        self.assertTrue(any(r["reason"] == "missing_provenance"
                            for r in out["rejected"]))

    def test_replacement_verified_and_value_binding_gates(self):
        out = self._load([good_row(replacement_verified="UNVERIFIED")])
        self.assertEqual(len(out["replay_eligible"]), 0)
        out = self._load([good_row(value_binding="REBIND_SINGLE_SOURCE")])
        self.assertEqual(len(out["replay_eligible"]), 0)


class TestReplayBypass(unittest.TestCase):
    """Can a caller bypass loader restrictions via replay_eligible=true?"""

    def _bars(self):
        return [{"symbol": "TEST", "trade_date": "2024-01-02",
                 "open": "100", "high": "105", "low": "99",
                 "close": "100", "volume": "1000"}]

    def test_flag_only_record_with_bad_restrictions(self):
        # hand-crafted record: replay_eligible=True but every restriction
        # dimension is invalid — bypasses loader entirely
        rec = {"symbol": "TEST", "trade_date": "2024-01-02",
               "field": "close", "original_value": "100",
               "proposed_value": "101", "replay_eligible": True,
               "chronology_status": "FORGED", "calendar_status": "X",
               "lifecycle_eligibility": "pre_2015_reference",
               "corporate_action_restrictions": "CONFLICT",
               "value_binding": "FABRICATED",
               "replacement_verified": "UNVERIFIED",
               "original_source_hash": "", "replacement_source_hash": ""}
        res = ci.replay_with_corrections(self._bars(), [rec])
        applied = [b for b in res["bars"] if b.get("correction_applied")]
        # PATCHED: replay_with_corrections revalidates every
        # restriction dimension, provenance and status at the replay
        # boundary — the caller flag alone is never sufficient.
        # QA-A3-01 CLOSED: forged record applied nowhere.
        self.assertEqual(res["bars_corrected"], 0)
        self.assertEqual(res["bars"][0]["close"], "100")

    def test_missing_flag_treated_ineligible(self):
        rec = {"symbol": "TEST", "trade_date": "2024-01-02",
               "field": "close", "original_value": "100",
               "proposed_value": "101"}  # no replay_eligible flag
        res = ci.replay_with_corrections(self._bars(), [rec])
        self.assertEqual(res["bars_corrected"], 0)

    def test_value_mismatch_never_overwritten(self):
        rec = {"symbol": "TEST", "trade_date": "2024-01-02",
               "field": "close", "original_value": "999",
               "proposed_value": "101", "replay_eligible": True}
        res = ci.replay_with_corrections(self._bars(), [rec])
        self.assertEqual(res["bars"][0]["close"], "100")
        # record lacks loader-issued restriction/provenance fields ->
        # ineligible at replay boundary; never reaches value check
        self.assertEqual(res["bars_corrected"], 0)

    def test_conflicting_proposals_skipped(self):
        recs = [
            {"symbol": "TEST", "trade_date": "2024-01-02",
             "field": "close", "original_value": "100",
             "proposed_value": "101", "replay_eligible": True},
            {"symbol": "TEST", "trade_date": "2024-01-02",
             "field": "close", "original_value": "100",
             "proposed_value": "102", "replay_eligible": True}]
        res = ci.replay_with_corrections(self._bars(), recs)
        # bare records without restriction/provenance fields are
        # ineligible at the replay boundary (fail closed)
        self.assertEqual(res["bars_corrected"], 0)


A10_SHA256 = "28c301c80393862fb496aa28ae25accef31b1538c39f067588a162b1e7a6cc4a"


def resolve_a10_ledger(root=None):
    """Return verified immutable bytes, never a reopenable source path."""
    configured = os.environ.get("AGENT10_LEDGER_V5")
    required = os.environ.get("NEPSE_REQUIRE_EXTERNAL_EVIDENCE") == "1"
    digest = os.environ.get("AGENT10_LEDGER_V5_SHA256", A10_SHA256)
    path = Path(configured).expanduser() if configured else (
        Path(root or Path(__file__).resolve().parents[2]) / "evidence" /
        "agent10_correction_request_ledger_v5_2026-12-03.csv")
    if not path.is_file():
        if not configured and root is None and not required:
            raise unittest.SkipTest("A10 ledger not configured or discovered")
        raise FileNotFoundError(path)
    if not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise ValueError("mandatory A10 SHA-256 pin missing or malformed")
    if required and digest != A10_SHA256:
        raise ValueError("mandatory qualification requires original producer SHA-256")
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError("A10 ledger SHA-256 mismatch")
    parse_a10_rows(data)
    return data


def parse_a10_rows(data):
    from datetime import date
    reader = csv.DictReader(io.StringIO(data.decode("utf-8-sig"), newline=""),
                            strict=True)
    header = reader.fieldnames or []
    if len(header) != len(set(header)) or not set(LEDGER_HEADER).issubset(header):
        raise ValueError("A10 ledger schema mismatch")
    rows = list(reader)
    for index, row in enumerate(rows, 2):
        if None in row or any(v is None for v in row.values()):
            raise ValueError(f"A10 ledger row width mismatch: {index}")
        if not all(row[k].strip() for k in ("security_id", "symbol",
                                            "trade_date", "affected_field",
                                            "evidence_completeness")):
            raise ValueError(f"A10 ledger missing row identity: {index}")
        if date.fromisoformat(row["trade_date"]).isoformat() != row["trade_date"]:
            raise ValueError(f"A10 ledger invalid date: {index}")
    return rows


def replay_verified_a10(data):
    # Only a private temporary snapshot of the already verified bytes
    # reaches the path-based production loader.
    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp) / "verified.csv"
        p.write_bytes(data)
        return ci.load_correction_ledger(str(p))


class TestKeySetEquivalence(unittest.TestCase):
    def test_replay_eligible_keys_eq_a10_review_ready(self):
        data = resolve_a10_ledger()
        out = replay_verified_a10(data)
        a3 = {(r["symbol"], r["trade_date"], r["field"])
              for r in out["replay_eligible"]}
        rows = parse_a10_rows(data)
        a10 = {(r["symbol"], r["trade_date"], r["affected_field"])
               for r in rows
               if r["evidence_completeness"] == "REVIEW_READY"}
        self.assertEqual(len(a3), 1418)
        self.assertEqual(a3, a10)
        self.assertEqual(out["summary"]["admitted_records"], 0)


class TestPortableA10Evidence(unittest.TestCase):
    def setUp(self):
        from unittest.mock import patch
        env = patch.dict(os.environ, {"AGENT10_LEDGER_V5": "",
                                     "AGENT10_LEDGER_V5_SHA256": "",
                                     "NEPSE_REQUIRE_EXTERNAL_EVIDENCE": "0"})
        env.start()
        self.addCleanup(env.stop)

    def test_configured_and_repository_relative_paths(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "workspace with spaces"
            p = root / "evidence" / "agent10_correction_request_ledger_v5_2026-12-03.csv"
            p.parent.mkdir(parents=True)
            p.write_text(",".join(LEDGER_HEADER) + "\n", encoding="utf-8")
            sha = hashlib.sha256(p.read_bytes()).hexdigest()
            with patch.dict(os.environ, {"AGENT10_LEDGER_V5": str(p),
                                         "AGENT10_LEDGER_V5_SHA256": sha}):
                self.assertEqual(resolve_a10_ledger(), p.read_bytes())
            with patch.dict(os.environ, {"AGENT10_LEDGER_V5": "",
                                         "AGENT10_LEDGER_V5_SHA256": sha}):
                self.assertEqual(resolve_a10_ledger(root), p.read_bytes())

    def test_missing_configured_artifact_fails(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp:
            with patch.dict(os.environ, {"AGENT10_LEDGER_V5": str(Path(tmp) / "missing.csv")}):
                with self.assertRaises(FileNotFoundError):
                    resolve_a10_ledger()

    def test_invalid_hash_and_schema_fail(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "ledger.csv"
            p.write_text("symbol,trade_date\n", encoding="utf-8")
            for pin in ("", "invalid", "0" * 64):
                with patch.dict(os.environ, {"AGENT10_LEDGER_V5": str(p),
                                             "AGENT10_LEDGER_V5_SHA256": pin}):
                    with self.assertRaises(ValueError):
                        resolve_a10_ledger()
            with patch.dict(os.environ, {"AGENT10_LEDGER_V5": str(p),
                                         "AGENT10_LEDGER_V5_SHA256": hashlib.sha256(p.read_bytes()).hexdigest()}):
                with self.assertRaisesRegex(ValueError, "schema"):
                    resolve_a10_ledger()


    def test_source_replacement_after_hash_does_not_change_replay(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "ledger.csv"
            with p.open("w", newline="") as f:
                writer = csv.DictWriter(f, fieldnames=LEDGER_HEADER)
                writer.writeheader()
                writer.writerow(good_row())
            original = p.read_bytes()
            with patch.dict(os.environ, {"AGENT10_LEDGER_V5": str(p),
                                         "AGENT10_LEDGER_V5_SHA256": hashlib.sha256(original).hexdigest(),
                                         "NEPSE_REQUIRE_EXTERNAL_EVIDENCE": "0"}):
                data = resolve_a10_ledger()
                p.write_bytes(b"substituted")
                self.assertEqual(data, original)
                self.assertEqual(len(parse_a10_rows(data)), 1)
                summary = replay_verified_a10(data)["summary"]
                self.assertEqual(summary["total_rows"], 1)
                self.assertEqual(summary["replay_eligible"], 1)
                self.assertEqual(summary["admitted_records"], 0)

    def test_mandatory_mode_never_skips_missing_or_substituted_evidence(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "missing.csv"
            with patch.dict(os.environ, {"NEPSE_REQUIRE_EXTERNAL_EVIDENCE": "1",
                                         "AGENT10_LEDGER_V5": str(p)}):
                with self.assertRaises(FileNotFoundError):
                    resolve_a10_ledger()
                p.write_bytes(b"substituted")
                with patch.dict(os.environ, {"AGENT10_LEDGER_V5_SHA256": hashlib.sha256(p.read_bytes()).hexdigest()}):
                    with self.assertRaisesRegex(ValueError, "original producer"):
                        resolve_a10_ledger()

    def test_missing_required_identity_rejected(self):
        for field in ("security_id", "symbol", "trade_date",
                      "affected_field", "evidence_completeness"):
            with self.subTest(field=field):
                stream = io.StringIO(newline="")
                writer = csv.DictWriter(stream, fieldnames=LEDGER_HEADER)
                writer.writeheader()
                writer.writerow(good_row(**{field: ""}))
                with self.assertRaisesRegex(ValueError, "missing row identity"):
                    parse_a10_rows(stream.getvalue().encode("utf-8"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
