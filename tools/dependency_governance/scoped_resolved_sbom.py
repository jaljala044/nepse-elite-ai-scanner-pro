"""Marker-aware graph from scoped installed metadata, not a live installation claim."""
import json
import base64
import re
from importlib import metadata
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

def validate_npm(root, evidence):
    expected = {}
    edges = {}
    roots = []
    for scope in ("frontend","e2e"):
        lock = json.loads((root/scope/"package-lock.json").read_text())
        manifest = json.loads((root/scope/"package.json").read_text())
        packages = lock["packages"]
        for kind in ("dependencies","devDependencies"):
            if manifest.get(kind,{}) != packages[""].get(kind,{}):
                raise ValueError("npm manifest drift: "+scope)
            roots.extend("npm:"+scope+":node_modules/"+n for n in manifest.get(kind,{}))
        for name,p in packages.items():
            if not name:
                continue
            ref="npm:"+scope+":"+name
            integrity=p["integrity"]
            if not integrity.startswith("sha512-") or not p["resolved"].startswith("https://registry.npmjs.org/"):
                raise ValueError("Unsupported npm provenance: "+ref)
            digest=base64.b64decode(integrity[7:],validate=True)
            if len(digest)!=64:
                raise ValueError("Invalid npm digest: "+ref)
            expected[ref]=(p["version"],digest.hex())
            edges[ref]=sorted("npm:"+scope+":node_modules/"+n for n in p.get("dependencies",{}))
    actual={}
    for c in evidence["components"]:
        ref=c["bom-ref"]
        if ref in actual:
            raise ValueError("Duplicate npm identity")
        hashes=c["hashes"]
        if len(hashes)!=1 or hashes[0]["alg"]!="SHA-512":
            raise ValueError("Invalid npm hash evidence")
        actual[ref]=(c["version"],hashes[0]["content"])
    actual_edges={}
    for edge in evidence["dependencies"]:
        if edge["ref"] in actual_edges:
            raise ValueError("Duplicate npm edge")
        actual_edges[edge["ref"]]=sorted(edge["dependsOn"])
    if expected!=actual or edges!=actual_edges:
        raise ValueError("npm lock/metadata graph drift")
    return sorted(set(roots))

def validate_bom(bom):
    refs=[bom["metadata"]["component"]["bom-ref"]]+[c["bom-ref"] for c in bom["components"]]
    if len(refs)!=len(set(refs)):
        raise ValueError("Duplicate BOM reference")
    seen=set()
    for d in bom["dependencies"]:
        if d["ref"] in seen or d["ref"] not in refs or not set(d["dependsOn"])<=set(refs):
            raise ValueError("Duplicate or dangling dependency")
        if len(d["dependsOn"])!=len(set(d["dependsOn"])):
            raise ValueError("Duplicate dependency target")
        seen.add(d["ref"])
    if "root" not in seen or bom["compositions"]!=[{"aggregate":"incomplete"}]:
        raise ValueError("Missing root or coverage declaration")
    return bom

def verify_installed(rows):
    for p in rows:
        dist=metadata.distribution(p["name"])
        if dist.version!=p["version"] or sorted(dist.requires or [])!=sorted(p["requires"]):
            raise ValueError("Installed metadata drift: "+p["name"])

def validate_capture_metadata(evidence, capture):
    if capture.get("schema") != "nepse-dependency-metadata-capture-provenance/1":
        raise ValueError("Unsupported metadata capture provenance schema")
    expected = {
        "source_commit": capture.get("checkout_commit"),
        "source_pr": capture.get("source_pr"),
        "source_pr_head": capture.get("source_pr_head"),
        "source_checkout_ref": capture.get("checkout_ref"),
        "source_job": capture.get("source_job"),
    }
    for key, value in expected.items():
        if value is None or evidence.get(key) != value:
            raise ValueError("Metadata capture provenance mismatch: " + key)
    return capture

