"""MacroDelta API.

Run from the repo root: .venv\\Scripts\\python.exe -m uvicorn backend.main:app --port 8080
Environment: DB_PATH (default ./macrodelta.db), DEMO_PASSWORD (optional gate), SESSION_SECRET (keeps sessions across restarts).
"""

import logging
import sqlite3
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.middleware.gzip import GZipMiddleware

from . import auth, db, macro, meta, series, spa

log = logging.getLogger("uvicorn.error")


@asynccontextmanager
async def lifespan(_: FastAPI):
    # Never raise here: the container must stay reachable while the database is being uploaded.
    ready, _, reason = db.status()
    if not ready:
        log.warning("Starting in degraded mode: %s", reason)
    if auth.password() and not auth.session_secret():
        log.warning("SESSION_SECRET is not set: everyone is signed out when this process stops.")
    yield


app = FastAPI(title="MacroDelta API", version="0.4.0", lifespan=lifespan, docs_url="/api/docs", redoc_url=None, openapi_url="/api/openapi.json")
app.add_middleware(GZipMiddleware, minimum_size=1000)


@app.middleware("http")
async def gate(request: Request, call_next):
    """Deny by default: every /api path needs auth except health and auth itself."""
    path = request.url.path
    is_open = path == "/api/health" or path.startswith("/api/auth/")
    if path.startswith("/api") and not is_open and not auth.is_authorized(request):
        return JSONResponse({"detail": "Authentication required."}, 401, headers={"Cache-Control": "no-store"})
    response = await call_next(request)
    if path.startswith("/api"):
        response.headers["Cache-Control"] = "private, no-store"
    return response


@app.exception_handler(db.DatabaseUnavailable)
def database_unavailable(_: Request, error: db.DatabaseUnavailable):
    return JSONResponse({"detail": f"Data is not available yet: {error}.", "status": "degraded"}, 503, headers={"Retry-After": "30"})


@app.exception_handler(sqlite3.Error)
def database_error(_: Request, error: sqlite3.Error):
    ready, _counts, reason = db.status()
    if not ready:
        return database_unavailable(_, db.DatabaseUnavailable(reason))
    log.error("Query failed", exc_info=error)
    return JSONResponse({"detail": "Internal error."}, 500)


@app.get("/api/health", tags=["health"])
def health():
    ready, row_counts, reason = db.status()
    body = {"status": "ok" if ready else "degraded", "db_ready": ready, "auth_required": auth.password() is not None}
    return {**body, "row_counts": row_counts} if ready else {**body, "reason": reason}


# spa answers every path that is left, so it must stay last.
for module in (auth, meta, macro, series, spa):
    app.include_router(module.router)
