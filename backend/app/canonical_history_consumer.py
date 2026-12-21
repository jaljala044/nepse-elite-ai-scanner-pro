"""Certified-history consumer for Agent-8 release bundles (T01/BT63-72).

Fail-closed gate between a ``staging_release_bundle`` envelope
(``nepse-release-manifest/1|2``) and the backtesting engine. A bundle
is consumable ONLY when every check passes:

Envelope / payload integrity
- schema/kind recognised, ``staging_only`` and ``research_only`` true,
  ``production_activation`` false, ``generation_immutable`` true,
  ``generation_id``/``release_id`` present (authenticated generation
  identity);
- ``dataset_sha256`` recomputes over the sorted ``path:sha256`` map;
- every ``payload_sha256`` entry verifies against staged bytes;
- no path traversal or symlink escape outside the repo root.

Authorization (Agent-8 p166.v1 attestation scheme, P154 HMAC +
P156 external keyring — same rules as tools/p166_admission_integration)
- ``release_gate_approval.json`` carries an ``attestation`` envelope
  with ``attestation_version == "p166.v1"``;
- signature = ``hmac-sha256:`` + HMAC-SHA256(key,
  canonical-json(payload)) verified against the operator keyring
  (supplied via ``keyring_path`` or ``NEPSE_OPERATOR_KEYRING``; a
  keyring inside the repo is refused);
- payload decision APPROVED, reviewer present, ``decided_at`
  timezone-aware and not after ``decision_cutoff``;
- revoked or expired authorization rejected;
- the bundle's certification summary must ALSO report
  ``gate_approval.authenticated == true`` — a forged summary cannot
  substitute for the verified approval, and a valid approval cannot
  rescue a summary that denies authentication.

Record-level evidence binding
- ``record_eligibility.eligible_records`` > 0 and reconciles EXACTLY
  with the count of ``eligible == "ELIGIBLE"`` ledger rows;
- every certification dimension must be VERIFIED for a row to count
  (identity, lifecycle, session, source_bytes, source_provenance,
  point_in_time, admission_authority, ca_clearance,
  raw_price_eligible, raw_price_authenticated,
  adjusted_series_eligible) — missing corporate-action clearance or
  an unsupported price basis rejects the row;
- duplicate certification records and duplicate OHLCV keys rejected;
- OHLCV ``security_id`` must equal the certification ``security_id``
  (incorrect security identity rejected);
- geometry valid (high >= low >= 0, open/close within [low, high]),
  all values finite, volume a non-negative integer;
- ``available_at`` timezone-aware and <= ``decision_cutoff``
  (point-in-time: no future information);
- ``decision_cutoff`` is REQUIRED.

Current Agent-8 bundles report ``eligible_records: 0`` and an
unauthenticated gate — this consumer returns BLOCKED today. That is
the correct, honest state; nothing here fabricates eligibility.
"""
from __future__ import annotations

import csv
import hashlib
import io
import hmac
import json
import os
from datetime import datetime, date
from zoneinfo import ZoneInfo
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Mapping

ACCEPTED_SCHEMAS = {"nepse-release-manifest/1", "nepse-release-manifest/2"}
APPROVAL_ATTEST_VERSION = "p166.v1"
KEYRING_ENV = "NEPSE_RELEASE_GATE_KEYRING"
REQUIRED_TOP = ("schema", "schema_version", "bundle_id", "kind",
                "staging_only", "production_activation", "research_only",
                "generation_id", "release_id", "generation_immutable",
                "dataset_sha256", "payload_sha256", "payload_roots",
                "record_eligibility", "files")
OHLCV_COLUMNS = ("symbol", "security_id", "session_date", "open",
                 "high", "low", "close", "volume", "available_at")
CERT_DIMENSIONS = ("identity", "lifecycle", "session", "source_bytes",
                   "source_provenance", "point_in_time",
                   "admission_authority", "ca_clearance",
                   "raw_price_eligible", "raw_price_authenticated",
                   "adjusted_series_eligible")
