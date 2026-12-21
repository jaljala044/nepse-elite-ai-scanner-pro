#!/usr/bin/env python3
"""Sanitized NABIL staging probe through the configured Basic-auth proxy.

Named route probes refuse redirects. Response
content is reduced to bounded schema metadata; arbitrary upstream text is
never copied into CI logs. Diagnostic only: no data or deployment mutation.
"""
from __future__ import annotations
import base64, http.client, json, os, sys, urllib.error, urllib.request
from datetime import datetime, timezone
from email.message import Message
from urllib.parse import urlencode, urlsplit

MAX_RESPONSE_BYTES = 8 * 1024 * 1024
_ALLOWED_HTTP_HOSTS = {"127.0.0.1", "localhost", "staging.ci.test"}

class RejectRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

def _safe_payload(payload):
    if not isinstance(payload, dict):
        return {"body_type": type(payload).__name__}
    safe = {}
    detail = payload.get("detail")
    if isinstance(detail, str) and detail in {
        "Candidate identity unavailable",
        "Candidate identity source unavailable",
    }:
        safe["detail"] = detail
    status = payload.get("status")
    if isinstance(status, str) and status in {"OK", "ok", "UNAVAILABLE", "RESEARCH_ONLY", "RESEARCH_ONLY_UNAVAILABLE"}:
        safe["status"] = status
    if payload.get("symbol") == "NABIL":
        safe["symbol"] = "NABIL"
    for key in ("research_only", "certified", "production_eligible", "production_promotion_allowed"):
        if isinstance(payload.get(key), bool):
            safe[key] = payload[key]
    if type(payload.get("admitted_records")) is int and payload["admitted_records"] == 0:
        safe["admitted_records"] = 0
    return safe

def request(url: str, authorization: str | None, host_header: str | None = None) -> dict:
    headers = {"Accept": "application/json"}
    if host_header:
        headers["Host"] = host_header
    if authorization:
        headers["Authorization"] = authorization
    req = urllib.request.Request(url, headers=headers, method="GET")
    opener = urllib.request.build_opener(RejectRedirects())
    try:
        try:
            response = opener.open(req, timeout=20)
        except urllib.error.HTTPError as exc:
            response = exc
        with response:
            status = response.code if isinstance(response, urllib.error.HTTPError) else response.status
            raw = response.read(MAX_RESPONSE_BYTES + 1)
            response_headers = response.headers
    except http.client.HTTPException:
        return {"status": "TRANSPORT_ERROR", "error_type": "HTTP_PROTOCOL_ERROR"}
    except (urllib.error.URLError, OSError):
        return {"status": "TRANSPORT_ERROR", "error_type": "REQUEST_FAILED"}
    valid_json = len(raw) <= MAX_RESPONSE_BYTES
    payload = None
    if valid_json:
        try:
            payload = json.loads(raw.decode("utf-8-sig"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            valid_json = False
    response_headers = response_headers or Message()
    directives = {part.strip().lower() for value in response_headers.get_all("Cache-Control", [])
                  for part in value.split(",")}
    content_types = response_headers.get_all("Content-Type", [])
    return {
        "status": status, "valid_json": valid_json,
        "private_no_store": {"private", "no-store"} <= directives and "public" not in directives,
        "json_content_type": len(content_types) == 1 and content_types[0].split(";", 1)[0].strip().lower() == "application/json",
        "payload": _safe_payload(payload) if valid_json else {
            "body_type": "non_json_or_oversized",
            "body_bytes": min(len(raw), MAX_RESPONSE_BYTES + 1)},
    }

def _route_contract(name: str, result: dict) -> bool:
    if result.get("valid_json") is not True or result.get("json_content_type") is not True:
        return False
    payload = result.get("payload") or {}
    if not isinstance(payload, dict):
        return False
    code = result.get("status")
    detail = payload.get("detail")
    unavailable_identity = (
        code in {404, 503}
        and detail in {
            "Candidate identity unavailable",
            "Candidate identity source unavailable",
        }
    )
    # Do not mistake FastAPI's generic {"detail":"Not Found"} for a route.
    if name in ("candidate_history", "intraday_chart") and unavailable_identity:
        return True
    if payload.get("symbol") != "NABIL" or payload.get("status") not in ("RESEARCH_ONLY", "UNAVAILABLE"):
        return False
    if payload.get("certified") is not False or payload.get("production_promotion_allowed") is not False or payload.get("admitted_records") != 0:
        return False
    if name == "candidate_history":
        return (code == 200 and payload.get("research_only") is True
                and payload.get("production_eligible") is False)
    if name == "daily_chart":
        return (code == 404 and payload.get("status") == "UNAVAILABLE") or code == 200
    return name == "intraday_chart" and code == 200


def route_paths(cutoff: str | None = None) -> dict[str, str]:
    """Named staging paths; historical chart checks carry both release identities."""
    decision_cutoff = cutoff or datetime.now(timezone.utc).isoformat()
    # Empty environment values must not request the unbound pinned cohort.
    generation_id = os.environ.get("NEPSE_STAGING_GENERATION_ID", "").strip() or "probe-generation"
    release_id = os.environ.get("NEPSE_STAGING_RELEASE_ID", "").strip() or "probe-release"
    return {
        "candidate_history": "/v1/research/candidate-history/NABIL",
        "daily_chart": "/v1/research/historical/NABIL?" + urlencode({
            "decision_cutoff": decision_cutoff,
            "generation_id": generation_id,
            "release_id": release_id,
        }),
        "intraday_chart": "/v1/research/intraday/NABIL",
    }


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
    paths = route_paths()
    output = {"schema": "nepse-nabil-staging-auth-probe/3",
        "captured_at_utc": datetime.now(timezone.utc).isoformat(),
        "origin_host": parsed.hostname, "credentials_disclosed": False,
        "client_identity_headers_sent": False, "checks": {}}
    failed = False
    for name, path in paths.items():
        unauth, authenticated = request(base + path, None, host_header), request(base + path, authorization, host_header)
        route_ok = _route_contract(name, authenticated)
        no_store = authenticated.get("private_no_store") is True
        output["checks"][name] = {"unauthenticated": unauth, "authenticated": authenticated,
            "auth_boundary_ok": unauth.get("status") == 401,
            "authenticated_request_reached_route": route_ok, "private_no_store": no_store}
        failed |= not output["checks"][name]["auth_boundary_ok"] or not route_ok or not no_store
    print(json.dumps(output, indent=2, sort_keys=True))
    return 1 if failed else 0

if __name__ == "__main__":
    raise SystemExit(main())
