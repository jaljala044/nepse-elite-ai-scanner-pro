"""Verify a VCS dependency is bound to an immutable source commit."""
import argparse
import json
import tomllib
from pathlib import Path

EXPECTED_SOURCE = "https://github.com/jaljala044/nepse-smc-data.git"
EXPECTED_NAME = "nepse-shared-validation"


def verify(lock_path: Path, source_root: Path, expected_commit: str) -> dict:
    if len(expected_commit) != 40 or any(c not in "0123456789abcdef" for c in expected_commit):
        raise ValueError("Expected a full lowercase Git commit SHA")
    vcs_lines = []
    for raw in lock_path.read_text().splitlines():
        line = raw.strip()
        if line and not line.startswith("#") and " @ git+" in line:
            vcs_lines.append(line)
    if len(vcs_lines) != 1:
        raise ValueError("Expected exactly one VCS requirement")
    parts = vcs_lines[0].split(" @ ", 1)
    if len(parts) != 2:
        raise ValueError("Malformed VCS requirement")
    name, source = parts
    prefix = "git+" + EXPECTED_SOURCE + "@"
    if name.lower().replace("_", "-").replace(".", "-") != EXPECTED_NAME:
        raise ValueError("Unexpected VCS package identity")
    if not source.startswith(prefix) or source.count("@") != 1:
        raise ValueError("VCS requirement must use the approved HTTPS repository and full commit")
    commit = source[len(prefix):]
    if len(commit) != 40 or any(c not in "0123456789abcdef" for c in commit):
        raise ValueError("VCS reference must be a full lowercase commit SHA")
    if commit != expected_commit:
        raise ValueError("VCS source or commit does not match the approved pin")
    try:
        project = tomllib.loads((source_root / "pyproject.toml").read_text())["project"]
    except (OSError, KeyError, tomllib.TOMLDecodeError) as exc:
        raise ValueError("VCS source pyproject is unavailable or malformed") from exc
    if project.get("name") != EXPECTED_NAME or project.get("version") != "0.1.0":
        raise ValueError("VCS source package metadata mismatch")
    license_data = project.get("license")
    license_text = license_data.get("text") if isinstance(license_data, dict) else license_data
    if license_text != "Proprietary project component":
        raise ValueError("VCS package license metadata changed; owner review required")
    license_file = any((source_root / n).is_file()
                       for n in ("LICENSE", "LICENSE.txt", "COPYING", "COPYING.txt"))
    return {
        "package_name": EXPECTED_NAME,
        "package_version": project["version"],
        "repository": EXPECTED_SOURCE,
        "commit": commit,
        "source": source,
        "license_metadata": license_text,
        "license_file_present": license_file,
        "license_status": "PROPRIETARY_METADATA_NO_LICENSE_FILE" if not license_file else "PROPRIETARY_METADATA_WITH_LICENSE_FILE",
        "verification": "PASS",
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("lock", type=Path)
    parser.add_argument("source_root", type=Path)
    parser.add_argument("--expected-commit", required=True)
    args = parser.parse_args()
    print(json.dumps(verify(args.lock, args.source_root, args.expected_commit),
                     sort_keys=True, indent=2))
