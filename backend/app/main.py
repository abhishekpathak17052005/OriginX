from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings, validate_required_settings
from app.middleware.media_body_limit import MediaBodyLimitMiddleware
from app.middleware.rate_limit import rate_limit_middleware
from app.routes.analysis import router as analysis_router
from app.routes.claims import router as claims_router
from app.routes.health import router as health_router
from app.routes.test_db import router as test_db_router


@asynccontextmanager
async def lifespan(_: FastAPI):
	if settings.SHARED_DEMO_HISTORY:
		validate_required_settings()
	yield


app = FastAPI(title="OriginX Backend", lifespan=lifespan)


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError):
    if request.url.path == "/analysis/media-forensics":
        # FastAPI's default errors can include the entire uploaded base64 payload.
        return JSONResponse({"detail": [
            {"loc": list(error["loc"]), "msg": error["msg"], "type": error["type"]}
            for error in exc.errors()
        ]}, status_code=422)
    return await request_validation_exception_handler(request, exc)


app.add_middleware(MediaBodyLimitMiddleware)

app.add_middleware(
	CORSMiddleware,
	allow_origins=settings.BACKEND_CORS_ORIGINS,
	allow_credentials=True,
	allow_methods=["*"],
	allow_headers=["*"],
)

app.middleware("http")(rate_limit_middleware)

app.include_router(health_router)
app.include_router(claims_router)
app.include_router(test_db_router)
app.include_router(analysis_router)
