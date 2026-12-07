"""T01/BT63-72 — certified-history consumer hardening tests.
Synthetic release bundles + synthetic HMAC keys only; no real data.
All expectations computed independently of the implementation."""
import csv
import io
from unittest.mock import patch
import hashlib
import hmac
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import canonical_history_consumer as chc  # noqa: E402

# --- synthetic operator key (test-only, never a real secret) ---
TEST_KEY = bytes.fromhex("ab" * 32)
TEST_KEY_ID = "k_" + hashlib.sha256(TEST_KEY).hexdigest()[:16]


def _canonical(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True).encode()


def _sign(payload: dict) -> str:
    return "hmac-sha256:" + hmac.new(
        TEST_KEY, _canonical(payload), hashlib.sha256).hexdigest()


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _digest(payload_sha256: dict) -> str:
    lines = "".join(f"{p}:{payload_sha256[p]}\n" for p in sorted(payload_sha256))
    return hashlib.sha256(lines.encode()).hexdigest()


OHLCV = (
    "symbol,security_id,session_date,open,high,low,close,volume,available_at\n"
    "AAA,1,2026-01-05,100,105,99,104,1000,2026-01-05T18:00:00+05:45\n"
    "AAA,1,2026-01-06,104,110,103,109,1200,2026-01-06T18:00:00+05:45\n"
    "BBB,2,2026-01-05,50,52,49,51,500,2026-01-05T18:00:00+05:45\n"
)
DIMS = ",".join(chc.CERT_DIMENSIONS)
LEDGER_HEADER = ("symbol,security_id,trade_date," + DIMS +
                 ",price_basis,eligible\n")


def _ledger_row(sym, sid, tdate, eligible="ELIGIBLE",
                dims=None, basis="RAW_UNADJUSTED"):
    d = dims or {k: "VERIFIED" for k in chc.CERT_DIMENSIONS}
    return (f"{sym},{sid},{tdate}," +
            ",".join(d[k] for k in chc.CERT_DIMENSIONS) +
            f",{basis},{eligible}\n")


LEDGER = (LEDGER_HEADER +
          _ledger_row("AAA", "1", "2026-01-05") +
          _ledger_row("AAA", "1", "2026-01-06") +
          _ledger_row("BBB", "2", "2026-01-05", eligible="BLOCKED",
                      dims={k: "UNVERIFIED" for k in chc.CERT_DIMENSIONS}))
SUMMARY = json.dumps({"gate_approval": {"authenticated": True}})


def _write_keyring(directory: Path) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    kr = directory / "operator_keyring.json"  # outside repo root
    kr.write_text(json.dumps({"keys": [
        {"key_id": TEST_KEY_ID, "key_hex": TEST_KEY.hex(),
         "usage": "operator"}]}))
    return kr


def _write_approval(root: Path, *, payload_over=None, sign_key=TEST_KEY,
                    attested=True, kid=TEST_KEY_ID,
                    bundle_id=None, dataset_sha256=None) -> Path:
    payload = {
        "kind": "release_gate_approval", "decision": "APPROVED",
        "request_sha256": "ab" * 32, "reviewer": "Test Reviewer",
        "decided_at": "2026-01-01T00:00:00+00:00",
    }
    if bundle_id is not None:
        payload["bundle_id"] = bundle_id
    if dataset_sha256 is not None:
        payload["dataset_sha256"] = dataset_sha256
    if payload_over:
        payload.update(payload_over)
    ap = root / "evidence" / "release_gate_approval.json"
    ap.parent.mkdir(parents=True, exist_ok=True)
    doc = {"kind": "release_gate_approval"}
    if attested:
        doc["attestation"] = {
            "attestation_version": "p166.v1", "payload": payload,
            "signature": ("hmac-sha256:" + hmac.new(
                sign_key, _canonical(payload),
                hashlib.sha256).hexdigest()),
            "signer_key_id": kid}
    else:
        doc.update(payload)
    ap.write_text(json.dumps(doc))
    return ap


