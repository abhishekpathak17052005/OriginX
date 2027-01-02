from contextlib import asynccontextmanager
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings, validate_required_settings
from app.middleware.media_body_limit import RequestBodyLimitMiddleware
from app.middleware.rate_limit import rate_limit_middleware
from app.routes.analysis import router as analysis_router
from app.routes.cases import router as cases_router
from app.routes.human_reviews import router as human_reviews_router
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
    # Never reflect arbitrary claim text, uploaded image bytes or provider data
    # in validation responses. Limit output even for deeply malformed arrays.
    details = []
    for error in exc.errors()[:8]:
        location = list(error["loc"])
        if error["type"] == "extra_forbidden":
            location = location[:-1] + ["unexpected_field"]
        details.append({"loc": location, "msg": error["msg"][:200], "type": error["type"]})
    return JSONResponse({"detail": details}, status_code=422)


app.add_middleware(RequestBodyLimitMiddleware)
app.middleware("http")(rate_limit_middleware)
# CORS also wraps rate-limit/body-limit rejection responses.
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.BACKEND_CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "X-OriginX-Admin-Token", "Authorization"],
    expose_headers=["X-Request-ID", "Retry-After"],
)


@app.middleware("http")
async def response_policy(request: Request, call_next):
    request_id = uuid4().hex
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


app.include_router(health_router)
app.include_router(claims_router)
app.include_router(test_db_router)
app.include_router(analysis_router)
app.include_router(human_reviews_router)
app.include_router(cases_router)
