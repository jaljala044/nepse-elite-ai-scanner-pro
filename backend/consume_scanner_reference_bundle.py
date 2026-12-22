"""Consumer for the master-data scanner reference bundle (PR #8).

Validates ``scanner_reference_bundle.v1`` artifacts and enforces the
review-only contract on the consumer side. The bundle is *not* an
authenticated production admission manifest: this tool will never emit
verification flags, corporate-action adjustments, sector memberships or
broker identities from bundle data.

Fail-closed guarantees:

- The bundle file must match ``--expected-sha256`` before parsing.
- Envelope must declare ``schema_version``/``bundle_version``
  ``scanner_reference_bundle.v1``, ``admitted_records == 0`` and
  ``production_activation is False``.
- Every listed artifact must exist under ``--bundle-root`` and match its
  pinned SHA-256; paths may not escape the root.
- ``security_master`` records are emitted to a review-only runtime JSON
  only when every record's verification flags are already ``False`` —
  a bundle that sets them is rejected outright. An optional independent
  ``--admission`` manifest is validated and reported, but cannot upgrade
  review-only bundle records: the bundle carries no primary-tier
  lifecycle evidence, so verified identities still require the
  CSV-pipeline adapter path.
- ``corporate_actions`` candidates are validated to be entirely
  ineligible (``scanner_record_eligible``/``adjustment_eligible``/
  ``adjustment_factor_verified`` all ``False`` for every candidate);
  nothing is emitted for ``NEPSE_CORPORATE_ACTIONS_JSON``.
- ``sector_membership`` and ``broker_identities`` adapters must report
  ``unavailable``; any other status fails the export.
- ``quarantine`` must report ``quarantined``; ``source_rights`` entries
  must all have ``admission_allowed is False``; ``release_gate`` must
  have ``canonical_security_master_admission is False``.
- All outputs are published atomically; a failed run never disturbs a
  previously valid artifact.

Usage (from ``backend/``)::

    python consume_scanner_reference_bundle.py \
        --bundle ../Nepse-master-data/evidence/scanner_reference_bundle_2026-12-01.json \
        --expected-sha256 <64-hex> \
        --bundle-root ../Nepse-master-data \
        --output-dir /etc/nepse/review-bundle
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from datetime import date
from pathlib import Path

from app import temporal_registry
from build_security_master_runtime_config import _canonical_sid, load_admission

import p150_approval

BUNDLE_SCHEMA = "scanner_reference_bundle.v1"
_HEX64 = frozenset("0123456789abcdef")
_REQUIRED_RECORD_FIELDS = {
    "security_id", "symbol", "instrument_type", "status",
    "valid_from", "evidence_id", "evidence_tier",
    "stable_id_verified", "effective_date_verified",
}


def _prepare_output_dir(path: Path) -> str | None:
    """Validate/create the consumer output directory.

    Returns an error string on failure, None on success. Covers the
    filesystem edge cases that previously surfaced as uncaught
    NotADirectoryError/FileExistsError/PermissionError: a regular file
    at the target or inside its parent chain, an existing non-directory
    entry, and missing parents (created)."""
    try:
        if path.exists() and not path.is_dir():
            return (f"output path exists and is not a directory: "
                    f"{path}")
        path.mkdir(parents=True, exist_ok=True)
    except NotADirectoryError:
        return (f"output path has a non-directory component: {path}")
    except PermissionError:
        return f"output directory not writable: {path}"
    except FileExistsError:
        return f"output path conflicts with existing entry: {path}"
    except OSError as exc:
        return f"cannot prepare output directory {path}: {exc}"
    if not path.is_dir():
        return f"output path is not a directory after create: {path}"
    return None


def _atomic_write(path: Path, text: str) -> None:
    tmp = path.with_name(f"{path.name}.tmp-{os.getpid()}")
    try:
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, path)
    except Exception:
        try:
            tmp.unlink(missing_ok=True)
        finally:
            raise


def _valid_sha256(value) -> bool:
    return isinstance(value, str) and len(value) == 64 and \
        all(ch in _HEX64 for ch in value.lower())


def _resolve_artifact(root: Path, rel: str, errors: list[str]) -> Path | None:
    candidate = Path(rel)
    if candidate.is_absolute() or ".." in candidate.parts:
        errors.append(f"artifact path escapes bundle root: {rel!r}")
        return None
    resolved = (root / candidate).resolve()
    try:
        resolved.relative_to(root.resolve())
    except ValueError:
        errors.append(f"artifact path escapes bundle root: {rel!r}")
        return None
    return resolved


def _check_envelope(bundle: dict, errors: list[str]) -> None:
    for key in ("schema_version", "bundle_version"):
        if bundle.get(key) != BUNDLE_SCHEMA:
            errors.append(f"{key} must be {BUNDLE_SCHEMA!r}")
    if bundle.get("admitted_records") != 0:
        errors.append("bundle admitted_records must be 0 (review-only)")
    if bundle.get("production_activation") is not False:
        errors.append("bundle production_activation must be false")


def _check_artifacts(bundle: dict, root: Path,
                     errors: list[str]
                     ) -> tuple[dict[str, tuple[Path, bytes]], int]:
    """Verify every pinned artifact digest and return
    (kind -> (path, raw), verified_entry_count).

    The returned bytes are the exact bytes that were hashed, so any
    later parsing consumes the verified content with no
    file-substitution window."""
    artifacts = bundle.get("artifacts")
    if not isinstance(artifacts, list) or not artifacts:
        errors.append("bundle artifacts must be a non-empty list")
        return {}, 0
    resolved: dict[str, tuple[Path, bytes]] = {}
    verified = 0
    seen_kinds = set()
    for index, entry in enumerate(artifacts):
        tag = f"artifacts[{index}]"
        if not isinstance(entry, dict):
            errors.append(f"{tag}: not an object")
            continue
        kind = entry.get("kind")
        rel = entry.get("path")
        digest = entry.get("sha256")
        if not isinstance(kind, str) or not kind.strip():
            errors.append(f"{tag}: missing kind")
            continue
        if kind in seen_kinds and kind != "quarantine_partition":
            errors.append(f"{tag}: duplicate artifact kind {kind!r}")
        seen_kinds.add(kind)
        if not isinstance(rel, str) or not rel.strip():
            errors.append(f"{tag}: missing path")
            continue
        if not _valid_sha256(digest):
            errors.append(f"{tag}: invalid sha256 for {kind!r}")
            continue
        path = _resolve_artifact(root, rel, errors)
        if path is None:
            continue
        if not path.is_file():
            errors.append(f"{tag}: artifact missing: {rel}")
            continue
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != digest.lower():
            errors.append(f"{tag}: sha256 mismatch for {kind!r} ({rel})")
            continue
        resolved.setdefault(kind, (path, raw))
        if kind == "quarantine_partition":
            resolved[f"{kind}:{rel}"] = (path, raw)
        verified += 1
    return resolved, verified


def _adapter(bundle: dict, name: str) -> dict:
    adapters = bundle.get("adapters")
    entry = adapters.get(name) if isinstance(adapters, dict) else None
    return entry if isinstance(entry, dict) else {}


def _check_security_master(bundle: dict, artifacts: dict,
                           errors: list[str]) -> tuple[list[dict] | None, dict]:
    adapter = _adapter(bundle, "security_master")
    report = {"status": adapter.get("status"), "records": 0,
              "emitted": False, "flags_stripped": 0}
    if adapter.get("status") != "review_only":
        errors.append("security_master adapter must be review_only")
    if adapter.get("admitted_records") != 0 or \
            adapter.get("production_activation") is not False:
        errors.append("security_master adapter must have "
                      "admitted_records=0 and production_activation=false")
    pinned = artifacts.get("security_master_export")
    if pinned is None:
        errors.append("security_master_export artifact missing or unpinned")
        return None, report
    # Parse the exact bytes that were digest-verified — never reopen the
    # file, so there is no hash/parse substitution window.
    try:
        payload = json.loads(pinned[1].decode("utf-8"))
    except Exception as exc:
        errors.append(f"security_master_export unreadable: "
                      f"{type(exc).__name__}")
        return None, report
    if not isinstance(payload, dict) or \
            payload.get("schema_version") != "scanner_security_master.v1" or \
            payload.get("admitted_records") != 0 or \
            payload.get("production_activation") is not False:
        errors.append("security_master_export must be schema 1.0 "
                      "review-only (admitted_records=0)")
        return None, report
    records = payload.get("records")
    if not isinstance(records, list) or not records or \
            payload.get("record_count") != len(records):
        errors.append("security_master_export record_count mismatch")
        return None, report
    normalized = []
    seen_sids = set()
    for index, row in enumerate(records):
        tag = f"security_master_export.records[{index}]"
        if not isinstance(row, dict) or \
                not _REQUIRED_RECORD_FIELDS <= set(row):
            errors.append(f"{tag}: missing required fields")
            continue
        sid = _canonical_sid(row.get("security_id"))
        if sid is None:
            errors.append(f"{tag}: non-canonical security_id")
            continue
        if sid in seen_sids:
            errors.append(f"{tag}: duplicate security_id {sid}")
            continue
        seen_sids.add(sid)
        # Bundle verification flags are never production authorization:
        # a record that arrives with flags set violates the review-only
        # contract and fails the whole export.
        if row.get("stable_id_verified") is not False or \
                row.get("effective_date_verified") is not False:
            errors.append(f"{tag}: verification flags must be false in "
                          "a review-only bundle")
            continue
        try:
            temporal_registry.SecurityMasterRecord(
                security_id=sid, symbol=str(row["symbol"]).strip().upper(),
                instrument_type=row["instrument_type"],
                status=row["status"],
                valid_from=date.fromisoformat(row["valid_from"]),
                valid_to=(date.fromisoformat(row["valid_to"])
                          if row.get("valid_to") else None),
                evidence_id=str(row["evidence_id"]),
                evidence_tier=str(row["evidence_tier"]),
                stable_id_verified=False,
                effective_date_verified=False)
        except Exception as exc:
            errors.append(f"{tag}: invalid record: {exc}")
            continue
        normalized.append({
            "security_id": sid,
            "symbol": str(row["symbol"]).strip().upper(),
            "instrument_type": row["instrument_type"],
            "status": row["status"],
            "valid_from": row["valid_from"],
            "valid_to": row.get("valid_to"),
            "evidence_id": str(row["evidence_id"]),
            "evidence_tier": str(row["evidence_tier"]),
            "stable_id_verified": False,
            "effective_date_verified": False,
        })
    if errors:
        return None, report
    try:
        temporal_registry.validate_security_master_snapshot(
            [temporal_registry.SecurityMasterRecord(
                security_id=r["security_id"], symbol=r["symbol"],
                instrument_type=r["instrument_type"], status=r["status"],
                valid_from=date.fromisoformat(r["valid_from"]),
                valid_to=(date.fromisoformat(r["valid_to"])
                          if r["valid_to"] else None),
                evidence_id=r["evidence_id"],
                evidence_tier=r["evidence_tier"],
                stable_id_verified=False, effective_date_verified=False)
             for r in normalized])
    except Exception as exc:
        errors.append(f"security master snapshot invalid: {exc}")
        return None, report
    normalized.sort(key=lambda r: (r["symbol"], r["valid_from"],
                                   r["security_id"]))
    report["records"] = len(normalized)
    report["emitted"] = True
    return normalized, report


ADMISSION_MANIFEST_SCHEMA = "authenticated_admission_manifest.v1"
RESOLUTION_MANIFEST_SCHEMA = "quarantine_resolution_manifest.v1"
POLICY_VERSION = "p150.authorization.v1"
ADMISSION_STATUSES = {"AUTHORIZED_ADMISSIONS_PRESENT",
                      "NO_AUTHORIZED_ADMISSIONS"}
RESOLUTION_STATUSES = {"AUTHORIZED_RESOLUTIONS_PRESENT",
                       "NO_AUTHORIZED_RESOLUTIONS"}


def _check_pinned_manifest(bundle: dict, artifacts: dict,
                           kind: str, schema: str, statuses: set,
                           list_key: str, errors: list[str],
                           approval_registry=None,
                           approval_key=None) -> dict:
    """Validate a digest-verified authorization manifest artifact."""
    report = {"status": None, "entries": 0, "accepted_shape": 0,
              "emitted": False}
    pinned = artifacts.get(kind)
    adapter_name = {"authenticated_admission_manifest":
                    "authenticated_admission",
                    "quarantine_resolution_manifest":
                    "quarantine_resolution"}[kind]
    adapter = _adapter(bundle, adapter_name)
    report["adapter_status"] = adapter.get("status")
    if adapter.get("status") not in statuses:
        errors.append(f"{adapter_name} adapter status must be one of "
                      f"{sorted(statuses)}")
    if adapter.get("admitted_records") != 0 or \
            adapter.get("production_activation") is not False:
        errors.append(f"{adapter_name} adapter must have "
                      "admitted_records=0 and production_activation=false")
    if pinned is None:
        errors.append(f"{kind} artifact missing or unpinned")
        return report
    try:
        doc = json.loads(pinned[1].decode("utf-8"))
    except Exception as exc:
        errors.append(f"{kind} unreadable: {type(exc).__name__}")
        return report
    if not isinstance(doc, dict) or doc.get("schema_version") != schema \
            or doc.get("policy_version") != POLICY_VERSION \
            or doc.get("admitted_records") != 0 \
            or doc.get("production_activation") is not False:
        errors.append(f"{kind} must be {schema} under "
                      f"{POLICY_VERSION} review-only")
        return report
    entries = doc.get(list_key)
    if not isinstance(entries, list):
        errors.append(f"{kind}.{list_key} must be a list")
        return report
    report["entries"] = len(entries)
    expected_status = ("AUTHORIZED_ADMISSIONS_PRESENT"
                       if list_key == "admissions" and entries
                       else "NO_AUTHORIZED_ADMISSIONS"
                       if list_key == "admissions"
                       else "AUTHORIZED_RESOLUTIONS_PRESENT"
                       if entries
                       else "NO_AUTHORIZED_RESOLUTIONS")
    if doc.get("status") != expected_status:
        errors.append(f"{kind}.status must be {expected_status!r}")
    report["accepted_shape"] = len(entries)
    report["status"] = doc.get("status")
    # HMAC trust anchor: entries must carry verifiable p150.approval.v1
    # attestations — asserted APPROVED fields alone never authorize.
    if entries:
        normalize = (p150_approval.normalize_admission_bound
                     if list_key == "admissions"
                     else p150_approval.normalize_quarantine_bound)
        decision_kind = (p150_approval.ADMISSION_KIND
                         if list_key == "admissions"
                         else p150_approval.QUARANTINE_KIND)
        superseded = p150_approval.superseded_ids(doc)
        verified = 0
        for index, entry in enumerate(entries):
            if not isinstance(entry, dict):
                errors.append(f"{kind}.{list_key}[{index}] not an object")
                continue
            did = entry.get("decision_id")
            if isinstance(did, str) and did.strip() in superseded:
                errors.append(f"{kind}.{list_key}[{index}] decision "
                              "superseded by newer decision")
                continue
            bound, berrs = normalize(entry)
            if bound is None:
                errors.append(f"{kind}.{list_key}[{index}] invalid "
                              f"decision binding: {berrs[:3]}")
                continue
            aerrs = p150_approval.verify_approval(
                decision_kind, bound, entry.get("approval"),
                approval_registry, approval_key)
            if aerrs:
                errors.append(f"{kind}.{list_key}[{index}] approval "
                              f"rejected: {aerrs}")
            else:
                verified += 1
        report["approvals_verified"] = verified
        report["approvals_rejected"] = len(entries) - verified
    return report


def _check_corporate_actions(bundle: dict, errors: list[str]) -> dict:
    """Corporate-action candidates must be entirely ineligible; nothing
    is ever emitted for NEPSE_CORPORATE_ACTIONS_JSON."""
    adapter = _adapter(bundle, "corporate_actions")
    report = {"status": adapter.get("status"), "candidates": 0,
              "emitted": False, "reason": "review_only_candidates"}
    if adapter.get("status") != "review_only":
        errors.append("corporate_actions adapter must be review_only")
    if adapter.get("admitted_records") != 0 or \
            adapter.get("production_activation") is not False:
        errors.append("corporate_actions adapter must have "
                      "admitted_records=0 and production_activation=false")
    if adapter.get("scanner_record_count") != 0 or \
            adapter.get("adjustment_eligible_count") != 0:
        errors.append("corporate_actions adapter reports eligible "
                      "scanner/adjustment records")
    candidates = adapter.get("candidates")
    if not isinstance(candidates, list):
        errors.append("corporate_actions.candidates must be a list")
        return report
    report["candidates"] = len(candidates)
    if adapter.get("candidate_count") != len(candidates):
        errors.append("corporate_actions.candidate_count mismatch")
    allowed_resolution = {
        "resolved_effective_dated_unverified",
        "unresolved_missing_symbol_or_effective_date",
        "unresolved_no_effective_interval",
        "ambiguous_multiple_security_ids"}
    for index, row in enumerate(candidates):
        if not isinstance(row, dict) or \
                row.get("scanner_record_eligible") is not False or \
                row.get("adjustment_eligible") is not False or \
                row.get("adjustment_factor_verified") is not False or \
                row.get("identity_verified") is not False or \
                row.get("production_authorized") is not False:
            errors.append(f"corporate_actions.candidates[{index}]: "
                          "candidate is not fully ineligible")
            break
        status = row.get("identity_resolution_status")
        if status is not None and status not in allowed_resolution:
            errors.append(f"corporate_actions.candidates[{index}]: "
                          f"unknown identity_resolution_status {status!r}")
            break
    return report


def _check_unavailable(bundle: dict, name: str, errors: list[str]) -> dict:
    adapter = _adapter(bundle, name)
    report = {"status": adapter.get("status"),
              "reason": adapter.get("reason"), "emitted": False}
    if adapter.get("status") != "unavailable":
        errors.append(f"{name} adapter must report unavailable")
    if adapter.get("admitted_records") != 0 or \
            adapter.get("production_activation") is not False:
        errors.append(f"{name} adapter must have admitted_records=0 and "
                      "production_activation=false")
    return report


def _check_quarantine(bundle: dict, errors: list[str]) -> dict:
    adapter = _adapter(bundle, "quarantine")
    report = {"status": adapter.get("status"), "emitted": False}
    if adapter.get("status") != "quarantined":
        errors.append("quarantine adapter must report quarantined")
    if adapter.get("admitted_records") != 0:
        errors.append("quarantine adapter admitted_records must be 0")
    return report


def _check_source_rights(bundle: dict, errors: list[str]) -> dict:
    adapter = _adapter(bundle, "source_rights")
    entries = adapter.get("entries")
    report = {"status": adapter.get("status"), "entries": 0,
              "emitted": False}
    if not isinstance(entries, list):
        errors.append("source_rights.entries must be a list")
        return report
    report["entries"] = len(entries)
    for index, row in enumerate(entries):
        if not isinstance(row, dict) or \
                row.get("admission_allowed") is not False or \
                row.get("rights_cleared") is not False:
            errors.append(f"source_rights.entries[{index}]: rights not "
                          "cleared for admission")
            break
    return report


def _check_release_gate(bundle: dict, errors: list[str]) -> dict:
    adapter = _adapter(bundle, "release_gate")
    report = {"status": adapter.get("status"), "emitted": False}
    if adapter.get("canonical_security_master_admission") is not False:
        errors.append("release_gate.canonical_security_master_admission "
                      "must be false")
    return report


def consume(bundle_path: Path, *, expected_sha256: str, bundle_root: Path,
            admitted: set[str] | None,
            approval_registry=None, approval_key=None
            ) -> tuple[dict | None, dict, list[str]]:
    """Validate the bundle and produce the consumer report.

    Returns (security_master_records_or_None, report, errors)."""
    errors: list[str] = []
    report = {
        "bundle": str(bundle_path),
        "bundle_sha256": "",
        "expected_sha256": expected_sha256.lower(),
        "admission_configured": admitted is not None,
        "admitted_identity_count": len(admitted) if admitted is not None else 0,
        "adapters": {}, "artifacts_verified": 0,
        "emitted_files": [], "admitted_records": 0,
        "note": "Review-only bundle consumption. Verification flags, "
                "corporate-action adjustments, sector membership and "
                "broker identities are never derived from bundle data.",
    }
    raw = bundle_path.read_bytes()
    source_sha = hashlib.sha256(raw).hexdigest()
    report["bundle_sha256"] = source_sha
    if source_sha != expected_sha256.lower():
        return None, report, ["bundle sha256 does not match "
                              "--expected-sha256"]
    try:
        bundle = json.loads(raw.decode("utf-8"))
    except Exception as exc:
        return None, report, [f"bundle is not valid JSON: {exc}"]
    if not isinstance(bundle, dict):
        return None, report, ["bundle must be a JSON object"]

    _check_envelope(bundle, errors)
    artifacts, verified_count = _check_artifacts(bundle, bundle_root,
                                                 errors)
    report["artifacts_verified"] = verified_count

    records, sm_report = _check_security_master(bundle, artifacts, errors)
    report["adapters"]["security_master"] = sm_report
    report["adapters"]["authenticated_admission"] = _check_pinned_manifest(
        bundle, artifacts, "authenticated_admission_manifest",
        ADMISSION_MANIFEST_SCHEMA, ADMISSION_STATUSES, "admissions",
        errors, approval_registry=approval_registry,
        approval_key=approval_key)
    report["adapters"]["quarantine_resolution"] = _check_pinned_manifest(
        bundle, artifacts, "quarantine_resolution_manifest",
        RESOLUTION_MANIFEST_SCHEMA, RESOLUTION_STATUSES, "resolutions",
        errors, approval_registry=approval_registry,
        approval_key=approval_key)
    report["adapters"]["corporate_actions"] = _check_corporate_actions(
        bundle, errors)
    for name in ("sector_membership", "broker_identities"):
        report["adapters"][name] = _check_unavailable(bundle, name, errors)
    report["adapters"]["quarantine"] = _check_quarantine(bundle, errors)
    report["adapters"]["source_rights"] = _check_source_rights(bundle, errors)
    report["adapters"]["release_gate"] = _check_release_gate(bundle, errors)

    if admitted is not None and records is not None:
        present = {r["security_id"] for r in records}
        report["admitted_matches_in_bundle"] = len(admitted & present)
        report["admitted_matches_note"] = (
            "Admission manifest validated; bundle records carry no "
            "primary-tier lifecycle evidence, so no verification flags "
            "are emitted. Verified identities still require the "
            "CSV-pipeline adapter.")
    if errors:
        report["errors"] = errors[:50]
        return None, report, errors
    return records, report, []


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--bundle", required=True, type=Path,
                        help="scanner_reference_bundle_*.json path")
    parser.add_argument("--expected-sha256", required=True,
                        help="trusted SHA-256 of the bundle file")
    parser.add_argument("--bundle-root", required=True, type=Path,
                        help="repository root containing artifact paths")
    parser.add_argument("--admission", type=Path,
                        help="independent admission manifest JSON "
                             "(validated and reported only; cannot "
                             "upgrade review-only bundle records)")
    parser.add_argument("--admission-sha256",
                        help="trusted SHA-256 of the admission manifest; "
                             "required whenever --admission is given")
    parser.add_argument("--approval-authorities", type=Path,
                        help="p150.approval_authorities.v1 registry JSON; "
                             "required to verify manifest HMAC "
                             "attestations when entries are present")
    parser.add_argument("--approval-authorities-sha256",
                        help="trusted SHA-256 of the authority registry; "
                             "required with --approval-authorities")
    parser.add_argument("--approval-key-file", type=Path,
                        help="HMAC approval key file outside the "
                             "repository (or NEPSE_APPROVAL_KEY env)")
    parser.add_argument("--output-dir", required=True, type=Path,
                        help="destination directory for consumer outputs")
    parser.add_argument("--report", type=Path,
                        help="optional consumer report JSON path")
    args = parser.parse_args(argv)

    if not _valid_sha256(args.expected_sha256):
        print("error: --expected-sha256 must be 64 lowercase hex",
              file=sys.stderr)
        return 2
    if not args.bundle.is_file():
        print(f"error: bundle not found: {args.bundle}", file=sys.stderr)
        return 2
    if not args.bundle_root.is_dir():
        print(f"error: bundle root not found: {args.bundle_root}",
              file=sys.stderr)
        return 2
    out_err = _prepare_output_dir(args.output_dir)
    if out_err:
        print(f"error: {out_err}", file=sys.stderr)
        return 2
    if args.report is not None:
        emitted = {args.output_dir / n for n in (
            "security_master.review-only.json",
            "security_master.review-only.json.provenance.json",
            "consumer_report.json")}
        try:
            if args.report.resolve() in {p.resolve() for p in emitted}:
                print("error: --report collides with an emitted "
                      "consumer artifact", file=sys.stderr)
                return 2
        except (OSError, RuntimeError):
            pass
    admitted = None
    if args.admission is not None:
        if not args.admission.is_file():
            print(f"error: admission manifest not found: {args.admission}",
                  file=sys.stderr)
            return 2
        if not _valid_sha256(args.admission_sha256 or ""):
            print("error: --admission-sha256 must be 64 lowercase hex "
                  "when --admission is given", file=sys.stderr)
            return 2
        admitted, admission_errors = load_admission(
            args.admission, expected_sha256=args.admission_sha256)
        if admission_errors:
            print(json.dumps({"admission_errors": admission_errors},
                             indent=2))
            print("error: invalid admission manifest", file=sys.stderr)
            return 1

    registry = key = None
    if args.approval_authorities or args.approval_key_file:
        registry, key, approval_errors = p150_approval.approval_context(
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
    records, report, errors = consume(
        args.bundle, expected_sha256=args.expected_sha256,
        bundle_root=args.bundle_root, admitted=admitted,
        approval_registry=registry, approval_key=key)
    sm_path = args.output_dir / "security_master.review-only.json"
    if errors or records is None:
        report["errors"] = errors[:50]
        try:
            _atomic_write(args.output_dir / "consumer_report.json",
                          json.dumps(report, indent=2, sort_keys=True) + "\n")
        except OSError:
            pass
        print(json.dumps(report, indent=2, sort_keys=True))
        print("error: refusing to emit from an invalid bundle",
              file=sys.stderr)
        return 1

    payload = json.dumps(records, indent=2) + "\n"
    report["emitted_files"] = ["security_master.review-only.json",
                               "security_master.review-only.json"
                               ".provenance.json",
                               "consumer_report.json"]
    report["security_master_sha256"] = hashlib.sha256(
        payload.encode()).hexdigest()
    provenance = {
        "schema_version": "artifact_provenance.v1",
        "producer": "consume_scanner_reference_bundle.py",
        "artifact": "security_master.review-only.json",
        "artifact_sha256": report["security_master_sha256"],
        "bundle_sha256": report["bundle_sha256"],
        "admission_sha256": None,
        "admission_configured": admitted is not None,
        "authorization": "review_only",
        "note": "Bundle records carry no primary-tier evidence; "
                "verification flags are never emitted from bundle data.",
    }
    prov_path = args.output_dir / (
        "security_master.review-only.json.provenance.json")
    try:
        _atomic_write(sm_path, payload)
        _atomic_write(prov_path,
                      json.dumps(provenance, indent=2, sort_keys=True)
                      + "\n")
        _atomic_write(args.output_dir / "consumer_report.json",
                      json.dumps(report, indent=2, sort_keys=True) + "\n")
    except OSError as exc:
        print(f"error: atomic publish failed: {exc}", file=sys.stderr)
        return 1
    print(json.dumps({"security_master_records": len(records),
                      "security_master_sha256":
                          report["security_master_sha256"],
                      "adapters": {k: v.get("status")
                                   for k, v in report["adapters"].items()}},
                     indent=2, sort_keys=True))
    if args.report:
        try:
            _atomic_write(args.report,
                          json.dumps(report, indent=2, sort_keys=True) + "\n")
        except OSError as exc:
            print(f"warning: report write failed: {exc}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
