#!/usr/bin/env python3
"""Sanitized NABIL staging probe through the configured Basic-auth proxy.

Basic credentials are retained only across same-origin redirects. Response
content is reduced to bounded schema metadata; arbitrary upstream text is
never copied into CI logs. Diagnostic only: no data or deployment mutation.
"""
from __future__ import annotations
import base64, json, os, sys, urllib.error, urllib.request
from datetime import datetime, timezone
from urllib.parse import urlencode, urlsplit

MAX_RESPONSE_BYTES = 8 * 1024 * 1024
_ALLOWED_HTTP_HOSTS = {"127.0.0.1", "localhost", "staging.ci.test"}

def _origin(url: str):
    parsed = urlsplit(url)
    return parsed.scheme.lower(), (parsed.hostname or "").lower(), parsed.port

class SameOriginRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        redirected = super().redirect_request(req, fp, code, msg, headers, newurl)
        if redirected is not None and _origin(req.full_url) != _origin(newurl):
            redirected.remove_header("Authorization")
            redirected.unredirected_hdrs.pop("Authorization", None)
        return redirected

def _safe_payload(payload):
    if not isinstance(payload, dict):
        return {"body_type": type(payload).__name__}
    safe = {"body_keys": sorted(set(payload) & {"symbol", "status", "research_only", "certified", "production_eligible", "production_promotion_allowed", "rows", "candles", "data", "detail"})}
    status = payload.get("status")
    if isinstance(status, str) and status in {"OK", "ok", "UNAVAILABLE", "RESEARCH_ONLY", "RESEARCH_ONLY_UNAVAILABLE"}:
        safe["status"] = status
    detail = payload.get("detail")
    if isinstance(detail, str) and detail in {
        "Candidate identity unavailable",
        "Candidate identity source unavailable",
    }:
        safe["detail"] = detail
    if payload.get("symbol") == "NABIL":
        safe["symbol"] = "NABIL"
    for key in ("research_only", "certified", "production_eligible", "production_promotion_allowed"):
        if isinstance(payload.get(key), bool):
            safe[key] = payload[key]
    return safe

def request(url: str, authorization: str | None, host_header: str | None = None) -> dict:
    headers = {"Accept": "application/json"}
    if host_header:
        headers["Host"] = host_header
    if authorization:
        headers["Authorization"] = authorization
    req = urllib.request.Request(url, headers=headers, method="GET")
    opener = urllib.request.build_opener(SameOriginRedirectHandler())
    try:
        with opener.open(req, timeout=20) as response:
            status, raw, response_headers = response.status, response.read(MAX_RESPONSE_BYTES + 1), response.headers
    except urllib.error.HTTPError as exc:
        status, raw, response_headers = exc.code, exc.read(MAX_RESPONSE_BYTES + 1), exc.headers
    except (urllib.error.URLError, TimeoutError) as exc:
        return {"status": "TRANSPORT_ERROR", "error_type": type(exc).__name__}
    valid_json = len(raw) <= MAX_RESPONSE_BYTES
    payload = None
    if valid_json:
        try:
            payload = json.loads(raw.decode("utf-8-sig"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            valid_json = False
    return {
        "status": status, "valid_json": valid_json,
        "cache_no_store": any(part.strip().lower() == "no-store" for value in response_headers.get_all("Cache-Control", []) for part in value.split(",")),
        "content_type_json": response_headers.get("Content-Type", "").split(";", 1)[0].strip().lower() == "application/json",
        "payload": _safe_payload(payload) if valid_json else {
            "body_type": "non_json_or_oversized",
            "body_bytes": min(len(raw), MAX_RESPONSE_BYTES + 1)},
    }

def _route_contract(name: str, result: dict) -> bool:
    if result.get("valid_json") is not True:
        return False
    payload = result.get("payload") or {}
    if not isinstance(payload, dict):
        return False
    code = result.get("status")
    detail = payload.get("detail")
    # Accept only the route's known fail-closed identity responses. FastAPI's
    # generic {"detail":"Not Found"} must not make an absent route pass.
    unavailable = (
        code in {404, 503}
        and detail in {
            "Candidate identity unavailable",
            "Candidate identity source unavailable",
        }
    )
    if name == "candidate_history":
        if unavailable:
            return True
        production_blocked = (
            payload.get("production_eligible") is False
            or payload.get("production_promotion_allowed") is False
        )
        return (code == 200 and payload.get("symbol") == "NABIL"
                and "status" in payload and payload.get("research_only") is True
                and production_blocked
                and payload.get("production_eligible") is not True)
    if name == "daily_chart":
        return (code == 404 and payload.get("symbol") == "NABIL"\n                and payload.get("status") == "UNAVAILABLE") or (
            code == 200 and payload.get("symbol") == "NABIL" and "status" in payload)
    if name == "intraday_chart":
        return unavailable or (
            code == 200 and payload.get("symbol") == "NABIL" and "status" in payload)
    return False

def main() -> int:
    base = os.environ.get("NEPSE_STAGING_BASE_URL", "").rstrip("/")
    username, password = os.environ.get("NEPSE_STAGING_USER", ""), os.environ.get("NEPSE_STAGING_PASSWORD", "")
    parsed = urlsplit(base)
    if parsed.scheme != "https" and not (
        os.environ.get("NEPSE_STAGING_ALLOW_HTTP") == "1"
        and parsed.scheme == "http" and parsed.hostname in _ALLOWED_HTTP_HOSTS):
        print("BLOCKED: HTTPS is required (HTTP is allowed only for explicit loopback/CI staging)", file=sys.stderr)
        return 2
    if not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
        print("BLOCKED: staging base URL must contain only an allowed origin/path", file=sys.stderr)
        return 2
    if not username or not password:
        print("BLOCKED: staging reverse-proxy Basic-auth username/password are required", file=sys.stderr)
        return 2
    authorization = "Basic " + base64.b64encode(f"{username}:{password}".encode()).decode()
    host_header = os.environ.get("NEPSE_STAGING_HOST_HEADER")
    paths = {
        "candidate_history": "/v1/research/candidate-history/NABIL",
        "daily_chart": "/v1/research/historical/NABIL?" + urlencode({"decision_cutoff": datetime.now(timezone.utc).isoformat()}),
        "intraday_chart": "/v1/research/intraday/NABIL",
    }
    output = {"schema": "nepse-nabil-staging-auth-probe/2",
        "captured_at_utc": datetime.now(timezone.utc).isoformat(),
        "origin_host": parsed.hostname, "credentials_disclosed": False,
        "client_identity_headers_sent": False, "checks": {}}
    failed = False
    for name, path in paths.items():
        unauth, authenticated = request(base + path, None, host_header), request(base + path, authorization, host_header)
        route_ok = _route_contract(name, authenticated)
        no_store = authenticated.get("cache_no_store") is True
        output["checks"][name] = {"unauthenticated": unauth, "authenticated": authenticated,
            "auth_boundary_ok": unauth.get("status") == 401,
            "authenticated_request_reached_route": route_ok, "private_no_store": no_store}
        failed |= not output["checks"][name]["auth_boundary_ok"] or not route_ok or not no_store
    print(json.dumps(output, indent=2, sort_keys=True))
    return 1 if failed else 0

if __name__ == "__main__":
    raise SystemExit(main())
