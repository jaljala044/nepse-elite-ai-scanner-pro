import unittest
from unittest.mock import patch
from scan_debian_image_licenses import parse_inventory, scan_image


class DebianImageLicenseInventoryTests(unittest.TestCase):
    def test_package_license_and_copyright_hash_are_preserved(self):
        raw="bash\\t5.2.37\\tamd64\\t/usr/share/doc/bash/copyright\\t"+"a"*64+"\\tGPL-3+; MIT\\n"
        result=parse_inventory(raw)
        self.assertEqual(result["package_count"],1)
        self.assertEqual(result["copyright_hashed"],1)
        self.assertEqual(result["packages"][0]["license_expressions"],"GPL-3+; MIT")

    def test_missing_copyright_remains_unknown(self):
        result=parse_inventory("unknown-pkg\\t1.0\\tall\\t\\t\\tUNKNOWN\\n")
        self.assertEqual(result["license_unknown"],1)
        self.assertEqual(result["packages"][0]["copyright_status"],"MISSING")

    def test_unpinned_image_is_rejected_before_docker(self):
        with self.assertRaises(ValueError):
            scan_image("python:3.12-slim")

    @patch("scan_debian_image_licenses.subprocess.run")
    def test_scan_uses_exact_digest_and_reports_inventory_hash(self, run):
        run.return_value.stdout="bash\\t5.2.37\\tamd64\\t/usr/share/doc/bash/copyright\\t"+"b"*64+"\\tGPL-3+\\n"
        image="python:3.12-slim@sha256:"+"c"*64
        result=scan_image(image)
        self.assertEqual(result["image_digest"],"c"*64)
        self.assertEqual(result["package_count"],1)
        self.assertEqual(len(result["inventory_sha256"]),64)
        run.assert_called_once()


if __name__ == "__main__":
    unittest.main()
