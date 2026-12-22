"""Hash the application and installed Python files in a disposable build image."""
import hashlib
import json
from pathlib import Path
import sys
import sysconfig


def manifest(roots):
    result = {}
    for root in roots:
        if not root.is_dir():
            raise ValueError(f"Missing image evidence path: {root}")
        for path in sorted(root.rglob("*")):
            if "__pycache__" in path.parts or path.suffix == ".pyc":
                continue
            if path.is_symlink():
                result[str(path)] = {"link": str(path.readlink())}
            elif path.is_file():
                with path.open("rb") as stream:
                    digest = hashlib.file_digest(stream, "sha256").hexdigest()
                result[str(path)] = {"sha256": digest, "mode": path.stat().st_mode & 0o777}
    return result


if __name__ == "__main__":
    roots = [Path(sysconfig.get_path("purelib")), *(Path(value) for value in sys.argv[1:])]
    print(json.dumps(manifest(roots), sort_keys=True))
