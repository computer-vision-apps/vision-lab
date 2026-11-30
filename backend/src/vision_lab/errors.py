"""Stable error codes shared by the core, the service and the HTTP layer.

The API never sends prose: it sends a code plus small scalar parameters, and the web app turns that
into text from public/vision-lab.model.json. That keeps every user-facing sentence in one file.
"""

from __future__ import annotations

from enum import StrEnum


class ErrorCode(StrEnum):
    INVALID_REQUEST = "invalid_request"
    INVALID_PARAMETER = "invalid_parameter"
    UNKNOWN_OPERATOR = "unknown_operator"
    UNKNOWN_SAMPLE = "unknown_sample"
    UNSUPPORTED_MEDIA_TYPE = "unsupported_media_type"
    CORRUPT_MEDIA = "corrupt_media"
    UNSUPPORTED_CODEC = "unsupported_codec"
    PAYLOAD_TOO_LARGE = "payload_too_large"
    DIMENSIONS_TOO_LARGE = "dimensions_too_large"
    DURATION_TOO_LONG = "duration_too_long"
    RESOURCE_LIMIT = "resource_limit"
    NOT_FOUND = "not_found"
    CANCELLED = "cancelled"
    PROCESSING_FAILED = "processing_failed"
    FORBIDDEN_ORIGIN = "forbidden_origin"
    MISSING_CLIENT_HEADER = "missing_client_header"
    AUTHENTICATION_REQUIRED = "authentication_required"
    IDEMPOTENCY_CONFLICT = "idempotency_conflict"
    MODEL_MISSING = "model_missing"
    MODEL_CORRUPT = "model_corrupt"
    INTERNAL = "internal_error"


HTTP_STATUS: dict[ErrorCode, int] = {
    ErrorCode.INVALID_REQUEST: 400,
    ErrorCode.INVALID_PARAMETER: 422,
    ErrorCode.UNKNOWN_OPERATOR: 422,
    ErrorCode.UNKNOWN_SAMPLE: 404,
    ErrorCode.UNSUPPORTED_MEDIA_TYPE: 415,
    ErrorCode.CORRUPT_MEDIA: 422,
    ErrorCode.UNSUPPORTED_CODEC: 422,
    ErrorCode.PAYLOAD_TOO_LARGE: 413,
    ErrorCode.DIMENSIONS_TOO_LARGE: 413,
    ErrorCode.DURATION_TOO_LONG: 413,
    ErrorCode.RESOURCE_LIMIT: 429,
    ErrorCode.NOT_FOUND: 404,
    ErrorCode.CANCELLED: 409,
    ErrorCode.PROCESSING_FAILED: 500,
    ErrorCode.FORBIDDEN_ORIGIN: 403,
    ErrorCode.MISSING_CLIENT_HEADER: 403,
    ErrorCode.AUTHENTICATION_REQUIRED: 401,
    ErrorCode.IDEMPOTENCY_CONFLICT: 409,
    ErrorCode.MODEL_MISSING: 503,
    ErrorCode.MODEL_CORRUPT: 503,
    ErrorCode.INTERNAL: 500,
}

ParamScalar = str | int | float | bool

# Values the API puts in error `params`. The web app keeps one sentence per entry in the content file,
# and a test keeps these tuples and the code that raises them in step.
PARAM_REASONS = ("type", "range", "odd", "choice", "unknown", "order", "degenerate")
RESOURCE_WHATS = (
    "experiments", "sessions", "storage", "experiment_bytes", "pending_uploads", "stored_frames", "analysis_busy",
    "rate", "clients", "busy", "cpu_time",
)  # fmt: skip


class LabError(Exception):
    """A deliberate, user-facing failure with a stable code and scalar parameters."""

    def __init__(self, code: ErrorCode, **params: ParamScalar) -> None:
        super().__init__(code.value)
        self.code = code
        self.params: dict[str, ParamScalar] = dict(params)

    @property
    def status(self) -> int:
        return HTTP_STATUS[self.code]


class OperationCancelled(Exception):
    """Raised inside a worker when its experiment was cancelled or deleted."""


class ConfigError(ValueError):
    """Raised at startup when an environment variable is missing, malformed or out of range."""