def provision_fixture_trust(root, env, ledger, ohlcv, approval):
    """Synthetic test artifacts only; trust files live outside bundle root."""
    records={}
    bars={}
    for row in csv.DictReader(io.StringIO(ohlcv)):
        bars.setdefault((row["symbol"],row["security_id"],row["session_date"]),row)
    for row in csv.DictReader(io.StringIO(ledger)):
        if row["eligible"]!="ELIGIBLE" or row["price_basis"]!="RAW_UNADJUSTED" or any(row[d]!="VERIFIED" for d in chc.CERT_DIMENSIONS):
            continue
        key=tuple(row[k] for k in ("symbol","security_id","trade_date"))
        if not all(key):
            continue
        bar=bars.get(key)
        if bar is None:
            # An unmatched ledger key stays authorized only for the original
            # synthetic row; substituted security IDs cannot inherit it.
            bar=next((dict(b,security_id=key[1]) for k,b in bars.items()
                      if k[0]==key[0] and k[2]==key[2]),None)
        if bar is None:
            continue
        bh=_sha(_canonical(bar))
        stamp=bar["available_at"]
        source=dict(source_identity="Synthetic Publisher",
                    ohlcv_record_sha256=bh,session_close_at=key[2]+"T15:00:00+05:45",
                    published_at=stamp,revision_published_at=stamp,
                    available_at=stamp,retrieved_at=stamp)
        records[_canonical(list(key)).decode()]=dict(symbol=key[0],security_id=key[1],
             trade_date=key[2],ledger_record_sha256=_sha(_canonical(row)),
             ohlcv_record_sha256=bh,source_sha256=_sha(_canonical(source)),source_evidence=source)
    binding={k:env[k] for k in ("bundle_id","release_id","generation_id","dataset_sha256") if k in env}
    binding["ledger_sha256"]=env["record_eligibility"].get("certification_ledger_sha256")
    binding["approval_sha256"]=_sha(_canonical(approval))
    entry=dict(binding=binding,reviewer="Synthetic Independent Reviewer",
               scope="CERTIFIED_HISTORICAL_RESEARCH",valid_from="2025-01-01T00:00:00Z",
               valid_until="2099-01-01T00:00:00Z",records=records)
    registry=dict(schema="nepse-pit-trust-registry/1",version=1,
                  valid_from="2025-01-01T00:00:00Z",valid_until="2099-01-01T00:00:00Z",
                  admission_reviewers=["Synthetic Independent Reviewer"],certified_bundles=[entry])
    d=root.parent/"synthetic-trust"
    a=root.parent/"synthetic-anchor"
    d.mkdir(exist_ok=True); a.mkdir(exist_ok=True)
    raw=_canonical(registry); pin=_sha(raw)
    (d/("registry-"+pin+".json")).write_bytes(raw)
    policy=dict(schema="nepse-pit-active-policy/1",policy_epoch=1,active_version=1,
                minimum_version=1,active_sha256=pin,revoked_versions=[],revoked_digests=[],
                revoked_reviewers=[],revoked_review_digests=[])
    raw=_canonical(policy)
    (d/"policy.json").write_bytes(raw)
    (a/"anchor.json").write_bytes(_canonical(dict(schema="nepse-pit-policy-anchor/1",
                    policy_epoch=1,policy_sha256=_sha(raw))))
    os.environ["NEPSE_PIT_TRUST_POLICY"]=str(d/"policy.json")
    os.environ["NEPSE_PIT_TRUST_POLICY_ANCHOR"]=str(a/"anchor.json")


