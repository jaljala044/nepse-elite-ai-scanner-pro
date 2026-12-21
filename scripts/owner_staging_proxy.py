"""Owner staging TLS reverse proxy (zero-cost, LAN/private use only).

Sits in front of the FastAPI app running with NEPSE_DEPLOYMENT_MODE=private.
- HTTPS via a locally generated self-signed certificate.
- HTTP Basic auth (PBKDF2-SHA256, credentials supplied via env).
- Injects the trusted-proxy headers the app's private gate requires.
- Enforces READ-ONLY for the staging subject: only GET/HEAD/OPTIONS plus
  read-compute POST endpoints (/v1/scan, /v1/research/*) are forwarded.
  All other mutating methods/paths are rejected at the proxy, so owner
  review cannot modify portfolios, watchlists, imports or ingestion even
  though the app would otherwise accept authenticated writes.

Environment:
  NEPSE_STAGING_PORT       listen port            (default 8443)
  NEPSE_STAGING_BIND       bind address           (default 0.0.0.0)
  NEPSE_STAGING_TLS_CERT   PEM certificate path   (required)
  NEPSE_STAGING_TLS_KEY    PEM private key path   (required)
  NEPSE_STAGING_USER       basic-auth username    (required)
  NEPSE_STAGING_PASS_HASH  "pbkdf2_sha256$<iter>$<salt_hex>$<hash_hex>"
  NEPSE_STAGING_SUBJECT    injected x-nepse-subject (default owner-review)
  NEPSE_PROXY_SECRET       must equal app's secret (required)
  NEPSE_STAGING_UPSTREAM   backend host:port      (default 127.0.0.1:8000)
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import http.client
import os
import ssl
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

READ_COMPUTE_POST_PATHS = frozenset({
    "/v1/scan",
    "/v1/research/broker-context",
    "/v1/research/broker-leaderboards",
    "/v1/research/broker-mode",
    "/v1/research/unified-broker-confluence",
    "/v1/research/broker-concentration",
    "/v1/research/broker-context-rotation",
    "/v1/research/broker-ledger-profiles",
    "/v1/research/market-health",
    "/v1/research/broker-dashboard",
    "/v1/research/backtest-dashboard",
    "/v1/research/early-signals",
    "/v1/research/trade-plan",
    "/v1/research/risk-gates",
    "/v1/research/horizon-screen",
    "/v1/research/idpat",
    "/v1/research/idpat/gate-readiness",
    "/v1/research/broker-patterns",
    "/v1/research/index-intelligence",
    "/v1/research/sector-rotation",
    "/v1/research/sector-confluence",
    "/v1/research/canonical-history/backtest",
})
IDENTITY_HEADERS = {"x-nepse-proxy-secret", "x-nepse-subject"}
HOP_BY_HOP = {
    "connection", "keep-alive", "proxy-authenticate", "proxy-authorization",
    "te", "trailers", "transfer-encoding", "upgrade", "host", "content-length",
}


def _pbkdf2_ok(password: str, stored: str) -> bool:
    try:
        scheme, iters, salt_hex, hash_hex = stored.split("$")
        if scheme != "pbkdf2_sha256":
            return False
        digest = hashlib.pbkdf2_hmac(
            "sha256", password.encode(), bytes.fromhex(salt_hex), int(iters))
        return hmac.compare_digest(digest.hex(), hash_hex)
    except (ValueError, TypeError):
        return False


def make_pass_hash(password: str, iters: int = 200_000) -> str:
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode(), salt, iters)
    return f"pbkdf2_sha256${iters}${salt.hex()}${digest.hex()}"


def _forwarded_headers(headers) -> dict[str, str]:
    return {
        key: value for key, value in headers.items()
        if key.lower() not in HOP_BY_HOP
        and key.lower() not in IDENTITY_HEADERS
        and key.lower() != "authorization"
    }


def _upstream_target(value: str) -> tuple[str, int]:
    parsed = urlsplit("//" + str(value))
    host = (parsed.hostname or "").lower()
    if (not host or parsed.username or parsed.password
            or parsed.path not in ("", "/") or parsed.query or parsed.fragment):
        raise ValueError("staging upstream must be a loopback host:port")
    if host not in {"127.0.0.1", "::1", "localhost"}:
        raise ValueError("staging upstream must be loopback; proxy secret is sent in cleartext HTTP")
    try:
        configured_port = parsed.port
        port = 80 if configured_port is None else configured_port
    except ValueError as exc:
        raise ValueError("invalid staging upstream port") from exc
    if not 1 <= port <= 65535:
        raise ValueError("invalid staging upstream port")
    return host, port


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "NepseOwnerStaging/1.0"

    # -- auth ----------------------------------------------------------
    def _authorized(self) -> bool:
        header = self.headers.get("Authorization", "")
        if not header.startswith("Basic "):
            return False
        try:
            raw = base64.b64decode(header[6:], validate=True).decode()
            user, _, password = raw.partition(":")
        except Exception:
            return False
        expected_user = os.environ.get("NEPSE_STAGING_USER", "")
        expected_hash = os.environ.get("NEPSE_STAGING_PASS_HASH", "")
        if not expected_user or not expected_hash:
            return False
        return (hmac.compare_digest(user, expected_user)
                and _pbkdf2_ok(password, expected_hash))

    def _deny(self, code: int, message: str) -> None:
        body = message.encode()
        self.send_response(code)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("WWW-Authenticate", 'Basic realm="NEPSE staging"')
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    # -- mutation gate ---------------------------------------------------
    def _mutation_allowed(self, method: str, path: str) -> bool:
        if method in ("GET", "HEAD", "OPTIONS"):
            return True
        if method == "POST":
            return path in READ_COMPUTE_POST_PATHS
        return False

    # -- proxy -----------------------------------------------------------
    def _proxy(self) -> None:
        if not self._authorized():
            self._deny(401, "Authentication required")
            return
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else None
        path = urlsplit(self.path).path or "/"
        if not self._mutation_allowed(self.command, path):
            self._deny(403, "Read-only staging: mutation rejected")
            return
        upstream = os.environ.get("NEPSE_STAGING_UPSTREAM", "127.0.0.1:8000")
        host, port = _upstream_target(upstream)
        conn = http.client.HTTPConnection(host, port, timeout=120)
        headers = _forwarded_headers(self.headers)
        headers["X-Nepse-Proxy-Secret"] = os.environ["NEPSE_PROXY_SECRET"]
        headers["X-Nepse-Subject"] = os.environ.get(
            "NEPSE_STAGING_SUBJECT", "owner-review")
        try:
            conn.request(self.command, self.path, body=body, headers=headers)
            resp = conn.getresponse()
            payload = resp.read()
            out_headers = {
                k: v for k, v in resp.getheaders()
                if k.lower() not in HOP_BY_HOP and k.lower() != "content-length"
            }
            self.send_response(resp.status)
            for k, v in out_headers.items():
                self.send_header(k, v)
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(payload)
        except Exception:
            try:
                self._deny(502, "Upstream unavailable")
            except Exception:
                pass
        finally:
            conn.close()

    do_GET = do_HEAD = do_OPTIONS = do_POST = do_PUT = do_PATCH = do_DELETE = \
        _proxy
    do_DELETE = _proxy
    do_PUT = _proxy
    do_PATCH = _proxy

    def log_message(self, fmt, *args):  # keep access log minimal
        sys.stderr.write("staging-proxy %s\n" % (fmt % args))


def main() -> None:
    cert = os.environ.get("NEPSE_STAGING_TLS_CERT", "")
    key = os.environ.get("NEPSE_STAGING_TLS_KEY", "")
    if not (cert and key and os.environ.get("NEPSE_STAGING_USER")
            and os.environ.get("NEPSE_STAGING_PASS_HASH")
            and os.environ.get("NEPSE_PROXY_SECRET")):
        sys.exit("missing required env (see module docstring)")
    try:
        _upstream_target(os.environ.get("NEPSE_STAGING_UPSTREAM", "127.0.0.1:8000"))
    except ValueError as exc:
        sys.exit(str(exc))
    bind = os.environ.get("NEPSE_STAGING_BIND", "0.0.0.0")
    port = int(os.environ.get("NEPSE_STAGING_PORT", "8443"))
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(cert, key)
    httpd = ThreadingHTTPServer((bind, port), Handler)
    httpd.socket = ctx.wrap_socket(httpd.socket, server_side=True)
    sys.stderr.write(f"owner staging proxy on https://{bind}:{port}\n")
    httpd.serve_forever()


if __name__ == "__main__":
    main()
