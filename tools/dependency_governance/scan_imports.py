"""Static AST inventory; never execute inspected scripts."""
import argparse
import ast
import json
import sys
from pathlib import Path


def scan(root):
    root = Path(root)
    if not root.exists() or not root.is_dir():
        raise ValueError(f"Scan root must be an existing directory: {root}")
    paths = sorted(root.rglob("*.py"))
    local = {p.stem for p in paths} | {
        p.parent.name for p in paths if p.name == "__init__.py"
    }
    rows = []
    for path in paths:
        try:
            tree = ast.parse(path.read_bytes(), filename=str(path))
        except (SyntaxError, UnicodeError) as exc:
            rows.append({"path": path.relative_to(root).as_posix(), "error": str(exc)})
            continue
        imports = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imports.update((alias.name.split(".")[0], False) for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                imports.add(((node.module or "").split(".")[0], bool(node.level)))
        rows.append({
            "path": path.relative_to(root).as_posix(),
            "imports": [
                {
                    "name": name,
                    "classification": (
                        "local" if relative or name in local
                        else "stdlib" if name in sys.stdlib_module_names
                        else "external_or_unresolved"
                    ),
                }
                for name, relative in sorted(imports)
            ],
        })
    return {
        "files": rows,
        "python": sys.version.split()[0],
        "limitations": (
            "Static imports only; local basename matching is heuristic; "
            "dynamic imports and executable calls not covered."
        ),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    print(json.dumps(scan(parser.parse_args().root), sort_keys=True, indent=2))
