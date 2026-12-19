import unittest
from concurrent.futures import ThreadPoolExecutor
from time import sleep, monotonic
from datetime import date
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.news_feed import (
    SOURCES, MAX_RESPONSE_BYTES, MAX_HTML_NESTING, MAX_HTML_NODES, _TreeParser, _fetch_source, _publication_sort_key, parse_rss_feed, parse_html_feed, get_news, _refresh_news, router,
)


class NewsPublisherParserTests(unittest.TestCase):
    def test_config_has_all_seven_requested_publishers(self):
        self.assertEqual(
            {source["id"] for source in SOURCES},
            {"artha_kendra", "mero_lagani", "share_sansar", "nepali_paisa",
             "insurance_khabar", "bajarko_chirfar", "nepse_bajar"},
        )

    def test_rss_parser_keeps_only_headline_and_original_link(self):
        source = next(x for x in SOURCES if x["id"] == "bajarko_chirfar")
        xml = b"""<?xml version="1.0"?><rss><channel><item>
        <title>Dividend declared by company</title>
        <link>https://bajarkochirfar.com/sample-story/</link>
        <pubDate>Tue, 15 Dec 2026 08:24:58 +0000</pubDate>
        <description>FULL ARTICLE BODY MUST NOT BE COPIED</description>
        </item></channel></rss>"""
        rows = parse_rss_feed(source, xml)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["title"], "Dividend declared by company")
        self.assertEqual(rows[0]["publisher_id"], "bajarko_chirfar")
        self.assertNotIn("FULL ARTICLE", str(rows[0]))
        self.assertEqual(rows[0]["published_date"], "2026-12-15")

    def test_html_parser_extracts_article_headline_and_rejects_external_links(self):
        source = next(x for x in SOURCES if x["id"] == "mero_lagani")
        html = b"""<html><body><div><h3><a href="/NewsDetail.aspx?newsID=123">
        Prime Commercial Bank announces dividend</a></h3><time>Dec 15, 2026 03:10 PM</time></div>
        <a href="https://evil.example/NewsDetail.aspx?newsID=2">Malicious headline</a></body></html>"""
        rows = parse_html_feed(source, html)
        self.assertEqual(len(rows), 1)
        self.assertIn("Prime Commercial Bank", rows[0]["title"])
        self.assertEqual(rows[0]["published_date"], "2026-12-15")

    def test_share_sansar_date_is_read_from_article_slug(self):
        source = next(x for x in SOURCES if x["id"] == "share_sansar")
        html = b'<h3><a href="/newsdetail/test-headline-2026-12-15">Latest NEPSE market headline</a></h3>'
        rows = parse_html_feed(source, html)
        self.assertEqual(rows[0]["published_date"], "2026-12-15")

    def test_non_https_or_unapproved_hosts_are_not_returned(self):
        source = next(x for x in SOURCES if x["id"] == "nepse_bajar")
        xml = b"""<rss><channel><item><title>Valid length headline</title>
        <link>http://www.nepsebajar.com/story/</link><pubDate>Tue, 15 Dec 2026 08:24:58 +0000</pubDate></item>
        <item><title>External headline must be rejected</title><link>https://evil.example/story/</link></item>
        </channel></rss>"""
        self.assertEqual(parse_rss_feed(source, xml), [])

    def test_fetch_rejects_cross_host_redirect_before_second_request(self):
        source = next(x for x in SOURCES if x["id"] == "nepse_bajar")
        class RedirectResponse:
            is_redirect = True
            headers = {"location": "http://127.0.0.1/latest/meta-data"}
            url = source["url"]
            def __enter__(self): return self
            def __exit__(self, *_args): return False
        class FakeClient:
            def __init__(self, **_kwargs): self.urls = []
            def __enter__(self): return self
            def __exit__(self, *_args): return False
            def stream(self, method, url):
                self.urls.append(url)
                return RedirectResponse()
        fake = FakeClient()
        with patch("app.news_feed.httpx.Client", return_value=fake):
            rows, status = _fetch_source(source, 0)
        self.assertEqual(rows, [])
        self.assertEqual(status["status"], "unavailable")
        self.assertEqual(fake.urls, [source["url"]])

    def test_fetch_rejects_compressed_body_before_decompression(self):
        source = next(x for x in SOURCES if x["id"] == "nepse_bajar")
        class Response:
            is_redirect = False
            headers = {"content-encoding": "gzip"}
            url = source["url"]
            def __enter__(self): return self
            def __exit__(self, *_args): return False
            def raise_for_status(self): return None
            def iter_raw(self, chunk_size=None):
                raise AssertionError("compressed response must be rejected before body iteration")
                yield b""
        class FakeClient:
            def __enter__(self): return self
            def __exit__(self, *_args): return False
            def stream(self, method, url): return Response()
        with patch("app.news_feed.httpx.Client", return_value=FakeClient()):
            rows, status = _fetch_source(source, 0)
        self.assertEqual(rows, [])
        self.assertEqual(status["status"], "unavailable")
        self.assertEqual(status["error"], "ValueError")

    def test_fetch_caps_streamed_response_size(self):
        source = next(x for x in SOURCES if x["id"] == "nepse_bajar")
        class LargeResponse:
            is_redirect = False
            headers = {"content-length": str(MAX_RESPONSE_BYTES + 1)}
            url = source["url"]
            def __enter__(self): return self
            def __exit__(self, *_args): return False
            def raise_for_status(self): return None
            def iter_raw(self, chunk_size=None): yield b"x" * (MAX_RESPONSE_BYTES + 1)
        class FakeClient:
            def __enter__(self): return self
            def __exit__(self, *_args): return False
            def stream(self, method, url): return LargeResponse()
        with patch("app.news_feed.httpx.Client", return_value=FakeClient()):
            rows, status = _fetch_source(source, 0)
        self.assertEqual(rows, [])
        self.assertEqual(status["status"], "unavailable")
        self.assertEqual(status["error"], "ValueError")

    def test_fetch_uses_short_per_read_timeout_and_bounded_decoded_chunks(self):
        source = next(x for x in SOURCES if x["id"] == "nepse_bajar")
        class Response:
            is_redirect = False
            headers = {}
            url = source["url"]
            def __enter__(self): return self
            def __exit__(self, *_args): return False
            def raise_for_status(self): return None
            def iter_raw(self, chunk_size=None):
                self.chunk_size = chunk_size
                yield b"<rss><channel></channel></rss>"
        response = Response()
        class FakeClient:
            def __init__(self, **kwargs): self.timeout = kwargs["timeout"]
            def __enter__(self): return self
            def __exit__(self, *_args): return False
            def stream(self, method, url): return response
        fake = FakeClient(timeout=None)
        with patch("app.news_feed.httpx.Client", return_value=fake) as client:
            rows, status = _fetch_source(source, 0)
        timeout = client.call_args.kwargs["timeout"]
        self.assertLessEqual(timeout.read, 2.0)
        self.assertLessEqual(timeout.connect, 2.0)
        self.assertEqual(response.chunk_size, 64 * 1024)
        self.assertEqual(rows, [])
        self.assertEqual(status["status"], "empty")

    def test_fetch_caps_stream_when_content_length_is_missing(self):
        source = next(x for x in SOURCES if x["id"] == "nepse_bajar")
        class StreamingResponse:
            is_redirect = False
            headers = {}
            url = source["url"]
            def __enter__(self): return self
            def __exit__(self, *_args): return False
            def raise_for_status(self): return None
            def iter_raw(self, chunk_size=None):
                self.chunk_size = chunk_size
                yield b"x" * (MAX_RESPONSE_BYTES // 2)
                yield b"y" * (MAX_RESPONSE_BYTES // 2)
                yield b"z" * 1
        class FakeClient:
            def __enter__(self): return self
            def __exit__(self, *_args): return False
            def stream(self, method, url): return StreamingResponse()
        with patch("app.news_feed.httpx.Client", return_value=FakeClient()):
            rows, status = _fetch_source(source, 0)
        self.assertEqual(rows, [])
        self.assertEqual(status["status"], "unavailable")
        self.assertEqual(status["error"], "ValueError")


    def test_rss_requires_explicit_article_link_and_does_not_use_atom_updated_as_published(self):
        source = next(x for x in SOURCES if x["id"] == "nepse_bajar")
        xml = b"""<feed xmlns="http://www.w3.org/2005/Atom">
          <entry><title>Headline without an article URL</title>
            <updated>2026-12-17T09:30:00Z</updated></entry>
          <entry><title>Linked headline with update only</title>
            <link href="https://www.nepsebajar.com/story/1"/>
            <updated>2026-12-17T09:30:00Z</updated></entry>
        </feed>"""
        rows = parse_rss_feed(source, xml)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["source_url"], "https://www.nepsebajar.com/story/1")
        self.assertIsNone(rows[0]["published_at"])
        self.assertIsNone(rows[0]["published_date"])

    def test_english_date_only_publication_keeps_date_without_inventing_midnight(self):
        source = next(x for x in SOURCES if x["id"] == "nepse_bajar")
        xml = b"""<rss><channel><item><title>Company announces annual results</title>
        <link>https://www.nepsebajar.com/story/english-date</link>
        <pubDate>Dec 17, 2026</pubDate></item></channel></rss>"""
        rows = parse_rss_feed(source, xml)
        self.assertEqual(rows[0]["published_date"], "2026-12-17")
        self.assertIsNone(rows[0]["published_at"])
        self.assertEqual(rows[0]["timestamp_status"], "date_only")

    def test_date_only_publication_keeps_date_without_inventing_midnight(self):
        source = next(x for x in SOURCES if x["id"] == "nepse_bajar")
        xml = b"""<rss><channel><item><title>Company announces annual results</title>
        <link>https://www.nepsebajar.com/story/2</link>
        <pubDate>2026-12-17</pubDate></item></channel></rss>"""
        rows = parse_rss_feed(source, xml)
        self.assertEqual(rows[0]["published_date"], "2026-12-17")
        self.assertIsNone(rows[0]["published_at"])
        self.assertEqual(rows[0]["timestamp_status"], "date_only")

    def test_timezone_unknown_datetime_preserves_local_date_without_instant(self):
        from app.news_feed import _parse_date
        self.assertEqual(_parse_date("2026-12-17T09:30:00"), (None, "2026-12-17"))

    def test_publication_timestamps_are_normalized_by_instant(self):
        source = next(x for x in SOURCES if x["id"] == "nepse_bajar")
        xml = b"""<rss><channel><item><title>Published headline</title>
        <link>https://www.nepsebajar.com/story/instant</link>
        <pubDate>2026-12-17T09:00:00+05:45</pubDate></item></channel></rss>"""
        rows = parse_rss_feed(source, xml)
        self.assertEqual(rows[0]["published_at"], "2026-12-17T03:15:00Z")
        self.assertEqual(rows[0]["published_date"], "2026-12-17")

    def test_image_only_link_does_not_hide_text_headline_for_same_article(self):
        source = next(x for x in SOURCES if x["id"] == "mero_lagani")
        html = b"""<div>
          <a href="/NewsDetail.aspx?newsID=456"><img src="/thumb.jpg" alt="thumbnail"/></a>
          <a href="/NewsDetail.aspx?newsID=456">Company announces annual financial results</a>
        </div>"""
        rows = parse_html_feed(source, html)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["title"], "Company announces annual financial results")

    def test_html_headline_event_date_is_not_publication_metadata(self):
        source = next(x for x in SOURCES if x["id"] == "mero_lagani")
        html = b"""<div><h3><a href="/NewsDetail.aspx?newsID=456">
        AGM scheduled for 2026-12-20 at company headquarters</a></h3></div>"""
        rows = parse_html_feed(source, html)
        self.assertEqual(len(rows), 1)
        self.assertIsNone(rows[0]["published_date"])

    def test_html_publication_time_does_not_leak_from_shared_listing_container(self):
        source = next(x for x in SOURCES if x["id"] == "mero_lagani")
        html = b"""<div class="listing">
          <article><h3><a href="/NewsDetail.aspx?newsID=456">First company announces dividend</a></h3>
            <time datetime="2026-12-15T10:00:00+05:45"></time></article>
          <article><h3><a href="/NewsDetail.aspx?newsID=457">Second company announces annual results</a></h3></article>
        </div>"""
        rows = parse_html_feed(source, html)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["published_date"], "2026-12-15")
        second = next(row for row in rows if row["source_url"].endswith("newsID=457"))
        self.assertIsNone(second["published_date"])
        self.assertIsNone(second["published_at"])

    def test_html_image_anchor_does_not_claim_headline_url(self):
        source = next(x for x in SOURCES if x["id"] == "mero_lagani")
        html = b"""<div class="news-card">
          <a href="/NewsDetail.aspx?newsID=789"><img src="/thumb.jpg" alt=""/></a>
          <a href="/NewsDetail.aspx?newsID=789">Actual company announces dividend headline</a>
          <p>Long descriptive excerpt must not replace the headline.</p>
        </div>"""
        rows = parse_html_feed(source, html)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["title"], "Actual company announces dividend headline")

    def test_publication_sort_uses_utc_instants_not_offset_strings(self):
        older = _publication_sort_key("2026-12-15T10:00:00+05:45", "2026-12-15")
        newer = _publication_sort_key("2026-12-15T08:00:00+00:00", "2026-12-15")
        self.assertLess(older, newer)
        self.assertLess(_publication_sort_key(None, "2026-12-15"), newer)

    def test_rights_shares_plural_category_is_recognized(self):
        source = next(x for x in SOURCES if x["id"] == "nepse_bajar")
        xml = b"""<rss><channel><item><title>Company announces rights shares issuance</title>
        <link>https://www.nepsebajar.com/story/3</link></item></channel></rss>"""
        rows = parse_rss_feed(source, xml)
        self.assertEqual(rows[0]["category"], "Rights shares")

    def test_book_closure_category_is_recognized(self):
        source = next(x for x in SOURCES if x["id"] == "nepse_bajar")
        xml = b"""<rss><channel><item><title>NABIL book closure date announced</title>
        <link>https://www.nepsebajar.com/story/book-closure</link></item></channel></rss>"""
        rows = parse_rss_feed(source, xml)
        self.assertEqual(rows[0]["category"], "Book closure")

    def test_annual_report_category_is_recognized(self):
        source = next(x for x in SOURCES if x["id"] == "nepse_bajar")
        xml = b"""<rss><channel><item><title>Company publishes annual report</title>
        <link>https://www.nepsebajar.com/story/annual-report</link></item></channel></rss>"""
        rows = parse_rss_feed(source, xml)
        self.assertEqual(rows[0]["category"], "Financial reports")

    def test_html_parser_bounds_deeply_nested_input(self):
        source = next(x for x in SOURCES if x["id"] == "mero_lagani")
        html = ("<div>" * 300 + '<a href="/NewsDetail.aspx?newsID=789">Valid headline after nesting</a>' + "</div>" * 300).encode()
        parser = _TreeParser()
        parser.feed(html.decode("utf-8"))
        rows = parse_html_feed(source, html)
        self.assertLessEqual(len(rows), 1)
        self.assertLessEqual(len(parser.stack), MAX_HTML_NESTING)
        self.assertLessEqual(parser.node_count, MAX_HTML_NODES)


    def test_unapproved_publishers_are_not_contacted(self):
        from app.news_feed import PUBLISHER_ACCESS_APPROVALS
        with patch("app.news_feed._fetch_source") as fetch:
            result = _refresh_news()
        fetch.assert_not_called()
        self.assertEqual(len(result["publishers"]), len(SOURCES))
        self.assertEqual({row["status"] for row in result["publishers"]}, {"pending_approval"})
        self.assertEqual(result["items"], [])
        self.assertEqual(result["status"], "unavailable")

    def test_refresh_returns_healthy_publishers_without_waiting_for_expired_fetch(self):
        from app import news_feed as news_module
        from threading import Event
        slow_finished = Event()
        def fake_fetch(source, index):
            if index == 0:
                sleep(0.4)
                slow_finished.set()
                return [], {"publisher_id": source["id"], "publisher": source["name"],
                            "status": "empty", "headline_count": 0}
            return [], {"publisher_id": source["id"], "publisher": source["name"],
                        "status": "empty", "headline_count": 0}
        started = monotonic()
        with (
            patch.dict("app.news_feed.PUBLISHER_ACCESS_APPROVALS",
                       {source["id"]: True for source in SOURCES}),
            patch("app.news_feed._publisher_cursor", 0),
            patch("app.news_feed._fetch_source", side_effect=fake_fetch),
            patch("app.news_feed.PUBLISHER_FETCH_DEADLINE_SECONDS", 0.05),
            patch("app.news_feed.PUBLISHER_COLLECTION_GRACE_SECONDS", 0.05),
        ):
            result = _refresh_news()
        elapsed = monotonic() - started
        self.assertLess(elapsed, 0.3, "expired publisher work must not block healthy publisher results")
        self.assertEqual(len(result["publishers"]), len(SOURCES))
        timed_out = [row for row in result["publishers"] if row.get("error") == "TimeoutError"]
        self.assertEqual(len(timed_out), 1)
        self.assertEqual(timed_out[0]["publisher_id"], SOURCES[0]["id"])
        self.assertEqual(sum(row["status"] == "deferred" for row in result["publishers"]), 4)
        self.assertTrue(all(row["retrieved_at"] is None for row in result["publishers"]
                            if row["status"] == "deferred"))
        self.assertEqual(result["status"], "partial")
        sleep(0.4)
        self.assertTrue(slow_finished.is_set())

    def test_concurrent_cache_misses_share_one_refresh(self):
        from app import news_feed as news_module
        with news_module._cache_lock:
            news_module._cache.clear()
            news_module._cache["expires"] = 0.0
        calls = []
        from threading import Lock
        calls_lock = Lock()
        def fake_fetch(source, index):
            with calls_lock:
                calls.append(index)
            sleep(0.03)
            return [], {"publisher_id": source["id"], "publisher": source["name"],
                         "status": "empty", "headline_count": 0}
        try:
            with (
                patch.dict("app.news_feed.PUBLISHER_ACCESS_APPROVALS",
                           {source["id"]: True for source in SOURCES}),
                patch("app.news_feed._publisher_cursor", 0),
                patch("app.news_feed._fetch_source", side_effect=fake_fetch),
            ):
                with ThreadPoolExecutor(max_workers=5) as pool:
                    results = list(pool.map(lambda _index: get_news(), range(5)))
            self.assertEqual(len(calls), 3, "only the immediately runnable bounded batch is submitted")
            self.assertEqual(len({result["retrieved_at"] for result in results}), 1)
            self.assertEqual(results[0]["available_publishers"], 3)
            self.assertEqual(sum(row["status"] == "deferred" for row in results[0]["publishers"]), 4)
            self.assertEqual(results[0]["status"], "partial")
        finally:
            with news_module._cache_lock:
                news_module._cache.clear()
                news_module._cache["expires"] = 0.0


    def test_approved_publishers_are_rotated_without_queued_starvation(self):
        from app import news_feed as news_module
        calls = []
        def fake_fetch(source, index):
            calls.append(index)
            return [], {"publisher_id": source["id"], "publisher": source["name"],
                        "status": "empty", "headline_count": 0}
        with (
            patch.dict("app.news_feed.PUBLISHER_ACCESS_APPROVALS",
                       {source["id"]: True for source in SOURCES}),
            patch.object(news_module, "_publisher_cursor", 0),
            patch("app.news_feed._fetch_source", side_effect=fake_fetch),
        ):
            results = [_refresh_news() for _ in range(3)]
        batches = [set(calls[i:i + 3]) for i in (0, 3, 6)]
        self.assertTrue(all(len(batch) <= 3 for batch in batches))
        self.assertEqual(set().union(*batches), set(range(len(SOURCES))))
        self.assertTrue(all(sum(row["status"] == "deferred" for row in r["publishers"]) ==
                            len(SOURCES) - min(3, len(SOURCES)) for r in results))