SUPPORTED_PRICE_BASIS = {"RAW_UNADJUSTED"}


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _dataset_digest(payload_sha256: Mapping[str, str]) -> str:
    lines = "".join(f"{p}:{payload_sha256[p]}\n"
                    for p in sorted(payload_sha256))
    return hashlib.sha256(lines.encode()).hexdigest()


def _canonical(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True).encode("utf-8")


def _resolve_payload_root(bundle_dir: Path, rel: str,
                          payload_roots: Mapping[str, str],
                          repo_root: Path) -> Path | None:
    """Locate a payload file. Rejects traversal/absolute paths and
    symlinks escaping the repo root (BT: path traversal rejected)."""
    rel_s = str(rel)
    if rel_s.startswith("/") or ".." in Path(rel_s).parts:
        return None
    for root in payload_roots.values():
        root_s = str(root)
        if root_s.startswith("/") or ".." in Path(root_s).parts:
            continue
        cand = repo_root / root_s / rel_s
        for p in (cand, cand.resolve()):
            try:
                p.resolve().relative_to(repo_root.resolve())
            except ValueError:
                continue
            if p.is_file():
                return p
    for cand in (repo_root / rel_s, bundle_dir / rel_s):
        try:
            cand.resolve().relative_to(repo_root.resolve())
        except ValueError:
            continue
        if cand.is_file():
            return cand
    return None


