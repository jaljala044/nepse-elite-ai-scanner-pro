"""Capture actual installed metadata and locked npm graph; never contact services."""
import argparse
import base64
import hashlib
import importlib.metadata as md
import json
import re
from pathlib import Path

def npm_graph(path):
    packages=json.loads(path.read_text())["packages"]
    scope=path.parent.name
    components=[]
    edges=[]
    for location,item in sorted(packages.items()):
        if not location:
            continue
        name=location.rsplit("node_modules/",1)[1]
        ref="npm:"+scope+":"+location
        version=item["version"]
        integrity=item["integrity"]
        algorithm,digest=integrity.split("-",1)
        if algorithm!="sha512" or len(base64.b64decode(digest,validate=True))!=64:
            raise ValueError("Unsupported integrity: "+ref)
        components.append({"type":"library","name":name,"version":version,"bom-ref":ref,"hashes":[{"alg":"SHA-512","content":base64.b64decode(digest).hex()}],"properties":[{"name":"nepse:license-evidence","value":item.get("license") or "UNKNOWN"},{"name":"nepse:source","value":str(path.parent.name)+"/package-lock.json"}]})
        targets=[]
        for dep,required in sorted(item.get("dependencies",{}).items()):
            prefix=location
            while True:
                candidate=(prefix+"/" if prefix else "")+"node_modules/"+dep
                if candidate in packages:
                    break
                if not prefix:
                    raise ValueError("Unresolved npm edge: "+ref+" -> "+dep)
                prefix=prefix.rsplit("/node_modules/",1)[0] if "/node_modules/" in prefix else ""
            if required!=packages[candidate]["version"]:
                raise ValueError("Unsupported or mismatched npm requirement: "+required)
            targets.append("npm:"+scope+":"+candidate)
        edges.append({"ref":ref,"dependsOn":targets})
    return components,edges

def installed_python():
    rows=[]
    for d in md.distributions():
        name=d.metadata["Name"]
        if not name:
            raise ValueError("Missing distribution name")
        files=[]
        for f in d.files or []:
            if f.name in ("METADATA","LICENSE","LICENSE.txt","NOTICE","NOTICE.txt") or "licenses" in f.parts:
                p=d.locate_file(f)
                if p.is_file():
                    files.append({"path":str(f),"sha256":hashlib.sha256(p.read_bytes()).hexdigest()})
        rows.append({"name":name,"version":d.version,"license_expression":d.metadata.get("License-Expression"),"license":d.metadata.get("License"),"classifiers":sorted(d.metadata.get_all("Classifier") or []),"requires":sorted(d.requires or []),"metadata_files":sorted(files,key=lambda x:x["path"])})
    return sorted(rows,key=lambda x:x["name"].lower())

def os_packages(path):
    rows=[]
    for block in path.read_text().split("\n\n"):
        fields=dict(line.split(": ",1) for line in block.splitlines() if ": " in line and not line.startswith(" "))
        if fields.get("Status")=="install ok installed":
            rows.append({k:fields[k] for k in ("Package","Version","Architecture")})
    return sorted(rows,key=lambda x:(x["Package"],x["Architecture"]))

def capture(root):
    c,e=[],[]
    for scope in ("frontend","e2e"):
        a,b=npm_graph(root/scope/"package-lock.json")
        c+=a
        e+=b
    return {"npm":{"components":c,"dependencies":e},"python":installed_python(),"os_packages":os_packages(Path("/var/lib/dpkg/status")) if Path("/var/lib/dpkg/status").is_file() else None,"limitations":["npm graph reflects lock declarations; installed licenses require independent comparison","Python requires are raw metadata including markers; no full resolved edge claim","OS inventory is current execution environment only, not all image layers"]}

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--root",type=Path,default=Path("."))
    p.add_argument("--image",action="store_true")
    a=p.parse_args()
    data={"python":installed_python(),"os_packages":os_packages(Path("/var/lib/dpkg/status")) if Path("/var/lib/dpkg/status").is_file() else None} if a.image else capture(a.root)
    print(json.dumps(data,sort_keys=True,indent=2))
