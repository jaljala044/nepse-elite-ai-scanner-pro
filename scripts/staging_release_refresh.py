#!/usr/bin/env python3
"""Offline staging refresh; never admits new canonical evidence.

Require an independently supplied manifest digest, a hash-bound CSV payload
and exact matches to the existing server-owned reviewed OHLCV manifest.
Stop the application before applying; restart to reload its in-memory state.
"""
import argparse
import fcntl
import csv
import hashlib
import io
import json
import os
import re
import sys
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from tempfile import NamedTemporaryFile
from contextlib import contextmanager

ROOT = Path(__file__).resolve().parents[1]
SUPPORTED_SCHEMA = {"nepse-release-manifest/1", "nepse-release-manifest/2"}
FIELDS = ("symbol", "date", "open", "high", "low", "close", "volume")
HEX = re.compile(r"[0-9a-f]{64}")
VERSION = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}")
SYMBOL = re.compile(r"[A-Z0-9._-]{1,20}")


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "duplicate JSON field")
        result[key] = value
    return result


def validate(path, expected_sha, reviewed, assess, quarantine_check, now):
    require(isinstance(expected_sha, str) and HEX.fullmatch(expected_sha),
            "independently approved manifest SHA-256 required")
    raw = path.read_bytes()
    require(digest(raw) == expected_sha, "manifest hash mismatch")
    m = json.loads(raw, object_pairs_hook=unique_object)
    require(isinstance(m, dict), "invalid manifest object")
    require(m.get("schema") in SUPPORTED_SCHEMA, "unsupported schema")
    require(isinstance(m.get("version"), str) and VERSION.fullmatch(m["version"]),
            "invalid release version")
    require(m.get("admission_state") == "admitted", "release not admitted")
    generated = datetime.fromisoformat(m["generated_at"].replace("Z", "+00:00"))
    require(generated.tzinfo is not None and generated <= now, "invalid release timestamp")
    ds = m.get("dataset_path") or m.get("dataset_file")
    require(isinstance(ds, str) and ds and not Path(ds).is_absolute(), "relative dataset path required")
    require(not (m.get("dataset_path") and m.get("dataset_file")
                 and m["dataset_path"] != m["dataset_file"]), "conflicting dataset paths")
    target = (path.parent / ds).resolve()
    require(target.is_relative_to(path.parent.resolve()) and target != path.resolve(),
            "dataset outside release directory")
    payload = target.read_bytes()
    require(isinstance(m.get("dataset_sha256"), str) and HEX.fullmatch(m["dataset_sha256"])
            and digest(payload) == m["dataset_sha256"], "dataset hash mismatch")
    entries = m.get("rows")
    require(isinstance(entries, list) and bool(entries), "empty release")
    declared = set()
    for entry in entries:
        require(isinstance(entry, dict) and entry.get("admission_state") == "admitted",
                "unadmitted release row")
        symbol, day = entry.get("symbol"), entry.get("date")
        require(isinstance(symbol, str) and SYMBOL.fullmatch(symbol), "invalid manifest symbol")
        require(isinstance(day, str) and date.fromisoformat(day).isoformat() == day,
                "invalid manifest date")
        key = (symbol, day)
        require(key not in declared, "duplicate manifest row")
        declared.add(key)
    reader = csv.DictReader(io.StringIO(payload.decode("utf-8-sig")), strict=True)
    require(reader.fieldnames is not None and len(reader.fieldnames) == len(FIELDS)
            and set(reader.fieldnames) == set(FIELDS), "invalid CSV columns")
    parsed, seen = {}, set()
    for r in reader:
        require(set(r) == set(FIELDS) and all(isinstance(v, str) for v in r.values()),
                "invalid CSV row")
        symbol, day = r["symbol"], r["date"]
        key = (symbol, day)
        require(key in declared and key not in seen, "unexpected or duplicate payload row")
        d = date.fromisoformat(day)
        require(d.isoformat() == day and d <= generated.date(), "invalid payload date")
        record = reviewed.get(key)
        require(record is not None and record.get("canonical_promotion_allowed") is True,
                "no server-owned canonical approval")
        from app.quarantine_guard import is_quarantined
        require(not is_quarantined(record), "quarantined reviewed record")
        row = {"date": d}
        for field in FIELDS[2:]:
            v = Decimal(r[field])
            require(v.is_finite() and Decimal(str(record.get(field))) == v,
                    "payload differs from reviewed evidence")
            if field == "volume":
                require(v >= 0 and v == v.to_integral_value() and v <= 2**63-1,
                        "invalid volume")
                row[field] = int(v)
            else:
                row[field] = float(v)
                require(Decimal(str(row[field])) == v, "price loses database precision")
        require(not assess(symbol, [row], generated.isoformat(), reviewed),
                "canonical eligibility failed")
        require(not quarantine_check(row, symbol), "quarantined row")
        parsed.setdefault(symbol, []).append(row)
        seen.add(key)
    require(seen == declared, "manifest/payload coverage mismatch")
    return m, parsed


