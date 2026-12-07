"""Marker-aware graph from scoped installed metadata, not a live installation claim."""
import json
from pathlib import Path
from packaging.requirements import Requirement
from packaging.utils import canonicalize_name
from generate_sbom import read_lock

ENV = {"implementation_name":"cpython","implementation_version":"3.12.0",
       "os_name":"posix","platform_machine":"x86_64","platform_release":"",
       "platform_system":"Linux","platform_version":"","python_full_version":"3.12.0",
       "platform_python_implementation":"CPython","python_version":"3.12",
       "sys_platform":"linux"}

def graph(rows, declarations, env=None):
    env = dict(ENV if env is None else env)
    packages = {}
    for row in rows:
        name = canonicalize_name(row["name"])
        if name in packages:
            raise ValueError("Duplicate installed identity: "+name)
        packages[name] = row
    edges = {}
    extras = {}
    queue = []
    inactive = set()
    def require(req, parent):
        name = canonicalize_name(req.name)
        if name not in packages:
            raise ValueError("Missing dependency: "+name)
        if req.url:
            raise ValueError("Direct URL needs separate provenance: "+name)
        if req.specifier and not req.specifier.contains(packages[name]["version"], prereleases=True):
            raise ValueError("Version mismatch: "+str(req))
        edges.setdefault(parent,set()).add(name)
        if name not in extras or not req.extras <= extras[name]:
            extras.setdefault(name,set()).update(req.extras)
            queue.append(name)
    for raw in declarations:
        req = Requirement(raw)
        if req.marker is None or req.marker.evaluate({**env,"extra":""}):
            require(req,"root")
    while queue:
        name = queue.pop()
        edges.setdefault(name,set())
        for raw in packages[name]["requires"]:
            req = Requirement(raw)
            if req.marker is None or any(req.marker.evaluate({**env,"extra":e}) for e in extras[name]|{""}):
                require(req,name)
                inactive.discard((name,raw))
            else:
                inactive.add((name,raw))
    return {"edges":{k:sorted(v) for k,v in sorted(edges.items())},
            "selected_extras":{k:sorted(v) for k,v in sorted(extras.items())},
            "inactive_requirements":[list(v) for v in sorted(inactive)],
            "unreachable_installed":sorted(set(packages)-set(extras))}

def build(root):
    evidence=json.loads((root/"docs/dependency-governance/c208-python-npm-metadata.json").read_text())
    declarations=[s.strip() for s in (root/"backend/requirements.txt").read_text().splitlines() if s.strip() and not s.lstrip().startswith("#")]
    locked=read_lock(root/"backend/requirements-lock.txt")
    rows=evidence["python"]
    versions={canonicalize_name(p["name"]):p["version"] for p in rows}
    for name,entry in locked.items():
        if entry["version"] and versions.get(name)!=entry["version"]:
            raise ValueError("Lock drift: "+name)
    result=graph(rows,declarations)
    components=[{"type":"library","name":canonicalize_name(p["name"]),"version":p["version"],
                 "bom-ref":"pypi:"+canonicalize_name(p["name"]),
                 "properties":[{"name":"nepse:license-evidence","value":p["license"]},
                               {"name":"nepse:scope","value":"runtime" if canonicalize_name(p["name"]) in result["selected_extras"] else "tooling-or-unreachable"}]} for p in rows]
    def ref(n): return "root" if n=="root" else "pypi:"+n
    dependencies=[{"ref":ref(k),"dependsOn":[ref(v) for v in vals]} for k,vals in result["edges"].items()]
    components.extend(evidence["npm"]["components"])
    dependencies.extend(evidence["npm"]["dependencies"])
    return {"bomFormat":"CycloneDX","specVersion":"1.5","version":1,
            "metadata":{"component":{"type":"application","name":"NEPSE scoped dependency evidence","bom-ref":"root"},
                        "properties":[{"name":"nepse:source-commit","value":evidence["source_commit"]},
                                      {"name":"nepse:source-job","value":str(evidence["source_job"])},
                                      {"name":"nepse:marker-profile","value":json.dumps(ENV,sort_keys=True)},
                                      {"name":"nepse:inactive-requirements","value":json.dumps(result["inactive_requirements"])},
                                      {"name":"nepse:limitations","value":"PR #589 metadata; modeled Linux CPython 3.12 x86_64 graph; no exact-head installation, native ARM64, Debian edges or VCS package verification claimed"}]},
            "components":sorted(components,key=lambda c:c["bom-ref"]),
            "dependencies":sorted(dependencies,key=lambda d:d["ref"]),
            "compositions":[{"aggregate":"incomplete"}]}

if __name__=="__main__":
    print(json.dumps(build(Path(".")),sort_keys=True,indent=2))
