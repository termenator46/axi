import json
import logging
import secrets
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from time import monotonic
from uuid import uuid4

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from redis.asyncio import Redis
from redis.exceptions import RedisError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException as StarletteHTTPException

from .auth import CSRF_DOC, DB, Fault, User
from .config import Settings
from .runs import router
from .schemas import Login, LoginResult
from .security import digest, dummy_hash, verify
from .store import sessions_for

log = logging.getLogger("axi")
log.setLevel(logging.INFO)
if not log.handlers:
    log.addHandler(logging.StreamHandler())
log.propagate = False

LOGIN_WINDOW = """
local value = redis.call('INCR', KEYS[1])
if value == 1 then redis.call('EXPIRE', KEYS[1], 60) end
return value
"""


def error(request: Request, status: int, code: str) -> JSONResponse:
    return JSONResponse(
        {"error": {"code": code, "request_id": request.state.request_id}}, status_code=status
    )


def create_app(config: Settings | None = None) -> FastAPI:
    settings = config or Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        factory = sessions_for(settings)
        cache = Redis.from_url(settings.cache(), socket_connect_timeout=2, socket_timeout=2)
        app.state.factory = factory
        app.state.cache = cache
        try:
            yield
        finally:
            await cache.aclose()
            await factory.kw["bind"].dispose()

    app = FastAPI(title="AXI Workflow API", version="1.0.0", lifespan=lifespan)
    from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

    from packages.telemetry.metrics import configure
    from packages.tools.gateway import fixture

    from .workspace import router as workspace_router

    configure("axi-api")
    app.include_router(router)
    app.include_router(workspace_router)
    app.mount("/sandbox", fixture)

    @app.get("/metrics", include_in_schema=False)
    async def metrics() -> Response:
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

    @app.middleware("http")
    async def audit(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        request.state.request_id = str(uuid4())
        start = monotonic()
        try:
            from packages.telemetry.metrics import REQUESTS, span

            with span("http.request"):
                response = await call_next(request)
            REQUESTS.labels(str(response.status_code // 100) + "xx").inc()
        except Exception:
            response = error(request, 500, "internal_error")
        response.headers["X-Request-ID"] = request.state.request_id
        response.headers["Cache-Control"] = "no-store"
        route = request.scope.get("route")
        log.info(
            json.dumps(
                {
                    "event": "http.request",
                    "request_id": request.state.request_id,
                    "route": getattr(route, "path", "unmatched"),
                    "method": request.method,
                    "status": response.status_code,
                    "duration_ms": round((monotonic() - start) * 1000, 2),
                }
            )
        )
        return response

    @app.exception_handler(Fault)
    async def fault(request: Request, exc: Fault) -> Response:
        return error(request, exc.status, exc.code)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException) -> Response:
        response = error(
            request,
            exc.status_code,
            {404: "not_found", 405: "method_not_allowed"}.get(exc.status_code, "http_error"),
        )
        response.headers.update(exc.headers or {})
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid(request: Request, exc: RequestValidationError) -> Response:
        return error(request, 422, "invalid_input")

    @app.exception_handler(SQLAlchemyError)
    @app.exception_handler(RedisError)
    async def unavailable(request: Request, exc: Exception) -> Response:
        return error(request, 503, "dependency_unavailable")

    @app.get("/health/live", tags=["health"])
    async def live() -> dict[str, str]:
        return {"status": "alive"}

    @app.get("/health/ready", tags=["health"])
    async def ready(db: DB, request: Request) -> dict[str, str]:
        revision = (
            await db.execute(text("SELECT version_num FROM alembic_version"))
        ).scalar_one_or_none()
        vector = (
            await db.execute(text("SELECT extversion FROM pg_extension WHERE extname='vector'"))
        ).scalar_one_or_none()
        if revision != "0002_execution" or not vector or not await request.app.state.cache.ping():
            raise Fault(503, "dependencies_not_ready")
        return {"status": "ready", "schema": revision, "pgvector": str(vector)}

    @app.post(
        "/v1/auth/login",
        tags=["auth"],
        openapi_extra={
            "parameters": [
                {
                    "name": "X-AXI-Client",
                    "in": "header",
                    "required": True,
                    "schema": {"type": "string", "enum": ["1"]},
                    "description": "Required for JSON sign-in.",
                }
            ]
        },
    )
    async def login(body: Login, db: DB, request: Request, response: Response) -> LoginResult:
        # JSON-only credentials and an explicit custom header prevent cross-origin form login.
        if request.headers.get("X-AXI-Client") != "1":
            raise Fault(403, "client_header_required")
        peer = request.client.host if request.client else "unknown"
        count = await request.app.state.cache.eval(LOGIN_WINDOW, 1, "axi:login:" + digest(peer))
        if int(count) > settings.login_limit:
            raise Fault(429, "login_rate_limited")
        row = (
            await db.execute(
                text("SELECT id,password_hash FROM users WHERE login=:login"), {"login": body.login}
            )
        ).one_or_none()
        valid = await run_in_threadpool(
            verify, row.password_hash if row else dummy_hash, body.password.get_secret_value()
        )
        if row is None or not valid:
            raise Fault(401, "invalid_credentials")
        token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        old_token = request.cookies.get("axi_session", "")
        if old_token:
            await db.execute(
                text("DELETE FROM sessions WHERE token_hash=:hash"), {"hash": digest(old_token)}
            )
        await db.execute(
            text("""INSERT INTO sessions VALUES(:hash,:user,:csrf,
            now()+make_interval(secs=>:ttl))"""),
            {
                "hash": digest(token),
                "user": row.id,
                "csrf": digest(csrf),
                "ttl": settings.session_seconds,
            },
        )
        response.set_cookie(
            "axi_session",
            token,
            max_age=settings.session_seconds,
            httponly=True,
            samesite="strict",
            secure=settings.cookie_secure,
            path="/",
        )
        return LoginResult(csrf_token=csrf)

    @app.post("/v1/auth/logout", tags=["auth"], status_code=204, openapi_extra=CSRF_DOC)
    async def logout(request: Request, db: DB, user: User) -> Response:
        await db.execute(
            text("DELETE FROM sessions WHERE token_hash=:hash"),
            {"hash": digest(request.cookies["axi_session"])},
        )
        response = Response(status_code=204)
        response.delete_cookie(
            "axi_session", path="/", secure=settings.cookie_secure, httponly=True, samesite="strict"
        )
        return response

    return app
