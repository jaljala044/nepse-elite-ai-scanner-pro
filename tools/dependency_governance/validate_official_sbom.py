"""Offline official CycloneDX 1.5 validation, bound to immutable upstream Git blobs."""
import hashlib
import json
import sys
from pathlib import Path
from jsonschema import Draft7Validator
from referencing import Registry, Resource

SCHEMAS = {
    "bom-1.5.schema.json": "c149728127117c39317b795032ed6e9a92e2f950",
    "jsf-0.82.schema.json": "f46bfb1e52731ad1280123ff3e2bd29bd18d4bc2",
    "spdx.schema.json": "f04d013c74c48de35726e93e367f0f738f51135d"
}

def validate(bom, directory):
    bom_document=json.loads(bom.read_text())
    if not isinstance(bom_document,dict) or bom_document.get("specVersion")!="1.5":
        raise ValueError("Unsupported CycloneDX specVersion; expected 1.5")
    registry=Registry()
    hashes={}
    documents={}
    for name,expected in sorted(SCHEMAS.items()):
        raw=(directory/name).read_bytes()
        git_sha=hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest()
        if git_sha!=expected:
            raise ValueError("Upstream schema blob mismatch: "+name)
        hashes[name]=hashlib.sha256(raw).hexdigest()
        schema_document=json.loads(raw)
        documents[name]=schema_document
        registry=registry.with_resource(schema_document["$id"],Resource.from_contents(schema_document))
    schema=documents["bom-1.5.schema.json"]
    Draft7Validator.check_schema(schema)
    Draft7Validator(schema,registry=registry).validate(bom_document)
    return {"schema_revision":"c320fc0f0b46873864927d9d5684eea7ba439728","schema_sha256":hashes,"validation":"PASS"}

if __name__=="__main__":
    print(json.dumps(validate(Path(sys.argv[1]),Path(sys.argv[2])),sort_keys=True,indent=2))
