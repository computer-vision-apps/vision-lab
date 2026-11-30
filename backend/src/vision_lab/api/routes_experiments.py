"""Experiment endpoints: create (multipart), poll, cancel, delete, derived pictures, pixels, manifest."""

from __future__ import annotations

import json
from typing import Annotated, Any

import numpy as np
from fastapi import APIRouter, Query, Request, Response
from fastapi.responses import FileResponse
from pydantic import ValidationError
from starlette.datastructures import UploadFile
from starlette.exceptions import HTTPException

from vision_lab.api.deps import SessionDep, StateDep
from vision_lab.api.models import (
    CreatedExperiment,
    ErrorInfo,
    ExperimentRequest,
    ExperimentView,
    FrameView,
    HistogramView,
    InputInfo,
    Progress,
    ResultInfo,
)
from vision_lab.config import Limits
from vision_lab.core.pixels import histogram_counts, pixel_info
from vision_lab.errors import ErrorCode, LabError
from vision_lab.service.experiment import Experiment, NewExperiment
from vision_lab.service.intake import checked_media, new_experiment, validated_request
from vision_lab.service.manifest import build_manifest
from vision_lab.service.samples import SampleCatalog
from vision_lab.service.store import Layer

router = APIRouter(prefix="/api/v1/experiments")
MAX_FIELD_BYTES = 64 * 1024
FrameQuery = Annotated[int | None, Query(ge=0, le=100_000)]
Coordinate = Annotated[int, Query(ge=0, le=100_000)]


def view_snapshot(snap: dict[str, Any]) -> ExperimentView:
    spec: NewExperiment = snap["spec"]
    done, total = snap["progress"]
    error = snap["error"]
    result = (
        ResultInfo(measurements=snap["measurements"], timing=snap["timing"], output_digest=snap["output_digest"])
        if snap["status"] == "completed"
        else None
    )
    return ExperimentView(
        experiment_id=snap["id"], status=snap["status"], kind=spec.kind, operator=spec.operator,
        parameters=dict(spec.parameters), created_at=snap["created_at"].isoformat(),
        completed_at=snap["completed_at"].isoformat() if snap["completed_at"] else None,
        input=InputInfo(source=spec.input_source, name=spec.input_name, sha256=spec.input_sha256,
                        bytes=spec.input_bytes, kind=spec.kind, **_known_input_fields(snap["input_info"])),
        progress=Progress(done=done, total=total), result=result,
        error=ErrorInfo(code=error[0], params=error[1]) if error else None, frame_count=snap["frame_count"],
    )  # fmt: skip


def _known_input_fields(info: dict[str, Any]) -> dict[str, Any]:
    allowed = ("width", "height", "channels", "dtype", "fps", "frames")
    fields = {key: info[key] for key in allowed if key in info}
    if "durationSeconds" in info:
        fields["duration_seconds"] = info["durationSeconds"]
    return fields


def _parse_request_field(raw: object) -> ExperimentRequest:
    if not isinstance(raw, str):
        raise LabError(ErrorCode.INVALID_REQUEST, field="request")
    try:
        return ExperimentRequest.model_validate_json(raw)
    except ValidationError as exc:
        errors = exc.errors()
        raise LabError(ErrorCode.INVALID_REQUEST, field=".".join(str(p) for p in errors[0]["loc"])[:60]) from exc


async def _read_form(request: Request) -> tuple[ExperimentRequest, bytes | None]:
    """Parse the multipart body: a JSON `request` part and, unless a sampleId is given, a `file` part."""
    try:
        async with request.form(max_files=1, max_fields=1, max_part_size=MAX_FIELD_BYTES) as form:
            dto = _parse_request_field(form.get("request"))
            upload = form.get("file")
            if upload is not None and not isinstance(upload, UploadFile):
                raise LabError(ErrorCode.INVALID_REQUEST, field="file")
            if (upload is None) == (dto.sample_id is None):  # exactly one input source
                raise LabError(ErrorCode.INVALID_REQUEST, field="file")
            return dto, await upload.read() if upload is not None else None
    except HTTPException as exc:  # Starlette turns malformed multipart into HTTP 400
        raise LabError(ErrorCode.INVALID_REQUEST, field="body") from exc


async def prepare_experiment(
    request: Request, samples: SampleCatalog, limits: Limits
) -> tuple[NewExperiment, bytes, str]:
    dto, uploaded = await _read_form(request)
    spec, parameters = validated_request(dto.operator, dto.parameters, dto.repeats, limits)
    data = uploaded if uploaded is not None else samples.read(str(dto.sample_id))
    fmt = checked_media(data, spec, limits)  # header-only: oversize inputs are refused without a pixel decode
    if uploaded is not None:
        new = new_experiment(data, spec, parameters, repeats=dto.repeats, source="upload", name="upload")
    else:
        new = new_experiment(data, spec, parameters, repeats=dto.repeats, source="sample", name=str(dto.sample_id))
    return new, data, fmt


