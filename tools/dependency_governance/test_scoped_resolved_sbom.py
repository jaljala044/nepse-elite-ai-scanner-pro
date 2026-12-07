import unittest
from scoped_resolved_sbom import graph, ENV

class ScopedGraphTests(unittest.TestCase):
    def test_extras_and_markers(self):
        rows=[{"name":"a","version":"1","requires":["b>=2; extra == 'standard'","c; sys_platform == 'win32'"]},
              {"name":"b","version":"2","requires":["d"]},{"name":"d","version":"1","requires":[]}]
        g=graph(rows,["a[standard]==1"])
        self.assertEqual(g["edges"],{"a":["b"],"b":["d"],"d":[],"root":["a"]})
        self.assertEqual(g,graph(list(reversed(rows)),["a[standard]==1"]))
        self.assertEqual(graph(rows,["a"])["edges"],{"a":[],"root":["a"]})
    def test_missing_active_dependency(self):
        with self.assertRaises(ValueError): graph([{"name":"a","version":"1","requires":["b"]}],["a"])
    def test_version_drift(self):
        with self.assertRaises(ValueError): graph([{"name":"a","version":"1","requires":[]}],["a>=2"])
    def test_duplicate_identity(self):
        with self.assertRaises(ValueError): graph([{"name":"a_b","version":"1"},{"name":"a-b","version":"1"}],[])

    def test_bom_references(self):
        from scoped_resolved_sbom import validate_bom
        bom={"metadata":{"component":{"bom-ref":"root"}},"components":[{"bom-ref":"a"}],"dependencies":[{"ref":"root","dependsOn":["a"]}],"compositions":[{"aggregate":"incomplete"}]}
        validate_bom(bom)
        bom["dependencies"][0]["dependsOn"].append("missing")
        with self.assertRaises(ValueError): validate_bom(bom)
        bom["dependencies"][0]["dependsOn"]=["a"]
        bom["components"].append({"bom-ref":"a"})
        with self.assertRaises(ValueError): validate_bom(bom)

    def test_actual_lock_graph_and_hash_tampering(self):
        import json
        from pathlib import Path
        from scoped_resolved_sbom import validate_npm
        root=Path(__file__).resolve().parents[2]
        evidence=json.loads((root/"docs/dependency-governance/c208-python-npm-metadata.json").read_text())["npm"]
        self.assertEqual(len(validate_npm(root,evidence)),2)
        evidence["components"][0]["hashes"][0]["content"]="0"*128
        with self.assertRaises(ValueError): validate_npm(root,evidence)

    def test_full_scoped_bom(self):
        from pathlib import Path
        from scoped_resolved_sbom import build
        root=Path(__file__).resolve().parents[2]
        bom=build(root)
        self.assertEqual(bom,build(root))
        roots=next(d["dependsOn"] for d in bom["dependencies"] if d["ref"]=="root")
        self.assertIn("npm:frontend:node_modules/lightweight-charts",roots)
        self.assertIn("npm:e2e:node_modules/@playwright/test",roots)
