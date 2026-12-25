"""Research API perimeter. Local process request budget, not distributed auth."""
import os,hmac,time,threading
from collections import defaultdict, deque
from starlette.responses import JSONResponse
PATHS={"/v1/research/unified-broker-confluence","/v1/research/broker-mode","/v1/research/broker-leaderboards","/v1/research/broker-ledger-profiles","/v1/research/broker-context","/v1/research/broker-concentration","/v1/research/broker-context-rotation","/v1/research/broker-dashboard","/v1/research/scoped-history","/v1/research/horizon-screen"}
MAX_BYTES=5*1024*1024
WINDOW=60
LIMIT=30
GLOBAL_LIMIT=30
class BrokerResearchSecurity:
    def __init__(self,app):
        self.app=app
        self.lock=threading.Lock()
        self.requests=defaultdict(deque)
        self.global_requests=deque()
    async def __call__(self,scope,receive,send):
        if (scope["type"]!="http"
                or (scope.get("path") not in PATHS
                    and not scope.get("path", "").startswith("/v1/research/historical/"))
                or scope.get("method")!="POST"):
            return await self.app(scope,receive,send)
        headers=scope.get("headers",[])
        async def deny(code,detail,headers=None):
            response_headers = {
                "Cache-Control": "private, no-store, max-age=0",
                "Pragma": "no-cache",
            }
            response_headers.update(headers or {})
            await JSONResponse({"detail":detail},status_code=code,headers=response_headers)(scope,receive,send)
        token=os.environ.get("NEPSE_BROKER_RESEARCH_TOKEN","")
        if not token: return await deny(503,"Research access not configured")
        auth=[v for k,v in headers if k.lower()==b"authorization"]
        if len(auth)!=1 or not hmac.compare_digest(auth[0],("Bearer "+token).encode()):
            return await deny(401,"Unauthorized",{"WWW-Authenticate":"Bearer"})
        with self.lock:
            now=time.monotonic()
            route_requests = self.requests[scope["path"]]
            while route_requests and route_requests[0]<=now-WINDOW:
                route_requests.popleft()
            while self.global_requests and self.global_requests[0]<=now-WINDOW:
                self.global_requests.popleft()
            # Keep the per-route budget while preserving the original shared
            # process ceiling across all research endpoints.
            limited=(len(route_requests)>=LIMIT
                     or len(self.global_requests)>=GLOBAL_LIMIT)
            if not limited:
                route_requests.append(now)
                self.global_requests.append(now)
        if limited: return await deny(429,"Research request limit exceeded",{"Retry-After":"60"})
        lengths=[v for k,v in headers if k.lower()==b"content-length"]
        try:
            if len(lengths)>1: raise ValueError()
            declared=int(lengths[0]) if lengths else None
            if declared is not None and declared<0: raise ValueError()
        except ValueError: return await deny(400,"Invalid content length")
        if declared is not None and declared>MAX_BYTES: return await deny(413,"Request too large")
        body=bytearray()
        while True:
            message=await receive()
            if message["type"]=="http.disconnect": return
            if message["type"]!="http.request": return await deny(400,"Invalid request body")
            chunk=message.get("body",b"")
            if len(body)+len(chunk)>MAX_BYTES: return await deny(413,"Request too large")
            body.extend(chunk)
            if not message.get("more_body",False): break
        if declared is not None and len(body)!=declared: return await deny(400,"Content length mismatch")
        delivered=False
        async def replay():
            nonlocal delivered
            if delivered: return await receive()
            delivered=True
            return {"type":"http.request","body":bytes(body),"more_body":False}
        async def protected_send(message):
            if message["type"] == "http.response.start":
                headers = [
                    (key, value) for key, value in message.get("headers", [])
                    if key.lower() not in {b"cache-control", b"pragma"}
                ]
                headers.extend([
                    (b"cache-control", b"private, no-store, max-age=0"),
                    (b"pragma", b"no-cache"),
                ])
                message = {**message, "headers": headers}
            await send(message)

        await self.app(scope,replay,protected_send)
