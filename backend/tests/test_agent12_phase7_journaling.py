"""Agent 12 Phase 7 — journaling, temporary files and process security.

SQLite creates the database, rollback journal, WAL/SHM and temp files with the
process umask. Harden-after-the-fact is not enough: the file exists with broad
bits between creation and chmod. These tests run the real SQLite library in a
child process under the service umask (077) and observe the *creation* modes:

* the database exists at 0600 before SQLite ever opens it;
* the rollback journal is 0600 while a write transaction is open;
* WAL and SHM are 0600 at creation, before ``secure_sidecars`` runs;
* SQLite temporary files (spill files) held open by the writer are 0600;
* a SIGKILL during a transaction leaves a recoverable store with no
  uncommitted row and an intact integrity check.
"""
import json
import os
import signal
import sqlite3
import stat
import subprocess
import sys
import time
import unittest
from pathlib import Path

from tests.private_store_fixtures import private_temp_directory
from app.private_paths import prepare_private_sqlite

PY = sys.executable
BACKEND = os.getcwd()


def child_env(**extra):
    env = dict(os.environ)
    env.update({"PYTHONPATH": BACKEND, "PYTHONUNBUFFERED": "1"})
    env.update(extra)
    return env


def run_child(script, *args, timeout=120, **env):
    completed = subprocess.run(
        [PY, "-c", script, *args], capture_output=True, text=True,
        env=child_env(**env), timeout=timeout)
    if completed.returncode != 0:
        raise AssertionError(
            f"child failed ({completed.returncode}):\n{completed.stdout}\n"
            f"{completed.stderr}")
    return completed.stdout.strip()


class CreationModeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = private_temp_directory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "private"

    def test_database_file_exists_private_before_sqlite_opens_it(self):
        path = prepare_private_sqlite(self.root / "store.sqlite3")
        info = os.lstat(path)
        self.assertTrue(stat.S_ISREG(info.st_mode))
        self.assertEqual(stat.S_IMODE(info.st_mode), 0o600)
        self.assertEqual(info.st_uid, os.geteuid())
        self.assertFalse(Path(str(path) + "-journal").exists())
        self.assertFalse(Path(str(path) + "-wal").exists())

    def test_service_import_sets_umask_077(self):
        script = (
            "import os\n"
            "import app.main\n"
            "previous = os.umask(0o022)\n"
            "print(oct(previous))\n"
        )
        self.assertEqual(run_child(script), "0o77")

    def test_rollback_journal_is_created_0600(self):
        script = (
            "import json, os, sqlite3, stat, sys\n"
            "from pathlib import Path\n"
            "from app.private_paths import prepare_private_sqlite\n"
            "os.umask(0o077)\n"
            "p = prepare_private_sqlite(Path(sys.argv[1]))\n"
            "c = sqlite3.connect(p, isolation_level=None)\n"
            "c.execute('CREATE TABLE t(v TEXT)')\n"
            "c.execute('BEGIN IMMEDIATE')\n"
            "c.execute(\"INSERT INTO t VALUES ('row')\")\n"
            "j = Path(str(p) + '-journal')\n"
            "print(json.dumps({'exists': j.exists(),\n"
            "  'mode': oct(stat.S_IMODE(os.stat(j).st_mode)) if j.exists() else None}))\n"
            "c.execute('ROLLBACK')\n"
            "c.close()\n"
        )
        result = json.loads(run_child(script, str(self.root / "store.sqlite3")))
        self.assertTrue(result["exists"], "no rollback journal was created")
        self.assertEqual(result["mode"], oct(0o600))

    def test_wal_and_shm_are_private_at_creation(self):
        script = (
            "import json, os, sqlite3, stat, sys\n"
            "from pathlib import Path\n"
            "from app.private_paths import prepare_private_sqlite\n"
            "os.umask(0o077)\n"
            "p = prepare_private_sqlite(Path(sys.argv[1]))\n"
            "c = sqlite3.connect(p)\n"
            "print(c.execute('PRAGMA journal_mode=WAL').fetchone()[0])\n"
            "c.execute('CREATE TABLE t(v TEXT)')\n"
            "c.execute(\"INSERT INTO t VALUES ('row')\")\n"
            "modes = {}\n"
            "for suffix in ('-wal', '-shm'):\n"
            "    side = Path(str(p) + suffix)\n"
            "    modes[suffix] = oct(stat.S_IMODE(os.stat(side).st_mode)) if side.exists() else None\n"
            "print(json.dumps(modes))\n"
            "c.close()\n"
        )
        lines = run_child(script, str(self.root / "store.sqlite3")).splitlines()
        self.assertEqual(lines[0], "wal")
        modes = json.loads(lines[1])
        self.assertEqual(modes["-wal"], oct(0o600))
        self.assertEqual(modes["-shm"], oct(0o600))

    def test_sqlite_temporary_files_are_private(self):
        """A sort that spills to disk must not create a readable temp file.

        SQLite may unlink temp files immediately after opening them, so the
        parent inspects the child's descriptors (including deleted files)
        rather than only the directory listing.
        """
        script = (
            "import os, sqlite3, sys, time\n"
            "os.environ['SQLITE_TMPDIR'] = sys.argv[1]\n"
            "os.umask(0o077)\n"
            "c = sqlite3.connect(':memory:')\n"
            "c.execute('PRAGMA temp_store=FILE')\n"
            "c.execute('PRAGMA cache_size=5')\n"
            "c.execute('CREATE TABLE big AS WITH RECURSIVE n(x) AS '\n"
            "          '(SELECT 1 UNION ALL SELECT x+1 FROM n WHERE x<250000) '\n"
            "          'SELECT x AS v FROM n')\n"
            "print('ready', flush=True)\n"
            "end = time.time() + 20\n"
            "while time.time() < end:\n"
            "    c.execute('SELECT count(*) FROM (SELECT v FROM big ORDER BY random())').fetchone()\n"
        )
        tempdir = Path(self.tmp.name) / "sqlite-temp"
        tempdir.mkdir(mode=0o700)
        process = subprocess.Popen(
            [PY, "-c", script, str(tempdir)], stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, text=True, env=child_env())
        try:
            self.assertEqual(process.stdout.readline().strip(), "ready")
            observed = {}
            deadline = time.time() + 15
            while time.time() < deadline and not observed:
                fd_dir = Path(f"/proc/{process.pid}/fd")
                if fd_dir.exists():
                    for entry in fd_dir.iterdir():
                        try:
                            info = os.stat(entry)
                        except OSError:
                            continue
                        if not stat.S_ISREG(info.st_mode):
                            continue
                        # Ignore the Python/sqlite library files; a spill file
                        # lives under SQLITE_TMPDIR or is already unlinked.
                        try:
                            target = os.readlink(entry)
                        except OSError:
                            target = ""
                        if "etilqs" in target or str(tempdir) in target:
                            observed[entry.name] = stat.S_IMODE(info.st_mode)
                if not observed:
                    time.sleep(0.05)
        finally:
            process.send_signal(signal.SIGKILL)
            process.communicate()
        self.assertTrue(observed,
                        "no SQLite temporary file was observed; the spill "
                        "could not be exercised in this environment")
        for descriptor, mode in observed.items():
            self.assertEqual(mode, 0o600, f"temp file fd {descriptor} mode {oct(mode)}")


