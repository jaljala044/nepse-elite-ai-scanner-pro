#!/usr/bin/env python3
"""Sanitized NABIL staging probe through the configured Basic-auth proxy.

The reverse proxy strips client-supplied x-nepse identity headers and injects
its own trusted subject/secret. This probe authenticates at the proxy with
Basic auth and never prints credentials or private identity headers.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from urllib.parse import urlencode, urlsplit

MAX_RESPONSE_BYTES = 8 * 1024 * 1024


class _SameOriginRedirect(urllib.request.HTTPRedirectHandler):
    """Never forward proxy credentials to a different scheme/host/port."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        redirected = super().redirect_request(req, fp, code, msg, headers, newurl)
        if redirected is None:
            return None
        old = urlsplit(req.full_url)
        new = urlsplit(newurl)
        old_origin = (old.scheme.lower(), old.hostname, old.port)
        new_origin = (new.scheme.lower(), new.hostname, new.port)
        if old_origin != new_origin:
            redirected.remove_header("Authorization")
            redirected.remove_header("authorization")
        return redirected


_OPENER = urllib.request.build_opener(_SameOriginRedirect())


def request(url: str, authorization: str | None, host_header: str | None = None) -> dict:
    headers = {"Accept": "application/json"}
    if host_header:
        headers["Host"] = host_header
    if authorization:
        headers["Authorization"] = authorization
    req = urllib.request.Request(url, headers=headers, method="GET")
    try:
        with _OPENER.open(req, timeout=20) as response:
            status = response.status
            raw = response.read(MAX_RESPONSE_BYTES + 1)
            response_headers = response.headers
    except urllib.error.HTTPError as exc:
        status = exc.code
        raw = exc.read(MAX_RESPONSE_BYTES + 1)
        response_headers = exc.headers
    except (urllib.error.URLError, TimeoutError) as exc:
        return {"status": "TRANSPORT_ERROR", "error_type": type(exc).__name__}
    valid_json = len(raw) <= MAX_RESPONSE_BYTES
    try:
        if not valid_json:
            raise ValueError("response_body_exceeds_limit")
        payload = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError):
        valid_json = False
        preview = raw[:160].decode("utf-8", errors="replace")
        payload = {"body_type": "non_json", "body_bytes": len(raw),
                   "body_sha256": hashlib.sha256(raw).hexdigest(),
                   "body_preview": "".join(ch if ch.isprintable() else " " for ch in preview),
                   "body_truncated": len(raw) > MAX_RESPONSE_BYTES}
    safe = {}
    if isinstance(payload, dict):
        for key in ("body_type", "body_bytes", "body_sha256", "body_preview",
                    "status", "reason", "symbol", "research_only",
                    "certified", "production_eligible", "production_promotion_allowed",
                    "admitted_records", "reasons", "error"):
            if key in payload:
                safe[key] = payload[key]
        safe["body_keys"] = sorted(payload.keys())[:80]
    else:
        safe = {"body_type": type(payload).__name__}
    return {
        "status": status,
        "valid_json": valid_json,
        "cache_control": response_headers.get("Cache-Control"),
        "content_type": response_headers.get("Content-Type"),
        "www_authenticate": response_headers.get("WWW-Authenticate"),
        "payload": safe,
    }


def _route_reached(name: str, result: dict) -> bool:
    """Require route-shaped data; allow only the documented historical UNAVAILABLE 404."""
    if result.get("valid_json") is not True:
        return False
    status = result.get("status")
    payload = result.get("payload") or {}
    if name == "daily_chart" and status == 404:
        return payload.get("status") == "UNAVAILABLE" and bool(
            payload.get("reason") or payload.get("reasons")
        )
    return status == 200 and payload.get("symbol") == "NABIL"


def main() -> int:
    base = os.environ.get("NEPSE_STAGING_BASE_URL", "").rstrip("/")
    username = os.environ.get("NEPSE_STAGING_USER", "")
    password = os.environ.get("NEPSE_STAGING_PASSWORD", "")
    parsed = urlsplit(base)
    http_allowed_hosts = {"127.0.0.1", "localhost", "staging.ci.test"}
    if parsed.scheme != "https" and not (
        os.environ.get("NEPSE_STAGING_ALLOW_HTTP") == "1"
        and parsed.scheme == "http"
        and parsed.hostname in http_allowed_hosts
    ):
        print("BLOCKED: HTTPS is required (HTTP is allowed only for explicit loopback/CI staging)", file=sys.stderr)
        return 2
    if not parsed.hostname or parsed.username or parsed.password:
        print("BLOCKED: staging base URL must have a valid host and no embedded credentials", file=sys.stderr)
        return 2
    if not username or not password:
        print("BLOCKED: staging reverse-proxy Basic-auth username/password are required", file=sys.stderr)
        return 2
    token = base64.b64encode(f"{username}:{password}".encode()).decode()
    authorization = "Basic " + token
    host_header = os.environ.get("NEPSE_STAGING_HOST_HEADER")

    paths = {
        "candidate_history": "/v1/research/candidate-history/NABIL",
        "daily_chart": "/v1/research/historical/NABIL?" + urlencode({
            "decision_cutoff": datetime.now(timezone.utc).isoformat()
        }),
        "intraday_chart": "/v1/research/intraday/NABIL",
    }
    output = {
        "schema": "nepse-nabil-staging-auth-probe/1",
        "captured_at_utc": datetime.now(timezone.utc).isoformat(),
        "origin_host": parsed.hostname,
        "credentials_disclosed": False,
        "client_identity_headers_sent": False,
        "checks": {},
    }
    failed = False
    for name, path in paths.items():
        url = base + path
        unauth = request(url, None, host_header)
        authenticated = request(url, authorization, host_header)
        route_reached = _route_reached(name, authenticated)
        output["checks"][name] = {
            "unauthenticated": unauth,
            "authenticated": authenticated,
            "auth_boundary_ok": unauth.get("status") == 401,
            "authenticated_request_reached_route": route_reached,
        }
        failed |= not output["checks"][name]["auth_boundary_ok"]
        failed |= not route_reached
    print(json.dumps(output, indent=2, sort_keys=True))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
