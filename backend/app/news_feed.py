"""Read-only NEPSE news/disclosure feed via a clearly labeled third-party mirror.

No source payload is promoted into the canonical market-data store. Missing or
timezone-naive publication timestamps remain unqualified and are never guessed.
"""
from __future__ import annotations

from datetime import datetime, timezone, date
from threading import Lock
from time import monotonic
from typing import Any
import re

import httpx
from fastapi import APIRouter, HTTPException, Query

BASE = "https://raw.githubusercontent.com/Shubhamnpk/yonepse/main/data/notify"
SOURCE_URLS = {
    "disclosures": f"{BASE}/disclosures.json",
    "exchange_messages": f"{BASE}/exchange_messages.json",
    "notices": f"{BASE}/notices.json",
}
SOURCE_ID = "yonepse_public_mirror"
SOURCE_NAME = "YONEPSE public JSON mirror (third-party; not NEPSE)"
SOURCE_TIER = "third_party_mirror"
CACHE_TTL_SECONDS = 300
MAX_RESPONSE_BYTES = 12 * 1024 * 1024
SYMBOL_RE = re.compile(r"^[A-Z0-9]{2,12}$")
CATEGORY_RULES = (
    ("AGM/SGM", re.compile(r"\b(agm|sgm|annual general meeting|special general meeting)\b", re.I)),
    ("Dividend", re.compile(r"\b(dividend|cash dividend|bonus share)\b", re.I)),
    ("Rights", re.compile(r"\b(right share|rights share|right offering)\b", re.I)),
    ("Book closure", re.compile(r"\b(book close|book closure)\b", re.I)),
    ("Financial reports", re.compile(r"\b(financial result|financial statement|quarterly report)\b", re.I)),
    ("Trading halt/resumption", re.compile(r"\b(suspend|suspension|halt|resume|resumption|revoke)\b", re.I)),
    ("Listing/delisting", re.compile(r"\b(listing|listed|delist|delisting)\b", re.I)),
    ("Appointment", re.compile(r"\b(appoint|appointment|director|ceo|auditor)\b", re.I)),
    ("NEPSE circular/news", re.compile(r"\b(circular|notice|nepse news|exchange message)\b", re.I)),
)
router = APIRouter()
_cache_lock = Lock()
_cache: dict[str, Any] = {"expires": 0.0, "items": [], "sources": [], "errors": []}


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _qualified_timestamp(value: Any) -> tuple[str | None, str]:
    if not isinstance(value, str) or not value.strip():
        return None, "missing"
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None, "invalid"
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None, "timezone_missing"
    return parsed.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"), "qualified"


def _category(title: str, body: str) -> str:
    text = f"{title} {body}"
    for name, pattern in CATEGORY_RULES:
        if pattern.search(text):
            return name
    return "General"


def _safe_http_url(value: Any, *, allowed_hosts: set[str] | None = None) -> str | None:
    if not isinstance(value, str) or len(value) > 2048:
        return None
    try:
        parsed = httpx.URL(value)
    except Exception:
        return None
    if parsed.scheme != "https" or not parsed.host or parsed.username or parsed.password:
        return None
    if parsed.port not in (None, 443):
        return None
    if allowed_hosts is not None and parsed.host.lower() not in allowed_hosts:
        return None
    return str(parsed)


def _normalise(kind: str, row: dict[str, Any]) -> dict[str, Any] | None:
    raw_id = row.get("id")
    if not isinstance(raw_id, (str, int)) or not str(raw_id).strip():
        return None
    title = row.get("title")
    if not isinstance(title, str) or not title.strip():
        return None
    body = row.get("body") if isinstance(row.get("body"), str) else ""
    symbol = row.get("symbol")
    if symbol is not None:
        symbol = str(symbol).strip().upper()
        if not SYMBOL_RE.fullmatch(symbol):
            symbol = None
    raw_published = row.get("publishedAt")
    published_at, timestamp_status = _qualified_timestamp(raw_published)
    published_date = raw_published[:10] if isinstance(raw_published, str) and re.match(r"^\d{4}-\d{2}-\d{2}", raw_published) else None

    attachment = None
    if kind == "disclosures":
        docs = row.get("documents")
        if isinstance(docs, list):
            for doc in docs:
                if isinstance(doc, dict):
                    attachment = _safe_http_url(doc.get("fileUrl"), allowed_hosts={"www.nepalstock.com.np", "nepalstock.com.np"})
                    if attachment:
                        break
    elif kind == "exchange_messages":
        attachment = _safe_http_url(row.get("fileUrl"), allowed_hosts={"www.nepalstock.com.np", "nepalstock.com.np"})

    return {
        "id": f"{SOURCE_ID}:{kind}:{raw_id}",
        "source_record_id": str(raw_id),
        "source": SOURCE_NAME,
        "source_id": SOURCE_ID,
        "source_tier": SOURCE_TIER,
        "record_type": kind,
        "symbol": symbol,
        "title": title.strip()[:500],
        "category": _category(title, body),
        "published_at": published_at,
        "published_at_raw": raw_published if isinstance(raw_published, str) else None,
        "published_date": published_date,
        "timestamp_status": timestamp_status,
        "retrieved_at": None,
        "source_record_url": SOURCE_URLS[kind],
        "attachment_url": attachment,
        "attachment_label": "NEPSE-hosted document link (not independently verified)" if attachment else None,
        "expires_at": row.get("expiresAt") if isinstance(row.get("expiresAt"), str) else None,
    }


