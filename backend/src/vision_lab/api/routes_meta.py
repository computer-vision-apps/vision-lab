"""Health, operator catalog and sample endpoints (none of these touch session data)."""

from __future__ import annotations

from fastapi import APIRouter, Response
from fastapi.responses import FileResponse, JSONResponse

from vision_lab.api.deps import StateDep
from vision_lab.api.models import LimitsView, OperatorInfo, SampleInfo, Suggestion
from vision_lab.core.operators import describe_operators
from vision_lab.service.samples import Sample

router = APIRouter()

_MEDIA_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".mp4": "video/mp4", ".webm": "video/webm"}


@router.get("/health/live")
def live() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/health/ready")
def ready(state: StateDep) -> JSONResponse:
    report = state.readiness.check()
    body = {
        "status": "ok" if report.ready else "unavailable",
        "samples": report.samples,
        "operators": report.operators,
        "checks": {name: "ok" if passed else "fail" for name, passed in report.checks.items()},
    }
    return JSONResponse(body, status_code=200 if report.ready else 503)


@router.get("/api/v1/limits", response_model=LimitsView)
def limits(state: StateDep) -> LimitsView:
    lim, cfg = state.settings.limits, state.settings
    return LimitsView(
        image_bytes=lim.max_image_bytes, video_bytes=lim.max_video_bytes, image_side=lim.max_image_side,
        image_pixels=lim.max_image_pixels, video_side=lim.max_video_side, video_seconds=lim.max_video_seconds,
        video_frames=lim.max_video_frames, stored_frames=lim.max_stored_frames,
        timing_repeats=lim.max_timing_repeats, experiments_per_session=cfg.max_experiments_per_session,
        mode="demo" if cfg.demo is not None else "local", retention_minutes=cfg.experiment_ttl_seconds // 60,
    )  # fmt: skip


@router.get("/api/v1/operators", response_model=list[OperatorInfo])
def operators() -> list[OperatorInfo]:
    return [OperatorInfo.model_validate(item) for item in describe_operators()]


def _sample_info(sample: Sample) -> SampleInfo:
    return SampleInfo(
        id=sample.id, kind=sample.kind, width=sample.width, height=sample.height, frames=sample.frames,
        fps=sample.fps, bytes=sample.size, sha256=sample.sha256, license=sample.license, source=sample.source,
        suggested=Suggestion.model_validate(sample.suggested), origin=sample.origin, author=sample.author,
        attribution=sample.attribution, license_url=sample.license_url,
    )  # fmt: skip


@router.get("/api/v1/samples", response_model=list[SampleInfo])
def samples(state: StateDep) -> list[SampleInfo]:
    return [_sample_info(sample) for sample in state.samples.all()]


@router.get("/api/v1/samples/{sample_id}/file")
def sample_file(sample_id: str, state: StateDep) -> FileResponse:
    sample = state.samples.get(sample_id)
    return FileResponse(sample.file, media_type=_MEDIA_TYPES[sample.file.suffix])


@router.get("/api/v1/samples/{sample_id}/preview")
def sample_preview(sample_id: str, state: StateDep) -> Response:
    data, media_type = state.samples.preview(sample_id)
    return Response(data, media_type=media_type)
