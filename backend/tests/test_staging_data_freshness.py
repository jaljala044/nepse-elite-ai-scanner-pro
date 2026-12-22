from __future__ import annotations

import os
import stat
import subprocess
import tempfile
import unittest
from datetime import date
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from staging_data_freshness import classify_json, classify_readiness


class StagingDataFreshnessTests(unittest.TestCase):
    TODAY = date(2026, 12, 2)

    def test_recent_session_is_fresh_at_inclusive_boundary(self):
        self.assertEqual(
            classify_readiness({"latest_session": "2026-11-22"}, today=self.TODAY),
            "FRESH",
        )

    def test_old_session_is_stale(self):
        self.assertEqual(
            classify_readiness({"latest_session": "2026-11-21"}, today=self.TODAY),
            "STALE",
        )

    def test_missing_session_date_is_unknown_not_fresh(self):
        self.assertEqual(
            classify_readiness({"status": "insufficient_evidence"}, today=self.TODAY),
            "UNKNOWN",
        )

    def test_null_or_empty_session_fields_are_unknown(self):
        self.assertEqual(
            classify_readiness(
                {"latest_session": None, "as_of": ""},
                today=self.TODAY,
            ),
            "UNKNOWN",
        )

    def test_invalid_session_date_is_invalid(self):
        self.assertEqual(
            classify_readiness({"latest_session": "not-a-date"}, today=self.TODAY),
            "INVALID",
        )

    def test_future_session_date_is_not_fresh(self):
        self.assertEqual(
            classify_readiness({"latest_session": "2026-12-03"}, today=self.TODAY),
            "FUTURE",
        )

    def test_invalid_primary_field_cannot_be_overridden(self):
        self.assertEqual(classify_readiness(
            {"latest_session": "bad", "as_of": "2026-12-01"},
            today=self.TODAY), "INVALID")

    def test_rejects_noncanonical_date_strings(self):
        for value in ("2026-12-01garbage", "20261201", "2026-W49-2",
                      "2026-12-01T00:00:00", " 2026-12-01"):
            with self.subTest(value=value):
                self.assertEqual(classify_readiness(
                    {"latest_session": value}, today=self.TODAY), "INVALID")

    def test_missing_primary_allows_secondary_date(self):
        self.assertEqual(classify_readiness(
            {"latest_session": None, "as_of": "2026-12-01"},
            today=self.TODAY), "FRESH")

    def test_malformed_json_is_invalid(self):
        self.assertEqual(classify_json("{", today=self.TODAY), "INVALID")


class StagingHealthcheckOutputTests(unittest.TestCase):
    def test_missing_session_date_is_reported_as_unknown(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            bin_dir = root / "bin"
            data_dir = root / "data"
            bin_dir.mkdir()
            data_dir.mkdir()

            stubs = {
                "curl": """#!/usr/bin/env bash
for arg in "$@"; do
  if [ "$arg" = "-w" ]; then printf '401'; exit 0; fi
done
url="${!#}"
case "$url" in
  */health) printf '{"status":"ok"}\\n' ;;
  */v1/research/readiness) printf '{"status":"insufficient_evidence"}\\n' ;;
  *) exit 1 ;;
esac
""",
                "docker": "#!/usr/bin/env bash\nexit 1\n",
                "df": "#!/usr/bin/env bash\nprintf 'Filesystem 1024-blocks Used Available Capacity Mounted on\\n/dev/root 10000000 1000 9999000 1% /\\n'\n",
                "python3": """#!/usr/bin/env bash
if [ "$1" = scripts/staging_release_refresh.py ]; then
  [ "$#" -eq 7 ] &&
  [ "$2" = --manifest ] && [ "$3" = "$RELEASE_MANIFEST" ] &&
  [ "$4" = --expected-manifest-sha256 ] && [ "$5" = "$RELEASE_MANIFEST_SHA256" ] &&
  [ "$6" = --dry-run ] && [ "$7" = --require-quarantine ]
  exit $?
fi
exec "$NEPSE_TEST_PYTHON" "$@"
""",
            }
            for name, content in stubs.items():
                path = bin_dir / name
                path.write_text(content, encoding="utf-8")
                path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

            env = os.environ.copy()
            env.update(
                {
                    "PATH": f"{bin_dir}{os.pathsep}{env.get('PATH', '')}",
                    "STAGING_DATA_DIR": str(data_dir),
                    "STAGING_BASE": "http://staging.test",
                    "NEPSE_PROXY_SECRET": "ci-test-secret",
                    "NEPSE_TEST_PYTHON": sys.executable,
                }
            )
            env.pop("STAGING_BACKUP_DIR", None)
            env.pop("RELEASE_MANIFEST", None)
            env.pop("RELEASE_MANIFEST_SHA256", None)

            result = subprocess.run(
                ["bash", str(ROOT / "scripts" / "staging_healthcheck.sh")],
                cwd=ROOT,
                env=env,
                text=True,
                capture_output=True,
                check=False,
            )

            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn(
                "data_freshness=UNKNOWN (no verified session date)",
                result.stdout,
            )
            self.assertIn("checks_unknown=1", result.stdout)
            self.assertNotIn("data_freshness=OK", result.stdout)

            env["RELEASE_MANIFEST"] = str(root / "fixture manifest.json")
            result = subprocess.run(
                ["bash", str(ROOT / "scripts" / "staging_healthcheck.sh")],
                cwd=ROOT, env=env, text=True, capture_output=True, check=False,
            )
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            self.assertIn("RELEASE_MANIFEST_SHA256 is required", result.stdout)

            env["RELEASE_MANIFEST_SHA256"] = "a" * 64
            result = subprocess.run(
                ["bash", str(ROOT / "scripts" / "staging_healthcheck.sh")],
                cwd=ROOT, env=env, text=True, capture_output=True, check=False,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("release_manifest_integrity=OK", result.stdout)


if __name__ == "__main__":
    unittest.main()