def build(root, check_installed=False, vcs_report=None):
    evidence=json.loads((root/"docs/dependency-governance/c208-python-npm-metadata.json").read_text())
    capture=json.loads((root/"docs/dependency-governance/c208-metadata-capture-provenance.json").read_text())
    validate_capture_metadata(evidence, capture)
    declarations=[s.strip() for s in (root/"backend/requirements.txt").read_text().splitlines() if s.strip() and not s.lstrip().startswith("#")]
    locked=read_lock(root/"backend/requirements-lock.txt")
    rows=evidence["python"]
    versions={canonicalize_name(p["name"]):p["version"] for p in rows}
    for name,entry in locked.items():
        if entry["version"] and versions.get(name)!=entry["version"]:
            raise ValueError("Lock drift: "+name)
    if check_installed:
        verify_installed(rows)
    npm_roots=validate_npm(root,evidence["npm"])
    result=graph(rows,declarations)
    declared_vcs=json.loads((root/"docs/dependency-governance/vcs-provenance.json").read_text())
    vcs_evidence = vcs_report or declared_vcs
    if vcs_report is not None:
        for key in ("package_name", "package_version", "repository", "commit",
                    "source", "license_metadata", "license_file_present"):
            if vcs_report.get(key) != declared_vcs.get(key):
                raise ValueError("Verified VCS report disagrees with declaration: " + key)
        if vcs_report.get("verification") != "PASS":
            raise ValueError("VCS checkout verification is not PASS")
    vcs_entries=[(name,entry) for name,entry in locked.items() if entry.get("source")]
    if len(vcs_entries)!=1:
        raise ValueError("Expected exactly one pinned VCS dependency")
    vcs_name,vcs_lock=vcs_entries[0]
    vcs_source=vcs_lock["source"]
    vcs_prefix="git+https://github.com/jaljala044/nepse-smc-data.git@"
    if (vcs_name!=canonicalize_name(vcs_evidence["package_name"])
            or not vcs_source.startswith(vcs_prefix)
            or vcs_source.count("@")!=1
            or vcs_source[len(vcs_prefix):]!=vcs_evidence["commit"]
            or vcs_source!=vcs_evidence["source"]):
        raise ValueError("VCS lock/provenance mismatch")
    if vcs_name in versions:
        raise ValueError("VCS dependency duplicated in PyPI metadata")
    result["edges"].setdefault("root",[]).append(vcs_name)
    result["edges"]["root"]=sorted(set(result["edges"]["root"]))
    result["edges"][vcs_name]=[]
    components=[{"type":"library","name":canonicalize_name(p["name"]),"version":p["version"],
                 "bom-ref":"pypi:"+canonicalize_name(p["name"]),
                 "properties":[{"name":"nepse:license-evidence","value":p["license"]},
                               {"name":"nepse:scope","value":"runtime" if canonicalize_name(p["name"]) in result["selected_extras"] else "tooling-or-unreachable"}]} for p in rows]
    components.append({
        "type":"library","name":vcs_name,"version":vcs_evidence["package_version"],
        "bom-ref":"pypi:"+vcs_name,
        "purl":"pkg:generic/"+vcs_name+"@"+vcs_evidence["package_version"],
        "properties":[
            {"name":"nepse:license-evidence","value":vcs_evidence["license_metadata"]},
            {"name":"nepse:scope","value":"ci-backend-validation"},
            {"name":"nepse:vcs-source","value":vcs_source},
            {"name":"nepse:vcs-commit","value":vcs_evidence["commit"]},
            {"name":"nepse:provenance-status","value":(
                "exact-commit-and-pyproject-verified" if vcs_report is not None
                else "declared-pending-independent-verification"
            )}
        ]
    })
    def ref(n): return "root" if n=="root" else "pypi:"+n
    dependencies=[{"ref":ref(k),"dependsOn":[ref(v) for v in vals]} for k,vals in result["edges"].items()]
    next(d for d in dependencies if d["ref"]=="root")["dependsOn"].extend(npm_roots)
    components.extend(evidence["npm"]["components"])
    dependencies.extend(evidence["npm"]["dependencies"])
    return validate_bom({"bomFormat":"CycloneDX","specVersion":"1.5","version":1,
            "metadata":{"component":{"type":"application","name":"NEPSE scoped dependency evidence","bom-ref":"root"},
                        "properties":[{"name":"nepse:source-commit","value":capture["checkout_commit"]},
                                      {"name":"nepse:source-pr-head","value":capture["source_pr_head"]},
                                      {"name":"nepse:source-checkout-ref","value":capture["checkout_ref"]},
                                      {"name":"nepse:source-job","value":str(capture["source_job"])},
                                      {"name":"nepse:marker-profile","value":json.dumps(ENV,sort_keys=True)},
                                      {"name":"nepse:inactive-requirements","value":json.dumps(result["inactive_requirements"])},
                                      {"name":"nepse:limitations","value":"PR #589 metadata; modeled Linux CPython 3.12 x86_64 graph; no native ARM64 or Debian OS-package edges claimed; VCS source is pinned to an exact commit and separately verified"}]},
            "components":sorted(components,key=lambda c:c["bom-ref"]),
            "dependencies":sorted(dependencies,key=lambda d:d["ref"]),
            "compositions":[{"aggregate":"incomplete"}]})

if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument("--verify-installed",action="store_true")
    parser.add_argument("--vcs-report",type=Path)
    args=parser.parse_args()
    report=json.loads(args.vcs_report.read_text()) if args.vcs_report else None
    print(json.dumps(build(Path("."),args.verify_installed,report),sort_keys=True,indent=2))
