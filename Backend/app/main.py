import logging
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api import router
from app.config import get_settings
from app.db import close_pool, init_pool
from app.errors import AppError
from app.jsonutil import dump
from app.limit import hit

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logger = logging.getLogger("westcrew")


class APIJSON(JSONResponse):
    def render(self, content) -> bytes:
        return super().render(dump(content))


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_pool()
    yield
    close_pool()


def create_app() -> FastAPI:
    settings = get_settings()
    production = settings.app_env == "production"
    app = FastAPI(
        title="Westcrew Networks CRM",
        default_response_class=APIJSON,
        docs_url=None if production else "/docs",
        redoc_url=None,
        lifespan=lifespan,
    )
    origins = [origin.strip() for origin in settings.allowed_origins.split(",") if origin.strip()]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-CSRF-Token"],
    )

    @app.middleware("http")
    async def protect(request: Request, call_next):
        if settings.app_env != "test" and request.url.path.startswith("/api"):
            ip = request.client.host if request.client else "local"
            try:
                if request.method in {"POST", "PUT", "PATCH", "DELETE"} and not request.url.path.startswith("/api/auth/"):
                    hit(f"write:{ip}:{request.url.path}", 60, 60)
            except AppError as exc:
                return APIJSON(exc.body(), status_code=exc.status)
        if request.method in {"POST", "PUT", "PATCH"} and not request.headers.get("content-type", "").startswith("multipart"):
            length = request.headers.get("content-length")
            if length and length.isdigit() and int(length) > 1_000_000:
                return APIJSON({"message": "This request is too large."}, status_code=413)
        from app.timing import bag

        timings = {"pool": 0, "db": 0, "perm": 0}
        token = bag.set(timings)
        started = time.perf_counter()
        try:
            response = await call_next(request)
        finally:
            bag.reset(token)
        total = (time.perf_counter() - started) * 1000
        response.headers["Server-Timing"] = (
            f"pool;dur={timings['pool']:.1f}, db;dur={timings['db']:.1f}, perm;dur={timings['perm']:.1f}, total;dur={total:.1f}"
        )
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Cache-Control"] = "no-store"
        trips = int(timings.get("trips") or 0)
        statements = int(timings.get("statements") or 0)
        response.headers["X-DB-Trips"] = str(trips)
        response.headers["X-DB-Statements"] = str(statements)
        _apply_auth_cookies(response, request)
        logger.info(
            "%s %s %s total_ms=%.0f pool_ms=%.0f db_ms=%.0f perm_ms=%.0f trips=%s statements=%s",
            request.method,
            request.url.path,
            response.status_code,
            total,
            timings["pool"],
            timings["db"],
            timings["perm"],
            trips,
            statements,
        )
        return response

    app.include_router(router)

    @app.exception_handler(Exception)
    async def unhandled(request: Request, exc: Exception):
        if settings.app_env == "test":
            logger.exception("request failed %s %s", request.method, request.url.path)
        else:
            logger.error("request failed %s %s %s", request.method, request.url.path, type(exc).__name__)
        return APIJSON({"message": "Something went wrong. Try again."}, status_code=500)

    @app.exception_handler(AppError)
    async def app_error(_request: Request, exc: AppError):
        return APIJSON(exc.body(), status_code=exc.status)

    @app.exception_handler(RequestValidationError)
    async def validation_error(_request: Request, exc: RequestValidationError):
        fields = {}
        for error in exc.errors():
            loc = [str(part) for part in error["loc"] if part not in {"body", "query", "path"}]
            if loc:
                fields[".".join(loc)] = error["msg"]
        return APIJSON({"message": "Check the form and try again.", "fields": fields}, status_code=422)

    @app.get("/")
    def root():
        return {"service": "westcrew-crm"}

    return app


def _apply_auth_cookies(response, request):
    from app.accounts import CSRF_COOKIE, SESSION_COOKIE
    from app.config import get_settings

    pending = getattr(request.state, "auth_cookies", None)
    if not pending:
        return
    settings = get_settings()
    max_age = settings.session_absolute_hours * 3600
    if pending.get("clear"):
        response.delete_cookie(SESSION_COOKIE, path="/", secure=True, samesite="lax")
        response.delete_cookie(CSRF_COOKIE, path="/", secure=True, samesite="lax")
        return
    if pending.get("session"):
        response.set_cookie(
            SESSION_COOKIE,
            pending["session"],
            max_age=max_age,
            path="/",
            secure=True,
            httponly=True,
            samesite="lax",
        )
    if pending.get("csrf"):
        response.set_cookie(
            CSRF_COOKIE,
            pending["csrf"],
            max_age=max_age,
            path="/",
            secure=True,
            httponly=False,
            samesite="lax",
        )


app = create_app()
