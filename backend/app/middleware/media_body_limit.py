"""Reject oversized media requests before JSON parsing, including chunked bodies."""
from starlette.responses import JSONResponse
from app.services.media_forensics import MAX_REQUEST_BYTES


class MediaBodyLimitMiddleware:
    def __init__(self, app, max_bytes: int = MAX_REQUEST_BYTES):
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] != "POST" or scope["path"] != "/analysis/media-forensics":
            await self.app(scope, receive, send)
            return

        async def reject():
            response = JSONResponse({"detail": "Media request exceeds the allowed body size."}, status_code=413)
            await response(scope, receive, send)

        lengths = [v for k, v in scope["headers"] if k == b"content-length"]
        if lengths:
            try:
                if len(lengths) != 1 or int(lengths[0]) < 0 or int(lengths[0]) > self.max_bytes:
                    await reject()
                    return
            except ValueError:
                await reject()
                return
        chunks = []
        size = 0
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            data = message.get("body", b"")
            size += len(data)
            if size > self.max_bytes:
                await reject()
                return
            if data:
                chunks.append(data)
            if not message.get("more_body", False):
                break
        body = b"".join(chunks)
        delivered = False

        async def bounded_receive():
            nonlocal delivered
            if not delivered:
                delivered = True
                return {"type": "http.request", "body": body, "more_body": False}
            return await receive()

        await self.app(scope, bounded_receive, send)