def _aware(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        d = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo is not None else None


def _load_keyring(path: str | None, repo_root: Path) -> dict[str, bytes]:
    """P156 semantics: keyring must live OUTSIDE the repo; returns {}
    when absent (fail-closed upstream as KEY_UNAVAILABLE)."""
    if not path:
        return {}
    kp = Path(path)
    try:
        kp.resolve().relative_to(repo_root.resolve())
        return {}  # in-repo keyring refused
    except ValueError:
        pass
    try:
        doc = json.loads(kp.read_text())
    except (OSError, json.JSONDecodeError):
        return {}
    keys = doc.get("keys") if isinstance(doc, dict) else None
    if not isinstance(keys, list):
        return {}
    out = {}
    for k in keys:
        if not isinstance(k, dict) or k.get("usage") != "release_gate":
            continue  # operator keys cannot sign release-gate approvals
        try:
            kid = str(k["key_id"]).strip()
            key = bytes.fromhex(str(k["key_hex"]))
        except (KeyError, ValueError, TypeError):
            continue
        if not kid or len(key) < 16 or k.get("revoked") is True:
            continue
        if kid in out:
            return {}
        out[kid] = key
    return out


def verify_release_gate_approval(approval_path: str | Path,
                                 keyring: Mapping[str, bytes],
                                 decision_cutoff: str | None = None
                                 ) -> dict[str, Any]:
    """Authenticate a p166.v1-attested release_gate_approval document.
    Returns {ok, reasons, payload}."""
    reasons: list[str] = []
    try:
        # single read: the same bytes feed JSON parsing AND the
        # revocation file-sha check — no verify-then-reread race
        appr_raw = Path(approval_path).read_bytes()
        doc = json.loads(appr_raw)
    except (OSError, ValueError) as exc:
        return {"ok": False, "reasons": [f"approval_unreadable:{exc}"],
                "payload": None}
    if not isinstance(doc, dict):
        return {"ok": False, "reasons": ["approval_not_object"],
                "payload": None}
    if doc.get("kind") != "release_gate_approval":
        reasons.append("approval_kind_mismatch")
    att = doc.get("attestation")
    if not isinstance(att, dict):
        return {"ok": False, "reasons": reasons + ["unsigned_approval"],
                "payload": None}
    if att.get("attestation_version") != APPROVAL_ATTEST_VERSION:
        reasons.append("attestation_version_unsupported")
    payload = att.get("payload")
    sig = att.get("signature")
    kid = att.get("signer_key_id")
    if not isinstance(payload, dict) or not isinstance(sig, str) or not kid:
        reasons.append("malformed_attestation")
        return {"ok": False, "reasons": reasons, "payload": payload}
    if not keyring:
        reasons.append("key_unavailable")
        return {"ok": False, "reasons": reasons, "payload": payload}
    key = keyring.get(str(kid))
    if key is None:
        reasons.append("unknown_signer")
        return {"ok": False, "reasons": reasons, "payload": payload}
    expected = "hmac-sha256:" + hmac.new(
        key, _canonical(payload), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected):
        reasons.append("invalid_signature")
        return {"ok": False, "reasons": reasons, "payload": payload}
    # ---- semantic checks on the SIGNED payload ----
    if payload.get("decision") != "APPROVED":
        reasons.append("decision_not_approved")
    if payload.get("revoked") is True or doc.get("revoked") is True:
        reasons.append("authorization_revoked")
    req_sha = payload.get("request_sha256")
    if not (isinstance(req_sha, str) and len(req_sha) == 64):
        reasons.append("request_sha256_missing")
    if not str(payload.get("reviewer") or "").strip():
        reasons.append("missing_reviewer")
    decided = _aware(str(payload.get("decided_at")))
    if decided is None:
        reasons.append("decided_at_invalid")
    else:
        cutoff = _aware(decision_cutoff) if decision_cutoff else None
        if cutoff is not None and decided > cutoff:
            reasons.append("decided_after_cutoff")
    exp = _aware(str(payload.get("expires_at") or payload.get("valid_until")))
    if exp is not None:
        cutoff = _aware(decision_cutoff) if decision_cutoff else None
        ref = cutoff or datetime.now().astimezone()
        if exp <= ref:
            reasons.append("authorization_expired")
    # ---- consumer-side revocation check (Agent-10 C03 finding) ----
    # Producer semantics (tools/release_gate.py + canonical_release.py):
    # evidence/release_gate_revocations.json sits beside evidence/ at
    # <approval_root>/evidence/. Dict form unions
    # revoked_approval_sha256 / revoked_request_sha256 /
    # revoked_payload_sha256; a bare list is also accepted; the
    # canonical_release revocation_status item form
    # ({"revocations": [{"approval_sha256": ..., "revoked": bool}]})
    # is honoured too. Approval-file sha and signed-payload sha use
    # the producer's exact encodings. Unreadable file fails closed.
    rev_checked = False
    appr_file = Path(approval_path)
    rev_path = appr_file.resolve().parent.parent / "evidence" / \
        "release_gate_revocations.json"
    # trusted location: exactly <approval_root>/evidence/, a regular
    # file, never a symlink
    rev_trusted = (rev_path.name == "release_gate_revocations.json"
                   and rev_path.parent.name == "evidence"
                   and not rev_path.is_symlink())
    if rev_path.exists() or rev_path.is_symlink():
        if not rev_trusted:
            reasons.append("revocations_untrusted_location")
        else:
            rev_checked = True
        try:
            rev = json.loads(rev_path.read_text())
            revoked_shas: set[str] = set()
            revoked_appr_shas: set[str] = set()
            malformed = False

            def _sha_list(v):
                return (isinstance(v, list)
                        and all(isinstance(x, str) and len(x) == 64
                                and all(c in "0123456789abcdefABCDEF"
                                        for c in x)
                                for x in v))

            if isinstance(rev, dict):
                for k in ("revoked_approval_sha256",
                          "revoked_request_sha256",
                          "revoked_payload_sha256"):
                    if k in rev:
                        if not _sha_list(rev[k]):
                            malformed = True
                        else:
                            revoked_shas.update(
                                x.lower() for x in rev[k])
                if "revocations" in rev:
                    items = rev["revocations"]
                    if not isinstance(items, list) or not all(
                            isinstance(it, dict) for it in items):
                        malformed = True
                    else:
                        for item in items:
                            sha = item.get("approval_sha256")
                            if sha is not None and not (
                                    isinstance(sha, str)
                                    and len(sha) == 64):
                                malformed = True
                            elif sha:
                                revoked_appr_shas.add(sha.lower())
                            if item.get("revoked") is True \
                                    and not sha:
                                revoked_appr_shas.add("*")
            elif isinstance(rev, list):
                if not _sha_list(rev):
                    malformed = True
                else:
                    revoked_shas.update(x.lower() for x in rev)
            else:
                malformed = True
            if malformed:
                reasons.append("revocations_malformed")
            else:
                appr_sha = hashlib.sha256(appr_raw).hexdigest()
                # producer payload digest: json.dumps(payload,
                # sort_keys=True) — NOT the attestation canonical form
                payload_sha = hashlib.sha256(json.dumps(
                    payload, sort_keys=True).encode()).hexdigest()
                req_sha = str(payload.get("request_sha256") or "")
                if appr_sha in revoked_shas or \
                        payload_sha in revoked_shas or \
                        req_sha.lower() in revoked_shas or \
                        appr_sha in revoked_appr_shas or \
                        "*" in revoked_appr_shas:
                    reasons.append("approval_revoked")
        except (OSError, ValueError):
            reasons.append("revocations_unreadable")
    return {"ok": not reasons, "reasons": reasons,
            "payload": payload, "revocations_checked": rev_checked}


def inspect_release_bundle(bundle_json: str | Path,
                           repo_root: str | Path | None = None,
                           approval_path: str | Path | None = None,
                           keyring_path: str | Path | None = None,
                           decision_cutoff: str | None = None,
                           _envelope_bytes: bytes | None = None
                           ) -> dict[str, Any]:
    """Verify a release-bundle envelope end-to-end. Never raises for
    malformed input — every defect becomes a reason."""
    bundle_dir = Path(bundle_json).resolve().parent
    root = Path(repo_root).resolve() if repo_root else bundle_dir.parent
    reasons: list[str] = []
    try:
        envelope_bytes = (_envelope_bytes if _envelope_bytes is not None
                          else Path(bundle_json).read_bytes())
        env = json.loads(envelope_bytes.decode("utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        return {"status": "BLOCKED",
                "reasons": [f"bundle_unreadable:{exc}"],
                "admission_allowed": False}
    if not isinstance(env, dict):
        return {"status": "BLOCKED", "reasons": ["bundle_not_object"],
                "admission_allowed": False}
    for k in REQUIRED_TOP:
        if k not in env:
            reasons.append(f"missing_field:{k}")
    schema = env.get("schema")
    if not isinstance(schema, str):
        reasons.append("schema_not_string")
    elif schema not in ACCEPTED_SCHEMAS:
        reasons.append("unsupported_schema")
    if env.get("kind") != "staging_release_bundle":
        reasons.append("unexpected_kind")
    if env.get("staging_only") is not True:
        reasons.append("not_staging_only")
    if env.get("production_activation") is not False:
        reasons.append("production_activation_flagged")
    if env.get("research_only") is not True:
        reasons.append("not_research_only")
    if env.get("generation_immutable") is not True:
        reasons.append("generation_not_immutable")
    for k in ("generation_id", "release_id", "bundle_id"):
        if not str(env.get(k) or "").strip():
            reasons.append(f"missing_generation_identity:{k}")

    payload_sha256 = env.get("payload_sha256")
    payload_roots = env.get("payload_roots")
    if not isinstance(payload_sha256, dict) or not payload_sha256 \
            or not all(isinstance(k, str) and isinstance(v, str)
                       for k, v in payload_sha256.items()):
        reasons.append("payload_sha256_malformed")
        payload_sha256 = {}
    if not isinstance(payload_roots, dict):
        reasons.append("payload_roots_malformed")
        payload_roots = {}
    verified_files = 0
    if payload_sha256:
        recomputed = _dataset_digest(payload_sha256)
        if recomputed != env.get("dataset_sha256"):
            reasons.append("dataset_sha256_mismatch")
        for rel, expect in payload_sha256.items():
            f = _resolve_payload_root(bundle_dir, rel, payload_roots,
                                      root)
            if f is None:
                reasons.append(f"payload_missing_or_escape:{rel}")
                continue
            if _sha256_file(f) != str(expect).lower():
                reasons.append(f"payload_sha256_mismatch:{rel}")
            else:
                verified_files += 1
    else:
        reasons.append("payload_sha256_empty")

    # S03/F02 (Agent-8 @54900e68, ported): undeclared payload
    # rejection — every file physically present inside a payload
    # namespace must be declared in payload_sha256. manifest.json is
    # bound separately via release_manifest_sha256. Scans the bundle
    # dir and each declared payload root; the repo root itself is
    # never a payload space.
    payload_prefixes = ("canonical/", "datasets/", "held/",
                        "archive_pre2011/", "certification/")
    declared = set(payload_sha256)
    scan_dirs = []
    if bundle_dir.resolve() != root.resolve():
        scan_dirs.append(bundle_dir)
    for root_s in payload_roots.values():
        rs = str(root_s)
        if rs.startswith("/") or ".." in Path(rs).parts:
            continue
        cand = root / rs
        if cand.is_dir() and cand.resolve() != root.resolve():
            scan_dirs.append(cand)
    undeclared: set[str] = set()
    for sd in scan_dirs:
        try:
            sd_r = sd.resolve()
        except OSError:
            continue
        for fp in sd_r.rglob("*"):
            if not fp.is_file():
                continue
            try:
                rel = fp.relative_to(sd_r).as_posix()
            except ValueError:
                continue
            if not rel.startswith(payload_prefixes):
                continue
            if rel in declared or rel == "manifest.json":
                continue
            undeclared.add(f"{sd.name}:{rel}")
            if len(undeclared) >= 5:
                break
        if len(undeclared) >= 5:
            break
    for u in sorted(undeclared):
        reasons.append(f"undeclared_payload:{u}")

    elig = env.get("record_eligibility")
    if not isinstance(elig, dict):
        reasons.append("record_eligibility_malformed")
        elig = {}
    eligible_records = elig.get("eligible_records")
    if not isinstance(eligible_records, int) or eligible_records <= 0:
        reasons.append("no_eligible_records")

    # ---- certification summary: claim cross-check only ----
    summary_ok = False
    summary_rel = elig.get("certification_summary")
    summary_sha = elig.get("certification_summary_sha256")
    if summary_rel:
        declared_summary_sha = payload_sha256.get(str(summary_rel))
        if not declared_summary_sha or str(declared_summary_sha).lower() != str(summary_sha or "").lower():
            reasons.append("certification_summary_not_bound_to_payload")
            sf = None
        else:
            sf = _resolve_payload_root(bundle_dir, str(summary_rel),
                                       payload_roots, root)
        if sf is not None and sf.is_file():
            if not summary_sha or _sha256_file(sf) != str(summary_sha):
                reasons.append("certification_summary_sha256_mismatch")
            else:
                try:
                    summary_bytes = sf.read_bytes()
                    if hashlib.sha256(summary_bytes).hexdigest() != str(summary_sha).lower():
                        reasons.append("certification_summary_sha256_mismatch")
                    else:
                        summ = json.loads(summary_bytes.decode("utf-8"))
                        gate = (summ.get("gate_approval") or {}) \
                            if isinstance(summ, dict) else {}
                        summary_ok = gate.get("authenticated") is True
                except (OSError, UnicodeDecodeError, json.JSONDecodeError):
                    reasons.append("certification_summary_unreadable")
        else:
            reasons.append("certification_summary_missing")
    else:
        reasons.append("certification_summary_unreferenced")

    # ---- authenticated release-gate approval (p166.v1 + keyring) ----
    appr_path = (Path(approval_path) if approval_path else
                 root / "evidence" / "release_gate_approval.json")
    kr_path = (str(keyring_path) if keyring_path is not None
               else os.environ.get(KEYRING_ENV))
    keyring = _load_keyring(kr_path, root)
    v = verify_release_gate_approval(appr_path, keyring,
                                     decision_cutoff=decision_cutoff)
    if not v["ok"]:
        reasons.extend(f"gate:{r}" for r in v["reasons"])
    # D6: the authenticated approval must be bound to THIS bundle —
    # signed payload bundle_id and dataset_sha256 must equal the
    # envelope's declared identity. An approval for a different bundle
    # or dataset admits nothing.
    appr_payload = v.get("payload")
    if not isinstance(appr_payload, dict) or \
            appr_payload.get("bundle_id") != env.get("bundle_id") or \
            appr_payload.get("dataset_sha256") != env.get("dataset_sha256"):
        reasons.append("approval_bundle_binding_mismatch")
    if not summary_ok:
        reasons.append("summary_gate_not_authenticated")

    admitted = not reasons
    return {
        "status": "ADMITTED_FOR_RESEARCH" if admitted else "BLOCKED",
        "admission_allowed": admitted,
        "production_promotion_allowed": False,
        "bundle_id": env.get("bundle_id"),
        "release_id": env.get("release_id"),
        "generation_id": env.get("generation_id"),
        "eligible_records": eligible_records,
        "verified_payload_files": verified_files,
        "gate_approval_authenticated": v["ok"],
        "revocations_checked": v.get("revocations_checked", False),
        "summary_gate_authenticated": summary_ok,
        "reasons": reasons,
        "policy": ("release_bundle_fail_closed_no_self_activation_"
                   "no_production_promotion"),
    }


def _dec(value: Any) -> Decimal | None:
    try:
        d = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    return d if d.is_finite() else None


def _load_certification_eligible(bundle_dir: Path, root: Path,
                                 env: dict, payload_roots: dict,
                                 payload_sha256: dict
                                 ) -> tuple[set[tuple[str, str, str]],
                                            list[str]]:
    """Return {(symbol, security_id, trade_date)} for rows that are
    ELIGIBLE **and** have every certification dimension VERIFIED with
    a supported price basis. Rejects duplicates."""
    elig = env.get("record_eligibility") or {}
    ledger_rel = elig.get("certification_ledger")
    reasons: list[str] = []
    if not ledger_rel:
        return set(), ["certification_ledger_unreferenced"]
    lf = _resolve_payload_root(bundle_dir, str(ledger_rel),
                               payload_roots, root)
    if lf is None or not lf.is_file():
        return set(), ["certification_ledger_missing"]
    ledger_sha = elig.get("certification_ledger_sha256")
    declared_ledger_sha = payload_sha256.get(str(ledger_rel))
    if not ledger_sha:
        return set(), ["certification_ledger_sha256_missing"]
    if not declared_ledger_sha or str(declared_ledger_sha).lower() != str(ledger_sha).lower():
        return set(), ["certification_ledger_not_bound_to_payload"]
    try:
        ledger_bytes = lf.read_bytes()
    except OSError:
        return set(), ["certification_ledger_unreadable"]
    if hashlib.sha256(ledger_bytes).hexdigest() != str(ledger_sha).lower():
        return set(), ["certification_ledger_sha256_mismatch"]
    try:
        ledger_text = ledger_bytes.decode("utf-8")
    except UnicodeDecodeError:
        return set(), ["certification_ledger_invalid_utf8"]
    keys: set[tuple[str, str, str]] = set()
    seen: set[tuple[str, str]] = set()
    eligible_count = 0
    for rec in csv.DictReader(io.StringIO(ledger_text, newline="")):
            sym = str(rec.get("symbol", "")).strip().upper()
            sid = str(rec.get("security_id", "")).strip()
            tdate = str(rec.get("trade_date", "")).strip()
            if not sym or not tdate:
                reasons.append("ledger_row_missing_key")
                continue
            if (sym, tdate) in seen:
                reasons.append(f"duplicate_certification_record:{sym}:{tdate}")
                continue
            seen.add((sym, tdate))
            if str(rec.get("eligible", "")).strip().upper() != "ELIGIBLE":
                continue
            dims_ok = all(
                str(rec.get(d, "")).strip().upper() == "VERIFIED"
                for d in CERT_DIMENSIONS)
            basis = str(rec.get("price_basis", "")).strip().upper()
            if not dims_ok:
                continue  # dimension not VERIFIED -> not consumable
            if basis not in SUPPORTED_PRICE_BASIS:
                reasons.append(f"unsupported_price_basis:{basis or 'MISSING'}")
                continue
            keys.add((sym, sid, tdate))
            eligible_count += 1
    declared = (env.get("record_eligibility") or {}).get("eligible_records")
    if isinstance(declared, int) and eligible_count != declared:
        reasons.append(
            f"eligible_count_mismatch:declared={declared}:actual={eligible_count}")
    return keys, reasons


def load_certified_ohlcv_bars(bundle_json: str | Path,
                              repo_root: str | Path | None = None,
                              approval_path: str | Path | None = None,
                              keyring_path: str | Path | None = None,
                              symbols: set[str] | None = None,
                              start_date: str | None = None,
                              end_date: str | None = None,
                              decision_cutoff: str | None = None,
                              max_rows: int = 5_000_000
                              ) -> dict[str, Any]:
    """Load OHLCV bars ONLY from an admitted bundle, filtered through
    the per-record certification ledger and the point-in-time cutoff.
    ``decision_cutoff`` is REQUIRED (BT: missing cutoff rejected)."""
    if decision_cutoff is None or _aware(decision_cutoff) is None:
        return {"status": "BLOCKED", "bars": [],
                "reasons": ["decision_cutoff_missing_or_invalid"],
                "verdict": {"admission_allowed": False}}
    bundle_path = Path(bundle_json).resolve()
    try:
        envelope_bytes = bundle_path.read_bytes()
    except OSError:
        return {"status": "BLOCKED", "bars": [],
                "reasons": ["bundle_unreadable"], "verdict": {"admission_allowed": False}}
    verdict = inspect_release_bundle(
        bundle_json, repo_root, approval_path=approval_path,
        keyring_path=keyring_path, decision_cutoff=decision_cutoff,
        _envelope_bytes=envelope_bytes)
    if not verdict["admission_allowed"]:
        return {"status": "BLOCKED", "bars": [], "reasons":
                verdict["reasons"], "verdict": verdict}
    cutoff = _aware(decision_cutoff)

    bundle_dir = bundle_path.parent
    root = Path(repo_root).resolve() if repo_root else bundle_dir.parent
    env = json.loads(envelope_bytes.decode("utf-8"))
    payload_roots = env.get("payload_roots") or {}
    payload_sha256 = env.get("payload_sha256") or {}

    eligible_keys, lreasons = _load_certification_eligible(
        bundle_dir, root, env, payload_roots, payload_sha256)
    if lreasons and not eligible_keys:
        return {"status": "BLOCKED", "bars": [], "reasons": lreasons,
                "verdict": verdict}
    if not eligible_keys:
        return {"status": "BLOCKED", "bars": [],
                "reasons": ["certification_ledger_no_eligible_rows"],
                "verdict": verdict}

    bars: list[dict[str, Any]] = []
    quarantined = 0
    ohlcv_dupes: set[tuple[str, str]] = set()
    ohlcv_files = sorted(
        rel for rel in payload_sha256
        if str(rel).startswith("canonical/") or "/canonical/" in f"/{rel}")
    hard_reasons: list[str] = list(lreasons)
    for rel in ohlcv_files:
        f = _resolve_payload_root(bundle_dir, rel, payload_roots, root)
        if f is None or not f.is_file():
            continue  # already flagged by inspect
        # Capture once: verify and parse exactly the same artifact bytes.
        try:
            artifact_bytes = f.read_bytes()
        except OSError:
            return {"status": "BLOCKED", "bars": [],
                    "reasons": [f"payload_unreadable:{rel}"],
                    "verdict": verdict}
        if hashlib.sha256(artifact_bytes).hexdigest() != str(payload_sha256[rel]).lower():
            return {"status": "BLOCKED", "bars": [],
                    "reasons": [f"payload_changed_after_verify:{rel}"],
                    "verdict": verdict}
        try:
            reader = csv.DictReader(io.StringIO(
                artifact_bytes.decode("utf-8"), newline=""))
        except UnicodeDecodeError:
            return {"status": "BLOCKED", "bars": [],
                    "reasons": [f"payload_invalid_utf8:{rel}"],
                    "verdict": verdict}
        missing = [col for col in OHLCV_COLUMNS
                   if col not in (reader.fieldnames or [])]
        if missing:
            return {"status": "BLOCKED", "bars": [],
                    "reasons": [f"ohlcv_missing_columns:{rel}:{missing}"],
                    "verdict": verdict}
        for rec in reader:
                sym = str(rec.get("symbol", "")).strip().upper()
                sid = str(rec.get("security_id", "")).strip()
                sdate = str(rec.get("session_date", "")).strip()
                if symbols and sym not in symbols:
                    continue
                if start_date and sdate < start_date:
                    continue
                if end_date and sdate > end_date:
                    continue
                key3 = (sym, sid, sdate)
                key2 = (sym, sdate)
                if key2 in ohlcv_dupes:
                    hard_reasons.append(
                        f"duplicate_ohlcv_key:{sym}:{sdate}")
                    quarantined += 1
                    continue
                ohlcv_dupes.add(key2)
                if key3 not in eligible_keys:
                    quarantined += 1
                    continue
                avail = _aware(rec.get("available_at"))
                if avail is None or avail > cutoff:
                    quarantined += 1
                    continue
                try:
                    session_day = date.fromisoformat(sdate)
                except (TypeError, ValueError):
                    quarantined += 1
                    continue
                market_cutoff_day = cutoff.astimezone(
                    ZoneInfo("Asia/Kathmandu")).date()
                if session_day > market_cutoff_day:
                    quarantined += 1
                    continue
                try:
                    o, h, l, c = (_dec(rec["open"]), _dec(rec["high"]),
                                  _dec(rec["low"]), _dec(rec["close"]))
                    vol = _dec(rec.get("volume"))
                except (KeyError, TypeError):
                    quarantined += 1
                    continue
                if None in (o, h, l, c, vol):
                    quarantined += 1  # nonfinite/unparseable
                    continue
                # geometry: low <= {o,c} <= high, all > 0, low <= high
                if not (Decimal(0) < l <= min(o, c) <= max(o, c) <= h):
                    quarantined += 1
                    continue
                # volume: non-negative integer
                if vol < 0 or vol != vol.to_integral_value():
                    quarantined += 1
                    continue
                if len(bars) >= max_rows:
                    return {"status": "BLOCKED", "bars": [],
                            "reasons": ["row_cap_exceeded"],
                            "verdict": verdict}
                bars.append({
                    "symbol": sym, "security_id": sid, "date": sdate,
                    "open": str(o), "high": str(h), "low": str(l),
                    "close": str(c), "volume": str(int(vol)),
                    "evidence_status": "verified",
                    "source_id": "canonical_release_bundle",
                    "evidence_id": (f"{env.get('bundle_id')}:"
                                    f"{rel}:{sdate}:{sym}:{sid}"),
                    "available_at": rec["available_at"],
                })
    if hard_reasons:
        return {"status": "BLOCKED", "bars": [], "reasons": hard_reasons,
                "quarantined_rows": quarantined, "verdict": verdict}
    return {
        "status": "LOADED",
        "bars": bars,
        "bar_count": len(bars),
        "quarantined_rows": quarantined,
        "symbols": sorted({b["symbol"] for b in bars}),
        "date_range": ([min(b["date"] for b in bars),
                        max(b["date"] for b in bars)]
                       if bars else None),
        "dataset_sha256": env.get("dataset_sha256"),
        "bundle_id": env.get("bundle_id"),
        "result_label": "HISTORICAL_RESEARCH",
        "production_promotion_allowed": False,
        "verdict": verdict,
        "policy": verdict["policy"],
    }


def bars_by_symbol(result: Mapping[str, Any]) -> dict[str, list[dict]]:
    """Group a LOADED ``load_certified_ohlcv_bars`` result into the
    ``bars_by_symbol`` shape consumed by ``run_strategy_horizons`` /
    ``replay_strategy_horizon``. Bars are passed through unmodified —
    no field is invented; consumers must keep the result's
    ``result_label`` / ``production_promotion_allowed`` semantics.
    Returns {} for any non-LOADED result (fail-closed)."""
    if not isinstance(result, Mapping) or result.get("status") != "LOADED":
        return {}
    out: dict[str, list[dict]] = {}
    for b in result.get("bars") or []:
        sym = str(b.get("symbol", "")).strip().upper()
        if sym:
            out.setdefault(sym, []).append(dict(b))
    for v in out.values():
        v.sort(key=lambda r: str(r.get("date", "")))
    return out
