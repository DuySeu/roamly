"""FastAPI application factory.

Run (from the repo root), after the .env is filled:

    PYTHONPATH=src uvicorn api.main:app_factory --factory --reload

Then open http://127.0.0.1:8000/docs for the interactive API. With ARCHITECTURE=monolithic the same
port also serves the built frontend (FRONTEND_DIST) and the API moves under /api.
"""

from __future__ import annotations

import functools
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path

import httpx
from fastapi import APIRouter, Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from api.deps import AppDeps, build_limiters, limit_api
from api.errors import register_error_handlers
from api.middleware import REQUEST_ID_HEADER, BodyLimitMiddleware, RequestIdMiddleware
from api.routes import chat, exports, health, models, ontology, places, stats, trips, users, weather
from core.config import config
from core.exceptions import NotFound
from core.logger import setup_logging
from core.settings import Settings, load_settings
from core.wiring import build_router
from db.pool import open_pool
from service.tavily.search import build_web_search

HTTP_TIMEOUT_S = 10.0
# The frontend bundle served with ARCHITECTURE=monolithic, built with VITE_API_BASE_URL=/api
FRONTEND_DIST = Path("frontend/dist")
# With ARCHITECTURE=monolithic the API routes live under this prefix, so they never clash with the
# frontend's pages (both have /trips/{id}); /health and /ready stay at the root for probes
MONOLITHIC_API_PREFIX = "/api"

# Routers behind the per-IP API limit; later tasks add theirs here
API_ROUTERS: tuple[APIRouter, ...] = (
    users.router,
    places.router,
    trips.router,
    exports.router,
    chat.router,
    stats.router,
    models.router,
    ontology.router,
    weather.router,
)


# Mount every router under prefix; health stays at the root and outside the per-IP limit so probes
# are never refused
def include_routers(app: FastAPI, prefix: str = "") -> None:
    app.include_router(health.router, tags=["health"])
    for router in API_ROUTERS:
        app.include_router(router, prefix=prefix, dependencies=[Depends(limit_api)])


# Serve the built frontend on every GET no API route took: a file of the bundle as is, any other
# path index.html so client-side routes survive a reload; an unknown API path stays a 404
def include_frontend(app: FastAPI, dist: Path) -> None:
    root = dist.resolve()
    index = root / "index.html"
    if not index.is_file():
        raise RuntimeError(f"ARCHITECTURE=monolithic needs the built frontend at {index}")
    api_prefix = MONOLITHIC_API_PREFIX.strip("/")

    # GET /{path} - A frontend file or page
    @app.get("/{path:path}", include_in_schema=False)
    def frontend(path: str) -> FileResponse:
        if path == api_prefix or path.startswith(f"{api_prefix}/"):
            raise NotFound("Not found")
        file = (root / path).resolve()
        return FileResponse(file if file.is_file() and file.is_relative_to(root) else index)


# Build the real services from settings; the caller closes them with close_deps
def build_deps(settings: Settings) -> AppDeps:
    now: Callable[[], datetime] = functools.partial(datetime.now, UTC)
    pool = open_pool(settings.db.conninfo())

    router = build_router(settings, pool, now)
    return AppDeps(
        settings=settings,
        pool=pool,
        router=router,
        http=httpx.Client(timeout=HTTP_TIMEOUT_S),
        search=build_web_search(settings, pool, now),
        limiters=build_limiters(settings, now),
        now=now,
    )


# Create the app; with no deps it builds the real ones and closes them on shutdown
def create_app(settings: Settings, deps: AppDeps | None = None) -> FastAPI:
    owned = deps is None
    app_deps = deps if deps is not None else build_deps(settings)

    # Close only what this function built
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        yield
        if owned:
            app_deps.http.close()
            app_deps.pool.close()

    app = FastAPI(title="Roamly API", lifespan=lifespan)
    app.state.deps = app_deps

    # Last added runs first: CORS wraps the request id, which wraps the body cap
    app.add_middleware(BodyLimitMiddleware)
    app.add_middleware(RequestIdMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=[REQUEST_ID_HEADER, "Content-Disposition"],
    )
    register_error_handlers(app)
    monolithic = settings.architecture == "monolithic"
    include_routers(app, MONOLITHIC_API_PREFIX if monolithic else "")
    if monolithic:
        include_frontend(app, FRONTEND_DIST)
    return app


# Factory for uvicorn: settings from the environment, logs set by ENVIRONMENT
def app_factory() -> FastAPI:
    settings = load_settings(config.ENV)
    setup_logging()
    return create_app(settings)
