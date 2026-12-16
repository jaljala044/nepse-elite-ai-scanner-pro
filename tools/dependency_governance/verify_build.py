"""Read-only release gate. Existing unresolved defects are failures, not waivers."""
import argparse
import hashlib
import json
import re
from pathlib import Path
from generate_sbom import read_lock, normalize
import yaml

def digest_tree(root):
    root=Path(root)
    if not root.exists() or not root.is_dir():
        raise ValueError("Artifact root must be an existing directory: "+str(root))
    result={}
    for p in sorted(root.rglob("*")):
        if p.is_symlink():
            raise ValueError("Symlink not supported: "+str(p))
        if p.is_file():
            result[p.relative_to(root).as_posix()]=hashlib.sha256(p.read_bytes()).hexdigest()
    return result

def check(root):
    root=Path(root)
    errors=[]
    if not root.exists() or not root.is_dir():
        return ["Repository root must be an existing directory: "+str(root)]
    try:
        lock=read_lock(root/"backend/requirements-lock.txt")
        for line in (root/"backend/requirements.txt").read_text().splitlines():
            line=line.strip()
            if not line or line.startswith("#"):
                continue
            match=re.match(r"([\w.-]+)(?:\[[^\]]+\])?(.*)",line)
            if not match:
                errors.append("Unsupported requirement: "+line)
                continue
            name=normalize(match[1])
            if name not in lock:
                errors.append("Missing lock entry: "+name)
            elif match[2].startswith("==") and lock[name]["version"]!=match[2][2:]:
                errors.append("Exact pin drift: "+name)
    except (OSError,ValueError) as e:
        errors.append(str(e))
    try:
        pkg=json.loads((root/"frontend/package.json").read_text())
        npm=json.loads((root/"frontend/package-lock.json").read_text())
        locked=npm["packages"][""]
        for scope in ("dependencies","devDependencies"):
            if pkg.get(scope,{})!=locked.get(scope,{}):
                errors.append("npm lock manifest drift: "+scope)
    except (OSError,ValueError,KeyError) as e:
        errors.append("npm lock unavailable/invalid: "+str(e))
    for p in [root/"Dockerfile",root/"Dockerfile.research",root/"backend/Dockerfile"]:
        if not p.is_file():
            errors.append("Missing "+str(p.relative_to(root)))
            continue
        for line in p.read_text().splitlines():
            if re.match(r"^\s*FROM\s",line,re.I) and not re.search(r"@sha256:[0-9a-f]{64}(?:\s|$)",line):
                errors.append("Unpinned image: "+str(p.relative_to(root))+": "+line)
    action_files = sorted(set((root/".github/workflows").glob("*.yml")) |
                          set((root/".github/workflows").glob("*.yaml")) |
                          set((root/".github/actions").rglob("*.yml")) |
                          set((root/".github/actions").rglob("*.yaml")))
    def action_uses(node):
        if isinstance(node, dict):
            for key, value in node.items():
                if key == "uses":
                    yield value
                yield from action_uses(value)
        elif isinstance(node, list):
            for value in node:
                yield from action_uses(value)
    for path in action_files:
        try:
            documents = list(yaml.safe_load_all(path.read_text(encoding="utf-8")))
        except (OSError, yaml.YAMLError) as exc:
            errors.append("Invalid workflow/action YAML: "+str(path.relative_to(root))+": "+str(exc))
            continue
        for document in documents:
            for reference in action_uses(document):
                if not isinstance(reference, str):
                    errors.append("Invalid action reference: "+str(path.relative_to(root)))
                elif reference.startswith("./"):
                    continue
                elif not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+(?:/[^@\\s]+)?@[0-9a-f]{40}", reference):
                    errors.append("Unpinned action: "+str(path.relative_to(root))+": "+reference)
    return errors

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--root",type=Path,default=Path("."))
    p.add_argument("--artifacts",type=Path)
    p.add_argument("--expected",type=Path)
    p.add_argument("--compare",type=Path)
    a=p.parse_args()
    errors=check(a.root)
    hashes=digest_tree(a.artifacts) if a.artifacts else None
    if a.expected and (hashes is None or hashes!=json.loads(a.expected.read_text())):
        errors.append("Artifact digest mismatch")
    if a.compare and (hashes is None or hashes!=digest_tree(a.compare)):
        errors.append("Repeated build digest mismatch")
    print(json.dumps({"pass":not errors,"errors":errors,"artifacts":hashes,"limitations":["PEP 440 range validation and installed graph require resolved environment","no container byte reproducibility claim"]},sort_keys=True,indent=2))
    raise SystemExit(bool(errors))

if __name__=="__main__":
    main()
