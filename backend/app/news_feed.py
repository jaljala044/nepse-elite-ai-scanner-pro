"""Headline-only aggregation from seven public Nepal financial-news publishers.

This adapter fetches publisher RSS/HTML listing pages, stores no article bodies,
and links every headline to its publisher's original article. It does not use
NEPSE APIs, official documents, or any mirror feed.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed, TimeoutError as FuturesTimeoutError
from datetime import date, datetime, timezone
from email.utils import parsedate_to_datetime
from html import unescape
from html.parser import HTMLParser
from threading import Lock
from time import monotonic
from typing import Any
from urllib.parse import urljoin, urlparse
import hashlib
import re
import xml.etree.ElementTree as ET

import httpx
from fastapi import APIRouter, HTTPException, Query

CACHE_TTL_SECONDS = 180
MAX_RESPONSE_BYTES = 5 * 1024 * 1024
MAX_ITEMS_PER_SOURCE = 40
MAX_HTML_NESTING = 128
MAX_HTML_NODES = 100000
PUBLISHER_FETCH_DEADLINE_SECONDS = 12.0
PUBLISHER_COLLECTION_GRACE_SECONDS = 0.5
MAX_CONCURRENT_PUBLISHERS = 3
USER_AGENT = "NEPSE-Elite-News-Headlines/1.0 (publisher-linked headline index)"
SOURCES: tuple[dict[str, str], ...] = (
    {"id": "artha_kendra", "name": "Artha Kendra", "kind": "html",
     "url": "https://arthakendra.com/category/nepse", "host": "arthakendra.com",
     "article": r"/news/\d+"},
    {"id": "mero_lagani", "name": "Mero Lagani", "kind": "html",
     "url": "https://merolagani.com/NewsList.aspx?id=0&popular=false", "host": "merolagani.com",
     "article": r"/NewsDetail\.aspx"},
    {"id": "share_sansar", "name": "ShareSansar", "kind": "html",
     "url": "https://www.sharesansar.com/news-page", "host": "www.sharesansar.com",
     "article": r"/newsdetail/"},
    {"id": "nepali_paisa", "name": "Nepali Paisa", "kind": "html",
     "url": "https://nepalipaisa.com/news", "host": "nepalipaisa.com",
     "article": r"/news-detail/\d+"},
    {"id": "insurance_khabar", "name": "Insurance Khabar", "kind": "rss",
     "url": "https://english.insurancekhabar.com/feed/", "host": "english.insurancekhabar.com",
     "article": r"/"},
    {"id": "bajarko_chirfar", "name": "Bajarko Chirfar", "kind": "rss",
     "url": "https://bajarkochirfar.com/feed/", "host": "bajarkochirfar.com",
     "article": r"/"},
    {"id": "nepse_bajar", "name": "Nepse Bajar", "kind": "rss",
     "url": "https://www.nepsebajar.com/feed/", "host": "www.nepsebajar.com",
     "article": r"/"},
)
SOURCE_BY_ID = {source["id"]: source for source in SOURCES}
# External source-use review is not present yet. Keep every publisher disabled
# until its automated-access, cache/display-rights and rate-limit evidence is accepted.
PUBLISHER_ACCESS_APPROVALS = {source["id"]: False for source in SOURCES}
SYMBOL_RE = re.compile(r"^[A-Z0-9]{2,12}$")
DATE_PATTERNS = (
    re.compile(r"\b(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+\d{1,2},?\s+\d{4}(?:[,\s]+\d{1,2}:\d{2}\s*(?:AM|PM))?", re.I),
    re.compile(r"\b\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2})?(?:Z|[+-]\d{2}:?\d{2})?)?"),
    re.compile(r"२०८[०-९]{1,2}\s+[^\s,]+(?:\s+\d{1,2}\s+गते)?(?:\s+\d{1,2}:\d{2})?"),
)
CATEGORY_RULES = (
    ("Book closure", re.compile(r"book\\s+clos(?:ure|ing)|book-close|बुक\\s*क्लोज|बुक\\s*बन्द", re.I)),
    ("Dividend / bonus", re.compile(r"dividend|लाभांश|बोनस", re.I)),
    ("AGM / SGM", re.compile(r"\bAGM\b|\bSGM\b|साधारण सभा", re.I)),
    ("Rights shares", re.compile(r"rights?\s+shares?|हकप्रद", re.I)),
    ("IPO / FPO", re.compile(r"\bIPO\b|\bFPO\b|आइपीओ|आईपीओ", re.I)),
    ("Financial reports", re.compile(r"annual report|quarterly report|financial report|वार्षिक प्रतिवेदन|वित्तीय प्रतिवेदन", re.I)),
    ("Financial results", re.compile(r"financial result|quarterly|वित्तीय विवरण|नाफा|घाटा", re.I)),
    ("Insurance", re.compile(r"insurance|बीमा|बिमक", re.I)),
    ("Banking", re.compile(r"bank|बैंक|बैंकिङ", re.I)),
    ("NEPSE / market", re.compile(r"NEPSE|नेप्से|सेयर बजार|शेयर बजार|stock market", re.I)),
)

router = APIRouter()
_cache_lock = Lock()
_refresh_lock = Lock()
_publisher_cursor_lock = Lock()
_publisher_cursor = 0
_cache: dict[str, Any] = {"expires": 0.0}


class _Node:
    __slots__ = ("tag", "attrs", "parent", "children")
    def __init__(self, tag: str, attrs: dict[str, str], parent: "_Node | None"):
        self.tag, self.attrs, self.parent, self.children = tag, attrs, parent, []

    def text(self) -> str:
        return " ".join(child if isinstance(child, str) else child.text() for child in self.children)


class _TreeParser(HTMLParser):
    VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link",
            "meta", "param", "source", "track", "wbr"}
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = _Node("document", {}, None)
        self.stack = [self.root]
        self.node_count = 0
        self.overflow_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]):
        tag = tag.lower()
        if self.overflow_depth:
            if tag not in self.VOID:
                self.overflow_depth += 1
            return
        if len(self.stack) >= MAX_HTML_NESTING or self.node_count >= MAX_HTML_NODES:
            if tag not in self.VOID:
                self.overflow_depth = 1
            return
        node = _Node(tag, {k.lower(): (v or "") for k, v in attrs}, self.stack[-1])
        self.stack[-1].children.append(node)
        self.node_count += 1
        if tag not in self.VOID:
            self.stack.append(node)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]):
        self.handle_starttag(tag, attrs)
        if tag.lower() not in self.VOID:
            self.handle_endtag(tag)

    def handle_endtag(self, tag: str):
        tag = tag.lower()
        if self.overflow_depth:
            self.overflow_depth -= 1
            return
        for index in range(len(self.stack) - 1, 0, -1):
            if self.stack[index].tag == tag:
                del self.stack[index:]
                return

    def handle_data(self, data: str):
        if data.strip():
            self.stack[-1].children.append(data)


def _walk(node: _Node):
    for child in node.children:
        if isinstance(child, _Node):
            yield child
            yield from _walk(child)


def _clean(value: str) -> str:
    return re.sub(r"\s+", " ", unescape(value or "")).strip()


def _canonical_url(value: str, source: dict[str, str]) -> str | None:
    parsed = urlparse(value)
    if parsed.scheme != "https" or parsed.hostname != source["host"]:
        return None
    if parsed.username or parsed.password or parsed.port not in (None, 443):
        return None
    return value.split("#", 1)[0]


def _date_label(value: str, article_url: str = "") -> str | None:
    for pattern in DATE_PATTERNS:
        match = pattern.search(value or "")
        if match:
            return _clean(match.group(0))
    # ShareSansar places a Gregorian publication date in its canonical slug.
    match = re.search(r"-(20\d{2}-\d{2}-\d{2})$", urlparse(article_url).path.rstrip("/"))
    return match.group(1) if match else None


def _parse_date(value: str | None) -> tuple[str | None, str | None]:
    if not value:
        return None, None
    raw = value.strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw):
        try:
            return None, date.fromisoformat(raw).isoformat()
        except ValueError:
            return None, None
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            # Preserve a publisher-local date without inventing a timezone or instant.
            return None, parsed.date().isoformat()
        normalized = parsed.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
        return normalized, parsed.date().isoformat()
    except ValueError:
        pass
    # Date-only publisher labels remain dates; do not fabricate midnight UTC.
    for fmt in ("%b %d, %Y", "%B %d, %Y", "%b %d %Y"):
        try:
            parsed_date = datetime.strptime(raw, fmt).date()
            return None, parsed_date.isoformat()
        except ValueError:
            continue
    try:
        parsed = parsedate_to_datetime(raw)
        return parsed.isoformat(), parsed.date().isoformat()
    except (TypeError, ValueError, OverflowError):
        pass
    for fmt in ("%b %d, %Y %I:%M %p", "%b %d %Y %I:%M %p"):
        try:
            parsed = datetime.strptime(raw, fmt)
            return parsed.isoformat(), parsed.date().isoformat()
        except ValueError:
            continue
    return None, None


def _publication_sort_key(published_at: str | None, published_date: str | None) -> str:
    """Sort real instants in UTC; keep unknown-time/date-only values separate."""
    if published_at:
        try:
            parsed = datetime.fromisoformat(published_at.replace("Z", "+00:00"))
            if parsed.tzinfo is not None:
                return "2|" + parsed.astimezone(timezone.utc).isoformat()
            return "1|" + parsed.date().isoformat()
        except ValueError:
            pass
    return "1|" + published_date if published_date else "0|"


def _category(title: str) -> str:
    for label, pattern in CATEGORY_RULES:
        if pattern.search(title):
            return label
    return "General market news"


def _item(source: dict[str, str], title: str, url: str, published_raw: str | None,
          source_index: int, item_index: int) -> dict[str, Any] | None:
    title = _clean(title)
    safe_url = _canonical_url(url, source)
    if not safe_url or len(title) < 8 or title.lower() in {"read more", "continue reading"}:
        return None
    if len(title) > 500:
        title = title[:497].rstrip() + "..."
    published_at, published_date = _parse_date(published_raw)
    stable = hashlib.sha256(safe_url.encode("utf-8")).hexdigest()[:24]
    return {
        "id": f"{source['id']}:{stable}",
        "publisher_id": source["id"],
        "publisher": source["name"],
        "source_tier": "secondary_publisher",
        "source_url": safe_url,
        "publisher_listing_url": source["url"],
        "title": title,
        "category": _category(title),
        "symbol": None,
        "published_at": published_at,
        "published_date": published_date,
        "published_label": published_raw,
        "timestamp_status": "parsed" if published_at else ("date_only" if published_date else ("source_label_unparsed" if published_raw else "missing")),
        "retrieved_at": None,
        "_source_index": source_index,
        "_item_index": item_index,
        "_sort_at": _publication_sort_key(published_at, published_date),
    }


def parse_rss_feed(source: dict[str, str], payload: bytes, source_index: int = 0) -> list[dict[str, Any]]:
    root = ET.fromstring(payload)
    rows = []
    items = [node for node in root.iter() if node.tag.rsplit("}", 1)[-1].lower() in {"item", "entry"}]
    for index, node in enumerate(items[:MAX_ITEMS_PER_SOURCE]):
        fields = {}
        for child in list(node):
            key = child.tag.rsplit("}", 1)[-1].lower()
            fields[key] = child
        title_node = fields.get("title")
        link_node = fields.get("link")
        title = "".join(title_node.itertext()).strip() if title_node is not None else ""
        link = ""
        if link_node is not None:
            link = link_node.attrib.get("href", "") or (link_node.text or "").strip()
        # A missing RSS article link must not resolve to the publisher feed URL.
        if not link:
            continue
        link = urljoin(source["url"], link)
        published_node = fields.get("pubdate")
        if published_node is None:
            published_node = fields.get("published")
        published = "".join(published_node.itertext()).strip() if published_node is not None else None
        item = _item(source, title, link, published, source_index, index)
        if item:
            rows.append(item)
    return rows


def _html_publication_label(
    node: _Node, article_url: str, source: dict[str, str] | None = None,
) -> str | None:
    # Only explicit publisher publication metadata inside this article's card
    # is trusted. Never climb into a listing container shared by other cards.
    current: _Node | None = node
    article_pattern = re.compile(source["article"], re.I) if source else None
    for _ in range(5):
        if current is None:
            break
        if source and article_pattern:
            for child in _walk(current):
                if child is node or child.tag != "a":
                    continue
                candidate = urljoin(source["url"], child.attrs.get("href", ""))
                parsed = urlparse(candidate)
                if (_canonical_url(candidate, source)
                        and article_pattern.search(parsed.path + ("?" + parsed.query if parsed.query else ""))
                        and candidate.split("#", 1)[0] != article_url):
                    return _date_label("", article_url)
        for key in ("data-published", "data-published-at", "data-publish-date"):
            value = current.attrs.get(key)
            if value:
                return value
        for child in _walk(current):
            if child.tag == "time":
                value = child.attrs.get("datetime") or child.text()
                if value.strip():
                    return _clean(value)
        current = current.parent
    return _date_label("", article_url)


def parse_html_feed(source: dict[str, str], payload: bytes, source_index: int = 0) -> list[dict[str, Any]]:
    parser = _TreeParser()
    parser.feed(payload.decode("utf-8", errors="replace"))
    pattern = re.compile(source["article"], re.I)
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for node in _walk(parser.root):
        if node.tag != "a":
            continue
        href = node.attrs.get("href", "")
        absolute = urljoin(source["url"], href)
        parsed = urlparse(absolute)
        if not pattern.search(parsed.path + ("?" + parsed.query if parsed.query else "")):
            continue
        safe_url = _canonical_url(absolute, source)
        if not safe_url or safe_url in seen:
            continue
        title = node.attrs.get("title") or _clean(node.text())
        # Thumbnail/image anchors must not claim an article URL before its headline link.
        if not title:
            continue
        parent = node.parent
        context = ""
        for _ in range(4):
            if parent is None:
                break
            context = _clean(parent.text())
            if len(context) > len(title) + 5:
                break
            parent = parent.parent
        if len(title) < 8 or title.lower() in {"read more", "continue reading"}:
            title = context
        # Trim common card metadata after a useful title; article bodies are never retained.
        title = re.split(r"\b(?:Published On|Read More|Continue Reading)\b", title, maxsplit=1, flags=re.I)[0]
        published = _html_publication_label(node, safe_url, source)
        item = _item(source, title, safe_url, published, source_index, len(rows))
        if item:
            seen.add(safe_url)
            rows.append(item)
        if len(rows) >= MAX_ITEMS_PER_SOURCE:
            break
    return rows


MAX_REDIRECTS = 3


def _fetch_source(source: dict[str, str], source_index: int) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    try:
        deadline = monotonic() + PUBLISHER_FETCH_DEADLINE_SECONDS
        content = b""
        current_url = source["url"]
        with httpx.Client(timeout=httpx.Timeout(2.0, connect=2.0),
                          headers={"User-Agent": USER_AGENT, "Accept": "text/html,application/rss+xml,application/atom+xml,*/*",
                                   "Accept-Encoding": "identity"},
                          follow_redirects=False) as client:
            for redirect_count in range(MAX_REDIRECTS + 1):
                if monotonic() >= deadline:
                    raise TimeoutError("publisher_deadline_exceeded")
                request_url = _canonical_url(current_url, source)
                if request_url is None:
                    raise ValueError("unexpected_request_host")
                with client.stream("GET", request_url) as response:
                    if response.is_redirect:
                        if redirect_count >= MAX_REDIRECTS:
                            raise ValueError("too_many_redirects")
                        location = response.headers.get("location")
                        if not location:
                            raise ValueError("redirect_missing_location")
                        # Validate every hop before making the next request. A
                        # publisher open-redirect must never reach an untrusted
                        # host or a private/network metadata address.
                        current_url = urljoin(request_url, location)
                        if _canonical_url(current_url, source) is None:
                            raise ValueError("unexpected_redirect_host")
                        continue
                    response.raise_for_status()
                    if _canonical_url(str(response.url), source) is None:
                        raise ValueError("unexpected_final_host")
                    content_encoding = response.headers.get("content-encoding", "identity").strip().lower()
                    if content_encoding not in {"", "identity"}:
                        raise ValueError("compressed_response_not_supported")
                    declared_length = response.headers.get("content-length")
                    if declared_length:
                        try:
                            if int(declared_length) > MAX_RESPONSE_BYTES:
                                raise ValueError("response_too_large")
                        except ValueError as exc:
                            if str(exc) == "response_too_large":
                                raise
                    chunks: list[bytes] = []
                    total_bytes = 0
                    # Bound each decoded chunk so a compressed response cannot inflate one
                    # publisher-controlled chunk into an unbounded allocation.
                    for chunk in response.iter_raw(chunk_size=64 * 1024):
                        if monotonic() >= deadline:
                            raise TimeoutError("publisher_deadline_exceeded")
                        total_bytes += len(chunk)
                        if total_bytes > MAX_RESPONSE_BYTES:
                            raise ValueError("response_too_large")
                        chunks.append(chunk)
                    content = b"".join(chunks)
                    break
            else:
                raise ValueError("too_many_redirects")
        if source["kind"] == "rss":
            items = parse_rss_feed(source, content, source_index)
        else:
            items = parse_html_feed(source, content, source_index)
        return items, {"publisher_id": source["id"], "publisher": source["name"],
                       "status": "available" if items else "empty",
                       "headline_count": len(items), "retrieved_at": None}
    except Exception as exc:
        return [], {"publisher_id": source["id"], "publisher": source["name"],
                    "status": "unavailable", "headline_count": 0,
                    "error": type(exc).__name__, "retrieved_at": None}


def get_news(*, force_refresh: bool = False) -> dict[str, Any]:
    now = monotonic()
    with _cache_lock:
        if not force_refresh and _cache.get("expires", 0) > now:
            return {key: value for key, value in _cache.items() if key != "expires"}
    # One in-process refresh at a time. Recheck after acquiring the lock so
    # concurrent requests share the first refresh instead of spawning more pools.
    with _refresh_lock:
        now = monotonic()
        with _cache_lock:
            if not force_refresh and _cache.get("expires", 0) > now:
                return {key: value for key, value in _cache.items() if key != "expires"}
        return _refresh_news()


def _refresh_news() -> dict[str, Any]:
    global _publisher_cursor
    retrieved_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    gathered: dict[int, tuple[list[dict[str, Any]], dict[str, Any]]] = {}
    approved = [(source, index) for index, source in enumerate(SOURCES)
                if PUBLISHER_ACCESS_APPROVALS.get(source["id"]) is True]
    selected: list[tuple[dict[str, Any], int]] = []
    if approved:
        # Never queue more work than can start immediately. Rotate bounded
        # batches so slow publishers cannot starve later approved publishers.
        with _publisher_cursor_lock:
            start = _publisher_cursor % len(approved)
            batch_size = min(MAX_CONCURRENT_PUBLISHERS, len(approved))
            selected = [approved[(start + offset) % len(approved)]
                        for offset in range(batch_size)]
            _publisher_cursor = (start + batch_size) % len(approved)
    selected_indices = {index for _, index in selected}
    for index, source in enumerate(SOURCES):
        if not PUBLISHER_ACCESS_APPROVALS.get(source["id"], False):
            state = "pending_approval"
        elif index not in selected_indices:
            state = "deferred"
        else:
            continue
        gathered[index] = ([], {"publisher_id": source["id"], "publisher": source["name"],
                                "status": state, "headline_count": 0,
                                "retrieved_at": None})
    pool = ThreadPoolExecutor(max_workers=len(selected)) if selected else None
    futures = {pool.submit(_fetch_source, source, index): index
               for source, index in selected} if pool else {}
    try:
        try:
            for future in as_completed(
                futures,
                timeout=PUBLISHER_FETCH_DEADLINE_SECONDS + PUBLISHER_COLLECTION_GRACE_SECONDS,
            ):
                index = futures[future]
                try:
                    gathered[index] = future.result()
                except Exception as exc:
                    source = SOURCES[index]
                    gathered[index] = ([], {"publisher_id": source["id"], "publisher": source["name"],
                                            "status": "unavailable", "headline_count": 0,
                                            "error": type(exc).__name__, "retrieved_at": None})
        except FuturesTimeoutError:
            # Do not wait for a publisher that exceeded the collection deadline.
            # Its worker has its own bounded connect/read/deadline checks and will
            # close its response; healthy publishers' completed results are kept.
            pass
    finally:
        for future, index in futures.items():
            if index not in gathered:
                future.cancel()
                source = SOURCES[index]
                gathered[index] = ([], {"publisher_id": source["id"], "publisher": source["name"],
                                        "status": "unavailable", "headline_count": 0,
                                        "error": "TimeoutError", "retrieved_at": None})
        if pool:
            pool.shutdown(wait=False, cancel_futures=True)
    items: list[dict[str, Any]] = []
    statuses: list[dict[str, Any]] = []
    for index in range(len(SOURCES)):
        rows, status = gathered.get(index, ([], {"publisher_id": SOURCES[index]["id"],
            "publisher": SOURCES[index]["name"], "status": "unavailable", "headline_count": 0}))
        for item in rows:
            item["retrieved_at"] = retrieved_at
            items.append(item)
        # A response-level refresh timestamp does not mean every publisher
        # was contacted. Keep per-publisher retrieval provenance unset for
        # publishers deliberately held pending or deferred to a later batch.
        if status.get("status") not in {"pending_approval", "deferred"}:
            status["retrieved_at"] = retrieved_at
        else:
            status["retrieved_at"] = None
        statuses.append(status)
    # Sort real publication instants by UTC. Date-only and timezone-unknown
    # values retain a separate lower-confidence ordering tier.
    items.sort(key=lambda item: (item["_sort_at"],
                                 -item["_source_index"], -item["_item_index"]), reverse=True)
    for item in items:
        item.pop("_source_index", None)
        item.pop("_item_index", None)
        item.pop("_sort_at", None)
    available = sum(1 for source in statuses if source["status"] in {"available", "empty"})
    result = {
        "status": "available" if available == len(SOURCES) else ("partial" if available or items else "unavailable"),
        "publisher_count": len(SOURCES),
        "available_publishers": available,
        "retrieved_at": retrieved_at,
        "cache_ttl_seconds": CACHE_TTL_SECONDS,
        "freshness": "publisher_listing_checked_at_retrieval",
        "publishers": statuses,
        "items": items,
    }
    with _cache_lock:
        _cache.clear()
        _cache.update(result)
        _cache["expires"] = monotonic() + CACHE_TTL_SECONDS
    return result


@router.get("/v1/news")
def news_feed(
    symbol: str | None = Query(default=None, min_length=2, max_length=12),
    source: str | None = Query(default=None, alias="publisher"),
    category: str | None = Query(default=None, max_length=60),
    date_from: date | None = None,
    date_to: date | None = None,
    limit: int = Query(default=100, ge=1, le=300),
):
    if symbol is not None and not SYMBOL_RE.fullmatch(symbol.strip().upper()):
        raise HTTPException(422, "Invalid symbol")
    if source and source not in SOURCE_BY_ID:
        raise HTTPException(422, "Unknown publisher")
    if date_from and date_to and date_from > date_to:
        raise HTTPException(422, "date_from cannot be after date_to")
    result = get_news()
    rows = result["items"]
    if source:
        rows = [item for item in rows if item["publisher_id"] == source]
    if symbol:
        token = symbol.strip().upper()
        rows = [item for item in rows if item.get("symbol") == token or
                re.search(rf"(?<![A-Z0-9]){re.escape(token)}(?![A-Z0-9])", item["title"].upper())]
    if category:
        rows = [item for item in rows if item["category"].casefold() == category.casefold()]
    if date_from:
        rows = [item for item in rows if item["published_date"] and item["published_date"] >= date_from.isoformat()]
    if date_to:
        rows = [item for item in rows if item["published_date"] and item["published_date"] <= date_to.isoformat()]
    return {**{key: value for key, value in result.items() if key != "items"},
            "count": len(rows), "items": rows[:limit]}


@router.get("/v1/news/status")
def news_status():
    result = get_news()
    return {key: result[key] for key in ("status", "publisher_count", "available_publishers",
        "retrieved_at", "cache_ttl_seconds", "freshness", "publishers")}
