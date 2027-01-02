"""Bound JSON request bytes before parsing, including streamed/chunked bodies."""
from asyncio import timeout
from threading import BoundedSemaphore
from starlette.responses import JSONResponse
from app.services.media_forensics import MAX_REQUEST_BYTES, MAX_BASE64_CHARS

MIB = 1024 * 1024
DEFAULT_BODY_BYTES = MIB
LARGE_ANALYSIS_BYTES = 6 * MIB
BODY_LIMITS = {
    "/analysis/investigation-brief": 512 * 1024,
    "/analysis/evidence-quality": 1 * MIB,
    "/analysis/adaptive-discovery": 2 * MIB,
    "/analysis/evidence-context": 512 * 1024,
    "/analysis/media-forensics": MAX_REQUEST_BYTES,
    "/analysis/ocr-image": MAX_BASE64_CHARS + 8192,
    "/analysis/propagation": LARGE_ANALYSIS_BYTES,
    "/analysis/anomaly-detection": LARGE_ANALYSIS_BYTES,
    "/analysis/bot-detection": LARGE_ANALYSIS_BYTES,
    "/analysis/narrative-evolution": LARGE_ANALYSIS_BYTES,
    "/analysis/claim-dna": LARGE_ANALYSIS_BYTES,
    "/analysis/risk-alerts": LARGE_ANALYSIS_BYTES,
}


class RequestBodyLimitMiddleware:
    def __init__(self, app, limits=None, default_limit=DEFAULT_BODY_BYTES,
                 max_concurrent=4, read_timeout=15):
        self.app = app
        self.limits = BODY_LIMITS if limits is None else limits
        self.default_limit = default_limit
        self.read_timeout = read_timeout
        self._slots = BoundedSemaphore(max_concurrent)

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        path = scope["path"].rstrip("/") or "/"
        method = scope["method"]
        limit = self.limits.get(path, self.default_limit) if method in {"POST", "PUT", "PATCH", "DELETE"} else None
        expensive = limit is not None or (method == "GET" and (path == "/cases" or path.startswith("/cases/"))) or (method == "GET" and path in {"/analysis/trending-news", "/dashboard/summary", "/dashboard/monthly-count", "/history/verifications", "/test-db/status", "/test-db/history"})

        async def reject(status, message):
            response = JSONResponse({"detail": message}, status_code=status,
                                    headers={"Retry-After": "2"} if status == 503 else None)
            await response(scope, receive, send)

        if not expensive:
            await self.app(scope, receive, send)
            return
        if not self._slots.acquire(blocking=False):
            await reject(503, "Analysis capacity is busy. Please retry shortly.")
            return
        try:
            if limit is None:
                await self.app(scope, receive, send)
                return
            lengths = [v for k, v in scope["headers"] if k == b"content-length"]
            if lengths:
                try:
                    if len(lengths) != 1 or not lengths[0].isdigit() or int(lengths[0]) > limit:
                        await reject(413, "Request exceeds the allowed body size.")
                        return
                except ValueError:
                    await reject(413, "Request exceeds the allowed body size.")
                    return
            chunks = []
            size = 0
            try:
                async with timeout(self.read_timeout):
                    while True:
                        message = await receive()
                        if message["type"] == "http.disconnect":
                            return
                        data = message.get("body", b"")
                        size += len(data)
                        if size > limit:
                            await reject(413, "Request exceeds the allowed body size.")
                            return
                        if data:
                            chunks.append(data)
                        if not message.get("more_body", False):
                            break
            except TimeoutError:
                await reject(408, "Request body was not received in time.")
                return
            body = b"".join(chunks)
            chunks.clear()
            delivered = False

            async def bounded_receive():
                nonlocal delivered
                if not delivered:
                    delivered = True
                    return {"type": "http.request", "body": body, "more_body": False}
                return await receive()

            await self.app(scope, bounded_receive, send)
        finally:
            self._slots.release()


class MediaBodyLimitMiddleware(RequestBodyLimitMiddleware):
    """Compatibility wrapper for the earlier media-only guard."""
    def __init__(self, app, max_bytes=MAX_REQUEST_BYTES):
        super().__init__(app, limits={"/analysis/media-forensics": max_bytes}, default_limit=None)