def build_bundle(root: Path, *, eligible=2, authed_summary=True,
                 ohlcv=OHLCV, ledger=LEDGER, approval=True,
                 mutate=None,
                 approval_over=None, bad_signature=False,
                 write_keyring=True, keyring_dir=None) -> Path:
    gen = root / "releases/generations/rel-test"
    cert = root / "evidence/bundle_payload_test"
    (gen / "canonical").mkdir(parents=True, exist_ok=True)
    (cert / "certification").mkdir(parents=True, exist_ok=True)
    (gen / "canonical/ohlcv_2026.csv").write_text(ohlcv)
    summ = ({"gate_approval": {"authenticated": True}}
            if authed_summary else {"gate_approval":
                                    {"authenticated": False}})
    (cert / "certification/cert.json").write_text(json.dumps(summ))
    (cert / "certification/ledger.csv").write_text(ledger)

    payload_sha256 = {
        "canonical/ohlcv_2026.csv": _sha(ohlcv.encode()),
        "certification/cert.json": _sha(json.dumps(summ).encode()),
        "certification/ledger.csv": _sha(ledger.encode()),
    }
    env = {
        "schema": "nepse-release-manifest/2", "schema_version": 1,
        "bundle_id": "staging_bundle_rel-test_x",
        "kind": "staging_release_bundle", "release_id": "rel-test",
        "generation_id": "rel-test", "generation_immutable": True,
        "staging_only": True, "production_activation": False,
        "research_only": True,
        "dataset_sha256": _digest(payload_sha256),
        "payload_sha256": payload_sha256,
        "payload_roots": {"generation": "releases/generations/rel-test",
                          "certification": "evidence/bundle_payload_test"},
        "record_eligibility": {
            "certification_ledger": "certification/ledger.csv",
            "certification_ledger_sha256": payload_sha256[
                "certification/ledger.csv"],
            "certification_summary": "certification/cert.json",
            "certification_summary_sha256": payload_sha256[
                "certification/cert.json"],
            "eligible_records": eligible,
        },
        "files": [],
    }
    if mutate:
        mutate(env)
    bpath = root / "evidence/staging_bundle_rel-test_x.json"
    bpath.parent.mkdir(parents=True, exist_ok=True)
    bpath.write_text(json.dumps(env))
    if approval:
        _write_approval(root, payload_over=approval_over,
                        bundle_id=env.get("bundle_id"),
                        dataset_sha256=env.get("dataset_sha256"))
    if approval:
        signed=json.loads((root/"evidence/release_gate_approval.json").read_text())
        provision_fixture_trust(root,env,ledger,ohlcv,signed["attestation"]["payload"])
    if write_keyring and keyring_dir is not None:
        _write_keyring(keyring_dir)
    return bpath


