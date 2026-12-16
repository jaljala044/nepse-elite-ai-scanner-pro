import json
import tempfile
import unittest
from pathlib import Path
from generate_sbom import generate, read_lock, validate
from verify_cost import check as cost_check, FLAGS
from verify_build import check, digest_tree
from scan_imports import scan

class GovernanceTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        (self.root/"backend").mkdir()
        (self.root/"frontend").mkdir()
        (self.root/"docs/dependency-governance").mkdir(parents=True)
        (self.root/".github/workflows").mkdir(parents=True)
        self.write("backend/requirements.txt","demo==1.0\n")
        self.write("backend/requirements-lock.txt","demo==1.0\nchild==2.0\n")
        self.write("frontend/package.json",json.dumps({"dependencies":{"chart":"1.0"}}))
        self.write("frontend/package-lock.json",json.dumps({"packages":{"":{"dependencies":{"chart":"1.0"}}}}))
        for path in ("Dockerfile","Dockerfile.research","backend/Dockerfile"):
            self.write(path,"FROM python@sha256:"+"a"*64+"\n")
        self.write(".github/workflows/test.yml","- uses: actions/checkout@"+"a"*40+"\n")
        self.write("docs/dependency-governance/dependency-inventory.json",json.dumps({"components":[{"name":"demo","ecosystem":"pypi","direct":True,"scope":"runtime","manifest":"backend/requirements.txt"}]}))
    def write(self,path,content):
        (self.root/path).write_text(content)
    def test_deterministic_sbom(self):
        a=generate(self.root)
        self.assertEqual(a,generate(self.root))
        self.assertTrue(validate(a))
        self.assertEqual(len(a["components"]),2)
    def test_invalid_sbom(self):
        a=generate(self.root)
        a["components"].append(a["components"][0])
        with self.assertRaises(ValueError): validate(a)
    def test_install_drift(self):
        with self.assertRaises(ValueError): generate(self.root,{"installed":[{"metadata":{"name":"demo","version":"2.0"}}]})
    def test_duplicate_lock(self):
        self.write("backend/requirements-lock.txt","demo==1\nDemo==2\n")
        with self.assertRaises(ValueError): read_lock(self.root/"backend/requirements-lock.txt")
    def test_malformed_lock(self):
        self.write("backend/requirements-lock.txt","demo>=1\n")
        with self.assertRaises(ValueError): read_lock(self.root/"backend/requirements-lock.txt")
    def test_valid_build(self):
        self.assertEqual(check(self.root),[])
    def test_missing_npm(self):
        (self.root/"frontend/package-lock.json").unlink()
        self.assertTrue(check(self.root))
    def test_pin_drift(self):
        self.write("backend/requirements.txt","demo==2.0\n")
        self.assertTrue(any("drift" in e for e in check(self.root)))
    def test_mutable_action_image(self):
        self.write("Dockerfile","FROM python:3.12\n")
        self.write(".github/workflows/test.yml","- uses: actions/checkout@v4\n")
        errors=check(self.root)
        self.assertTrue(any("Unpinned image" in e for e in errors))
        self.assertTrue(any("Unpinned action" in e for e in errors))
    def test_action_pin_scanner_parses_yaml_structure_and_composite_actions(self):
        pinned = "a" * 40
        self.write(".github/workflows/flow.yml",
                   "jobs:\\n  test:\\n    steps: [{name: checkout, uses: actions/checkout@v4}]\\n")
        errors = check(self.root)
        self.assertTrue(any("actions/checkout@v4" in error for error in errors), errors)
        self.write(".github/workflows/flow.yml",
                   "jobs:\\n  test:\\n    steps: [{name: checkout, uses: actions/checkout@" + pinned + "}]\\n")
        action_dir = self.root/".github/actions/example"
        action_dir.mkdir(parents=True, exist_ok=True)
        (action_dir/"action.yml").write_text(
            "name: composite\\nruns:\\n  using: composite\\n  steps:\\n    - uses: actions/setup-python@v4\\n")
        errors = check(self.root)
        self.assertTrue(any("actions/setup-python@v4" in error for error in errors), errors)
        (action_dir/"action.yml").write_text(
            "name: composite\\nruns:\\n  using: composite\\n  steps:\\n    - uses: actions/setup-python@" + pinned + "\\n")
        errors = check(self.root)
        self.assertFalse(any("Unpinned action" in error for error in errors), errors)

    def test_hash_drift(self):
        a=digest_tree(self.root)
        self.write("Dockerfile","changed")
        self.assertNotEqual(a,digest_tree(self.root))
    def test_artifact_digest_root_requires_directory(self):
        with self.assertRaises(ValueError):
            digest_tree(self.root/"missing")
        file_root=self.root/"not-a-directory"
        file_root.write_text("x")
        with self.assertRaises(ValueError):
            digest_tree(file_root)
        empty=self.root/"empty"
        empty.mkdir()
        self.assertEqual(digest_tree(empty),{})
        self.assertTrue(check(self.root/"missing"))
    def test_cost_positive(self):
        policy={**dict.fromkeys(FLAGS,False),"admitted_records":0}
        self.assertEqual(cost_check(policy,[{"name":"local","enabled":True,"additional_cost":0,"cost_status":"VERIFIED_ZERO","evidence":"fixture","metered":False}]),[])
    def test_cost_unknown(self):
        policy={**dict.fromkeys(FLAGS,False),"admitted_records":0}
        self.assertTrue(cost_check(policy,[{"name":"api","enabled":True,"additional_cost":0,"cost_status":"UNKNOWN"}]))
    def test_cost_paid(self):
        policy={**dict.fromkeys(FLAGS,False),"admitted_records":0}
        self.assertTrue(cost_check(policy,[{"name":"api","enabled":True,"additional_cost":1,"cost_status":"VERIFIED_ZERO","evidence":"fixture","metered":False}]))
    def test_cost_flag(self):
        self.assertTrue(cost_check({},[]))
    def test_ast(self):
        self.write("local.py","import os\nimport external_fake\nfrom . import foo\n")
        rows=scan(self.root)["files"]
        self.assertEqual({i["classification"] for i in rows[0]["imports"]},{"local","stdlib","external_or_unresolved"})

    def test_vcs_component_preserves_inventory_license_and_generic_purl(self):
        inventory={"components":[
            {"name":"demo","ecosystem":"pypi","direct":True,"scope":"runtime",
             "manifest":"backend/requirements.txt","license":"MIT"},
            {"name":"nepse-shared-validation","ecosystem":"pypi","direct":True,
             "scope":"ci-backend-validation","manifest":"backend/requirements-lock.txt",
             "license":"Proprietary project component","resolved_version":"0.1.0"}
        ]}
        self.write("docs/dependency-governance/dependency-inventory.json",
                   json.dumps(inventory))
        self.write("backend/requirements-lock.txt",
                   "demo==1.0\nchild==2.0\n"
                   "nepse-shared-validation @ git+https://github.com/jaljala044/nepse-smc-data.git@edbdfcff33afe0b6711639a0a56cbce0d32ea9fb\n")
        bom=generate(self.root)
        vcs=next(c for c in bom["components"]
                 if c["name"]=="nepse-shared-validation")
        props={p["name"]:p["value"] for p in vcs["properties"]}
        self.assertEqual(vcs["purl"],"pkg:generic/nepse-shared-validation@0.1.0")
        self.assertEqual(props["nepse:license-evidence"],
                         "Proprietary project component")
        self.assertEqual(props["nepse:vcs-commit"],
                         "edbdfcff33afe0b6711639a0a56cbce0d32ea9fb")

if __name__=="__main__": unittest.main()
