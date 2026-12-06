"""Loopback API using verified principals for all experiment resources."""

from __future__ import annotations

import json
import re
from asyncio import timeout
from dataclasses import dataclass
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, Response
from starlette.requests import ClientDisconnect

from vision_lab.api.models import CreatedExperiment, ExperimentView
from vision_lab.api.routes_experiments import prepare_experiment, view_snapshot
from vision_lab.config import Limits
from vision_lab.errors import ErrorCode, LabError
from vision_lab.service.durable_store import DurableStore
from vision_lab.service.identity import AccessTokens
from vision_lab.service.job_records import job_snapshot
from vision_lab.service.manifest import build_manifest
from vision_lab.service.samples import SampleCatalog
from vision_lab.service.service_workers import ServiceWorkers

router = APIRouter(prefix="/api/v1/experiments")
UPLOAD_TIMEOUT_SECONDS = 30
_IDEMPOTENCY_KEY = re.compile(r"[A-Za-z0-9._-]{1,96}")


@dataclass(frozen=True)
class ServiceState:
    store: DurableStore
    workers: ServiceWorkers
    samples: SampleCatalog
    tokens: AccessTokens
    limits: Limits


def service_state(request: Request) -> ServiceState:
    state: ServiceState = request.app.state.service
    return state


State = Annotated[ServiceState, Depends(service_state)]


def authenticated_owner(request: Request, state: State) -> str:
    headers = request.headers.getlist("authorization")
    owner = state.tokens.owner(headers[0]) if len(headers) == 1 else None
    if owner is None:
        raise LabError(ErrorCode.AUTHENTICATION_REQUIRED)
    return owner


Owner = Annotated[str, Depends(authenticated_owner)]


def _request_key(request: Request) -> str | None:
    keys = request.headers.getlist("idempotency-key")
    if not keys:
        return None
    if len(keys) != 1 or not _IDEMPOTENCY_KEY.fullmatch(keys[0]):
        raise LabError(ErrorCode.INVALID_REQUEST, field="Idempotency-Key")
    return keys[0]


@router.post("", status_code=202, response_model=CreatedExperiment)
async def create(request: Request, response: Response, owner: Owner, state: State) -> CreatedExperiment:
    key = _request_key(request)
    release = state.workers.reserve(owner)
    handed_off = False
    try:
        async with timeout(UPLOAD_TIMEOUT_SECONDS):
            spec, data, fmt, _ = await prepare_experiment(request, state.samples, state.limits)
        job_id, job = state.store.admit(owner, spec, key)
        if job is not None:
            state.workers.submit(job, data, fmt, release)
            handed_off = True
    except (ClientDisconnect, TimeoutError) as exc:
        raise LabError(ErrorCode.INVALID_REQUEST, field="body") from exc
    finally:
        if not handed_off:
            release()
    response.headers["Location"] = f"/api/v1/experiments/{job_id}"
    return CreatedExperiment(experiment_id=job_id, status="queued")


@router.get("", response_model=list[ExperimentView])
def owned_experiments(owner: Owner, state: State) -> list[ExperimentView]:
    return [view_snapshot(job_snapshot(row)) for row in state.store.rows(owner)]


@router.delete("", status_code=204)
def delete_history(owner: Owner, state: State) -> Response:
    state.store.delete_all_owned(owner)
    return Response(status_code=204)


@router.get("/{experiment_id}", response_model=ExperimentView)
def status(experiment_id: str, owner: Owner, state: State) -> ExperimentView:
    return view_snapshot(job_snapshot(state.store.read_row(owner, experiment_id)))


@router.get("/{experiment_id}/output")
def output(
    experiment_id: str, owner: Owner, state: State, frame: Annotated[int, Query(ge=0, le=100_000)] = 0
) -> Response:
    return Response(state.store.output(owner, experiment_id, frame), media_type="image/png")


@router.get("/{experiment_id}/manifest")
def manifest(experiment_id: str, owner: Owner, state: State) -> Response:
    snapshot = job_snapshot(state.store.read_row(owner, experiment_id))
    if snapshot["status"] != "completed":
        raise LabError(ErrorCode.NOT_FOUND)
    headers = {"Content-Disposition": f'attachment; filename="vision-lab-experiment-{experiment_id[:8]}.json"'}
    body = json.dumps(snapshot.get("manifest") or build_manifest(snapshot), indent=2)
    return Response(body, media_type="application/json", headers=headers)


@router.delete("/{experiment_id}", status_code=204)
def delete(experiment_id: str, owner: Owner, state: State) -> Response:
    state.store.delete_owned(owner, experiment_id)
    return Response(status_code=204)
