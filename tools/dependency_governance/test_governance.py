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
        digest = "a" * 64
        self.write("backend/requirements-docker-lock.txt",
                   f"demo==1.0 --hash=sha256:{digest}\nchild==2.0 --hash=sha256:{digest}\n")
        (self.root / "e2e").mkdir()
        for scope in ("frontend", "e2e"):
            manifest = {"dependencies": {"chart": "1.0"}}
            self.write(f"{scope}/package.json", json.dumps(manifest))
            self.write(f"{scope}/package-lock.json", json.dumps({
                "lockfileVersion": 3, "packages": {
                    "": manifest, "node_modules/chart": {
                        "version": "1.0",
                        "resolved": "https://registry.npmjs.org/chart/-/chart-1.0.tgz",
                        "integrity": "sha512-YQ==",
                    },
                },
            }))
        for path in ("Dockerfile", "Dockerfile.research", "backend/Dockerfile"):
            self.write(path, f"FROM python@sha256:{digest}\n"
                       "RUN python -m pip install --no-cache-dir --require-hashes "
                       "--only-binary=:all: -r requirements-docker-lock.txt\n")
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
    def test_reject_unlocked_npm_forms(self):
        for command in (
            "npm install --no-save playwright",
            "npm --prefix e2e i playwright",
            "npm add playwright",
            "npm exec -- playwright test",
            "npx playwright test",
            "npm\\\n  install playwright",
            "npm ci && npm install another",
        ):
            with self.subTest(command=command):
                self.write(".github/workflows/test.yml", "run: " + command + "\n")
                self.assertTrue(any("Unlocked npm command" in e for e in check(self.root)))

    def test_allow_locked_npm_and_local_playwright(self):
        self.write(".github/workflows/test.yml",
                   "run: |\n  npm --prefix e2e ci --ignore-scripts\n"
                   "  node e2e/node_modules/@playwright/test/cli.js install chromium\n")
        self.assertEqual(check(self.root), [])

    def test_reject_unlocked_additional_docker_install(self):
        dockerfile = self.root / "Dockerfile"
        for command in (
            "RUN python -m pip install -r requirements.txt",
            'RUN ["pip3", "install", "some-package"]',
            "RUN pip install --require-hashes -r other.txt",
            "RUN pip install --require-hashes -r requirements-docker-lock.txt some-package",
        ):
            with self.subTest(command=command):
                original = dockerfile.read_text()
                self.write("Dockerfile", original + command + "\n")
                self.assertTrue(any("Unlocked Docker Python install" in e for e in check(self.root)))
                self.write("Dockerfile", original)

    def test_reject_missing_hash_and_docker_pin_drift(self):
        self.write("backend/requirements-docker-lock.txt", "demo==1.0\n")
        self.assertTrue(any("Invalid Docker Python lock row" in e for e in check(self.root)))
        self.write("backend/requirements-docker-lock.txt",
                   "demo==2.0 --hash=sha256:" + "a" * 64 + "\n")
        self.assertTrue(any("differs from the exact" in e for e in check(self.root)))

    def test_reject_playwright_lock_drift_and_unbound_tarball(self):
        self.write("e2e/package.json", '{"dependencies":{"@playwright/test":"1.65.1"}}')
        errors = check(self.root)
        self.assertTrue(any("e2e/dependencies" in e for e in errors))
        lock_path = self.root / "frontend/package-lock.json"
        lock = json.loads(lock_path.read_text())
        lock["packages"]["node_modules/chart"]["resolved"] = "http://registry.npmjs.org/chart.tgz"
        self.write("frontend/package-lock.json", json.dumps(lock))
        self.assertTrue(any("Unbound npm lock entry" in e for e in check(self.root)))

    def test_hash_drift(self):
        a=digest_tree(self.root)
        self.write("Dockerfile","changed")
        self.assertNotEqual(a,digest_tree(self.root))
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

if __name__=="__main__": unittest.main()
