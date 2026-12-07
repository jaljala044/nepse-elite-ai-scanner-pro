"""P0 regression tests: CSV uploads are capped before multipart spooling.

``_read_csv_upload`` bounded memory, but Starlette had already streamed the
complete part to a spool file before the endpoint ran, so an oversized upload
was still written to disk. The transport guard rejects a declared oversized
``Content-Length`` without reading the body and aborts a chunked body at the cap.
"""
import asyncio
import unittest

from fastapi import HTTPException

from app import main


class CsvUploadGuardTests(unittest.TestCase):
    def _scope(self, path=main.CSV_INGEST_PATH, content_length=None):
        headers = []
        if content_length is not None:
            headers.append((b"content-length", str(content_length).encode()))
        return {"type": "http", "path": path, "headers": headers}

    def _run(self, scope, receive, downstream):
        sent = []

        async def send(message):
            sent.append(message)

        asyncio.run(main.CsvUploadGuardMiddleware(downstream)(scope, receive, send))
        return sent

    def test_declared_oversized_length_is_rejected_without_reading_the_body(self):
        reads = []

        async def receive():
            reads.append(True)
            return {"type": "http.request", "body": b"", "more_body": False}

        async def downstream(scope, receive, send):
            raise AssertionError("the multipart body must not be parsed")

        sent = self._run(
            self._scope(content_length=main.MAX_CSV_REQUEST_BYTES + 1),
            receive,
            downstream,
        )
        self.assertEqual(reads, [], "the body was read before the size check")
        self.assertEqual(sent[0]["status"], 413)
        self.assertIn(b"15 MiB", sent[1]["body"])

    def test_chunked_body_is_aborted_at_the_cap(self):
        chunk = b"x" * (1024 * 1024)
        served = {"chunks": 0}
        consumed = {"bytes": 0}

        async def receive():
            served["chunks"] += 1
            return {"type": "http.request", "body": chunk, "more_body": True}

        async def downstream(scope, receive, send):
            while True:
                message = await receive()
                consumed["bytes"] += len(message.get("body", b""))
                if not message.get("more_body"):
                    break

        with self.assertRaises(HTTPException) as raised:
            self._run(self._scope(), receive, downstream)
        self.assertEqual(raised.exception.status_code, 413)
        self.assertLessEqual(
            consumed["bytes"],
            main.MAX_CSV_REQUEST_BYTES + len(chunk),
            "the guard must stop reading once the cap is crossed",
        )
        self.assertLessEqual(
            served["chunks"], main.MAX_CSV_REQUEST_BYTES // len(chunk) + 2
        )

    def test_exact_cap_is_accepted(self):
        consumed = []

        async def receive():
            return {"type": "http.request", "body": b"x", "more_body": False}

        async def downstream(scope, receive, send):
            consumed.append(await receive())
            await send({"type": "http.response.start", "status": 200, "headers": []})
            await send({"type": "http.response.body", "body": b""})

        sent = self._run(
            self._scope(content_length=main.MAX_CSV_REQUEST_BYTES),
            receive,
            downstream,
        )
        self.assertEqual(sent[0]["status"], 200, "the exact cap must be allowed")
        self.assertEqual(len(consumed), 1)

    def test_malformed_content_length_falls_back_to_stream_counting(self):
        for declared in ("not-a-number", "-1", ""):
            with self.subTest(content_length=declared):
                consumed = []

                async def receive():
                    return {"type": "http.request", "body": b"x",
                            "more_body": False}

                async def downstream(scope, receive, send):
                    consumed.append(await receive())
                    await send({"type": "http.response.start",
                                "status": 200, "headers": []})
                    await send({"type": "http.response.body", "body": b""})

                headers = [(b"content-length", declared.encode())]
                sent = []

                async def send(message):
                    sent.append(message)

                asyncio.run(main.CsvUploadGuardMiddleware(downstream)(
                    {"type": "http", "path": main.CSV_INGEST_PATH,
                     "headers": headers}, receive, send))
                self.assertEqual(sent[0]["status"], 200)
                self.assertEqual(len(consumed), 1)

    def test_small_body_is_passed_through_unchanged(self):
        payload = b"symbol,date,open,high,low,close,volume\n"
        consumed = {"bytes": 0}

        async def receive():
            if consumed["bytes"]:
                return {"type": "http.request", "body": b"", "more_body": False}
            consumed["bytes"] = len(payload)
            return {"type": "http.request", "body": payload, "more_body": False}

        async def downstream(scope, receive, send):
            message = await receive()
            self.assertEqual(message["body"], payload)
            await send({"type": "http.response.start", "status": 200, "headers": []})
            await send({"type": "http.response.body", "body": b"ok"})

        sent = self._run(self._scope(content_length=len(payload)), receive, downstream)
        self.assertEqual(sent[0]["status"], 200)

    def test_other_paths_are_not_inspected(self):
        seen = []

        async def receive():
            raise AssertionError("other routes must not be guarded here")

        async def downstream(scope, receive, send):
            seen.append(scope["path"])
            await send({"type": "http.response.start", "status": 200, "headers": []})
            await send({"type": "http.response.body", "body": b""})

        sent = self._run(
            self._scope(path="/v1/scan", content_length=main.MAX_CSV_REQUEST_BYTES * 4),
            receive,
            downstream,
        )
        self.assertEqual(seen, ["/v1/scan"])
        self.assertEqual(sent[0]["status"], 200)



