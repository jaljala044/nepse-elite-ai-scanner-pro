"""Deterministic static inventory of a pinned external Python repository."""
import argparse
import hashlib
import json
from pathlib import Path
from scan_imports import scan

EXCLUDED = {".git", ".venv", "venv", "__pycache__", "node_modules"}
MANIFEST_NAMES = {
    "requirements.txt", "pyproject.toml", "setup.py", "setup.cfg",
    "Pipfile", "Pipfile.lock", "poetry.lock", "uv.lock",
    "package.json", "package-lock.json", "npm-shrinkwrap.json",
    "pnpm-lock.yaml", "yarn.lock", "environment.yml", "environment.yaml",
    "conda.yml", "conda.yaml", "Dockerfile",
}


def inventory(root: Path, source_commit: str) -> dict:
    root = root.resolve()
    scanned = scan(root)
    rows = []
    external = set()
    errors = []
    for item in scanned["files"]:
        path = root / item["path"]
        raw = path.read_bytes()
        imports = item.get("imports", [])
        external.update(i["name"] for i in imports
                        if i["classification"] == "external_or_unresolved")
        if item.get("error"):
            errors.append({"path": item["path"], "error": item["error"]})
        rows.append({
            "path": item["path"],
            "sha256": hashlib.sha256(raw).hexdigest(),
            "imports": imports,
            "parse_error": item.get("error"),
        })
    manifests = []
    for path in sorted(root.rglob("*")):
        if not path.is_file() or any(part in EXCLUDED for part in path.parts):
            continue
        name = path.name
        if name in MANIFEST_NAMES or (
            name.startswith("requirements") and name.endswith(".txt")
        ) or (name.startswith("Dockerfile.") and name != "Dockerfile"):
            manifests.append(path.relative_to(root).as_posix())
    return {
        "schema": "nepse-master-data-static-dependency-inventory/1",
        "repository": "jaljala044/Nepse-master-data",
        "source_commit": source_commit,
        "python_file_count": len(rows),
        "python_files": rows,
        "dependency_manifests": sorted(set(manifests)),
        "external_or_unresolved_imports": sorted(external),
        "parse_errors": errors,
        "limitations": [
            "Static AST imports only; dynamic imports and runtime plugin loading are not covered.",
            "Local module classification uses the existing basename heuristic.",
            "No declared dependency manifest does not prove the repository is stdlib-only.",
            "Source inventory is pinned to the supplied Git commit and does not execute inspected code."
        ]
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("--source-commit", required=True)
    args = parser.parse_args()
    print(json.dumps(inventory(args.root, args.source_commit),
                     sort_keys=True, indent=2))
