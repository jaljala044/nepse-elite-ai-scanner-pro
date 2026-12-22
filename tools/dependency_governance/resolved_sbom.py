"""Build scope-separated CycloneDX inventory from captured hosted evidence."""
import argparse
import json
from pathlib import Path
from generate_sbom import normalize

def build(evidence, scope):
    data=evidence[scope]
    components=[]
    edges=[]
    for p in data["python"]:
        name=normalize(p["name"])
        ref="pypi:"+name
        props=[{"name":"nepse:license-evidence","value":p.get("license_expression") or p.get("license") or "UNKNOWN"}]
        props.extend({"name":"nepse:metadata-file-sha256:"+f["path"],"value":f["sha256"]} for f in p["metadata_files"])
        props.extend({"name":"nepse:requires-dist","value":v} for v in p["requires"])
        components.append({"type":"library","name":name,"version":p["version"],"bom-ref":ref,"properties":props})
    for p in data.get("os_packages") or []:
        components.append({"type":"library","name":p["Package"],"version":p["Version"],"bom-ref":"deb:"+p["Package"]+":"+p["Architecture"],"properties":[{"name":"nepse:architecture","value":p["Architecture"]},{"name":"nepse:license-evidence","value":"UNKNOWN"}]})
    if data.get("npm"):
        components.extend(data["npm"]["components"])
        edges.extend(data["npm"]["dependencies"])
    refs=[c["bom-ref"] for c in components]
    if len(refs)!=len(set(refs)):
        raise ValueError("Duplicate component identity")
    for e in edges:
        if e["ref"] not in refs or not set(e["dependsOn"])<=set(refs):
            raise ValueError("Dangling dependency")
    return {"bomFormat":"CycloneDX","specVersion":"1.5","version":1,"metadata":{"component":{"type":"application","name":"NEPSE "+scope,"bom-ref":"root"},"properties":[{"name":"nepse:source-job","value":str(data["job"])},{"name":"nepse:reported-source-sha256","value":data["reported_sha256"]},{"name":"nepse:limitations","value":"Incomplete: Python requires-dist not evaluated; Debian dependency edges/licenses, browser binaries and build-only layers unresolved. Metadata file hashes are not distribution hashes."}]},"components":sorted(components,key=lambda c:c["bom-ref"]),"dependencies":sorted(edges,key=lambda e:e["ref"]),"compositions":[{"aggregate":"incomplete"}]}

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("evidence",type=Path)
    p.add_argument("scope",choices=["python","api","backend","research"])
    a=p.parse_args()
    print(json.dumps(build(json.loads(a.evidence.read_text()),a.scope),sort_keys=True,indent=2))