def _fetch_json(client: httpx.Client, url: str) -> Any:
    response = client.get(url)
    response.raise_for_status()
    if len(response.content) > MAX_RESPONSE_BYTES:
        raise ValueError("news source response exceeds size limit")
    return response.json()


def fetch_news_payloads(client: httpx.Client) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    items: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    for kind, url in SOURCE_URLS.items():
        try:
            payload = _fetch_json(client, url)
            if kind == "notices":
                rows = payload.get("general", []) if isinstance(payload, dict) else None
            else:
                rows = payload
            if not isinstance(rows, list):
                raise ValueError("unexpected feed shape")
            for row in rows:
                if not isinstance(row, dict):
                    continue
                item = _normalise(kind, row)
                if item:
                    items.append(item)
        except (httpx.HTTPError, ValueError, TypeError) as exc:
            errors.append({"source_id": SOURCE_ID, "feed": kind, "error": type(exc).__name__})
    return items, errors


def get_news(*, force_refresh: bool = False) -> dict[str, Any]:
    now = monotonic()
    with _cache_lock:
        if not force_refresh and _cache["expires"] > now:
            return {k: v for k, v in _cache.items() if k != "expires"}
    retrieved_at = _utc_now()
    headers = {"User-Agent": "NEPSE-Elite-AI-Scanner/1.0 (read-only news research)"}
    with httpx.Client(timeout=httpx.Timeout(12.0, connect=5.0), headers=headers,
                      follow_redirects=False) as client:
        items, errors = fetch_news_payloads(client)
    for item in items:
        item["retrieved_at"] = retrieved_at
    # Deduplicate only by source + record ID, never by headline similarity.
    unique = {item["id"]: item for item in items}
    ordered = list(unique.values())
    # Only fully timezone-qualified timestamps participate in chronological sorting.
    ordered.sort(key=lambda x: (x["published_at"] is not None, x["published_at"] or ""), reverse=True)
    result = {
        "status": "available" if ordered else "unavailable",
        "source_id": SOURCE_ID,
        "source": SOURCE_NAME,
        "source_tier": SOURCE_TIER,
        "retrieved_at": retrieved_at,
        "cache_ttl_seconds": CACHE_TTL_SECONDS,
        "freshness": "source_freshness_unverified",
        "items": ordered,
        "errors": errors,
    }
    with _cache_lock:
        _cache.update(result)
        _cache["expires"] = monotonic() + CACHE_TTL_SECONDS
    return result


@router.get("/v1/news")
def news_feed(
    symbol: str | None = Query(default=None, min_length=2, max_length=12),
    category: str | None = Query(default=None, max_length=40),
    record_type: str | None = Query(default=None, pattern="^(disclosures|exchange_messages|notices)$"),
    date_from: date | None = None,
    date_to: date | None = None,
    limit: int = Query(default=100, ge=1, le=300),
):
    if symbol is not None and not SYMBOL_RE.fullmatch(symbol.strip().upper()):
        raise HTTPException(422, "Invalid symbol")
    if date_from and date_to and date_from > date_to:
        raise HTTPException(422, "date_from cannot be after date_to")
    result = get_news()
    rows = result["items"]
    if symbol:
        rows = [x for x in rows if x["symbol"] == symbol.strip().upper()]
    if category:
        rows = [x for x in rows if x["category"].casefold() == category.casefold()]
    if record_type:
        rows = [x for x in rows if x["record_type"] == record_type]
    if date_from:
        rows = [x for x in rows if x["published_date"] and x["published_date"] >= date_from.isoformat()]
    if date_to:
        rows = [x for x in rows if x["published_date"] and x["published_date"] <= date_to.isoformat()]
    return {**{k: v for k, v in result.items() if k != "items"},
            "count": len(rows), "items": rows[:limit]}


@router.get("/v1/news/status")
def news_status():
    result = get_news()
    return {k: result[k] for k in ("status", "source_id", "source", "source_tier",
                                    "retrieved_at", "cache_ttl_seconds", "freshness", "errors")}
