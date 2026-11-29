"""Application factory: wires settings, store, runner, samples, middleware and the built web app."""

from __future__ import annotations

import logging
import tempfile
from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from time import monotonic, time

from fastapi import FastAPI
from starlette.staticfiles import StaticFiles

from vision_lab import __version__
from vision_lab.api import routes_analysis, routes_experiments, routes_meta, routes_metrics
from vision_lab.api.deps import AppState
from vision_lab.api.errors import install_error_handlers
from vision_lab.api.middleware import (
    BodyLimitMiddleware,
    LoopbackGuardMiddleware,
    RequestContextMiddleware,
    SecurityHeadersMiddleware,
)
from vision_lab.assets import discover
from vision_lab.config import Settings
from vision_lab.errors import ConfigError
from vision_lab.service.analysis import AnalysisService
from vision_lab.service.health import ReadinessMonitor
from vision_lab.service.metrics import Metrics
from vision_lab.service.runner import ExperimentRunner
from vision_lab.service.samples import SampleCatalog
from vision_lab.service.scratch import STORE_PREFIX, sweep_stale, write_owner
from vision_lab.service.store import ExperimentStore

LOG = logging.getLogger("vision_lab")


def _samples_directory(explicit: Path | None, config: Settings) -> Path:
    directory = explicit or config.samples_dir or discover().samples
    if directory is None:
        raise ConfigError("no sample fixtures were found; set VISION_LAB_SAMPLES_DIR to a folder with manifest.json")
    return directory


def create_app(
    settings: Settings | None = None,
    *,
    samples_dir: Path | None = None,
    clock: Callable[[], float] | None = None,
) -> FastAPI:
    config = settings or Settings()
    if config.service is not None:
        from vision_lab.api.service_app import create_service_app

        return create_service_app(config, _samples_directory(samples_dir, config), clock or time)
    metrics = Metrics(__version__)
    catalog = SampleCatalog.load(_samples_directory(samples_dir, config))  # fails closed on a checksum mismatch

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
        for name in sweep_stale(Path(tempfile.gettempdir())):  # leftovers of a server that was killed
            LOG.info("removed scratch folder %s left by a server that no longer runs", name)
        root = Path(tempfile.mkdtemp(prefix=STORE_PREFIX))  # owned scratch space, removed at shutdown
        write_owner(root)  # names this process, so a later start can tell the folder was abandoned
        store = ExperimentStore(root, config, clock or monotonic)
        runner = ExperimentRunner(store, config, metrics)
        readiness = ReadinessMonitor(store, runner, catalog, min_free_bytes=config.min_free_bytes)
        app.state.lab = AppState(config, store, runner, catalog, AnalysisService(), readiness, metrics)
        LOG.info("vision-lab %s ready (%d samples)", __version__, len(catalog.all()))
        try:
            yield
        finally:
            store.cancel_all()  # first: otherwise shutdown would wait for a running job to finish by itself
            runner.shutdown()
            store.close()

    app = FastAPI(
        title="Vision Lab", version=__version__, lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None
    )
    install_error_handlers(app)
    app.include_router(routes_meta.router)
    app.include_router(routes_experiments.router)
    app.include_router(routes_analysis.router)
    if config.metrics:
        app.include_router(routes_metrics.router)
    if config.static_dir is not None:
        app.mount("/", StaticFiles(directory=config.static_dir, html=True), name="web")
    # Added innermost-first: the last one added is the outermost layer.
    app.add_middleware(BodyLimitMiddleware, max_bytes=config.limits.max_body_bytes)
    app.add_middleware(LoopbackGuardMiddleware)
    app.add_middleware(RequestContextMiddleware, metrics=metrics)
    app.add_middleware(SecurityHeadersMiddleware)
    return app
