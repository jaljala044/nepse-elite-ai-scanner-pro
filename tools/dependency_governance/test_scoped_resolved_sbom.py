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