class TestBundleGate(unittest.TestCase):
    def setUp(self):
        env_patch=patch.dict(os.environ,{})
        env_patch.start()
        self.addCleanup(env_patch.stop)
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.root = base / "repo"       # bundle repo root
        self.ext = base / "keys"        # operator keyring OUTSIDE repo
        self.kr = _write_keyring(self.ext)

    def tearDown(self):
        self.tmp.cleanup()

    def _inspect(self, bp, **kw):
        kw.setdefault("keyring_path", self.kr)
        return chc.inspect_release_bundle(
            bp, self.root, decision_cutoff="2026-02-01T00:00:00+00:00",
            **kw)

    def _load(self, bp, **kw):
        kw.setdefault("keyring_path", self.kr)
        return chc.load_certified_ohlcv_bars(
            bp, self.root, decision_cutoff="2026-02-01T00:00:00+00:00",
            **kw)

    # ---------- happy path ----------
    def test_admitted_bundle_loads_eligible_rows(self):
        bp = build_bundle(self.root)
        v = self._inspect(bp)
        self.assertTrue(v["admission_allowed"], v["reasons"])
        out = self._load(bp, symbols={"AAA"})
        self.assertEqual(out["status"], "LOADED")
        # independent: AAA 2 ELIGIBLE rows; BBB BLOCKED excluded
        self.assertEqual(out["bar_count"], 2)
        self.assertEqual(out["bars"][0]["close"], "104")
        self.assertEqual(out["bars"][0]["security_id"], "1")
        self.assertEqual(out["result_label"], "HISTORICAL_RESEARCH")
        self.assertFalse(out["production_promotion_allowed"])

    # ---------- BT63 forged authenticated summary ----------
    def test_forged_authenticated_summary_rejected(self):
        # summary claims authenticated but NO valid approval attestation
        bp = build_bundle(self.root, approval=False)
        v = self._inspect(bp)
        self.assertFalse(v["admission_allowed"])
        self.assertTrue(any("unsigned_approval" in r or "gate:" in r
                            for r in v["reasons"]))

    def test_forged_summary_plus_fake_attestation_rejected(self):
        # attacker forges attestation with WRONG key
        bp = build_bundle(self.root, approval=False)
        _write_approval(self.root, sign_key=b"\x01" * 32)
        v = self._inspect(bp)
        self.assertFalse(v["admission_allowed"])
        self.assertTrue(any("invalid_signature" in r for r in v["reasons"]))

    # ---------- missing hashes / digests ----------
    def test_missing_certification_hash_rejected(self):
        def m(env):
            del env["record_eligibility"]["certification_ledger_sha256"]
        bp = build_bundle(self.root, mutate=m)
        out = self._load(bp)
        self.assertEqual(out["status"], "BLOCKED")
        # ledger sha missing -> mismatch path in _load_certification_eligible
        self.assertTrue(any("sha256" in r for r in out["reasons"]))

    def test_missing_generation_digest_rejected(self):
        def m(env):
            del env["dataset_sha256"]
        bp = build_bundle(self.root, mutate=m)
        v = self._inspect(bp)
        self.assertFalse(v["admission_allowed"])

    # ---------- traversal / symlink ----------
    def test_path_traversal_rejected(self):
        def m(env):
            env["payload_sha256"]["../escape.csv"] = "0" * 64
            env["dataset_sha256"] = _digest(env["payload_sha256"])
        bp = build_bundle(self.root, mutate=m)
        v = self._inspect(bp)
        self.assertFalse(v["admission_allowed"])
        self.assertTrue(any("escape" in r or "missing" in r
                            for r in v["reasons"]))

    def test_symlink_escape_rejected(self):
        # payload file is a symlink pointing OUTSIDE repo_root -> the
        # resolved path escapes and must be refused
        self.root.mkdir(parents=True, exist_ok=True)
        outside = self.ext / "outside_secret.csv"
        outside.write_text("x")
        cdir = self.root / "releases/generations/rel-test/canonical"
        cdir.mkdir(parents=True, exist_ok=True)
        os.symlink(outside, cdir / "link.csv")
        sha = _sha(b"x")
        def m(env):
            env["payload_sha256"]["canonical/link.csv"] = sha
            env["dataset_sha256"] = _digest(env["payload_sha256"])
        bp = build_bundle(self.root, mutate=m)
        v = self._inspect(bp)
        self.assertFalse(v["admission_allowed"])
        self.assertTrue(any("escape" in r or "missing" in r
                            for r in v["reasons"]))

    # ---------- cutoff / PIT ----------
    def test_missing_decision_cutoff_rejected(self):
        bp = build_bundle(self.root)
        out = chc.load_certified_ohlcv_bars(bp, self.root)
        self.assertEqual(out["status"], "BLOCKED")
        self.assertIn("decision_cutoff_missing_or_invalid", out["reasons"])

    def test_future_publication_availability_rejected(self):
        # approval decided AFTER cutoff -> rejected
        bp = build_bundle(self.root,
                          approval_over={"decided_at":
                                         "2026-03-01T00:00:00+00:00"})
        v = self._inspect(bp)
        self.assertFalse(v["admission_allowed"])
        self.assertTrue(any("decided_after_cutoff" in r for r in v["reasons"]))

    # ---------- identity / duplicates / geometry / values ----------
    def test_incorrect_security_identity_rejected(self):
        # OHLCV row claims security_id 999 but ledger binds sid 1
        ohlcv_bad = OHLCV.replace("AAA,1,", "AAA,999,")
        bp = build_bundle(self.root, ohlcv=ohlcv_bad)
        out = self._load(bp, symbols={"AAA"})
        self.assertEqual(out["bar_count"], 0)
        self.assertGreater(out["quarantined_rows"], 0)

    def test_duplicate_certification_records_rejected(self):
        dup = LEDGER + _ledger_row("AAA", "1", "2026-01-05")
        bp = build_bundle(self.root, ledger=dup, eligible=3)
        out = self._load(bp)
        # duplicate row flagged; eligible count still reconciles? dup
        # is skipped before counting -> actual=2 vs declared=3 ->
        # mismatch -> BLOCKED
        self.assertEqual(out["status"], "BLOCKED")
        self.assertTrue(any("duplicate_certification" in r or
                            "eligible_count_mismatch" in r
                            for r in out["reasons"]))

    def test_duplicate_ohlcv_keys_rejected(self):
        ohlcv_dup = OHLCV + (
            "AAA,1,2026-01-05,100,105,99,104,1000,"
            "2026-01-05T18:00:00+05:45\n")
        bp = build_bundle(self.root, ohlcv=ohlcv_dup)
        out = self._load(bp, symbols={"AAA"})
        self.assertEqual(out["status"], "BLOCKED")
        self.assertTrue(any("duplicate_ohlcv_key" in r
                            for r in out["reasons"]))

    def test_invalid_geometry_rejected(self):
        ohlcv_bad = OHLCV.replace(
            "AAA,1,2026-01-05,100,105,99,104",
            "AAA,1,2026-01-05,100,90,99,104")  # high < close
        bp = build_bundle(self.root, ohlcv=ohlcv_bad)
        out = self._load(bp, symbols={"AAA"})
        # bad row quarantined, good row loads
        self.assertEqual(out["status"], "LOADED")
        self.assertEqual(out["bar_count"], 1)
        self.assertEqual(out["bars"][0]["date"], "2026-01-06")

    def test_nonfinite_values_rejected(self):
        ohlcv_nan = OHLCV.replace(
            "AAA,1,2026-01-05,100,105,99,104",
            "AAA,1,2026-01-05,NaN,105,99,104")
        bp = build_bundle(self.root, ohlcv=ohlcv_nan)
        out = self._load(bp, symbols={"AAA"})
        self.assertEqual(out["bar_count"], 1)
        self.assertEqual(out["bars"][0]["date"], "2026-01-06")

    def test_negative_fractional_volume_rejected(self):
        for bad in ("-5", "10.5"):
            ohlcv_v = OHLCV.replace(
                "AAA,1,2026-01-05,100,105,99,104,1000",
                f"AAA,1,2026-01-05,100,105,99,104,{bad}")
            bp = build_bundle(self.root, ohlcv=ohlcv_v)
            out = self._load(bp, symbols={"AAA"})
            self.assertEqual(out["bar_count"], 1, bad)
            self.assertEqual(out["bars"][0]["date"], "2026-01-06")

    # ---------- post-verification tamper ----------
    def test_changed_payload_after_verification_rejected(self):
        bp = build_bundle(self.root)
        f = self.root / "releases/generations/rel-test/canonical/ohlcv_2026.csv"
        # verify passes at inspect; tamper before load re-hash
        v1 = self._inspect(bp)
        self.assertTrue(v1["admission_allowed"])
        f.write_text(OHLCV + "AAA,1,2026-01-07,1,1,1,1,1,"
                     "2026-01-07T18:00:00+05:45\n")
        out = self._load(bp)
        self.assertEqual(out["status"], "BLOCKED")

    # ---------- malformed nested manifest ----------
    def test_malformed_nested_manifest_no_exception(self):
        self.root.mkdir(parents=True, exist_ok=True)
        for bad in ('"justastring"', "[1,2,3]", "{bad json"):
            bp = self.root / f"bad_{abs(hash(bad))}.json"
            bp.write_text(bad)
            v = chc.inspect_release_bundle(
                bp, self.root,
                decision_cutoff="2026-02-01T00:00:00+00:00")
            self.assertEqual(v["status"], "BLOCKED")

    # ---------- CA clearance / price basis ----------
    def test_missing_ca_clearance_rejected(self):
        dims = {k: "VERIFIED" for k in chc.CERT_DIMENSIONS}
        dims["ca_clearance"] = "UNVERIFIED"
        ledger = (LEDGER_HEADER +
                  _ledger_row("AAA", "1", "2026-01-05", dims=dims) +
                  _ledger_row("AAA", "1", "2026-01-06"))
        # declared eligible must equal actual ELIGIBLE-dimension rows
        bp = build_bundle(self.root, ledger=ledger, eligible=1)
        out = self._load(bp, symbols={"AAA"})
        self.assertEqual(out["bar_count"], 1)
        self.assertEqual(out["bars"][0]["date"], "2026-01-06")

    def test_incorrect_price_basis_rejected(self):
        ledger = (LEDGER_HEADER +
                  _ledger_row("AAA", "1", "2026-01-05",
                              basis="TOTAL_RETURN_ADJUSTED") +
                  _ledger_row("AAA", "1", "2026-01-06"))
        bp = build_bundle(self.root, ledger=ledger, eligible=1)
        out = self._load(bp, symbols={"AAA"})
        # unsupported basis poisons the whole bundle — fail closed
        self.assertEqual(out["status"], "BLOCKED")
        self.assertTrue(any("unsupported_price_basis" in r
                            for r in out["reasons"]))

    # ---------- revoked / expired / missing keyring ----------
    def test_revoked_authorization_rejected(self):
        bp = build_bundle(self.root,
                          approval_over={"revoked": True})
        v = self._inspect(bp)
        self.assertFalse(v["admission_allowed"])
        self.assertTrue(any("revoked" in r for r in v["reasons"]))

    def test_expired_authorization_rejected(self):
        bp = build_bundle(self.root, approval_over={
            "expires_at": "2026-01-15T00:00:00+00:00"})
        v = self._inspect(bp)
        self.assertFalse(v["admission_allowed"])
        self.assertTrue(any("expired" in r for r in v["reasons"]))

    def test_missing_keyring_rejected(self):
        bp = build_bundle(self.root, write_keyring=False)
        v = chc.inspect_release_bundle(
            bp, self.root,
            decision_cutoff="2026-02-01T00:00:00+00:00")
        self.assertFalse(v["admission_allowed"])
        self.assertTrue(any("key_unavailable" in r for r in v["reasons"]))

    def test_eligible_count_must_reconcile(self):
        # declare 5 but only 2 dimension-clean ELIGIBLE rows exist
        bp = build_bundle(self.root, eligible=5)
        out = self._load(bp)
        self.assertEqual(out["status"], "BLOCKED")
        self.assertTrue(any("eligible_count_mismatch" in r
                            for r in out["reasons"]))


