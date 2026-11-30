"""Wire contracts (camelCase JSON). Persistence and domain objects never leak through these."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

ParamDefault = bool | int | float | str


class ApiModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class ParamInfo(ApiModel):
    name: str
    kind: str
    default: ParamDefault
    minimum: float | None = None
    maximum: float | None = None
    step: float | None = None
    choices: list[str] = Field(default_factory=list)
    odd: bool = False


class OperatorInfo(ApiModel):
    id: str
    kind: str
    group: str
    params: list[ParamInfo]


class Suggestion(ApiModel):
    operator: str
    parameters: dict[str, Any]


class SampleInfo(ApiModel):
    id: str
    kind: str
    width: int
    height: int
    frames: int | None = None
    fps: float | None = None
    bytes: int
    sha256: str
    license: str
    source: str
    suggested: Suggestion
    origin: str = "synthetic"
    author: str | None = None
    attribution: str | None = None
    license_url: str | None = None


class LimitsView(ApiModel):
    image_bytes: int
    video_bytes: int
    image_side: int
    image_pixels: int
    video_side: int
    video_seconds: float
    video_frames: int
    stored_frames: int
    timing_repeats: int
    experiments_per_session: int
    mode: str = "local"  # "demo" shows the public-demo banner and changes the privacy text
    retention_minutes: int = 30


class SuiteInfo(ApiModel):
    id: str
    has_result: bool


class EvaluationTable(ApiModel):
    id: str
    columns: list[str]
    rows: list[list[Any]]


class EvaluationPicture(ApiModel):
    id: str
    data_uri: str = Field(alias="dataUri")


class EvaluationView(ApiModel):
    suite: str
    generated_at_utc: str
    elapsed_seconds: float
    environment: dict[str, Any]
    tables: list[EvaluationTable]
    gallery: list[EvaluationPicture]


class ExperimentRequest(ApiModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, extra="forbid")

    operator: str = Field(min_length=1, max_length=64)
    parameters: dict[str, Any] = Field(default_factory=dict, max_length=40)
    sample_id: str | None = Field(default=None, min_length=1, max_length=64)
    repeats: int = Field(default=5, ge=1, le=100)


class CreatedExperiment(ApiModel):
    experiment_id: str
    status: str


class InputInfo(ApiModel):
    source: str
    name: str
    sha256: str
    bytes: int
    kind: str
    width: int | None = None
    height: int | None = None
    channels: int | None = None
    dtype: str | None = None
    fps: float | None = None
    frames: int | None = None
    duration_seconds: float | None = None


class Progress(ApiModel):
    done: int
    total: int


class ResultInfo(ApiModel):
    measurements: dict[str, Any]
    timing: dict[str, Any]
    output_digest: str | None


class ErrorInfo(ApiModel):
    code: str
    params: dict[str, Any]


class ExperimentView(ApiModel):
    experiment_id: str
    status: str
    kind: str
    operator: str
    parameters: dict[str, Any]
    created_at: str
    completed_at: str | None
    input: InputInfo
    progress: Progress
    result: ResultInfo | None
    error: ErrorInfo | None
    frame_count: int


class FrameView(ApiModel):
    position: int
    index: int
    time_seconds: float
    measurements: dict[str, Any]


class HistogramView(ApiModel):
    bins: int
    total: int
    channels: dict[str, list[int]]
