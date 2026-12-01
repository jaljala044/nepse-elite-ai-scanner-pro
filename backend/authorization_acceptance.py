"""Cross-repository authorization acceptance runner.

Produces a single JSON acceptance record for a producer/consumer
integration: exact commits, artifact digests, schema compatibility,
evidence classification, authorization status, accepted/rejected
record counts and the integration result. Reusable for any future
producer bundle revision — run it only against committed producer
artifacts, never locally modified files.

Usage (from ``backend/``)::

    python authorization_acceptance.py \
        --producer-repo ../Nepse-master-data \
        --producer-ref c331be741a741b9029c154a3218a86ac62c0c22e \
        --bundle ../Nepse-master-data/evidence/scanner_reference_bundle_2026-12-01.json \
        --expected-bundle-sha256 <64-hex> \
        --bundle-root ../Nepse-master-data \
        --output acceptance_record.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from consume_scanner_reference_bundle import consume
import p150_approval

_HEX64 = frozenset("0123456789abcdef")


def _git_commit(repo: Path, ref: str) -> str | None:
    try:
        out = subprocess.run(
            ["git", "-C", str(repo), "rev-parse", ref],
            capture_output=True, text=True, timeout=30)
        if out.returncode == 0:
            return out.stdout.strip()
    except Exception:
        pass
    return None


def _valid_sha256(value) -> bool:
    return isinstance(value, str) and len(value) == 64 and \
        all(ch in _HEX64 for ch in value.lower())


def run_acceptance(*, producer_repo: Path, producer_ref: str,
                   consumer_repo: Path, bundle_path: Path,
                   expected_bundle_sha256: str,
                   bundle_root: Path,
                   admission: set[str] | None = None,
                   approval_registry=None, approval_key=None
                   ) -> tuple[dict, int]:
    """Run the consumer against committed producer artifacts and return
    (acceptance_record, exit_code)."""
    record = {
        "schema_version": "authorization_acceptance.v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "producer": {
            "repo": str(producer_repo),
            "requested_ref": producer_ref,
            "commit": _git_commit(producer_repo, producer_ref),
        },
        "consumer": {
            "repo": str(consumer_repo),
            "commit": _git_commit(consumer_repo, "HEAD"),
        },
        "bundle": {
            "path": str(bundle_path),
            "expected_sha256": expected_bundle_sha256.lower(),
            "actual_sha256": "",
        },
        "schema_compatibility": "unknown",
        "evidence_classification": "unknown",
        "authorization_status": "review_only",
        "approval_trust_anchor": {
            "registry_configured": approval_registry is not None,
            "key_configured": approval_key is not None,
        },
        "counts": {},
        "integration_result": "failed",
        "errors": [],
    }
    if not bundle_path.is_file():
        record["errors"].append("bundle not found")
        return record, 2
    raw = bundle_path.read_bytes()
    record["bundle"]["actual_sha256"] = hashlib.sha256(raw).hexdigest()
    if record["bundle"]["actual_sha256"] != expected_bundle_sha256.lower():
        record["errors"].append("bundle sha256 mismatch")
        return record, 2
    try:
        envelope = json.loads(raw.decode("utf-8"))
    except Exception as exc:
        record["errors"].append(f"bundle unreadable: {exc}")
        return record, 2
    if isinstance(envelope, dict):
        record["schema_compatibility"] = (
            "compatible" if envelope.get("schema_version")
            == "scanner_reference_bundle.v1" else "incompatible")
        record["evidence_classification"] = (
            "review_only" if envelope.get("admitted_records") == 0
            and envelope.get("production_activation") is False
            else "not_review_only")
        # Pin the authorization-manifest digests carried inside the
        # bundle so the acceptance record binds the exact producer
        # authorization artifacts, not just the envelope.
        manifests = {}
        for artifact in envelope.get("artifacts") or []:
            kind = artifact.get("kind")
            if kind in ("authenticated_admission_manifest",
                        "quarantine_resolution_manifest"):
                manifests[kind] = {
                    "path": artifact.get("path"),
                    "sha256": artifact.get("sha256"),
                    "status": (envelope.get("adapters") or {})
                    .get(kind.replace("_manifest", ""), {})
                    .get("status"),
                }
        record["authorization_manifests"] = manifests

    records, report, errors = consume(
        bundle_path, expected_sha256=expected_bundle_sha256,
        bundle_root=bundle_root, admitted=admission,
        approval_registry=approval_registry, approval_key=approval_key)
    record["counts"] = {
        "artifacts_verified": report.get("artifacts_verified", 0),
        "security_master_accepted":
            report["adapters"].get("security_master", {}).get("records", 0),
        "security_master_rejected":
            len(errors),
        "corporate_action_candidates_reviewed":
            report["adapters"].get("corporate_actions", {})
            .get("candidates", 0),
        "corporate_actions_accepted_for_runtime": 0,
        "corporate_actions_rejected":
            report["adapters"].get("corporate_actions", {})
            .get("candidates", 0),
    }
    record["adapter_status"] = {
        name: (entry.get("status") if isinstance(entry, dict)
               else entry)
        for name, entry in report.get("adapters", {}).items()}
    if errors:
        record["errors"] = errors[:50]
        return record, 1
    record["integration_result"] = "passed"
    return record, 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--producer-repo", required=True, type=Path,
                        help="master-data repository checkout")
    parser.add_argument("--producer-ref", required=True,
                        help="producer commit SHA or ref to record")
    parser.add_argument("--consumer-repo", type=Path, default=Path("."),
                        help="scanner repository checkout (default: cwd)")
    parser.add_argument("--bundle", required=True, type=Path,
                        help="committed scanner_reference_bundle JSON")
    parser.add_argument("--expected-bundle-sha256", required=True)
    parser.add_argument("--bundle-root", required=True, type=Path,
                        help="root containing bundle artifact paths")
    parser.add_argument("--output", required=True, type=Path,
                        help="acceptance record JSON destination")
    parser.add_argument("--approval-authorities", type=Path,
                        help="p150.approval_authorities.v1 registry JSON")
    parser.add_argument("--approval-authorities-sha256",
                        help="trusted SHA-256 of the registry")
    parser.add_argument("--approval-key-file", type=Path,
                        help="HMAC approval key file outside the repo "
                             "(or NEPSE_APPROVAL_KEY env)")
    args = parser.parse_args(argv)

    if not _valid_sha256(args.expected_bundle_sha256):
        print("error: --expected-bundle-sha256 must be 64 lowercase hex",
              file=sys.stderr)
        return 2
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
    record, rc = run_acceptance(
        producer_repo=args.producer_repo,
        producer_ref=args.producer_ref,
        consumer_repo=args.consumer_repo,
        bundle_path=args.bundle,
        expected_bundle_sha256=args.expected_bundle_sha256,
        bundle_root=args.bundle_root,
        approval_registry=registry, approval_key=key)
    try:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        tmp = args.output.with_name(args.output.name
                                    + f".tmp-{os.getpid()}")
        tmp.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n")
        os.replace(tmp, args.output)
    except OSError as exc:
        print(f"error: acceptance record write failed: {exc}",
              file=sys.stderr)
        return 1
    print(json.dumps({k: record[k] for k in
                      ("integration_result", "schema_compatibility",
                       "evidence_classification", "authorization_status",
                       "counts")}, indent=2, sort_keys=True))
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