class CsvUploadAuthOrderTests(unittest.TestCase):
    """Authentication is decided from headers before any upload body is read."""

    SECRET = "k" * 40
    ADMIN = "admin@example.com"

    def setUp(self):
        import os
        import tempfile
        from pathlib import Path
        from unittest.mock import patch

        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        env = patch.dict(os.environ, {
            "NEPSE_DEPLOYMENT_MODE": "production",
            "NEPSE_ALLOW_UNAUTHENTICATED_DEVELOPMENT": "",
            "NEPSE_ENVIRONMENT": "",
            "NEPSE_API_DATABASE": str(Path(self.tmp.name) / "market.duckdb"),
            "NEPSE_PRIVATE_DB": str(Path(self.tmp.name) / "accounts.sqlite3"),
            "NEPSE_PROXY_SECRET": self.SECRET,
            "NEPSE_ADMIN_SUBJECTS": self.ADMIN,
            "NEPSE_PRIVATE_DB_ALLOW_SHARED_PARENT": "1",
        })
        env.start()
        self.addCleanup(env.stop)

    def _post_oversized(self, headers):
        reads = []
        sent = []
        scope = {
            "type": "http", "asgi": {"version": "3.0"},
            "http_version": "1.1", "method": "POST", "scheme": "http",
            "path": main.CSV_INGEST_PATH, "raw_path": main.CSV_INGEST_PATH.encode(),
            "query_string": b"", "root_path": "",
            "headers": headers + [
                (b"content-length", str(main.MAX_CSV_REQUEST_BYTES + 1).encode()),
            ],
            "client": ("127.0.0.1", 1234), "server": ("testserver", 80),
        }

        async def receive():
            reads.append(True)
            return {"type": "http.request", "body": b"", "more_body": False}

        async def send(message):
            sent.append(message)

        asyncio.run(main.app(scope, receive, send))
        return sent, reads

    def test_unauthenticated_oversized_upload_is_401_before_the_body(self):
        sent, reads = self._post_oversized([])
        self.assertEqual(sent[0]["status"], 401)
        self.assertEqual(reads, [], "an unauthenticated body must not be read")

    def test_authenticated_oversized_upload_is_413_before_the_body(self):
        headers = [
            (b"x-nepse-proxy-secret", self.SECRET.encode()),
            (b"x-nepse-subject", self.ADMIN.encode()),
        ]
        sent, reads = self._post_oversized(headers)
        self.assertEqual(sent[0]["status"], 413)
        self.assertEqual(reads, [], "an oversized body must be refused unread")


if __name__ == "__main__":
    unittest.main()
