from __future__ import annotations

import json
import logging
import os
import sqlite3
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from .config import get_config
from .db import init_db
from .errors import ApiError
from .routers import auth as auth_router
from .routers import bills as bills_router
from .routers import budgets as budgets_router
from .routers import categories as categories_router
from .routers import export as export_router
from .routers import reconcile as reconcile_router
from .routers import recurring as recurring_router
from .routers import stats as stats_router
from .routers import sync as sync_router
from .scheduler import shutdown_scheduler, start_scheduler

access_log = logging.getLogger("ledger.access")
app_log = logging.getLogger("ledger.app")


class _JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        return json.dumps(
            {"ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"), "level": record.levelname, "logger": record.name, "msg": record.getMessage()},
            ensure_ascii=False,
        )


def configure_logging() -> None:
    root = logging.getLogger("ledger")
    if root.handlers:
        return
    handler = logging.StreamHandler()
    handler.setFormatter(_JsonFormatter())
    root.addHandler(handler)
    root.setLevel(logging.INFO)
    root.propagate = False


@asynccontextmanager
async def lifespan(app: FastAPI):
    configure_logging()
    init_db()
    if os.getenv("DISABLE_SCHEDULER", "0") != "1":
        start_scheduler()
    try:
        yield
    finally:
        shutdown_scheduler()


def create_app() -> FastAPI:
    app = FastAPI(title="Auto Ledger", version="3.0", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url="/api/v1/openapi.json")
    configure_logging()

    @app.middleware("http")
    async def request_logging(request: Request, call_next):
        request_id = uuid.uuid4().hex[:16]
        started = time.perf_counter()
        status = 500
        try:
            response = await call_next(request)
            status = response.status_code
        except Exception:
            latency = round((time.perf_counter() - started) * 1000, 2)
            access_log.info(
                json.dumps(
                    {
                        "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                        "level": "ERROR",
                        "request_id": request_id,
                        "method": request.method,
                        "path": request.url.path,
                        "status": 500,
                        "latency_ms": latency,
                    },
                    ensure_ascii=False,
                )
            )
            raise
        latency = round((time.perf_counter() - started) * 1000, 2)
        response.headers["X-Request-ID"] = request_id
        if not request.url.path.startswith("/assets"):
            access_log.info(
                json.dumps(
                    {
                        "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                        "level": "INFO",
                        "request_id": request_id,
                        "method": request.method,
                        "path": request.url.path,
                        "status": status,
                        "latency_ms": latency,
                    },
                    ensure_ascii=False,
                )
            )
        return response

    @app.exception_handler(ApiError)
    async def api_error_handler(request: Request, exc: ApiError):
        return JSONResponse(status_code=exc.status_code, content={"code": exc.code, "message": exc.message})

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(request: Request, exc: RequestValidationError):
        try:
            first = exc.errors()[0]
            msg = str(first.get("msg", "invalid request"))
            loc = ".".join(str(x) for x in first.get("loc", []) if x != "body")
            if loc:
                msg = f"{loc}: {msg}"
        except Exception:
            msg = "invalid request"
        return JSONResponse(status_code=400, content={"code": "INVALID_REQUEST", "message": msg})

    @app.exception_handler(sqlite3.IntegrityError)
    async def integrity_error_handler(request: Request, exc: sqlite3.IntegrityError):
        app_log.error("integrity error request_id=%s", request.headers.get("X-Request-ID", ""))
        return JSONResponse(status_code=409, content={"code": "CONFLICT", "message": "constraint violation"})

    @app.exception_handler(StarletteHTTPException)
    async def http_error_handler(request: Request, exc: StarletteHTTPException):
        code = {404: "NOT_FOUND", 405: "INVALID_REQUEST", 401: "UNAUTHENTICATED", 403: "FORBIDDEN"}.get(exc.status_code, "INTERNAL_ERROR")
        return JSONResponse(status_code=exc.status_code, content={"code": code, "message": str(exc.detail)})

    @app.exception_handler(Exception)
    async def unhandled_error_handler(request: Request, exc: Exception):
        app_log.error("unhandled error: %s", type(exc).__name__)
        return JSONResponse(status_code=500, content={"code": "INTERNAL_ERROR", "message": "internal server error"})

    @app.get("/health")
    def health():
        return {"status": "ok"}

    app.include_router(auth_router.router)
    app.include_router(sync_router.router)
    app.include_router(bills_router.router)
    app.include_router(reconcile_router.router)
    app.include_router(stats_router.router)
    app.include_router(budgets_router.router)
    app.include_router(recurring_router.router)
    app.include_router(categories_router.router)
    app.include_router(export_router.router)

    try:
        dist = get_config().frontend_dist
    except Exception:
        dist = None
    dist = Path(os.getenv("FRONTEND_DIST", str(dist))) if dist else None
    if dist is not None and dist.exists():
        assets = dist / "assets"
        if assets.exists():
            app.mount("/assets", StaticFiles(directory=str(assets)), name="assets")

        @app.get("/{full_path:path}", include_in_schema=False)
        def spa_fallback(full_path: str):
            if full_path.startswith(("api/", "health")) or full_path == "api":
                return JSONResponse(status_code=404, content={"code": "NOT_FOUND", "message": "not found"})
            candidate = (dist / full_path).resolve()
            try:
                candidate.relative_to(dist.resolve())
                if full_path and candidate.is_file():
                    return FileResponse(str(candidate))
            except ValueError:
                pass
            index = dist / "index.html"
            if index.is_file():
                return FileResponse(str(index))
            return JSONResponse(status_code=404, content={"code": "NOT_FOUND", "message": "not found"})

    return app


app = create_app()
