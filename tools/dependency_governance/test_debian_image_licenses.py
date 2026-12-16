import subprocess
import unittest
from unittest.mock import patch
from scan_debian_image_licenses import parse_inventory, scan_image


class DebianImageLicenseInventoryTests(unittest.TestCase):
    def test_package_license_and_copyright_hash_are_preserved(self):
        raw = "\t".join([
            "bash", "5.2.37", "amd64", "/usr/share/doc/bash/copyright",
            "a" * 64, "GPL-3+; MIT",
        ]) + "\n"
        result = parse_inventory(raw)
        self.assertEqual(result["package_count"], 1)
        self.assertEqual(result["copyright_hashed"], 1)
        self.assertEqual(result["packages"][0]["license_expressions"], "GPL-3+; MIT")

    def test_missing_copyright_remains_unknown(self):
        raw = "\t".join(["unknown-pkg", "1.0", "all", "", "", "UNKNOWN"]) + "\n"
        result = parse_inventory(raw)
        self.assertEqual(result["license_unknown"], 1)
        self.assertEqual(result["packages"][0]["copyright_status"], "MISSING")

    def test_literal_backslash_t_is_not_accepted_as_tab_delimiter(self):
        with self.assertRaises(ValueError):
            parse_inventory("bash\\\\t5.2.37\\\\tamd64\\\\t\\\\t\\\\tUNKNOWN\\\\n")

    def test_unpinned_image_is_rejected_before_docker(self):
        with self.assertRaises(ValueError):
            scan_image("python:3.12-slim")

    @patch("scan_debian_image_licenses.subprocess.run")
    def test_scan_uses_exact_digest_and_reports_inventory_hash(self, run):
        run.return_value.stdout = "\t".join([
            "bash", "5.2.37", "amd64", "/usr/share/doc/bash/copyright",
            "b" * 64, "GPL-3+",
        ]) + "\n"
        image = "python:3.12-slim@sha256:" + "c" * 64
        result = scan_image(image)
        self.assertEqual(result["image_digest"], "c" * 64)
        self.assertEqual(result["package_count"], 1)
        self.assertEqual(len(result["inventory_sha256"]), 64)
        run.assert_called_once()



    @patch("scan_debian_image_licenses.subprocess.run")
    def test_failed_docker_package_query_is_propagated(self, run):
        run.side_effect = subprocess.CalledProcessError(1, ["docker"])
        with self.assertRaises(subprocess.CalledProcessError):
            scan_image("python:3.12-slim@sha256:" + "e" * 64)

    @patch("scan_debian_image_licenses.subprocess.run")
    def test_scan_checks_producer_before_parsing_and_avoids_hidden_pipelines(self, run):
        run.return_value.stdout = "\\t".join([
            "bash", "5.2.37", "amd64", "/usr/share/doc/bash/copyright",
            "b" * 64, "GPL-3+",
        ]) + "\\n"
        scan_image("python:3.12-slim@sha256:" + "f" * 64)
        script = run.call_args.args[0][-1]
        self.assertIn('packages="$(dpkg-query', script)
        self.assertIn('sha_line="$(sha256sum', script)
        self.assertIn('sort -u "$tmp" > "$sorted"', script)
        self.assertNotIn("dpkg-query -W -f=", script.split("packages=",1)[0])

if __name__ == "__main__":
    unittest.main()
