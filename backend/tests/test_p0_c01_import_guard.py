"""P0-C01: the legacy importer must not claim typed ingestion."""
import unittest
from unittest.mock import patch

from fastapi import HTTPException
from starlette.requests import Request

from app.main import GenerationImportRequest, import_generation


class TestP0C01ImportGuard(unittest.TestCase):
    def setUp(self):
        self.request = Request({"type": "http", "headers": []})

    def test_authenticated_import_never_inspects_or_persists(self):
        for path in ("synthetic-bundle.json", "/untrusted/path.json", "../bundle.json"):
            with self.subTest(path=path), patch(
                "app.private_accounts.principal", return_value="synthetic-operator"
            ) as auth, patch(
                "app.main.inspect_release_bundle"
            ) as inspect, patch(
                "app.storage.persist_generation"
            ) as persist:
                with self.assertRaises(HTTPException) as caught:
                    import_generation(GenerationImportRequest(bundle_json=path), self.request)
                self.assertEqual(caught.exception.status_code, 503)
                self.assertEqual(caught.exception.detail, "Verified typed generation import unavailable")
                auth.assert_called_once_with(self.request)
                inspect.assert_not_called()
                persist.assert_not_called()

    def test_authentication_precedes_unavailable_response(self):
        with patch(
            "app.private_accounts.principal",
            side_effect=HTTPException(status_code=401, detail="Unauthorized"),
        ), patch("app.main.inspect_release_bundle") as inspect, patch(
            "app.storage.persist_generation"
        ) as persist:
            with self.assertRaises(HTTPException) as caught:
                import_generation(GenerationImportRequest(bundle_json="synthetic.json"), self.request)
            self.assertEqual(caught.exception.status_code, 401)
            inspect.assert_not_called()
            persist.assert_not_called()


if __name__ == "__main__":
    unittest.main()
