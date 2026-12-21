from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from capture_immutable import write_new_bytes, write_new_text
from capture_chukul_security_history import capture as capture_chukul
from capture_nepse_company_list import capture as capture_company_list
from capture_nepse_price_volume_history import capture as capture_price_volume
from capture_nepse_security_classification import capture as capture_classification


class NeverClient:
    def __init__(self, *args, **kwargs):
        raise AssertionError("capture must reject existing artifacts before creating a network client")


class ImmutableCaptureOutputTests(unittest.TestCase):
    def test_create_only_writers_preserve_existing_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "evidence.bin"
            write_new_bytes(path, b"original")
            with self.assertRaises(FileExistsError):
                write_new_bytes(path, b"replacement")
            self.assertEqual(path.read_bytes(), b"original")

    def test_text_writer_is_create_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "report.json"
            write_new_text(path, '{"ok":true}\n')
            with self.assertRaises(FileExistsError):
                write_new_text(path, '{"ok":false}\n')
            self.assertEqual(path.read_text(), '{"ok":true}\n')

    def test_chukul_capture_refuses_existing_manifest_before_network(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            marker = out / "capture-report.json"
            marker.write_text("preserve")
            with self.assertRaises(FileExistsError):
                capture_chukul(["AAA"], out)
            self.assertEqual(marker.read_text(), "preserve")

    def test_company_list_capture_refuses_existing_raw_file_before_network(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            marker = out / "nepse_official_company_list_2026-11-29.raw.json"
            marker.write_bytes(b"preserve")
            with patch.dict(sys.modules, {"nepse_client": SimpleNamespace(NepseClient=NeverClient)}):
                with self.assertRaises(FileExistsError):
                    capture_company_list(out)
            self.assertEqual(marker.read_bytes(), b"preserve")

    def test_price_volume_capture_refuses_existing_day_before_network(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            marker = out / "2026-11-24-response-body.bin"
            marker.write_bytes(b"preserve")
            with patch.dict(sys.modules, {"nepse_client": SimpleNamespace(NepseClient=NeverClient)}):
                with self.assertRaises(FileExistsError):
                    capture_price_volume(out, "2026-11-24", "2026-11-24")
            self.assertEqual(marker.read_bytes(), b"preserve")

    def test_classification_capture_refuses_existing_page_before_network(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            marker = out / "page-000-response-body.bin"
            marker.write_bytes(b"preserve")
            with patch.dict(sys.modules, {"nepse_client": SimpleNamespace(NepseClient=NeverClient)}):
                with self.assertRaises(FileExistsError):
                    capture_classification(out)
            self.assertEqual(marker.read_bytes(), b"preserve")

    def test_chukul_rejects_path_like_symbols(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                capture_chukul(["../escape"], Path(tmp))


if __name__ == "__main__":
    unittest.main()
