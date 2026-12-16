"""Deterministic declared/locked CycloneDX 1.5 inventory; no network access."""
import argparse
import json
import re
from pathlib import Path
from urllib.parse import quote

def normalize(name):
    return re.sub(r"[-_.]+", "-", name).lower()

def read_lock(path):
    entries = {}
    for raw in path.read_text().splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        match = re.fullmatch(r"([\w.-]+)==([^\s;]+)", line)
        git = re.fullmatch(r"([\w.-]+) @ (git\+https://[^\s]+@([0-9a-f]{40}))", line)
        if not match and not git:
            raise ValueError("Unsupported lock entry: " + line)
        name = normalize((match or git)[1])
        if name in entries:
            raise ValueError("Duplicate lock entry: " + name)
        entries[name] = {"version": match[2] if match else None, "source": git[2] if git else None}
    if not entries:
        raise ValueError("Empty lock")
    return entries

def generate(root, installed=None):
    inventory = json.loads((root / "docs/dependency-governance/dependency-inventory.json").read_text())
    lock = read_lock(root / "backend/requirements-lock.txt")
    components = {}
    for row in inventory["components"]:
        eco, name = row["ecosystem"], row["name"]
        key = (eco, normalize(name) if eco == "pypi" else name)
        components[key] = row.copy()
    for name in lock:
        components.setdefault(("pypi", name), dict(name=name, ecosystem="pypi", direct=False, scope="backend-lock", manifest="backend/requirements-lock.txt", declared_requirement="", license="UNKNOWN"))
    metadata = {}
    if installed is not None:
        for item in installed["installed"]:
            m = item["metadata"]
            metadata[normalize(m["name"])] = m
    result = []
    for (eco, name), row in sorted(components.items()):
        locked = lock.get(name, {}) if eco == "pypi" else {}
        version = locked.get("version") or row.get("resolved_version")
        m = metadata.get(name, {}) if eco == "pypi" else {}
        if m and version and m.get("version") != version:
            raise ValueError("Installed version drift: " + name)
        if m and not version:
            version = m.get("version")
        ref = eco + ":" + name
        props = {"ecosystem":eco,"declared":row.get("declared_requirement",""),"direct":str(row["direct"]).lower(),"build-scope":row["scope"],"source":row["manifest"],"resolution": "installed" if m else "lock-declared" if version else "unresolved","license-evidence":m.get("license_expression") or m.get("license") or row.get("license") or "UNKNOWN"}
        if locked.get("source"):
            props["vcs-source"] = locked["source"]
            props["vcs-commit"] = locked["source"].rsplit("@",1)[-1]
        c = {"type":"container" if eco=="oci" else "library" if eco in ("pypi","npm") else "application","name":name,"bom-ref":ref,"properties":[{"name":"nepse:"+k,"value":str(v)} for k,v in sorted(props.items())]}
        if version:
            c["version"] = version
        if locked.get("source"):
            c["purl"] = "pkg:generic/"+quote(name,safe="/")+("@"+quote(version,safe="") if version else "")
        elif eco in ("pypi","npm"):
            c["purl"] = "pkg:"+eco+"/"+quote(name,safe="/")+("@"+quote(version,safe="") if version else "")
        result.append(c)
    return {"bomFormat":"CycloneDX","specVersion":"1.5","version":1,"metadata":{"component":{"type":"application","name":"NEPSE ELITE AI SCANNER PRO","bom-ref":"project"},"properties":[{"name":"nepse:coverage","value":"partial; lock declarations are not installed evidence; npm, OS and container graph unresolved"}]},"components":result,"dependencies":[{"ref":"project","dependsOn":sorted(c["bom-ref"] for c in result if any(p["name"]=="nepse:direct" and p["value"]=="true" for p in c["properties"]))}],"compositions":[{"aggregate":"incomplete"}]}

def validate(bom):
    if bom.get("bomFormat")!="CycloneDX" or bom.get("specVersion")!="1.5" or bom.get("version")!=1:
        raise ValueError("Unsupported SBOM envelope")
    refs=set()
    for c in bom["components"]:
        if not c.get("name") or not c.get("type") or not c.get("bom-ref") or c["bom-ref"] in refs:
            raise ValueError("Invalid or duplicate component")
        refs.add(c["bom-ref"])
    refs.add("project")
    for d in bom["dependencies"]:
        if d["ref"] not in refs or not set(d["dependsOn"]) <= refs:
            raise ValueError("Dangling dependency")
    if bom["compositions"] != [{"aggregate":"incomplete"}]:
        raise ValueError("Coverage must remain incomplete")
    return True

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--root",type=Path,default=Path("."))
    p.add_argument("--pip-inspect",type=Path)
    a=p.parse_args()
    bom=generate(a.root,json.loads(a.pip_inspect.read_text()) if a.pip_inspect else None)
    validate(bom)
    print(json.dumps(bom,sort_keys=True,indent=2))

if __name__=="__main__":
    main()
