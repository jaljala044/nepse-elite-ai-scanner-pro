"""Agent 12 Phase 6 — authentication, identity headers and privacy.

Covers header ambiguity (duplicate/conflicting/comma-joined identity headers),
direct backend access without the proxy contract, secret rotation while
requests run concurrently, per-process secret isolation, administrator
demotion on every privileged route, CSV formula injection and private-data
leakage in logs or diagnostics.
"""
import logging
import os
import subprocess
import sys
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from tests.private_store_fixtures import private_temp_directory
from fastapi.testclient import TestClient

from app import main
from app.portfolio_analytics import _csv_safe

SECRET = "p6-" + "s" * 44
NEW_SECRET = "p6-" + "n" * 44
ALICE = "alice@example.com"
BOB = "bob@example.com"
PRIVATE_NAME = "PHASE6-CONFIDENTIAL-BOOK"
PRIVATE_SYMBOL = "PH6SECRETSYM"


def headers(secret=SECRET, subject=ALICE):
    return {"x-nepse-proxy-secret": secret, "x-nepse-subject": subject}


class Phase6AuthTests(unittest.TestCase):
    def setUp(self):
        self.tmp = private_temp_directory()
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        env = patch.dict(os.environ, {
            "NEPSE_DEPLOYMENT_MODE": "production",
            "NEPSE_ALLOW_UNAUTHENTICATED_DEVELOPMENT": "",
            "NEPSE_ENVIRONMENT": "", "NEPSE_ENV": "", "APP_ENV": "",
            "ENVIRONMENT": "", "NEPSE_PRODUCTION": "",
            "NEPSE_API_DATABASE": str(base / "market.duckdb"),
            "NEPSE_PRIVATE_DB": str(base / "private" / "accounts.sqlite3"),
            "NEPSE_PORTFOLIO_DB": str(base / "private" / "portfolios.sqlite3"),
            "NEPSE_PROXY_SECRET": SECRET,
            "NEPSE_ADMIN_SUBJECTS": ALICE,
            "NEPSE_PRIVATE_DB_ALLOW_SHARED_PARENT": "1",
        })
        env.start()
        self.addCleanup(env.stop)
        self.client = TestClient(main.app, raise_server_exceptions=False)
        self.pid = self.client.post(
            "/v1/portfolios", json={"name": PRIVATE_NAME},
            headers=headers()).json()["id"]

    def test_duplicate_or_conflicting_identity_headers_are_refused(self):
        cases = {
            "two secrets": [("x-nepse-proxy-secret", SECRET),
                            ("x-nepse-proxy-secret", "wrong")],
            "two subjects": [("x-nepse-proxy-secret", SECRET),
                             ("x-nepse-subject", ALICE),
                             ("x-nepse-subject", BOB)],
            "comma joined subject": [("x-nepse-proxy-secret", SECRET),
                                     ("x-nepse-subject", f"{ALICE},{BOB}")],
            "comma joined secret": [("x-nepse-proxy-secret", f"{SECRET},{SECRET}"),
                                    ("x-nepse-subject", ALICE)],
        }
        for label, raw in cases.items():
            with self.subTest(case=label):
                reply = self.client.get("/v1/portfolios", headers=raw)
                self.assertEqual(reply.status_code, 401, label)
                self.assertIn("Authentication required", reply.text)

    def test_malformed_credentials_are_refused(self):
        cases = [
            ("no headers", {}),
            ("empty secret", headers(secret="")),
            ("short secret", headers(secret="s" * 31)),
            ("wrong secret", headers(secret="p6-" + "x" * 44)),
            ("secret trailing space", headers(secret=SECRET + " ")),
            ("empty subject", headers(subject="")),
            ("subject whitespace", headers(subject="alice @example.com")),
            ("subject newline", headers(subject="alice\nexample.com")),
            ("subject too long", headers(subject="a" * 201)),
            ("subject slash", headers(subject="alice/../../bob")),
        ]
        for label, raw in cases:
            with self.subTest(case=label):
                self.assertEqual(
                    self.client.get("/v1/portfolios", headers=raw).status_code,
                    401, label)

    def test_header_names_are_case_insensitive_but_unambiguous(self):
        raw = [("X-NEPSE-Proxy-Secret", SECRET), ("X-NEPSE-Subject", ALICE)]
        self.assertEqual(self.client.get("/v1/portfolios", headers=raw).status_code,
                         200)

    def test_direct_backend_access_without_proxy_contract_is_refused(self):
        routes = ["/v1/portfolios", f"/v1/portfolios/{self.pid}/positions",
                  f"/v1/portfolios/{self.pid}/export/transactions",
                  "/v1/account/watchlist", "/v1/imports",
                  "/v1/research/canonical-history/backtest"]
        for route in routes:
            with self.subTest(route=route):
                reply = self.client.get(route)
                self.assertIn(reply.status_code, (401, 403), route)
                self.assertNotIn(PRIVATE_NAME, reply.text)

    def test_secret_rotation_rejects_old_credentials_under_concurrency(self):
        from concurrent.futures import ThreadPoolExecutor
        import traceback

        barrier = threading.Barrier(20, timeout=15)

        def call(use_new):
            barrier.wait()
            try:
                with TestClient(main.app, raise_server_exceptions=True) as client:
                    reply = client.get("/v1/portfolios", headers=headers(
                        secret=NEW_SECRET if use_new else SECRET))
                    return reply.status_code, None
            except Exception as exc:
                # Capture exception class and source locations only. Never log
                # exception messages, request headers, locals or response bodies.
                frames = traceback.extract_tb(exc.__traceback__)
                return None, (type(exc).__name__, [
                    (Path(f.filename).name, f.lineno, f.name) for f in frames
                ])

        with patch.dict(os.environ, {"NEPSE_PROXY_SECRET": NEW_SECRET}):
            with ThreadPoolExecutor(max_workers=20) as pool:
                futures = [pool.submit(call, i % 2 == 0) for i in range(20)]
                results = [f.result(timeout=30) for f in futures]
        self.assertEqual([error for _, error in results if error], [])
        self.assertEqual([code for code, _ in results],
                         [200, 401] * 10)

    def test_secret_is_isolated_per_worker_process(self):
        script = (
            "import os,sys\n"
            f"os.environ['NEPSE_PROXY_SECRET']=sys.argv[1]\n"
            "os.environ['NEPSE_DEPLOYMENT_MODE']='production'\n"
            "from fastapi.testclient import TestClient\n"
            "from app.main import app\n"
            "c=TestClient(app)\n"
            "h=lambda s:{'x-nepse-proxy-secret':s,'x-nepse-subject':'worker@example.com'}\n"
            "print(c.get('/v1/portfolios',headers=h(sys.argv[1])).status_code,"
            "c.get('/v1/portfolios',headers=h(sys.argv[2])).status_code)\n"
        )
        def worker_env(label):
            root = Path(self.tmp.name) / str(label)
            return dict(os.environ, PYTHONPATH=os.getcwd(),
                        NEPSE_API_DATABASE=str(root / "market.duckdb"),
                        NEPSE_PRIVATE_DB=str(root / "private" / "a.sqlite3"),
                        NEPSE_PORTFOLIO_DB=str(root / "private" / "p.sqlite3"),
                        NEPSE_PRIVATE_DB_ALLOW_SHARED_PARENT="1")

        processes = [
            subprocess.Popen([sys.executable, "-c", script, own, other],
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             text=True, env=worker_env(label))
            for label, (own, other) in enumerate(
                ((SECRET, NEW_SECRET), (NEW_SECRET, SECRET)))
        ]
        outputs = []
        for process in processes:
            out, err = process.communicate(timeout=90)
            self.assertEqual(process.returncode, 0, err[-800:])
            outputs.append(out.strip())
        self.assertEqual(outputs, ["200 401", "200 401"])

    def test_administrator_demotion_blocks_every_privileged_route(self):
        privileged = [
            ("post", "/v1/ingest/csv", {"files": {"file": ("x.csv", b"symbol\nNABIL\n", "text/csv")}}),
            ("post", "/v1/imports", {"json": {"files": ["x"]}}),
            ("post", "/v1/research/canonical-history/backtest", {}),
        ]
        with patch.dict(os.environ, {"NEPSE_ADMIN_SUBJECTS": ""}):
            for method, route, kwargs in privileged:
                with self.subTest(route=route):
                    reply = getattr(self.client, method)(route, headers=headers(),
                                                         **kwargs)
                    self.assertEqual(reply.status_code, 403, route)
                    self.assertNotIn("NABIL", reply.text)
        # A non-admin subject is refused even while another admin exists.
        for method, route, kwargs in privileged:
            reply = getattr(self.client, method)(route, headers=headers(subject=BOB),
                                                 **kwargs)
            self.assertEqual(reply.status_code, 403, route)

    def test_export_neutralizes_spreadsheet_formulas(self):
        dangerous = ["=cmd|' /C calc'!A0", "+1+1", "-2+3", "@SUM(A1)", "\tTAB", "\rCR"]
        for value in dangerous:
            with self.subTest(value=value):
                self.assertTrue(_csv_safe(value).startswith("'"), value)
        # The established contract quotes every dangerous prefix, including
        # negative-looking cells, rather than trying to classify numbers.
        self.assertEqual(_csv_safe("-12.50"), "'-12.50")
        self.assertEqual(_csv_safe("NABIL"), "NABIL")
        self.assertEqual(_csv_safe(None), "")
        self.assertEqual(_csv_safe(10), "10")
        # A name that would be a formula is stored verbatim (data integrity)
        # but never exported raw; the export cell is neutralized.
        risky = self.client.post("/v1/portfolios",
                                 json={"name": "=HYPERLINK(\"http://x\")"},
                                 headers=headers())
        self.assertEqual(risky.status_code, 201)
        pid = risky.json()["id"]
        self.client.post(f"/v1/portfolios/{pid}/transactions", headers=headers(),
                         json={"symbol": "NABIL", "side": "BUY", "quantity": 1,
                               "price": 1, "trade_date": "2025-01-02"})
        export = self.client.get(f"/v1/portfolios/{pid}/export/transactions",
                                 headers=headers())
        self.assertEqual(export.status_code, 200)
        for line in export.text.splitlines()[1:]:
            first = line.split(",")[0]
            self.assertFalse(first.startswith(("=", "+", "-", "@")), line)
        self.assertNotIn("=HYPERLINK", export.text)

    def test_private_values_do_not_leak_into_logs_or_diagnostics(self):
        self.client.put("/v1/account/watchlist",
                        json={"symbols": [PRIVATE_SYMBOL]}, headers=headers())
        logger = logging.getLogger()
        records = []

        class Capture(logging.Handler):
            def emit(self, record):
                records.append(record.getMessage())

        handler = Capture()
        logger.addHandler(handler)
        previous = logger.level
        logger.setLevel(logging.DEBUG)
        try:
            self.client.get("/v1/portfolios", headers=headers())
            self.client.get(f"/v1/portfolios/{self.pid}/export/transactions",
                            headers=headers())
            self.client.get("/v1/account/watchlist", headers=headers())
            self.client.get("/v1/portfolios", headers=headers(secret="wrong"))
            self.client.get("/v1/portfolios/evidence-runtime", headers=headers())
        finally:
            logger.removeHandler(handler)
            logger.setLevel(previous)
        blob = "\n".join(records)
        for secret in (PRIVATE_NAME, PRIVATE_SYMBOL, SECRET):
            self.assertNotIn(secret, blob)
        runtime = self.client.get("/v1/portfolios/evidence-runtime", headers=headers())
        self.assertEqual(runtime.status_code, 200)
        for secret in (PRIVATE_NAME, PRIVATE_SYMBOL, SECRET):
            self.assertNotIn(secret, runtime.text)


if __name__ == "__main__":
    unittest.main()