class TestRevocationFileLevel5(unittest.TestCase):
    """Consumer-side release_gate_revocations.json verification —
    Agent-10 C03 finding: revocation was producer-side only."""

    def setUp(self):
        env_patch=patch.dict(os.environ,{})
        env_patch.start()
        self.addCleanup(env_patch.stop)
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.root = base / "repo"
        self.ext = base / "keys"
        self.kr = _write_keyring(self.ext)

    def tearDown(self):
        self.tmp.cleanup()

    def _inspect(self, bp):
        return chc.inspect_release_bundle(
            bp, self.root,
            keyring_path=self.kr,
            decision_cutoff="2026-02-01T00:00:00+00:00")

    def _approval_payload_sha(self):
        # producer encoding: sha256(json.dumps(payload, sort_keys=True))
        ap = self.root / "evidence" / "release_gate_approval.json"
        doc = json.loads(ap.read_text())
        payload = doc["attestation"]["payload"]
        return hashlib.sha256(json.dumps(
            payload, sort_keys=True).encode()).hexdigest()

    def _write_revocations(self, doc):
        p = self.root / "evidence" / "release_gate_revocations.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(doc) if not isinstance(doc, str)
                     else doc)
        return p

    def test_revoked_payload_sha_rejected(self):
        bp = build_bundle(self.root)
        self._write_revocations(
            {"revoked_payload_sha256": [self._approval_payload_sha()]})
        v = self._inspect(bp)
        self.assertFalse(v["admission_allowed"])
        self.assertTrue(v["revocations_checked"])
        self.assertTrue(any("approval_revoked" in r
                            for r in v["reasons"]))

    def test_revoked_approval_file_sha_rejected(self):
        bp = build_bundle(self.root)
        ap = self.root / "evidence" / "release_gate_approval.json"
        file_sha = hashlib.sha256(ap.read_bytes()).hexdigest()
        self._write_revocations({"revoked_approval_sha256": [file_sha]})
        v = self._inspect(bp)
        self.assertFalse(v["admission_allowed"])
        self.assertTrue(any("approval_revoked" in r
                            for r in v["reasons"]))

    def test_revoked_request_sha_rejected(self):
        bp = build_bundle(self.root)
        # request_sha256 in fixture payload is "ab"*32
        self._write_revocations({"revoked_request_sha256": ["ab" * 32]})
        v = self._inspect(bp)
        self.assertFalse(v["admission_allowed"])
        self.assertTrue(any("approval_revoked" in r
                            for r in v["reasons"]))

    def test_unrelated_revocation_still_admits(self):
        bp = build_bundle(self.root)
        self._write_revocations(
            {"revoked_payload_sha256": ["00" * 32]})
        v = self._inspect(bp)
        self.assertTrue(v["admission_allowed"], v["reasons"])
        self.assertTrue(v["revocations_checked"])

    def test_revocations_item_form_rejected(self):
        bp = build_bundle(self.root)
        ap = self.root / "evidence" / "release_gate_approval.json"
        file_sha = hashlib.sha256(ap.read_bytes()).hexdigest()
        self._write_revocations({"revocations": [
            {"approval_sha256": file_sha, "revoked": True,
             "reason": "owner_changed_mind"}]})
        v = self._inspect(bp)
        self.assertFalse(v["admission_allowed"])
        self.assertTrue(any("approval_revoked" in r
                            for r in v["reasons"]))

    def test_unreadable_revocations_fail_closed(self):
        bp = build_bundle(self.root)
        self._write_revocations("{not json")
        v = self._inspect(bp)
        self.assertFalse(v["admission_allowed"])
        self.assertTrue(any("revocations_unreadable" in r
                            for r in v["reasons"]))
    def test_malformed_revocations_schema_rejected(self):
        for bad in ({"revoked_payload_sha256": "not-a-list"},
                    {"revoked_payload_sha256": ["zz" * 32]},
                    {"revocations": "not-a-list"},
                    {"revocations": [{"approval_sha256": 123}]},
                    '"just-a-string"'):
            bp = build_bundle(self.root)
            self._write_revocations(bad)
            v = self._inspect(bp)
            self.assertFalse(v["admission_allowed"], bad)
            self.assertTrue(any("revocations_malformed" in r
                                for r in v["reasons"]), bad)

    def test_symlink_revocations_rejected(self):
        bp = build_bundle(self.root)
        target = self.root / "evidence" / "real_revocations.json"
        target.write_text(json.dumps(
            {"revoked_payload_sha256": ["00" * 32]}))
        link = self.root / "evidence" / "release_gate_revocations.json"
        link.symlink_to(target)
        v = self._inspect(bp)
        self.assertFalse(v["admission_allowed"])
        self.assertTrue(any("revocations_untrusted_location" in r
                            for r in v["reasons"]))