@router.post("", status_code=202, response_model=CreatedExperiment)
async def create_experiment(
    request: Request, response: Response, session: SessionDep, state: StateDep
) -> CreatedExperiment:
    state.admit(request)  # demo mode: rate and capacity are checked before the body is read
    new, data, fmt = await prepare_experiment(request, state.samples, state.settings.limits)
    state.store.reserve_payload(len(data))
    try:
        experiment = state.store.create(session, new)
        state.runner.submit(experiment, data, fmt)
    except BaseException:
        state.store.release_payload(len(data))
        raise
    response.headers["Location"] = f"/api/v1/experiments/{experiment.id}"
    return CreatedExperiment(experiment_id=experiment.id, status="queued")


@router.get("", response_model=list[ExperimentView])
def list_experiments(session: SessionDep, state: StateDep) -> list[ExperimentView]:
    if not session:  # demo mode: nobody has run anything in this browser yet
        return []
    return [view_snapshot(e.snapshot()) for e in reversed(state.store.list(session))]


@router.get("/{experiment_id}", response_model=ExperimentView)
def get_experiment(experiment_id: str, session: SessionDep, state: StateDep) -> ExperimentView:
    return view_snapshot(state.store.get(session, experiment_id).snapshot())


@router.post("/{experiment_id}/cancel", status_code=202, response_model=ExperimentView)
def cancel_experiment(experiment_id: str, session: SessionDep, state: StateDep) -> ExperimentView:
    experiment = state.store.get(session, experiment_id)
    if not experiment.is_terminal():
        experiment.request_cancel()
    return view_snapshot(experiment.snapshot())


@router.delete("/{experiment_id}", status_code=204)
def delete_experiment(experiment_id: str, session: SessionDep, state: StateDep) -> Response:
    state.store.delete(session, experiment_id)
    return Response(status_code=204)


def _completed(state: StateDep, session: str, experiment_id: str) -> Experiment:
    experiment = state.store.get(session, experiment_id)
    if experiment.snapshot()["status"] != "completed":
        raise LabError(ErrorCode.NOT_FOUND)
    return experiment


def _frame_for(experiment: Experiment, frame: int | None) -> int | None:
    if experiment.spec.kind == "image":
        return None
    index = 0 if frame is None else frame
    if index >= experiment.snapshot()["frame_count"]:
        raise LabError(ErrorCode.NOT_FOUND)
    return index


def _picture(state: StateDep, session: str, experiment_id: str, *, layer: Layer, frame: int | None) -> FileResponse:
    experiment = _completed(state, session, experiment_id)
    path = state.store.layer_path(experiment, layer, _frame_for(experiment, frame), ".png")
    if not path.is_file():
        raise LabError(ErrorCode.NOT_FOUND)
    return FileResponse(path, media_type="image/png")


@router.get("/{experiment_id}/source")
def source_picture(experiment_id: str, session: SessionDep, state: StateDep, frame: FrameQuery = None) -> FileResponse:
    return _picture(state, session, experiment_id, layer="source", frame=frame)


@router.get("/{experiment_id}/output")
def output_picture(experiment_id: str, session: SessionDep, state: StateDep, frame: FrameQuery = None) -> FileResponse:
    return _picture(state, session, experiment_id, layer="output", frame=frame)


@router.get("/{experiment_id}/frames", response_model=list[FrameView])
def frames(experiment_id: str, session: SessionDep, state: StateDep) -> list[FrameView]:
    experiment = _completed(state, session, experiment_id)
    with experiment.lock:
        return [
            FrameView(position=i, index=f.index, time_seconds=f.time_seconds, measurements=f.measurements)
            for i, f in enumerate(experiment.frames)
        ]


@router.get("/{experiment_id}/pixel")
def pixel(  # ruff: ignore[too-many-arguments] - FastAPI route: every argument is an HTTP parameter or dependency
    experiment_id: str, *, x: Coordinate, y: Coordinate, session: SessionDep, state: StateDep,
    layer: Layer = "output", frame: FrameQuery = None,
) -> dict[str, Any]:  # fmt: skip
    experiment = _completed(state, session, experiment_id)
    with state.store.open_layer(experiment, layer, _frame_for(experiment, frame)) as picture:
        return pixel_info(np.asarray(picture), x, y)


@router.get("/{experiment_id}/histogram", response_model=HistogramView)
def histogram(
    experiment_id: str, session: SessionDep, state: StateDep, *, layer: Layer = "output", frame: FrameQuery = None
) -> HistogramView:
    experiment = _completed(state, session, experiment_id)
    with state.store.open_layer(experiment, layer, _frame_for(experiment, frame)) as picture:
        array = np.asarray(picture)
        return HistogramView(bins=256, total=int(array.shape[0] * array.shape[1]), channels=histogram_counts(array))


@router.get("/{experiment_id}/manifest")
def manifest(experiment_id: str, session: SessionDep, state: StateDep) -> Response:
    experiment = _completed(state, session, experiment_id)
    body = json.dumps(build_manifest(experiment.snapshot()), indent=2)
    headers = {"Content-Disposition": f'attachment; filename="vision-lab-experiment-{experiment.id[:8]}.json"'}
    return Response(body, media_type="application/json", headers=headers)
