import base64
import hashlib
import os
import unittest
from unittest.mock import patch
from starlette.responses import JSONResponse
from starlette.testclient import TestClient
from app.render_preview import PrivatePreview


async def echo(scope, receive, send):
    headers = dict(scope["headers"])
    await JSONResponse({"subject": headers.get(b"x-nepse-subject", b"").decode(),
                        "secret_present": b"x-nepse-proxy-secret" in headers,
                        "authorization_present": b"authorization" in headers})(scope, receive, send)


class PreviewTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(PrivatePreview(echo))
        self.env = patch.dict(os.environ, {
            "NEPSE_DEPLOYMENT_MODE": "private",
            "NEPSE_PREVIEW_USER": "reviewer",
            "NEPSE_PREVIEW_PASSWORD_SHA256": hashlib.sha256(b"test-only-password").hexdigest(),
            "NEPSE_PROXY_SECRET": "test-only-" + "x" * 32,
            "NEPSE_ADMIN_SUBJECTS": "",
        })
        self.env.start()
        self.addCleanup(self.env.stop)
        self.auth = {"Authorization": "Basic " + base64.b64encode(b"reviewer:test-only-password").decode()}

    def test_health_public(self):
        self.assertEqual(self.client.get("/health").status_code, 200)

    def test_no_credentials(self):
        response = self.client.get("/terminal/")
        self.assertEqual(response.status_code, 401)
        self.assertIn("Basic", response.headers["WWW-Authenticate"])

    def test_forged_proxy_headers(self):
        self.assertEqual(self.client.get("/terminal/", headers={
            "X-Nepse-Proxy-Secret": os.environ["NEPSE_PROXY_SECRET"],
            "X-Nepse-Subject": "admin"}).status_code, 401)

    def test_authenticated_headers_replaced(self):
        response = self.client.get("/terminal/", headers={**self.auth, "X-Nepse-Subject": "admin"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"subject": "staging-preview-reviewer",
                                           "secret_present": True, "authorization_present": False})
        self.assertIn("no-store", response.headers["Cache-Control"])

    def test_bad_password(self):
        self.assertEqual(self.client.get("/terminal/", headers={"Authorization": "Basic " +
            base64.b64encode(b"reviewer:wrong").decode()}).status_code, 401)

    def test_read_only(self):
        self.assertEqual(self.client.post("/v1/ingest/csv", headers=self.auth).status_code, 405)
        self.assertEqual(self.client.get("/v1/portfolios", headers=self.auth).status_code, 403)
        self.assertEqual(self.client.get("/v1/chart-preferences", headers=self.auth).status_code, 403)

    def test_missing_configuration(self):
        with patch.dict(os.environ, {"NEPSE_PREVIEW_PASSWORD_SHA256": ""}):
            self.assertEqual(self.client.get("/terminal/", headers=self.auth).status_code, 503)

    def test_admin_configuration_fails_closed(self):
        with patch.dict(os.environ, {"NEPSE_ADMIN_SUBJECTS": "admin"}):
            self.assertEqual(self.client.get("/terminal/", headers=self.auth).status_code, 503)

    def test_scan_only_post_exception(self):
        self.assertEqual(self.client.post("/v1/scan", headers=self.auth, json={}).status_code, 200)
        self.assertEqual(self.client.post("/v1/scan", json={}).status_code, 401)
        self.assertEqual(self.client.post("/v1/scan/other", headers=self.auth).status_code, 405)
        self.assertEqual(self.client.post("/v1/portfolios", headers=self.auth).status_code, 405)
        self.assertEqual(self.client.put("/v1/scan", headers=self.auth).status_code, 405)
