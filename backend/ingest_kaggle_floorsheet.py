"""Safely stage authorized Kaggle or owner-supplied NEPSE floorsheet ZIPs.

Raw archives remain at their source location. Extracted evidence is published
under an immutable, content-addressed directory with its matching manifest.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

DATASET = "qramkrishna/nepal-stock-exchange-data"
REPO_ROOT = Path(__file__).resolve().parents[1]
STAGING = REPO_ROOT / "data" / "raw" / "kaggle"
OWNER_VOLUME = Path("/Volumes/Untitled 2")
OWNER_ARCHIVE = OWNER_VOLUME / "Evidence proof " / "Desktop"
KAGGLE_ARCHIVE_DIR = "kaggle-qramkrishna-nepal-stock-exchange-data"
MAX_ARCHIVE_BYTES = 2 * 1024 * 1024 * 1024
MAX_TOTAL_UNCOMPRESSED = 5 * 1024 * 1024 * 1024
MAX_MEMBER_BYTES = 512 * 1024 * 1024
MAX_FILES = 2500
ALLOWED_SUFFIXES = {".csv", ".txt", ".json"}


def safe_member_path(name: str) -> Path:
    if "\\" in name or "\x00" in name:
        raise ValueError(f"Unsafe archive member path: {name!r}")
    pure = PurePosixPath(name)
    if pure.is_absolute() or not pure.parts or any(
        part in ("", ".", "..") for part in pure.parts
    ):
        raise ValueError(f"Unsafe archive member path: {name!r}")
    return Path(*pure.parts)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def inspect_csv(path: Path) -> dict:
    try:
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.reader(handle)
            header = next(reader, [])
            sample_rows = sum(1 for _ in zip(range(3), reader))
        return {"header": header, "sample_rows": sample_rows}
    except Exception as exc:
        return {"inspection_error": f"{type(exc).__name__}: {exc}"}


def owner_archive_ready() -> bool:
    try:
        return (
            os.path.ismount(OWNER_VOLUME)
            and OWNER_VOLUME.resolve(strict=True) == OWNER_VOLUME
            and OWNER_ARCHIVE.resolve(strict=True) == OWNER_ARCHIVE
            and OWNER_ARCHIVE.is_dir()
            and os.access(OWNER_ARCHIVE, os.W_OK)
            and OWNER_ARCHIVE.stat().st_dev == OWNER_VOLUME.stat().st_dev
        )
    except OSError:
        return False


def _extract_to_private_directory(archive: Path, archive_sha256: str,
                                  downloaded: bool) -> tuple[Path, dict]:
    STAGING.mkdir(parents=True, exist_ok=True)
    final_dir = STAGING / "qramkrishna_nepal_stock_exchange_data" / archive_sha256
    final_dir.parent.mkdir(parents=True, exist_ok=True)
    if final_dir.exists():
        raise FileExistsError(
            f"Content-addressed staging already exists; refusing to modify it: {final_dir}"
        )

    temp_dir = Path(tempfile.mkdtemp(prefix=".floorsheet-stage-", dir=final_dir.parent))
    try:
        files = []
        total_size = 0
        seen_paths: set[str] = set()
        with zipfile.ZipFile(archive) as bundle:
            members = [member for member in bundle.infolist() if not member.is_dir()]
            if len(members) > MAX_FILES:
                raise ValueError(f"Archive has too many files: {len(members)}")
            for member in members:
                relative = safe_member_path(member.filename)
                normalized = relative.as_posix().casefold()
                if normalized in seen_paths:
                    raise ValueError(f"Duplicate archive member path: {member.filename!r}")
                seen_paths.add(normalized)
                mode = member.external_attr >> 16
                if stat.S_ISLNK(mode):
                    raise ValueError(f"Symbolic links are not allowed: {member.filename!r}")
                if member.file_size > MAX_MEMBER_BYTES:
                    raise ValueError(f"Archive member exceeds size limit: {member.filename}")
                total_size += member.file_size
                if total_size > MAX_TOTAL_UNCOMPRESSED:
                    raise ValueError("Archive exceeds total uncompressed size limit")
                if relative.suffix.lower() not in ALLOWED_SUFFIXES:
                    continue

                destination = temp_dir / relative
                destination.parent.mkdir(parents=True, exist_ok=True)
                with bundle.open(member) as source, destination.open("xb") as target:
                    shutil.copyfileobj(source, target)
                record = {
                    "path": str((final_dir / relative).relative_to(REPO_ROOT)),
                    "bytes": destination.stat().st_size,
                    "sha256": sha256_file(destination),
                    "format": relative.suffix.lower(),
                }
                if relative.suffix.lower() == ".csv":
                    record.update(inspect_csv(destination))
                files.append(record)

        if not files:
            raise ValueError("Archive contains no supported CSV, TXT or JSON files")

        now = datetime.now(timezone.utc).isoformat()
        manifest = {
            "source_type": "kaggle_dataset" if downloaded else "owner_supplied_archive",
            "dataset": DATASET if downloaded else None,
            "source_identity": DATASET if downloaded else "owner_supplied_unverified",
            "downloaded_at_utc": now if downloaded else None,
            "staged_at_utc": now,
            "archive_sha256": archive_sha256,
            "archive_bytes": archive.stat().st_size,
            "files_extracted": len(files),
            "files": files,
            "coverage_note": (
                "The Kaggle dataset listing describes historical floorsheet records "
                "through 2019-10-10. Validate actual per-file dates before combining "
                "with other sources."
            ) if downloaded else (
                "Owner-supplied archive; publisher and dataset identity are unverified. "
                "Do not attribute it to Kaggle without independent provenance."
            ),
            "status": "raw_staged_schema_inspection_required",
        }
        (temp_dir / "manifest.json").write_text(
            json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
        )
        # Same-filesystem rename publishes the complete immutable directory at once.
        os.rename(temp_dir, final_dir)
        return final_dir, manifest
    except Exception:
        shutil.rmtree(temp_dir, ignore_errors=True)
        raise


def run() -> int:
    parser = argparse.ArgumentParser(
        description="Archive and safely stage NEPSE historical floorsheet ZIP evidence"
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--confirm-download", action="store_true",
        help="Download the identified Kaggle dataset to the mounted owner archive",
    )
    mode.add_argument(
        "--archive", type=Path,
        help="Stage an existing authorized ZIP without network access",
    )
    args = parser.parse_args()

    downloaded = args.confirm_download
    if args.archive is not None:
        archive = args.archive
        if not archive.is_file() or archive.is_symlink() or archive.suffix.lower() != ".zip":
            parser.error("--archive must identify an existing non-symlink ZIP")
    else:
        if not owner_archive_ready():
            print("Owner evidence archive is not mounted; no download attempted.", file=sys.stderr)
            return 2
        if shutil.which("kaggle") is None:
            print("Kaggle CLI not found. Install it and configure your Kaggle account locally.", file=sys.stderr)
            return 2
        work = OWNER_ARCHIVE / KAGGLE_ARCHIVE_DIR
        try:
            work.mkdir(exist_ok=False)
        except FileExistsError:
            print("Kaggle archive directory already exists; inspect it and use --archive.", file=sys.stderr)
            return 2
        completed = subprocess.run(
            ["kaggle", "datasets", "download", "-d", DATASET, "-p", str(work)],
            check=False,
        )
        if completed.returncode != 0:
            print("Kaggle CLI download failed. Inspect the archive directory; no fallback used.", file=sys.stderr)
            return completed.returncode
        if not owner_archive_ready():
            print("Owner archive is no longer mounted; no staging attempted.", file=sys.stderr)
            return 2
        archives = sorted(
            path for path in work.glob("*.zip")
            if path.is_file() and not path.is_symlink()
        )
        if len(archives) != 1:
            print("Expected exactly one ZIP in the designated archive directory.", file=sys.stderr)
            return 3
        archive = archives[0]

    if archive.stat().st_size > MAX_ARCHIVE_BYTES:
        print(f"Archive exceeds {MAX_ARCHIVE_BYTES} byte safety limit.", file=sys.stderr)
        return 4

    archive_sha256 = sha256_file(archive)
    final_dir, manifest = _extract_to_private_directory(
        archive, archive_sha256, downloaded
    )
    print(json.dumps({
        "source_type": manifest["source_type"],
        "archive_sha256": archive_sha256,
        "files_extracted": manifest["files_extracted"],
        "manifest": str((final_dir / "manifest.json").relative_to(REPO_ROOT)),
        "note": "Immutable local staging only; raw archive is not committed to GitHub.",
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