@contextmanager
def _database_refresh_lock(directory):
    """Serialize all releases targeting the same database through readback."""
    lock_path = directory / ".staging-refresh.lock"
    fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)


def _release_receipt_directory():
    """Use a stable sidecar for the exact target database, not the manifest folder."""
    database = os.getenv("NEPSE_API_DATABASE")
    require(database, "explicit staging database required")
    target = Path(database).expanduser().resolve()
    directory = target.parent / (target.name + ".release-receipts")
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    return directory


def _bind_release_version(directory, version, expected_sha):
    """Durably pin version identity before any database write.

    This is deliberately a write-ahead binding: a failed import/readback keeps
    the version reserved for the original bytes. A retry with those bytes is
    safe; rebinding the version is never safe.
    """
    prefix = ".version-binding-" + version + "-"
    bindings = []
    for item in directory.iterdir():
        if item.name.startswith(".version-binding-" + version + "-") and item.name.endswith(".json"):
            try:
                prior = json.loads(item.read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                raise ValueError("existing release version binding is unreadable") from exc
            require(isinstance(prior, dict)
                    and prior.get("version") == version
                    and HEX.fullmatch(str(prior.get("sha256", ""))),
                    "existing release version binding is invalid")
            bindings.append(prior["sha256"])
    require(not bindings or all(value == expected_sha for value in bindings),
            "release version is already bound to a different manifest digest")
    binding = directory / (prefix + expected_sha + ".json")
    payload = json.dumps({"version": version, "sha256": expected_sha},
                         sort_keys=True, separators=(",", ":")).encode("utf-8")
    if binding.exists():
        require(binding.read_bytes() == payload, "existing release version binding differs")
        return
    temp = None
    try:
        with NamedTemporaryFile(mode="wb", dir=directory, delete=False) as stream:
            temp = Path(stream.name)
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        try:
            os.link(temp, binding)
        except FileExistsError:
            require(binding.read_bytes() == payload, "concurrent release version binding differs")
        dir_fd = os.open(directory, os.O_RDONLY)
        try:
            os.fsync(dir_fd)
        finally:
            os.close(dir_fd)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def _check_prior_release_receipts(directory, version, expected_sha):
    """Validate immutable write-ahead binding and any successful receipts."""
    _bind_release_version(directory, version, expected_sha)
    prefix = ".last-applied-" + version + "-"
    for receipt in directory.iterdir():
        name = receipt.name
        if not (name.startswith(prefix) and name.endswith(".json")
                and len(name) == len(prefix) + 64 + len(".json")):
            continue
        suffix = name[len(prefix):-len(".json")]
        if any(ch not in "0123456789abcdef" for ch in suffix):
            continue
        try:
            prior = json.loads(receipt.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise ValueError("existing release readback receipt is unreadable") from exc
        require(isinstance(prior, dict) and prior.get("status") == "readback_verified",
                "existing release readback receipt is invalid")
        require(prior.get("sha256") == expected_sha,
                "release version is already bound to a different manifest digest")


def apply_release(path, expected_sha, manifest, parsed, persist, connect, load_state):
    # A marker is a receipt, not proof that the current restored database contains
    # the release. Reapply through the digest-idempotent database writer and
    # perform readback on every invocation, including after backup restoration.
    directory = _release_receipt_directory()
    version = manifest["version"]
    marker = directory / (".last-applied-" + version + "-" + expected_sha + ".json")
    source = "reviewed-release:" + expected_sha
    count = sum(map(len, parsed.values()))
    expected_batch_id = "release:" + expected_sha

    with _database_refresh_lock(directory):
        _check_prior_release_receipts(directory, version, expected_sha)
        result = persist(source, parsed)
        require(result.get("batch_id") == expected_batch_id,
                "database returned an unexpected release batch identity")
        require(result.get("rows_accepted") == count,
                "database returned an unexpected accepted row count")

        con = connect()
        try:
            for symbol, rows in parsed.items():
                for row in rows:
                    actual = con.execute(
                        "SELECT open, high, low, close, volume FROM daily_ohlcv "
                        "WHERE symbol=? AND trading_date=?", [symbol, row["date"]]).fetchone()
                    require(actual == tuple(row[k] for k in FIELDS[2:]),
                            "database readback mismatch")
            batch = con.execute(
                "SELECT source_label, rows_accepted FROM ingestion_batches WHERE batch_id=?",
                [expected_batch_id]).fetchone()
            require(batch == (source, count), "batch readback mismatch")
        finally:
            con.close()

        state, _ = load_state()
        for symbol, rows in parsed.items():
            loaded = {r["date"]: r for r in state.get(symbol, [])}
            require(all(loaded.get(r["date"]) == r for r in rows),
                    "runtime readback mismatch")

        report = {"version": version, "sha256": expected_sha,
                  "dataset_sha256": manifest["dataset_sha256"], "rows": count,
                  "batch_id": expected_batch_id, "status": "readback_verified"}
        if marker.exists():
            try:
                prior = json.loads(marker.read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                raise ValueError("existing release readback receipt is unreadable") from exc
            require(prior == report, "existing release readback receipt differs from verified database")
            return report

        # Publish the immutable receipt only after physical and runtime readback.
        temp = None
        try:
            with NamedTemporaryFile(mode="w", dir=directory, delete=False, encoding="utf-8") as f:
                temp = Path(f.name)
                json.dump(report, f, sort_keys=True)
                f.flush()
                os.fsync(f.fileno())
            os.link(temp, marker)
        finally:
            if temp is not None:
                temp.unlink(missing_ok=True)
        return report


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", required=True, type=Path)
    ap.add_argument("--expected-manifest-sha256", default=os.getenv("RELEASE_MANIFEST_SHA256"))
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--require-quarantine", action="store_true",
                    help="Require pinned quarantine evidence even during dry-run.")
    ap.add_argument("--offline-confirmed", action="store_true")
    args = ap.parse_args()
    try:
        require(args.dry_run or args.offline_confirmed, "stop service and confirm offline operation")
        require(args.dry_run or os.getenv("NEPSE_API_DATABASE"), "explicit staging database required")
        sys.path.insert(0, str(ROOT / "backend"))
        from app.scanner_eligibility import REVIEWED_ROWS, assess
        from app.quarantine_guard import runtime_quarantine_keys, ledger_blocked
        keys = runtime_quarantine_keys(required=args.require_quarantine or not args.dry_run)
        manifest, parsed = validate(args.manifest, args.expected_manifest_sha256,
                                    REVIEWED_ROWS, assess,
                                    lambda row, symbol: ledger_blocked(row, keys, symbol),
                                    datetime.now(timezone.utc))
        if args.dry_run:
            print("DRY-RUN OK:", sum(map(len, parsed.values())), "reviewed rows; no database write")
            return 0
        from app.database import persist_reviewed_release, connect, load_state
        report = apply_release(args.manifest, args.expected_manifest_sha256,
                               manifest, parsed, persist_reviewed_release, connect, load_state)
        print("READBACK VERIFIED:", json.dumps(report, sort_keys=True))
        return 0
    except Exception as exc:
        print("REJECT:", str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
