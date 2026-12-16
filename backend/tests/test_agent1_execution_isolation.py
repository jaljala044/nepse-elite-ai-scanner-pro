"""A19–A21/A28: subprocess qualification of test entrypoints and isolation."""
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor

import duckdb

TESTS = Path(__file__).resolve().parent
MODULES = ("test_historical_reader", "test_canonical_history_consumer")
ISO = "test_certification_isolation"


class TestExecutionIsolation(unittest.TestCase):
    def run_child(self, args, database):
        env = dict(os.environ)
        env.pop("PYTHONPATH", None)
        env["NEPSE_API_DATABASE"] = str(database)
        result = subprocess.run([sys.executable, *args], cwd=TESTS,
                                env=env, capture_output=True, text=True,
                                timeout=240)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result.stdout + result.stderr

    def test_direct_and_discovery_identical_test_populations(self):
        with tempfile.TemporaryDirectory() as td:
            for module in MODULES:
                with self.subTest(module=module):
                    direct = self.run_child([module + ".py", "-v"], Path(td) / "direct.duckdb")
                    discovery = self.run_child(["-m", "unittest", "discover", "-s", ".", "-p",
                                                module + ".py", "-v"], Path(td) / "discover.duckdb")
                    def identities(output):
                        return sorted(re.findall(r"^(test_\w+) \((?:__main__|"
                            + module + r")\.(\w+)\.test_\w+\) \.\.\.", output, re.M))
                    self.assertTrue(identities(direct), direct)
                    self.assertEqual(identities(direct), identities(discovery))
                    self.assertEqual(len(identities(direct)), int(re.search(r"Ran (\d+) tests?", direct)[1]))

    def test_order_and_concurrent_certification_isolation(self):
        script = """import os, sys, unittest
before = dict(os.environ)
for name in sys.argv[1:]:
    suite = unittest.defaultTestLoader.loadTestsFromName(name)
    result = unittest.TextTestRunner().run(suite)
    assert result.wasSuccessful(), name
    assert dict(os.environ) == before, name
"""
        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "sentinel.duckdb"
            with duckdb.connect(str(db)) as con:
                con.execute("CREATE TABLE sentinel (id INTEGER)")
                con.execute("INSERT INTO sentinel VALUES (42)")
            before = db.read_bytes()
            # Readers get separate disposable caller databases; concurrent
            # certification workers must preserve the shared original.
            for i, order in enumerate((MODULES + (ISO,), (ISO,) + MODULES[::-1])):
                self.run_child(["-c", script, *order], Path(td) / f"order-{i}.duckdb")
            with ThreadPoolExecutor(max_workers=2) as pool:
                futures = [pool.submit(self.run_child, ["-c", script, ISO], db)
                           for _ in range(2)]
                for future in futures:
                    future.result()
            self.assertEqual(db.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
