"""Verify and atomically activate a runtime generation manifest (T09).

``runtime_generation_manifest.v1`` pins every runtime evidence artifact
by SHA-256. This tool:

- ``check``: validates the manifest (schema, digests, revocation,
  expiry) and verifies each listed artifact file on disk.
- ``activate``: runs the same verification, then atomically publishes
  ``active_generation.json`` (same-directory temp + ``os.replace``) so
  ops tooling can confirm which generation is live. A failed
  verification never disturbs the previous pointer — rollback is
  re-activating the prior manifest.
- ``status``: reports the currently active generation pointer.

Runtime enforcement is separate: set ``NEPSE_RUNTIME_GENERATION_JSON``
and ``NEPSE_RUNTIME_GENERATION_SHA256`` so ``app.runtime_generation``
rejects any tracked artifact whose digest is not in the manifest.

Usage (from ``backend/``)::

    python verify_runtime_generation.py check \
        --manifest /etc/nepse/generation.json \
        --expected-sha256 <64-hex>
    python verify_runtime_generation.py activate \
        --manifest /etc/nepse/generation.json \
        --expected-sha256 <64-hex> \
        --pointer /etc/nepse/active_generation.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from app import runtime_generation  # noqa: E402


def _sha256_file(path: Path) -> str | None:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None


def _verify_artifacts(manifest: dict) -> tuple[list[dict], list[str]]:
    """Verify every manifest artifact digest against the file on disk."""
    results = []
    errors = []
    for env_name in sorted(manifest.get("artifacts") or {}):
        entry = manifest["artifacts"][env_name]
        expected = str(entry.get("sha256", "")).lower()
        actual = _sha256_file(Path(str(entry.get("path", ""))))
        ok = actual == expected
        results.append({"env": env_name, "path": entry.get("path"),
                        "expected_sha256": expected,
                        "actual_sha256": actual, "verified": ok})
        if not ok:
            errors.append(f"{env_name}: artifact digest mismatch or "
                          f"unreadable ({entry.get('path')})")
    return results, errors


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


def _load_pointer(pointer: Path):
    try:
        doc = json.loads(pointer.read_text())
    except Exception:
        return None
    return doc if isinstance(doc, dict) else None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("check", "activate", "status"):
        p = sub.add_parser(name)
        p.add_argument("--manifest", type=Path)
        p.add_argument("--expected-sha256")
        p.add_argument("--pointer", type=Path,
                       default=Path("active_generation.json"))
    args = parser.parse_args(argv)

    if args.command == "status":
        doc = _load_pointer(args.pointer)
        print(json.dumps(doc if doc is not None else
                         {"status": "no_active_generation"}, indent=2,
                         sort_keys=True))
        return 0 if doc is not None else 1

    if not args.manifest or not args.expected_sha256:
        print("error: --manifest and --expected-sha256 are required",
              file=sys.stderr)
        return 2
    manifest, errors = runtime_generation.load_generation(
        args.manifest, args.expected_sha256)
    if manifest is None:
        print(json.dumps({"manifest_errors": errors}, indent=2))
        print("error: invalid generation manifest", file=sys.stderr)
        return 1
    artifact_results, artifact_errors = _verify_artifacts(manifest)
    report = {
        "generation_id": manifest.get("generation_id"),
        "manifest_sha256": hashlib.sha256(
            args.manifest.read_bytes()).hexdigest(),
        "artifacts_checked": len(artifact_results),
        "artifacts_verified": sum(1 for r in artifact_results if r["verified"]),
        "artifact_results": artifact_results,
        "errors": artifact_errors,
    }
    if artifact_errors:
        print(json.dumps(report, indent=2, sort_keys=True))
        print("error: generation artifacts failed verification",
              file=sys.stderr)
        return 1
    if args.command == "check":
        report["status"] = "verified"
        print(json.dumps(report, indent=2, sort_keys=True))
        return 0
    # activate: publish the pointer atomically only after full
    # verification; the previous pointer is preserved on any failure.
    pointer_doc = {
        "schema_version": "active_generation.v1",
        "generation_id": manifest.get("generation_id"),
        "manifest_sha256": report["manifest_sha256"],
        "activated_at": datetime.now(timezone.utc).isoformat(),
        "artifacts_verified": report["artifacts_verified"],
    }
    try:
        _atomic_write(args.pointer,
                      json.dumps(pointer_doc, indent=2, sort_keys=True)
                      + "\n")
    except OSError as exc:
        print(f"error: activation pointer publish failed: {exc}",
              file=sys.stderr)
        return 1
    report["status"] = "activated"
    report["pointer"] = str(args.pointer)
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
