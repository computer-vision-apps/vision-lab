"""Application state and request-scoped dependencies (session cookie handling)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Request, Response

from vision_lab.config import Settings
from vision_lab.errors import ErrorCode, LabError
from vision_lab.service.admission import Admission
from vision_lab.service.analysis import AnalysisService
from vision_lab.service.health import ReadinessMonitor
from vision_lab.service.metrics import Metrics
from vision_lab.service.runner import ExperimentRunner
from vision_lab.service.samples import SampleCatalog
from vision_lab.service.store import BUSY_RETRY_SECONDS, ExperimentStore

SESSION_COOKIE = "vl_session"


@dataclass
class AppState:
    settings: Settings
    store: ExperimentStore
    runner: ExperimentRunner
    samples: SampleCatalog
    analysis: AnalysisService
    readiness: ReadinessMonitor
    metrics: Metrics
    admission: Admission | None = None  # demo mode only

    def admit(self, request: Request) -> None:
        """Demo mode: refuse a client over its rate, or anyone while the server is busy, before the request body is
        read or anything decoded. The store checks capacity again, atomically, when the job is created."""
        demo = self.settings.demo
        if self.admission is None or demo is None:
            return
        self.admission.admit(str(request.scope.get("state", {}).get("client_ip", "unknown")))
        stats = self.store.stats()
        if stats.queued + stats.processing >= demo.max_active_jobs:
            limit = demo.max_active_jobs
            raise LabError(ErrorCode.RESOURCE_LIMIT, what="busy", limit=limit, retryAfter=BUSY_RETRY_SECONDS)


def get_state(request: Request) -> AppState:
    state: AppState = request.app.state.lab
    return state


def read_session_cookie(request: Request) -> str | None:
    """Return the session token, refusing requests that carry the cookie more than once."""
    values = []
    for header in request.headers.getlist("cookie"):
        for part in header.split(";"):
            name, _, value = part.strip().partition("=")
            if name == SESSION_COOKIE:
                values.append(value)
    if len(values) > 1:
        raise LabError(ErrorCode.INVALID_REQUEST, field="duplicate_session_cookie")
    return values[0] if values else None


def get_session(request: Request, response: Response, state: Annotated[AppState, Depends(get_state)]) -> str:
    """The caller's session token. In demo mode a read never creates a session (an empty token means none), so
    sessions are only created by starting a run, which is rate-limited."""
    create = state.settings.demo is None or request.method not in {"GET", "HEAD"}
    token, created = state.store.resolve_session(read_session_cookie(request), create=create)
    if created:
        response.set_cookie(
            SESSION_COOKIE,
            token,
            max_age=state.settings.experiment_ttl_seconds,
            httponly=True,
            samesite="strict",
            secure=request.url.scheme == "https",
            path="/",
        )
    return token


StateDep = Annotated[AppState, Depends(get_state)]
SessionDep = Annotated[str, Depends(get_session)]
