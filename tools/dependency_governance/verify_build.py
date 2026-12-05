"""Read-only release gate. Existing unresolved defects are failures, not waivers."""
import argparse
import hashlib
import json
import re
import shlex
from pathlib import Path
from generate_sbom import read_lock, normalize

def digest_tree(root):
    result={}
    for p in sorted(root.rglob("*")):
        if p.is_symlink():
            raise ValueError("Symlink not supported: "+str(p))
        if p.is_file():
            result[p.relative_to(root).as_posix()]=hashlib.sha256(p.read_bytes()).hexdigest()
    return result

DOCKERFILES = ("Dockerfile", "Dockerfile.research", "backend/Dockerfile")
NPM_PROJECTS = ("frontend", "e2e")
HASH = re.compile(r"--hash=sha256:[0-9a-f]{64}")
EXACT = re.compile(r"([\w.-]+)==([^\s;]+)")
NPM_COMMAND = re.compile(r"(?<![\w.-])(?:npm(?:\.cmd)?|npx(?:\.cmd)?)(?=[\s\x22\x27]|$)")
NPM_UNLOCKED = re.compile(r"(?:^|[\s\x22\x27])(?:i|in|ins|inst|insta|instal|install|add|update|up|upgrade|exec|x|install-test|it)(?=[\s\x22\x27]|$)")
PIP_COMMAND = re.compile(r"(?:^|[\s\x22\x27/])(?:pip(?:3(?:\.\d+)?)?)((?:\s|[\x22\x27,])*install)\b")
DOCKER_INSTALL = ["--no-cache-dir", "--require-hashes", "--only-binary=:all:", "-r", "requirements-docker-lock.txt"]


def hashed_packages(path):
    entries = {}
    data = "\n".join(line for line in path.read_text().splitlines()
                     if line.strip() and not line.lstrip().startswith("#"))
    for line in data.replace("\\\n", " ").splitlines():
        pin, *hashes = line.split()
        match = EXACT.fullmatch(pin)
        if not match or not hashes or not all(HASH.fullmatch(item) for item in hashes):
            raise ValueError("Invalid Docker Python lock row: " + pin)
        name = normalize(match[1])
        if name in entries:
            raise ValueError("Duplicate Docker lock entry: " + name)
        entries[name] = match[2]
    if not entries:
        raise ValueError("Empty Docker Python lock")
    return entries


def check_npm_package(root, project):
    pkg = json.loads((root / project / "package.json").read_text())
    lock = json.loads((root / project / "package-lock.json").read_text())
    packages = lock["packages"]
    manifest = packages[""]
    errors = []
    if lock.get("lockfileVersion") != 3 or not len(packages) > 1:
        errors.append("Invalid npm lock format or empty resolution: " + project)
    for scope in ("dependencies", "devDependencies", "optionalDependencies", "peerDependencies"):
        if pkg.get(scope, {}) != manifest.get(scope, {}):
            errors.append("npm lock manifest drift: " + project + "/" + scope)
    for name, row in packages.items():
        if not name:
            continue
        if (not row.get("version")
                or not str(row.get("resolved", "")).startswith("https://registry.npmjs.org/")
                or not re.fullmatch(r"sha512-[A-Za-z0-9+/]+={0,2}", row.get("integrity", ""))):
            errors.append("Unbound npm lock entry: " + project + "/" + name)
    for script in pkg.get("scripts", {}).values():
        errors.extend(check_npm_commands(script, project + "/package.json"))
    return errors


def commands(text):
    content = "\n".join(line for line in text.splitlines()
                        if not line.lstrip().startswith("#"))
    return re.split(r"[;&|\n]+", re.sub(r"\\\n\s*", " ", content))


def check_npm_commands(text, path):
    errors = []
    for command in commands(text):
        for match in NPM_COMMAND.finditer(command):
            if match[0].startswith("npx") or NPM_UNLOCKED.search(command[match.end():]):
                errors.append("Unlocked npm command: " + path + ": " + command.strip())
                break
    return errors


def check_docker_installs(text, path):
    errors = []
    saw_lock = False
    for command in commands(text):
        if not PIP_COMMAND.search(command):
            continue
        normalized = command.strip()
        if normalized.upper().startswith("RUN "):
            normalized = normalized[4:].strip()
        try:
            args = json.loads(normalized) if normalized.startswith("[") else shlex.split(normalized, comments=True)
        except ValueError:
            args = []
        if (args[:4] == ["python", "-m", "pip", "install"]
                and args[4:] == DOCKER_INSTALL):
            saw_lock = True
        else:
            errors.append("Unlocked Docker Python install: " + path + ": " + command.strip())
    if not saw_lock:
        errors.append("Missing hash-locked Python install: " + path)
    return errors


def check(root):
    errors=[]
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
        docker_lock = hashed_packages(root / "backend/requirements-docker-lock.txt")
        if docker_lock != {name: row["version"] for name, row in lock.items()
                           if row["version"] is not None}:
            errors.append("Docker Python lock differs from the exact C208 registry pins")
    except (OSError, ValueError, UnboundLocalError) as e:
        errors.append(str(e))
    for project in NPM_PROJECTS:
        try:
            errors.extend(check_npm_package(root, project))
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
            errors.append("npm lock unavailable/invalid: " + project + ": " + str(e))
    for path in DOCKERFILES:
        p = root / path
        if not p.is_file():
            errors.append("Missing "+str(p.relative_to(root)))
            continue
        text = p.read_text()
        errors.extend(check_npm_commands(text, path))
        errors.extend(check_docker_installs(text, path))
        for line in text.splitlines():
            if re.match(r"^\s*FROM\s",line,re.I) and not re.search(r"@sha256:[0-9a-f]{64}(?:\s|$)",line):
                errors.append("Unpinned image: "+str(p.relative_to(root))+": "+line)
    for p in sorted((root/".github/workflows").glob("*.y*ml")):
        text = p.read_text()
        errors.extend(check_npm_commands(text, p.relative_to(root).as_posix()))
        for line in text.splitlines():
            m=re.match(r"^\s*(?:-\s*)?uses:\s*['\"]?([^\s'\"]+)",line)
            if m and not m[1].startswith("./") and not re.search(r"@[0-9a-f]{40}$",m[1]):
                errors.append("Unpinned action: "+str(p.relative_to(root))+": "+m[1])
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
    print(json.dumps({"pass":not errors,"errors":errors,"artifacts":hashes,"limitations":["Python dependency compatibility is verified by the actual isolated installation job","install check covers the three Dockerfiles and npm commands in workflows, Dockerfiles, and the two package manifests"]},sort_keys=True,indent=2))
    raise SystemExit(bool(errors))

if __name__=="__main__":
    main()
