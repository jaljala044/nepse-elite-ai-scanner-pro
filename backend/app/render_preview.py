"""Single-reviewer, read-only HTTPS staging entrypoint for Render.

Not a production identity provider. Never enable on a production dataset.
Render terminates TLS; private API identity is injected only after Basic auth.
"""
import base64
import binascii
import hashlib
import hmac
import os
import re

from starlette.responses import JSONResponse, RedirectResponse
from .main import app as backend


class PrivatePreview:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            if scope["type"] == "lifespan":
                return await self.app(scope, receive, send)
            if scope["type"] == "websocket":
                return await send({"type": "websocket.close", "code": 1008})
            return
        async def reply(status, detail, challenge=False):
            headers = {"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"}
            if challenge:
                headers["WWW-Authenticate"] = 'Basic realm="NEPSE staging", charset="UTF-8"'
            await JSONResponse({"detail": detail}, status_code=status, headers=headers)(scope, receive, send)

        if scope["path"] == "/health" and scope["method"] == "GET":
            return await self.app(scope, receive, send)

        username = os.getenv("NEPSE_PREVIEW_USER", "")
        digest = os.getenv("NEPSE_PREVIEW_PASSWORD_SHA256", "")
        secret = os.getenv("NEPSE_PROXY_SECRET", "")
        if (os.getenv("NEPSE_DEPLOYMENT_MODE") != "private"
                or not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", username)
                or not re.fullmatch(r"[a-f0-9]{64}", digest)
                or len(secret) < 32
                or os.getenv("NEPSE_ADMIN_SUBJECTS", "").strip()):
            return await reply(503, "Private staging authentication not configured")
        # Accept exactly one Authorization header. Never trust caller identity headers.
        headers = scope.get("headers", [])
        auth = [v for k, v in headers if k.lower() == b"authorization"]
        if len(auth) != 1 or len(auth[0]) > 1024:
            return await reply(401, "Authentication required", True)
        try:
            scheme, encoded = auth[0].split(b" ", 1)
            if scheme.lower() != b"basic":
                raise ValueError()
            user, password = base64.b64decode(encoded, validate=True).split(b":", 1)
            valid_user = hmac.compare_digest(user, username.encode())
            valid_password = hmac.compare_digest(hashlib.sha256(password).hexdigest(), digest)
            if not (valid_user and valid_password):
                raise ValueError()
        except (ValueError, binascii.Error):
            return await reply(401, "Authentication required", True)

        # Free hosting is ephemeral: do not allow account, import or portfolio mutations.
        if scope["method"] not in {"GET", "HEAD"} and not (
                scope["method"] == "POST" and scope["path"] == "/v1/scan"):
            return await reply(405, "Read-only staging preview")
        if scope["path"] == "/":
            return await RedirectResponse("/terminal/", headers={"Cache-Control": "no-store"})(scope, receive, send)
        if scope["path"] == "/v1/chart-preferences" or scope["path"].startswith(("/v1/account", "/v1/portfolios", "/v1/imports", "/v1/ingest")):
            return await reply(403, "Private data unavailable in staging preview")

        clean = [(k, v) for k, v in headers if k.lower() not in
                 {b"authorization", b"x-nepse-proxy-secret", b"x-nepse-subject"}]
        clean.extend([(b"x-nepse-proxy-secret", secret.encode()),
                      (b"x-nepse-subject", b"staging-preview-reviewer")])
        async def safe_send(message):
            if message["type"] == "http.response.start":
                message = dict(message)
                message["headers"] = [(k, v) for k, v in message.get("headers", [])
                                      if k.lower() not in {b"cache-control", b"pragma"}]
                message["headers"].extend([(b"cache-control", b"private, no-store"), (b"pragma", b"no-cache")])
            await send(message)
        await self.app({**scope, "headers": clean}, receive, safe_send)


app = PrivatePreview(backend)
