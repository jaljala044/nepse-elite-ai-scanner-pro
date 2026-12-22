"""Server-owned, hash-pinned Agent-8 history connection.

No client paths, uploads, writes, admission, or promotion. Candidate bars
are explicitly separate from the legacy API DATA and certified replay.
A manifest hash binds bytes; it is not release authority.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import re
import tempfile
import threading
from contextlib import contextmanager
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

from . import canonical_history_consumer as chc
from . import historical_backtest_runner as runner

HEX = re.compile(r"[0-9a-f]{64}")
SAFE_PATH = re.compile(r"[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*")
DATASETS = ("daily_ohlcv_extension", "lifecycle_unverified_history")
_LOCK = threading.Lock()
MAX_PAYLOAD_BYTES = 500 * 1024 * 1024
MAX_REPLAY_BYTES = 8 * 1024 * 1024


class RuntimeBlocked(ValueError):
    pass


def _fail(reason):
    raise RuntimeBlocked(reason)


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _relative(value):
    if not isinstance(value, str) or not SAFE_PATH.fullmatch(value):
        _fail("unsafe_relative_path")
    if any(p in (".", "..") for p in value.split("/")):
        _fail("unsafe_relative_path")
    return value


def _path(root, rel):
    rel = _relative(rel)
    p = root
    for part in rel.split("/"):
        p = p / part
        if p.is_symlink():
            _fail("symlink_in_bundle_path")
    if not p.resolve().is_relative_to(root):
        _fail("bundle_path_escape")
    return p


def _read(p, cap):
    if not p.is_file():
        _fail("artifact_missing")
    with p.open("rb") as stream:
        raw = stream.read(cap + 1)
    if len(raw) > cap:
        _fail("artifact_size_limit")
    return raw


def _pinned_json(path, expected, cap):
    if not isinstance(expected, str) or not HEX.fullmatch(expected):
        _fail("artifact_pin_missing_or_invalid")
    raw = _read(path, cap)
    if _sha(raw) != expected:
        _fail("artifact_sha256_mismatch")
    doc = json.loads(raw)
    if not isinstance(doc, dict):
        _fail("artifact_not_object")
    return raw, doc


def _context():
    """Cached bundle context. The key binds the resolved root, the
    manifest relative path, the trusted byte pin and the manifest's
    stat signature — any manifest or payload change under the root
    misses via the callers' tree signatures, and a manifest swap
    misses here via its own stat signature before the pin is even
    checked. The verified parse is reused across requests (P0-02/03).
    """
    from . import runtime_cache as rc
    base = os.getenv("NEPSE_CANONICAL_BUNDLE_ROOT", "").strip()
    relative = os.getenv("NEPSE_CANONICAL_BUNDLE_MANIFEST", "").strip()
    expected = os.getenv("NEPSE_CANONICAL_BUNDLE_SHA256", "").strip()
    # A small byte-identical D04 subset is packaged with the research image.
    # Explicit configuration is all-or-nothing; never silently fall back
    # after a deployment pin is supplied but invalid.
    names = ("NEPSE_CANONICAL_BUNDLE_ROOT", "NEPSE_CANONICAL_BUNDLE_MANIFEST",
             "NEPSE_CANONICAL_BUNDLE_SHA256")
    if not any(name in os.environ for name in names):
        base = str(Path(__file__).resolve().parents[2] /
                   "data/reference/canonical-research-04a")
        relative = "evidence/staging_bundle_rel-2026-12-04a_2026-12-04a.json"
        expected = "c8d998740163b2c9e49d9c0cab474576f56572440e5eec3418b1fb4e8d97e327"
    if not base or not relative or not expected:
        _fail("canonical_bundle_not_configured")
    root = Path(base).expanduser().resolve()
    cand = root.joinpath(*[seg for seg in relative.split("/") if seg])
    key = ("ctx", str(root), relative, expected,
           rc.stat_signature(cand))
    return rc.get_or_compute(
        key, lambda: _context_verified(root, relative, expected))


def _context_verified(root, relative, expected):
    mp = _path(root, relative)
    raw, doc = _pinned_json(mp, expected, 2 * 1024 * 1024)
    if (doc.get("schema") != "nepse-release-manifest/2"
            or doc.get("schema_version") != 1
            or doc.get("kind") != "staging_release_bundle"
            or doc.get("staging_only") is not True
            or doc.get("research_only") is not True
            or doc.get("generation_immutable") is not True
            or doc.get("production_activation") is not False
            or type(doc.get("admitted_records")) is not int
            or doc["admitted_records"] != 0
            or not isinstance(doc.get("bundle_id"), str)
            or not doc["bundle_id"]
            or doc.get("generation_id") != doc.get("release_id")
            or not doc.get("generation_id")):
        _fail("bundle_contract_rejected")
    if doc.get("revoked_at") or doc.get("superseded_by"):
        _fail("bundle_revoked_or_superseded")
    activation = doc.get("activation")
    if (not isinstance(activation, dict)
            or activation.get("requires_authenticated_release_gate") is not True
            or activation.get("self_activation") == "ALLOWED"):
        _fail("bundle_activation_contract_rejected")
    roots = doc.get("payload_roots")
    hashes = doc.get("payload_sha256")
    files = doc.get("files")
    states = doc.get("dataset_admission_states")
    elig = doc.get("record_eligibility")
    if (not isinstance(roots, dict) or not roots
            or not isinstance(hashes, dict) or not hashes
            or not isinstance(files, list) or len(files) != len(hashes)
            or not isinstance(states, dict)
            or any(v not in ("RESEARCH_ONLY", "REFERENCE_BOUND", "BLOCKED")
                   for v in states.values())
            or not isinstance(elig, dict)
            or type(elig.get("eligible_records")) is not int
            or elig["eligible_records"] < 0):
        _fail("bundle_inventory_invalid")
    for rel in roots.values():
        _path(root, rel)
    entries = {}
    normalized = set()
    total_bytes = 0
    for f in files:
        if not isinstance(f, dict):
            _fail("bundle_inventory_invalid")
        rel = _relative(f.get("path"))
        digest = f.get("sha256")
        if (rel.lower() in normalized or not isinstance(digest, str)
                or not HEX.fullmatch(digest) or hashes.get(rel) != digest
                or f.get("present") is not True or f.get("hash_ok") is not True
                or type(f.get("bytes")) is not int or f["bytes"] < 0
                or type(f.get("rows")) is not int or f["rows"] < 0):
            _fail("bundle_inventory_invalid")
        normalized.add(rel.lower())
        total_bytes += f["bytes"]
        entries[rel] = f
    if total_bytes > MAX_PAYLOAD_BYTES or set(entries) != set(hashes):
        _fail("bundle_inventory_invalid")
    if chc._dataset_digest(hashes) != doc.get("dataset_sha256"):
        _fail("bundle_dataset_digest_mismatch")
    for field in ("certification_ledger", "certification_summary"):
        rel = elig.get(field)
        if (not isinstance(rel, str) or rel not in hashes
                or hashes[rel] != elig.get(field + "_sha256")):
            _fail("certification_binding_invalid")
    return root, mp, raw, doc, entries


def _payload(ctx, rel):
    root, _, _, doc, entries = ctx
    f = entries.get(rel)
    if f is None:
        _fail("payload_not_declared")
    paths = {_path(root, r + "/" + rel) for r in doc["payload_roots"].values()}
    present = [p for p in paths if p.is_file()]
    if len(present) != 1:
        _fail("payload_missing_or_ambiguous:" + rel)
    raw = _read(present[0], f["bytes"])
    if len(raw) != f["bytes"] or _sha(raw) != f["sha256"]:
        _fail("payload_integrity_mismatch:" + rel)
    return present[0], raw


def _base(status, reasons):
    return {"status": status, "reasons": reasons, "research_only": True,
            "production_promotion_allowed": False, "admitted_records": 0}


def _binding(approval, doc):
    payload = approval.get("payload")
    return (approval.get("ok") is True and isinstance(payload, dict)
            and payload.get("bundle_id") == doc["bundle_id"]
            and payload.get("dataset_sha256") == doc["dataset_sha256"])


def _keyring(root):
    loc = os.getenv("NEPSE_OPERATOR_KEYRING", "").strip()
    if loc and Path(loc).expanduser().resolve().is_relative_to(root):
        _fail("operator_keyring_inside_bundle_root")
    return loc or None


def _cutoff(value):
    now = datetime.now(timezone.utc)
    if value is None:
        return now.isoformat()
    stamp = chc._aware(value)
    if stamp is None or stamp > now:
        _fail("decision_cutoff_invalid_or_future")
    return stamp.isoformat()


def _blocked(exc):
    return _base("BLOCKED", [str(exc) if isinstance(exc, RuntimeBlocked)
                            else "artifact_unavailable_or_invalid:" + type(exc).__name__])


def status():
    """Read-only diagnostic; gate inspection does not admit or load bars.
    Result is cached briefly and concurrent identical calls coalesce;
    the manifest pin and artifact stat signatures are rechecked on
    every request, so tampering always misses the cache."""
    from . import runtime_cache as rc
    try:
        ctx = _context()
        root, mp, raw, doc, _ = ctx
        kr = _keyring(root)
        key = ("crs", doc.get("bundle_id"), doc.get("dataset_sha256"),
               rc.stat_signature(mp), rc.tree_signature(root), kr or "")
        return rc.get_or_compute(
            key, lambda: _status_compute(ctx, doc, kr), ttl=30.0)
    except (OSError, ValueError, TypeError, KeyError, AttributeError,
            RuntimeError) as exc:
        return _blocked(exc)


def _status_compute(ctx, doc, kr):
    root, mp, raw, doc_, entries = ctx
    cutoff = _cutoff(None)
    verdict = chc.inspect_release_bundle(mp, root, keyring_path=kr,
                                        decision_cutoff=cutoff)
    approval = chc.verify_release_gate_approval(
        root / "evidence/release_gate_approval.json",
        chc._load_keyring(kr, root), decision_cutoff=cutoff)
    reasons = list(verdict.get("reasons") or [])
    if not _binding(approval, doc):
        reasons.append("signed_bundle_dataset_binding_required")
    if _sha(_read(mp, len(raw))) != _sha(raw):
        _fail("manifest_changed_during_inspection")
    return {**_base("BLOCKED" if reasons else "GATE_CHECK_PASSED", reasons),
            "bundle_id": doc["bundle_id"], "dataset_sha256": doc["dataset_sha256"],
            "declared_eligible_records": doc["record_eligibility"]["eligible_records"],
            "verified_payload_files": verdict.get("verified_payload_files", 0),
            "declared_payload_files": len(entries),
            "gate_approval_authenticated": verdict.get("gate_approval_authenticated", False),
            "certified_bars_loaded": False}


def research_history(symbol, security_id):
    """Verify each requested RESEARCH_ONLY partition's exact bytes.

    This is a subset read, NOT verification of the whole generation.
    All candidate rows remain unadmitted, even if geometry is valid.
    Conflicting duplicates are withheld, never source-selected.

    The verified result is cached by bundle identity plus stat
    signatures of every file under the bundle root, so any payload or
    manifest change misses and re-verifies. Failures are never cached;
    concurrent identical calls coalesce onto one computation."""
    from . import runtime_cache as rc
    out = {**_base("UNAVAILABLE", []), "symbol": symbol, "rows": [],
           "certified": False, "data_class": "research_candidate",
           "verification_scope": "requested_payloads_only"}
    try:
        # The longer frozen Agent-6 source is a separate chart-only
        # view. Explicit operator configuration always supersedes it.
        if not any(name in os.environ for name in (
                "NEPSE_CANONICAL_BUNDLE_ROOT", "NEPSE_CANONICAL_BUNDLE_MANIFEST",
                "NEPSE_CANONICAL_BUNDLE_SHA256")):
            from . import agent6_history_runtime
            result = agent6_history_runtime.report(symbol, security_id)
            if result is not None:
                return result
        ctx = _context()
        root, mp, raw, doc, _ = ctx
        cutoff_day = datetime.now(timezone.utc).date()
        key = ("crh", doc.get("bundle_id"), doc.get("dataset_sha256"),
               rc.stat_signature(mp), rc.tree_signature(root),
               symbol, str(security_id), cutoff_day.isoformat())
        return rc.get_or_compute(
            key, lambda: _research_history_compute(
                ctx, symbol, security_id, cutoff_day, out))
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RuntimeError) as exc:
        return {**out, "reasons": _blocked(exc)["reasons"]}


def _research_history_compute(ctx, symbol, security_id, cutoff_day, out):
    root, mp, raw, doc, entries = ctx
    rows, conflicts, loaded, missing = {}, set(), [], []
    invalid = 0
    for ds in DATASETS:
        rel = f"datasets/{ds}/{ds}.csv"
        if doc["dataset_admission_states"].get(ds) != "RESEARCH_ONLY" or rel not in ctx[4]:
            continue
        try:
            _, raw = _payload(ctx, rel)
        except RuntimeBlocked as exc:
            if str(exc).startswith("payload_missing_or_ambiguous:"):
                missing.append(ds)
                continue
            raise
        reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig"), newline=""))
        required = {"symbol", "security_id", "trade_date", "open", "high", "low", "close", "volume"}
        if not required <= set(reader.fieldnames or []):
            _fail("research_payload_schema_invalid:" + ds)
        count = 0
        for r in reader:
            count += 1
            if r["symbol"].strip().upper() != symbol:
                continue
            try:
                day = date.fromisoformat(r["trade_date"])
                if (not security_id or r["security_id"].strip() != str(security_id)
                        or day < date(2015, 1, 1) or day > cutoff_day):
                    raise ValueError()
                o, h, l, c, v = [Decimal(r[k]) for k in ("open", "high", "low", "close", "volume")]
                if (not all(x.is_finite() for x in (o, h, l, c, v))
                        or not Decimal(0) < l <= min(o, c) <= max(o, c) <= h
                        or v < 0 or v != v.to_integral_value()):
                    raise ValueError()
            except (ValueError, TypeError, InvalidOperation):
                invalid += 1
                continue
            key = day.isoformat()
            values = (o, h, l, c, v)
            if key in rows and rows[key][0] != values:
                conflicts.add(key)
            elif key not in rows:
                rows[key] = (values, ds, r.get("source_id"), r.get("provenance_ref"))
        if count != ctx[4][rel]["rows"]:
            _fail("research_payload_row_count_mismatch:" + ds)
        loaded.append(ds)
    output = []
    for day, (vals, ds, source, provenance) in sorted(rows.items()):
        if day not in conflicts:
            output.append({"date": day, "open": str(vals[0]), "high": str(vals[1]),
                           "low": str(vals[2]), "close": str(vals[3]), "volume": str(int(vals[4])),
                           "dataset": ds, "source_id": source, "provenance_ref": provenance})
    if _sha(_read(ctx[1], len(ctx[2]))) != _sha(ctx[2]):
        _fail("manifest_changed_during_read")
    return {**out, "status": "RESEARCH_ONLY" if output else "UNAVAILABLE",
            "bundle_id": doc["bundle_id"], "rows": output,
            "verified_partitions": loaded, "missing_partitions": missing,
            "invalid_rows": invalid, "conflicting_dates_withheld": sorted(conflicts),
            "reasons": [] if output else ["no_supported_candidate_bars"],
            "note": "Candidate observations only; identity, lifecycle, CA and PIT certification may be incomplete. Not usable for certified replay or scoring."}


@contextmanager
def _snapshot(ctx):
    """Copy exact verified payload bytes to private temporary storage."""
    root, mp, raw, doc, entries = ctx
    with tempfile.TemporaryDirectory(prefix="nepse-replay-") as tmp:
        target = Path(tmp).resolve()
        for rel in entries:
            source, contents = _payload(ctx, rel)
            dest = target / source.relative_to(root)
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(contents)
        dest = target / mp.relative_to(root)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(raw)
        for rel in ("evidence/release_gate_approval.json",
                    "evidence/release_gate_revocations.json"):
            p = _path(root, rel)
            if p.is_file():
                q = target / rel
                q.parent.mkdir(parents=True, exist_ok=True)
                q.write_bytes(_read(p, 2 * 1024 * 1024))
        yield target, dest


def run_backtest(decision_cutoff=None):
    """Only server-pinned inputs and a separately authenticated bundle.
    No API-provided signals, file paths, or approval assertions.
    """
    out = _base("BLOCKED_EXTERNAL", [])
    if not _LOCK.acquire(blocking=False):
        return {**out, "reasons": ["canonical_runtime_busy"]}
    try:
        ctx = _context()
        root, _, _, doc, _ = ctx
        cutoff = _cutoff(decision_cutoff)
        if doc["record_eligibility"]["eligible_records"] == 0:
            return {**out, "bundle_id": doc["bundle_id"],
                    "reasons": ["no_eligible_records"]}
        kr = _keyring(root)
        inputs_path = os.getenv("NEPSE_HISTORICAL_REPLAY_INPUTS", "").strip()
        inputs_pin = os.getenv("NEPSE_HISTORICAL_REPLAY_INPUTS_SHA256", "").strip()
        if not inputs_path:
            _fail("verified_replay_inputs_not_configured")
        _, inputs = _pinned_json(Path(inputs_path).expanduser(), inputs_pin, MAX_REPLAY_BYTES)
        if (inputs.get("bundle_id") != doc["bundle_id"]
                or inputs.get("dataset_sha256") != doc["dataset_sha256"]
                or not isinstance(inputs.get("signals"), list)
                or not inputs["signals"] or len(inputs["signals"]) > 10000
                or not isinstance(inputs.get("suspensions"), list)):
            _fail("replay_input_contract_invalid")
        for s in inputs["suspensions"]:
            if (not isinstance(s, dict) or not s.get("symbol")
                    or date.fromisoformat(s["start_date"]) > date.fromisoformat(s["end_date"])):
                _fail("suspension_interval_invalid")
        with _snapshot(ctx) as (snap, manifest):
            approval = chc.verify_release_gate_approval(
                snap / "evidence/release_gate_approval.json",
                chc._load_keyring(kr, snap), decision_cutoff=_cutoff(None))
            if not _binding(approval, doc):
                _fail("signed_bundle_dataset_binding_required")
            result = runner.run_certified_historical_backtest(
                bundle_json=manifest, repo_root=snap, keyring_path=kr,
                decision_cutoff=cutoff, signals=inputs["signals"],
                suspensions=inputs["suspensions"],
                strategy_id=inputs.get("strategy_id", "trend_momentum"))
            # Never report a replay on a changed manifest or authorization.
            if _sha(_read(ctx[1], len(ctx[2]))) != _sha(ctx[2]):
                _fail("manifest_changed_during_replay")
            current = chc.verify_release_gate_approval(
                root / "evidence/release_gate_approval.json",
                chc._load_keyring(kr, root), decision_cutoff=_cutoff(None))
            if not _binding(current, doc) or current.get("payload") != approval.get("payload"):
                _fail("authorization_changed_during_replay")
            for h in result.get("horizon_results", []):
                if isinstance(h.get("bars_source"), dict):
                    h["bars_source"]["bundle"] = doc["bundle_id"]
            return {**result, "bundle_id": doc["bundle_id"],
                    "replay_input_sha256": inputs_pin, "research_only": True}
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RuntimeError) as exc:
        return {**out, "reasons": _blocked(exc)["reasons"]}
    finally:
        _LOCK.release()
