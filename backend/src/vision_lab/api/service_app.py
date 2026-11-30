"""The opt-in app exposes a resource API on one exact loopback origin.

Frozen: the multi-user service is kept working and tested but gets no new features (docs/runbook.md, section 10).
"""

from __future__ import annotations

import asyncio
import logging
import shutil
from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, Response
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers
from starlette.types import ASGIApp, Receive, Scope, Send

from vision_lab import __version__
from vision_lab.api.errors import correlation_id_of, error_response, install_error_handlers
from vision_lab.api.middleware import BodyLimitMiddleware, RequestContextMiddleware, SecurityHeadersMiddleware
from vision_lab.api.service_routes import ServiceState, State, router
from vision_lab.config import Settings
from vision_lab.errors import ConfigError, ErrorCode
from vision_lab.service.durable_store import DurableStore
from vision_lab.service.identity import AccessTokens
from vision_lab.service.samples import SampleCatalog
from vision_lab.service.service_workers import ServiceWorkers

LOG = logging.getLogger("vision_lab.service")
SWEEP_SECONDS = 30


class ServiceIngress:
    def __init__(self, app: ASGIApp, origin: str) -> None:
        self.app = app
        self.origin = origin
        self.authority = urlsplit(origin).netloc

    def accepts(self, headers: Headers) -> bool:
        return (
            headers.getlist("host") == [self.authority]
            and headers.getlist("origin") in ([], [self.origin])
            and headers.get("sec-fetch-site") != "cross-site"
            and not any(key == "forwarded" or key.startswith("x-forwarded-") for key in headers)
        )

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and not self.accepts(Headers(scope=scope)):
            await error_response(ErrorCode.FORBIDDEN_ORIGIN, {}, correlation_id_of(scope))(scope, receive, send)
            return
        await self.app(scope, receive, send)


async def _retention_sweep(store: DurableStore, stop: asyncio.Event) -> None:
    while not stop.is_set():
        try:
            await asyncio.wait_for(stop.wait(), timeout=SWEEP_SECONDS)
        except TimeoutError:
            try:
                await run_in_threadpool(store.sweep)
            except Exception:
                LOG.exception("service retention sweep failed")


def create_service_app(settings: Settings, samples_dir: Path, clock: Callable[[], float]) -> FastAPI:
    profile = settings.service
    if profile is None:
        raise ConfigError("service settings are required")
    tokens = AccessTokens(profile)
    samples = SampleCatalog.load(samples_dir)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
        store = DurableStore(settings, clock)
        try:
            workers = ServiceWorkers(store, settings)
            app.state.service = ServiceState(store, workers, samples, tokens, settings.limits)
            stop = asyncio.Event()
            sweep = asyncio.create_task(_retention_sweep(store, stop))
            try:
                yield
            finally:
                stop.set()
                await sweep
                await run_in_threadpool(workers.close)
        finally:
            store.close()

    app = FastAPI(
        title="Vision Lab Service", version=__version__, lifespan=lifespan,
        docs_url=None, redoc_url=None, openapi_url=None, redirect_slashes=False,
    )
    install_error_handlers(app)
    app.include_router(router)

    @app.get("/health/live")
    def live() -> dict[str, str]:
        return {"status": "live"}

    @app.get("/health/ready")
    def ready(state: State, response: Response) -> dict[str, str]:
        try:
            state.store.probe_writable()
            if shutil.disk_usage(state.store.root).free >= settings.min_free_bytes:
                return {"status": "ready"}
        except OSError:
            LOG.warning("service storage is unavailable")
        response.status_code = 503
        return {"status": "unready"}

    app.add_middleware(BodyLimitMiddleware, max_bytes=settings.limits.max_body_bytes)
    app.add_middleware(ServiceIngress, origin=profile.origin)
    app.add_middleware(RequestContextMiddleware)
    app.add_middleware(SecurityHeadersMiddleware)
    return app