class CrashConsistencyTests(unittest.TestCase):
    def test_sigkill_during_transaction_recovers_without_uncommitted_rows(self):
        with private_temp_directory() as base:
            root = Path(base) / "private"
            path = prepare_private_sqlite(root / "store.sqlite3")
            ready = Path(base) / "inflight"
            script = (
                "import os, sqlite3, sys, time\n"
                "os.umask(0o077)\n"
                "p, marker = sys.argv[1], sys.argv[2]\n"
                "c = sqlite3.connect(p, isolation_level=None)\n"
                "c.execute('PRAGMA synchronous=FULL')\n"
                "c.execute('CREATE TABLE t(v TEXT)')\n"
                "c.execute(\"INSERT INTO t VALUES ('committed')\")\n"
                "c.execute('BEGIN IMMEDIATE')\n"
                "c.execute(\"INSERT INTO t VALUES ('uncommitted')\")\n"
                "open(marker, 'w').write('inflight')\n"
                "time.sleep(30)\n"
            )
            process = subprocess.Popen([PY, "-c", script, str(path), str(ready)],
                                       env=child_env(), stdout=subprocess.PIPE,
                                       stderr=subprocess.PIPE)
            try:
                deadline = time.time() + 20
                while not ready.exists() and time.time() < deadline:
                    time.sleep(0.02)
                self.assertTrue(ready.exists(), "child did not reach its transaction")
            finally:
                process.send_signal(signal.SIGKILL)
                process.communicate()
            connection = sqlite3.connect(path)
            try:
                self.assertEqual(
                    connection.execute("PRAGMA integrity_check").fetchone()[0], "ok")
                rows = [row[0] for row in connection.execute("SELECT v FROM t ORDER BY v")]
            finally:
                connection.close()
            self.assertEqual(rows, ["committed"])
            self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)

    def test_reopening_and_migrating_is_idempotent(self):
        with private_temp_directory() as base:
            path = prepare_private_sqlite(Path(base) / "private" / "store.sqlite3")
            for _ in range(3):
                prepare_private_sqlite(path)
                connection = sqlite3.connect(path)
                connection.execute(
                    "CREATE TABLE IF NOT EXISTS t(v TEXT PRIMARY KEY)")
                connection.execute("INSERT OR IGNORE INTO t VALUES ('one')")
                connection.commit()
                connection.close()
            connection = sqlite3.connect(path)
            try:
                rows = [row[0] for row in connection.execute("SELECT v FROM t")]
            finally:
                connection.close()
            self.assertEqual(rows, ["one"])


if __name__ == "__main__":
    unittest.main()
