"""Same-origin and bounded-body perimeter for private chart preferences."""
from urllib.parse import urlsplit
from starlette.responses import JSONResponse

PATH = "/v1/chart-preferences"
MAX_BODY_BYTES = 128 * 1024


def _without_default_port(scheme, authority):
    authority = authority.lower()
    default = {"http": ":80", "https": ":443"}.get(scheme)
    return authority[:-len(default)] if default and authority.endswith(default) else authority


class ChartPreferencesSecurity:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http" or scope.get("path") != PATH:
            return await self.app(scope, receive, send)
        headers = scope.get("headers", [])
        method = scope.get("method", "")
        async def deny(status, detail):
            await JSONResponse(
                {"detail": detail}, status_code=status,
                headers={"Cache-Control": "private, no-store, max-age=0",
                         "Pragma": "no-cache"},
            )(scope, receive, send)

        if method in {"PUT", "DELETE"}:
            origins = [v.decode("latin-1") for k, v in headers if k.lower() == b"origin"]
            hosts = [v.decode("latin-1") for k, v in headers if k.lower() == b"host"]
            fetch_sites = [v.decode("latin-1").lower() for k, v in headers
                           if k.lower() == b"sec-fetch-site"]
            if (len(origins) != 1 or len(hosts) != 1
                    or fetch_sites and fetch_sites != ["same-origin"]):
                return await deny(403, "Same-origin request required")
            try:
                origin = urlsplit(origins[0])
                if (origin.scheme != scope.get("scheme") or _without_default_port(origin.scheme, origin.netloc) != _without_default_port(scope.get("scheme", ""), hosts[0])
                        or origin.username is not None or origin.password is not None
                        or origin.path not in ("", "/") or origin.query or origin.fragment):
                    return await deny(403, "Same-origin request required")
            except ValueError:
                return await deny(403, "Same-origin request required")

        async def private_send(message):
            if message["type"] == "http.response.start":
                kept = [(key, value) for key, value in message.get("headers", [])
                        if key.lower() not in {b"cache-control", b"pragma"}]
                kept.extend([
                    (b"cache-control", b"private, no-store, max-age=0"),
                    (b"pragma", b"no-cache"),
                ])
                message = {**message, "headers": kept}
            await send(message)

        if method != "PUT":
            return await self.app(scope, receive, private_send)

        lengths = [v for k, v in headers if k.lower() == b"content-length"]
        try:
            if len(lengths) > 1:
                raise ValueError()
            declared = int(lengths[0]) if lengths else None
            if declared is not None and declared < 0:
                raise ValueError()
        except ValueError:
            return await deny(400, "Invalid content length")
        if declared is not None and declared > MAX_BODY_BYTES:
            return await deny(413, "Chart preference request too large")

        body = bytearray()
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            if message["type"] != "http.request":
                return await deny(400, "Invalid request body")
            chunk = message.get("body", b"")
            if len(body) + len(chunk) > MAX_BODY_BYTES:
                return await deny(413, "Chart preference request too large")
            body.extend(chunk)
            if not message.get("more_body", False):
                break
        if declared is not None and len(body) != declared:
            return await deny(400, "Content length mismatch")

        delivered = False
        async def replay():
            nonlocal delivered
            if delivered:
                return await receive()
            delivered = True
            return {"type": "http.request", "body": bytes(body), "more_body": False}
        await self.app(scope, replay, private_send)
        return