class NewsRouteTests(unittest.TestCase):
    def setUp(self):
        app = FastAPI()
        app.include_router(router)
        self.client = TestClient(app)
        self.payload = {
            "status": "partial", "publisher_count": 7, "available_publishers": 7,
            "retrieved_at": "2026-12-15T12:00:00Z", "cache_ttl_seconds": 180,
            "freshness": "publisher_listing_checked_at_retrieval", "publishers": [],
            "items": [
                {"id": "a:1", "publisher_id": "artha_kendra", "title": "NABIL announces dividend",
                 "symbol": None, "category": "Dividend / bonus", "published_date": "2026-12-14"},
                {"id": "m:2", "publisher_id": "mero_lagani", "title": "Prime Commercial Bank market news",
                 "symbol": None, "category": "General market news", "published_date": "2026-12-15"},
            ],
        }

    def test_publisher_and_date_filters(self):
        with patch("app.news_feed.get_news", return_value=self.payload):
            response = self.client.get("/v1/news", params={"publisher": "artha_kendra", "date_from": "2026-12-14"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["count"], 1)
        self.assertEqual(response.json()["items"][0]["publisher_id"], "artha_kendra")

    def test_timezone_unknown_publication_label_remains_in_its_local_date_filter(self):
        payload = {**self.payload, "items": [{
            "id": "m:3", "publisher_id": "mero_lagani",
            "title": "NABIL announces annual results", "symbol": None,
            "category": "Financial results", "published_at": None,
            "published_date": "2026-12-17",
        }]}
        with patch("app.news_feed.get_news", return_value=payload):
            response = self.client.get("/v1/news", params={
                "date_from": "2026-12-17", "date_to": "2026-12-17",
            })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["count"], 1)

    def test_symbol_filter_matches_exact_headline_token(self):
        with patch("app.news_feed.get_news", return_value=self.payload):
            response = self.client.get("/v1/news", params={"symbol": "NABIL"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["count"], 1)

    def test_invalid_publisher_and_reversed_date_range_rejected(self):
        with patch("app.news_feed.get_news", return_value=self.payload):
            bad_publisher = self.client.get("/v1/news", params={"publisher": "not_a_publisher"})
            reversed_dates = self.client.get("/v1/news", params={"date_from": "2026-12-16", "date_to": "2026-12-15"})
        self.assertEqual(bad_publisher.status_code, 422)
        self.assertEqual(reversed_dates.status_code, 422)


class NewsApplicationIntegrationTests(unittest.TestCase):
    def test_main_application_serves_news_from_cached_provider_payload(self):
        from app.main import app
        payload = {
            "status": "partial", "publisher_count": 7, "available_publishers": 0,
            "retrieved_at": "2026-12-15T12:00:00Z", "cache_ttl_seconds": 180,
            "freshness": "publisher_listing_checked_at_retrieval", "publishers": [],
            "items": [],
        }
        with patch("app.news_feed.get_news", return_value=payload):
            response = TestClient(app).get("/v1/news")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["publisher_count"], 7)
        self.assertEqual(response.json()["items"], [])


if __name__ == "__main__":
    unittest.main()