if __name__ == "__main__":
    unittest.main()


class TestIncrementalBarsBySymbol(unittest.TestCase):
    """Item-2 readiness: LOADED consumer output groups into the
    bars_by_symbol contract the horizon engine consumes, sorted by
    date, unmodified, and fails closed on non-LOADED results."""

    def test_grouping_sorted_and_unmodified(self):
        res = {"status": "LOADED", "bars": [
            {"symbol": "bbb", "date": "2026-01-06", "close": "10"},
            {"symbol": "AAA", "date": "2026-01-05", "close": "9"},
            {"symbol": "AAA", "date": "2026-01-06", "close": "11"},
        ]}
        g = chc.bars_by_symbol(res)
        self.assertEqual(sorted(g), ["AAA", "BBB"])
        self.assertEqual([b["date"] for b in g["AAA"]],
                         ["2026-01-05", "2026-01-06"])
        self.assertEqual(g["AAA"][0]["close"], "9")

    def test_blocked_result_yields_empty(self):
        self.assertEqual(chc.bars_by_symbol(
            {"status": "BLOCKED", "bars": [{"symbol": "X"}]}), {})
        self.assertEqual(chc.bars_by_symbol(None), {})
        self.assertEqual(chc.bars_by_symbol({"status": "LOADED"}), {})
