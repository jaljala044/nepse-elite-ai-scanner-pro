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


if __name__ == "__main__":
    unittest.main()
