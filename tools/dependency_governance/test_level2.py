import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path
from capture_metadata import npm_graph, os_packages
from lifecycle_gate import evaluate

class Level2Tests(unittest.TestCase):
    def test_npm_graph(self):
        for scope,count in (("frontend",2),("e2e",3)):
            c,e=npm_graph(Path(scope)/"package-lock.json")
            self.assertEqual(len(c),count)
            self.assertTrue(all(x["hashes"] for x in c))
            self.assertTrue(all(set(x["dependsOn"])<={y["bom-ref"] for y in c} for x in e))
    def test_os_inventory(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"status"
            p.write_text("Package: example\nStatus: install ok installed\nVersion: 1\nArchitecture: amd64\n\nPackage: old\nStatus: deinstall ok config-files\n")
            self.assertEqual(os_packages(p),[{"Package":"example","Version":"1","Architecture":"amd64"}])
    def test_advisory_and_expiry(self):
        c={"ecosystem":"pypi","name":"fixture","version":"1"}
        a={**c,"id":"SYNTHETIC"}
        e={**a,"owner":"fixture","approval_evidence":"synthetic","expires":"2026-12-05"}
        self.assertEqual(len(evaluate([c],[a],[e],dt.date(2026,12,6))),1)
        self.assertEqual(evaluate([c],[a],[e],dt.date(2026,12,5)),[])
        self.assertEqual(len(evaluate([c],[a],[],dt.date(2026,12,5))),1)
    def test_exception_not_cross_version(self):
        c={"ecosystem":"npm","name":"fixture","version":"2"}
        a={**c,"id":"SYNTHETIC"}
        e={**a,"version":"1","owner":"fixture","approval_evidence":"synthetic","expires":"2027-01-01"}
        self.assertEqual(len(evaluate([c],[a],[e],dt.date(2026,12,6))),1)
