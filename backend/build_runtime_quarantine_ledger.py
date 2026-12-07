"""Provisioning adapter: OHLCV exception ledger (schema 1.1) -> runtime
quarantine ledger (schema 1.0) for ``NEPSE_QUARANTINE_LEDGER``.

The portfolio evidence boundary pins a strict runtime ledger
(``quarantine_guard.quarantine_keys``): ``schema_version`` must be ``1.0``,
``counts.total_exception_records`` must equal the exception count, and
``source_audit.repositories`` must contain exactly the two pinned upstream
repositories with 40-hex commit SHAs.

This converter fails closed:

- ``--expected-sha256`` must match the input artifact's SHA-256 before
  any conversion runs.
- ``quarantined_unresolved`` dispositions are carried into the runtime
  ledger. Records claiming resolution are released only when a valid
  ``quarantine_resolution_manifest.v1`` decision binds their exact
  ``exception_id`` and quarantine key (``--resolutions``); otherwise
  they are held quarantined. Disposition names alone never authorize
  exclusion; every other disposition aborts the export — no
  resolved-prefix or unknown status is silently dropped.
- Any malformed exception row, count drift, missing/extra repository or
  non-hex digest aborts the export — a partial quarantine overlay is
  never emitted.
- Output is published atomically (same-directory temp + ``os.replace``);
  a failed run never disturbs a previously valid artifact. The emitted
  file's SHA-256 is printed for pinning as
  ``NEPSE_QUARANTINE_LEDGER_SHA256``.

Usage (from ``backend/``)::

    python build_runtime_quarantine_ledger.py \
        --input ../data/evidence/ohlcv_exception_ledger.json \
        --expected-sha256 <64-hex> \
        --output /etc/nepse/quarantine_ledger.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from datetime import date, datetime, timezone
from pathlib import Path

from app.quarantine_guard import EXPECTED_QUARANTINE_REPOSITORIES

import p150_approval

HEX40 = re.compile(r"^[0-9a-f]{40}$")
HEX64 = re.compile(r"^[0-9a-f]{64}$")
QUARANTINED_DISPOSITIONS = frozenset({"quarantined_unresolved"})
# Dispositions that *claim* resolution. Since PA-04 these names alone
# never authorize exclusion: a record is released only when a valid
# quarantine_resolution_manifest.v1 decision binds its exception_id.
CLAIMED_RESOLVED_DISPOSITIONS = frozenset({
    "resolved_with_user_authoritative_evidence",
    "resolved_with_nepse_field_evidence",
})
RESOLUTION_MANIFEST_SCHEMA = "quarantine_resolution_manifest.v1"
POLICY_VERSION = "p150.authorization.v1"
ALLOWED_RESOLUTION_USES = frozenset(
    {"ohlcv_quarantine_release", "ohlcv_consumption"})


def _canonical_day(value) -> str | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        return None
    return value if parsed.isoformat() == value else None


def _atomic_write(path: Path, text: str) -> None:
    """Publish via same-directory temp file + os.replace; never clobber on error."""
    tmp = path.with_name(f"{path.name}.tmp-{os.getpid()}")
    try:
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, path)
    except Exception:
        try:
            tmp.unlink(missing_ok=True)
        finally:
            raise


def _aware_not_future(value) -> bool:
    if not isinstance(value, str) or not value.strip():
        return False
    try:
        dt = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return False
    return dt.tzinfo is not None and dt.utcoffset() is not None \
        and dt <= datetime.now(timezone.utc)


def load_resolutions(path: Path, expected_sha256: str, *,
                     approval_registry: dict | None = None,
                     approval_key: bytes | None = None
                     ) -> tuple[dict[str, dict] | None, dict, list[str]]:
    """Load a ``quarantine_resolution_manifest.v1`` document.

    Returns (authorized, report, errors) where authorized maps
    ``exception_id`` -> resolution grant. Every accepted resolution must
    bind the exception identity, quarantine key (security_id, symbol,
    trade_date, price_basis), supporting evidence, source artifact
    digest, independent decision id, authorized reviewer, approval
    timestamp, policy version, permitted use, ``RELEASE_FROM_QUARANTINE``
    semantics with no revocation — and verify its ``p150.approval.v1``
    HMAC attestation against the pinned authority registry and external
    approval key. Disposition names alone never authorize.
    """
    report = {"schema_version": None, "policy_version": None,
              "resolution_entries": 0, "accepted": 0, "rejected": 0,
              "revoked_or_superseded": 0}
    try:
        raw_bytes = path.read_bytes()
    except Exception as exc:
        return None, report, [f"resolution manifest unreadable: "
                              f"{type(exc).__name__}"]
    if hashlib.sha256(raw_bytes).hexdigest() != expected_sha256.lower():
        return None, report, ["resolution manifest sha256 does not match "
                              "--resolutions-sha256"]
    try:
        doc = json.loads(raw_bytes.decode("utf-8"))
    except Exception as exc:
        return None, report, [f"resolution manifest unreadable: {exc}"]
    if not isinstance(doc, dict):
        return None, report, ["resolution manifest must be a JSON object"]
    report["schema_version"] = doc.get("schema_version")
    report["policy_version"] = doc.get("policy_version")
    errors: list[str] = []
    if doc.get("schema_version") != RESOLUTION_MANIFEST_SCHEMA:
        errors.append(f"schema_version must be {RESOLUTION_MANIFEST_SCHEMA!r}")
    if doc.get("policy_version") != POLICY_VERSION:
        errors.append(f"policy_version must be {POLICY_VERSION!r}")
    if doc.get("admitted_records") != 0 or \
            doc.get("production_activation") is not False:
        errors.append("manifest must have admitted_records=0 and "
                      "production_activation=false")
    resolutions = doc.get("resolutions")
    if not isinstance(resolutions, list):
        errors.append("resolutions must be a list")
        resolutions = []
    report["resolution_entries"] = len(resolutions)
    status = doc.get("status")
    expected_status = ("AUTHORIZED_RESOLUTIONS_PRESENT" if resolutions
                       else "NO_AUTHORIZED_RESOLUTIONS")
    if status != expected_status:
        errors.append(f"status must be {expected_status!r} for "
                      f"{len(resolutions)} resolution entries")
    authorized: dict[str, dict] = {}
    superseded = p150_approval.superseded_ids(doc)
    for index, entry in enumerate(resolutions):
        tag = f"resolutions[{index}]"
        if not isinstance(entry, dict):
            report["rejected"] += 1
            errors.append(f"{tag}: not an object")
            continue
        e: list[str] = []
        original = entry.get("original_exception")
        exc_id = original.get("exception_id") \
            if isinstance(original, dict) else None
        if not isinstance(exc_id, str) or not exc_id.strip():
            e.append("missing original exception_id binding")
        key = entry.get("quarantine_key")
        key_ok = False
        if not isinstance(key, dict):
            e.append("missing quarantine_key")
        else:
            ks = key.get("symbol")
            kd = _canonical_day(key.get("trade_date"))
            ksid = key.get("security_id")
            kpb = key.get("price_basis")
            key_ok = (isinstance(ks, str) and ks.strip()
                      and kd is not None
                      and _canonical_sid_local(ksid)
                      and isinstance(kpb, str) and kpb.strip())
            if not key_ok:
                e.append("invalid quarantine_key")
        evidence_ids = entry.get("supporting_evidence_ids")
        if not isinstance(evidence_ids, list) or not evidence_ids or \
                any(not isinstance(x, str) or not x.strip()
                    for x in evidence_ids):
            e.append("missing supporting_evidence_ids")
        artifact = entry.get("source_artifact")
        if not isinstance(artifact, dict):
            e.append("missing source_artifact")
        else:
            apath, asha = artifact.get("path"), artifact.get("sha256")
            if not (isinstance(apath, str) and apath.strip()
                    and not Path(apath).is_absolute()
                    and ".." not in Path(apath).parts
                    and isinstance(asha, str)
                    and HEX64.match(asha.lower())):
                e.append("invalid source_artifact binding")
        for field in ("decision_id", "independent_decision_id",
                      "reviewer"):
            if not isinstance(entry.get(field), str) \
                    or not entry[field].strip():
                e.append(f"missing {field}")
        if not _aware_not_future(entry.get("decided_at")):
            e.append("invalid approval timestamp")
        if entry.get("policy_version") != POLICY_VERSION:
            e.append("policy_version mismatch")
        if entry.get("permitted_use") not in ALLOWED_RESOLUTION_USES:
            e.append("permitted_use does not authorize quarantine release")
        if entry.get("resolution") != "RELEASE_FROM_QUARANTINE":
            e.append("resolution is not RELEASE_FROM_QUARANTINE")
        if entry.get("authorization") != "APPROVED":
            e.append("authorization is not APPROVED")
        if entry.get("independent_review") is not True:
            e.append("independent_review is not true")
        if entry.get("revoked_at") or entry.get("superseded_by"):
            report["revoked_or_superseded"] += 1
            e.append("decision revoked or superseded")
        e.extend(p150_approval.decision_lifecycle_errors(entry))
        rid = entry.get("decision_id")
        if isinstance(rid, str) and rid.strip() in superseded:
            e.append("decision superseded by newer decision")
        # HMAC trust anchor: asserted APPROVED/reviewer fields never
        # authorize — the approval attestation must verify.
        bound, bound_errors = p150_approval.normalize_quarantine_bound(
            entry)
        if bound is None:
            e.extend(bound_errors)
        else:
            e.extend(p150_approval.verify_approval(
                p150_approval.QUARANTINE_KIND, bound,
                entry.get("approval"), approval_registry, approval_key))
        if e:
            report["rejected"] += 1
            errors.extend(f"{tag}: {x}" for x in e)
            continue
        if exc_id.strip() in authorized:
            report["rejected"] += 1
            errors.append(f"{tag}: duplicate exception_id binding")
            continue
        authorized[exc_id.strip()] = {
            "symbol": key["symbol"].strip().upper(),
            "trade_date": key["trade_date"],
            "security_id": key.get("security_id"),
            "decision_id": entry["decision_id"].strip(),
        }
        report["accepted"] += 1
    if resolutions and report["accepted"] == 0:
        errors.append("no admissible resolution decisions")
    if errors:
        return None, report, errors
    return authorized, report, []


def _canonical_sid_local(value) -> bool:
    sid = str(value or "").strip()
    return sid.isdigit() and len(sid) <= 10 and int(sid) >= 1 \
        and str(int(sid)) == sid


def convert(ledger: dict, resolutions: dict[str, dict] | None = None
            ) -> tuple[dict | None, dict, list[str]]:
    """Convert a schema-1.1 exception ledger to the strict runtime 1.0 form.

    Returns (runtime_ledger_or_None, report, errors)."""
    errors: list[str] = []
    report = {"input_schema_version": ledger.get("schema_version"),
              "input_exception_count": 0, "carried_count": 0,
              "excluded_authorized_resolved_count": 0,
              "claimed_resolved_held_count": 0,
              "repositories": [], "admitted_records": 0}
    if ledger.get("schema_version") != "1.1":
        return None, report, ["input schema_version must be '1.1'"]
    exceptions = ledger.get("exceptions")
    counts = ledger.get("counts")
    source_audit = ledger.get("source_audit")
    repositories = (source_audit or {}).get("repositories") \
        if isinstance(source_audit, dict) else None
    report_digest = (source_audit or {}).get("source_audit_report_sha256") \
        if isinstance(source_audit, dict) else None

    if not isinstance(exceptions, list):
        errors.append("exceptions must be a list")
        exceptions = []
    report["input_exception_count"] = len(exceptions)
    if not isinstance(counts, dict) or \
            counts.get("total_exception_records") != len(exceptions):
        errors.append("counts.total_exception_records does not match "
                      "exceptions length")
    if not isinstance(repositories, dict) or \
            set(repositories) != EXPECTED_QUARANTINE_REPOSITORIES:
        errors.append("source_audit.repositories must contain exactly "
                      f"{sorted(EXPECTED_QUARANTINE_REPOSITORIES)}")
        repositories = {}
    commits = {}
    for repo, meta in repositories.items():
        commit = meta.get("commit_sha") if isinstance(meta, dict) else None
        if not isinstance(commit, str) or not HEX40.match(commit.lower()):
            errors.append(f"invalid commit_sha for {repo}")
        else:
            commits[repo] = commit.lower()
    if not isinstance(report_digest, str) or not HEX64.match(report_digest):
        errors.append("source_audit_report_sha256 must be 64 lowercase hex")

    carried = []
    seen_ids = set()
    for index, row in enumerate(exceptions):
        tag = f"exceptions[{index}]"
        if not isinstance(row, dict):
            errors.append(f"{tag}: not an object")
            continue
        identity = row.get("exception_id")
        symbol = row.get("symbol")
        disposition = row.get("disposition")
        day = _canonical_day(row.get("trade_date"))
        if not isinstance(identity, str) or not identity.strip() \
                or identity in seen_ids:
            errors.append(f"{tag}: missing or duplicate exception_id")
            continue
        if not isinstance(symbol, str) or not symbol.strip():
            errors.append(f"{tag}: missing symbol")
            continue
        if day is None:
            errors.append(f"{tag}: trade_date must be canonical YYYY-MM-DD")
            continue
        if not isinstance(disposition, str) or not disposition.strip():
            errors.append(f"{tag}: missing disposition")
            continue
        seen_ids.add(identity)
        if disposition in QUARANTINED_DISPOSITIONS:
            carried.append({"exception_id": identity.strip(),
                            "symbol": symbol.strip().upper(),
                            "trade_date": day,
                            "disposition": disposition.strip()})
            report["carried_count"] += 1
        elif disposition in CLAIMED_RESOLVED_DISPOSITIONS:
            # Disposition names are not authorization: the record stays
            # quarantined unless a resolution manifest binds this exact
            # exception_id to an authorized independent decision whose
            # quarantine key matches the ledger row.
            grant = (resolutions or {}).get(identity.strip())
            if grant is not None and \
                    grant["symbol"] == symbol.strip().upper() and \
                    grant["trade_date"] == day:
                report["excluded_authorized_resolved_count"] += 1
            else:
                carried.append({"exception_id": identity.strip(),
                                "symbol": symbol.strip().upper(),
                                "trade_date": day,
                                "disposition": "quarantined_unresolved"})
                report["claimed_resolved_held_count"] += 1
                report["carried_count"] += 1
        else:
            errors.append(f"{tag}: unauthorized disposition {disposition!r}")
    report["repositories"] = sorted(commits)
    if errors:
        return None, report, errors
    runtime = {
        "schema_version": "1.0",
        "exceptions": sorted(carried,
                             key=lambda r: (r["symbol"], r["trade_date"],
                                            r["exception_id"])),
        "counts": {"total_exception_records": len(carried)},
        "source_audit": {
            "repositories": {repo: {"commit_sha": commits[repo]}
                             for repo in sorted(commits)},
            "source_audit_report_sha256": report_digest.lower(),
        },
    }
    return runtime, report, []


def _valid_sha256(value: str) -> bool:
    return isinstance(value, str) and len(value) == 64 and \
        all(ch in "0123456789abcdef" for ch in value.lower())


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--input", required=True, type=Path,
                        help="schema-1.1 OHLCV exception ledger JSON")
    parser.add_argument("--expected-sha256", required=True,
                        help="trusted SHA-256 of the input artifact")
    parser.add_argument("--output", required=True, type=Path,
                        help="destination runtime quarantine ledger JSON")
    parser.add_argument("--resolutions", type=Path,
                        help="quarantine_resolution_manifest.v1 JSON; "
                             "claimed-resolved records are excluded only "
                             "when a manifest decision binds their "
                             "exception_id — disposition names alone "
                             "never release quarantine")
    parser.add_argument("--resolutions-sha256",
                        help="trusted SHA-256 of the resolution manifest; "
                             "required whenever --resolutions is given")
    parser.add_argument("--approval-authorities", type=Path,
                        help="p150.approval_authorities.v1 registry JSON; "
                             "required to verify resolution-manifest HMAC "
                             "attestations")
    parser.add_argument("--approval-authorities-sha256",
                        help="trusted SHA-256 of the authority registry; "
                             "required with --approval-authorities")
    parser.add_argument("--approval-key-file", type=Path,
                        help="HMAC approval key file outside the "
                             "repository (or NEPSE_APPROVAL_KEY env)")
    parser.add_argument("--report", type=Path,
                        help="optional conversion report JSON path")
    args = parser.parse_args(argv)
    if not _valid_sha256(args.expected_sha256):
        print("error: --expected-sha256 must be 64 lowercase hex",
              file=sys.stderr)
        return 2
    if not args.input.is_file():
        print(f"error: input not found: {args.input}", file=sys.stderr)
        return 2
    # Hash and parse the same bytes — no file-substitution window.
    raw = args.input.read_bytes()
    source_sha = hashlib.sha256(raw).hexdigest()
    if source_sha != args.expected_sha256.lower():
        print("error: input sha256 does not match --expected-sha256",
              file=sys.stderr)
        return 2
    try:
        ledger = json.loads(raw.decode("utf-8"))
    except Exception as exc:
        print(f"error: input is not valid JSON: {exc}", file=sys.stderr)
        return 2
    if not isinstance(ledger, dict):
        print("error: input must be a JSON object", file=sys.stderr)
        return 2
    resolutions = None
    if args.resolutions is not None:
        if not args.resolutions.is_file():
            print(f"error: resolution manifest not found: "
                  f"{args.resolutions}", file=sys.stderr)
            return 2
        if not _valid_sha256(args.resolutions_sha256 or ""):
            print("error: --resolutions-sha256 must be 64 lowercase hex "
                  "when --resolutions is given", file=sys.stderr)
            return 2
        # Approval trust anchor is only consulted when the operator
        # supplies it; manifests with entries but no anchor fail closed
        # inside load_resolutions (untrusted/missing approval).
        registry = key = None
        approval_errors = []
        if args.approval_authorities or args.approval_key_file:
            registry, key, approval_errors = \
                p150_approval.approval_context(
                    args.approval_authorities,
                    args.approval_authorities_sha256,
                    key_file=(str(args.approval_key_file)
                              if args.approval_key_file else None))
            if approval_errors:
                print(json.dumps({"approval_errors": approval_errors},
                                 indent=2))
                print("error: approval trust anchor unavailable",
                      file=sys.stderr)
                return 1
        resolutions, res_report, res_errors = load_resolutions(
            args.resolutions,
            expected_sha256=args.resolutions_sha256,
            approval_registry=registry, approval_key=key)
        if res_errors:
            print(json.dumps({"resolution_report": res_report,
                              "resolution_errors": res_errors}, indent=2))
            print("error: invalid resolution manifest", file=sys.stderr)
            return 1
    runtime, report, errors = convert(ledger, resolutions=resolutions)
    report["input_sha256"] = source_sha
    report["expected_sha256"] = args.expected_sha256.lower()
    if resolutions is not None:
        report["authorized_resolutions"] = len(resolutions)
    if errors:
        report["errors"] = errors[:50]
        print(json.dumps(report, indent=2, sort_keys=True))
        print("error: refusing to emit a partial quarantine overlay",
              file=sys.stderr)
        return 1
    payload = json.dumps(runtime, indent=2, sort_keys=True) + "\n"
    try:
        _atomic_write(args.output, payload)
    except OSError as exc:
        print(f"error: atomic publish failed: {exc}", file=sys.stderr)
        return 1
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    report["output_sha256"] = digest
    report["pin_as"] = {
        "NEPSE_QUARANTINE_LEDGER": str(args.output.resolve()),
        "NEPSE_QUARANTINE_LEDGER_SHA256": digest,
    }
    if args.report:
        try:
            _atomic_write(args.report,
                          json.dumps(report, indent=2, sort_keys=True) + "\n")
        except OSError as exc:
            print(f"warning: report write failed: {exc}", file=sys.stderr)
    print(json.dumps({k: report[k] for k in
                      ("carried_count", "excluded_authorized_resolved_count",
                       "output_sha256")},
                     indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
