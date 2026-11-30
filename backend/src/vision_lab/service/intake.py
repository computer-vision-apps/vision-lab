"""Admission checks shared by the HTTP route and the command line: nothing is decoded until these pass."""

from __future__ import annotations

import hashlib
from collections.abc import Iterable, Mapping

from vision_lab import models
from vision_lab.config import Limits
from vision_lab.core.operators import OperatorSpec, get_operator
from vision_lab.core.types import Params
from vision_lab.errors import ErrorCode, LabError
from vision_lab.io.images import check_upload_head, probe_image_size
from vision_lab.service.experiment import InputSource, NewExperiment

_BOOLEANS = {"true": True, "false": False}


def validated_request(
    operator_id: str, raw_parameters: Mapping[str, object], repeats: int, limits: Limits
) -> tuple[OperatorSpec, Params]:
    """Resolve the operator and normalise its parameters, or raise the coded error a client can show."""
    spec = get_operator(operator_id)
    parameters = spec.validate(raw_parameters)
    if not 1 <= repeats <= limits.max_timing_repeats:
        raise LabError(ErrorCode.INVALID_PARAMETER, name="repeats", reason="range")
    for model_id in spec.models:  # refuse before queuing: say "download the model" now, not after a wait
        models.store().path(model_id)
    return spec, parameters


def checked_media(data: bytes, spec: OperatorSpec, limits: Limits) -> str:
    """Cheap checks on the bytes before any decode: allow-listed format, right kind, size, header dimensions."""
    fmt, media = check_upload_head(data, limits)
    if media != spec.kind:
        raise LabError(ErrorCode.UNSUPPORTED_MEDIA_TYPE, expected=spec.kind, got=media)
    if media == "image":
        probe_image_size(data, limits)  # header only: an oversize picture is refused without a pixel decode
    return fmt


def new_experiment(
    data: bytes, spec: OperatorSpec, parameters: Params, *, repeats: int, source: InputSource, name: str
) -> NewExperiment:
    return NewExperiment(
        kind=spec.kind, operator=spec.id, parameters=parameters, repeats=repeats, input_source=source,
        input_name=name, input_sha256=hashlib.sha256(data).hexdigest(), input_bytes=len(data),
    )  # fmt: skip


def _coerce(kind: str | None, text: str) -> object:
    """Turn command-line text into the JSON type the parameter expects; leave anything doubtful as text.

    Text that does not parse stays a string, so `spec.validate` reports the same `type` error the API would.
    """
    if kind == "bool":
        return _BOOLEANS.get(text.lower(), text)
    if kind in {"int", "float"}:
        try:
            return int(text) if kind == "int" else float(text)
        except ValueError:
            try:
                return float(text)
            except ValueError:
                return text
    return text


def settings_from_text(spec: OperatorSpec, pairs: Iterable[str]) -> dict[str, object]:
    """Parse repeated `name=value` arguments. Unknown names are kept so validation rejects them by name."""
    kinds = {param.name: param.kind for param in spec.params}
    parsed: dict[str, object] = {}
    for pair in pairs:
        name, separator, text = pair.partition("=")
        if not separator or not name or name in parsed:
            raise LabError(ErrorCode.INVALID_REQUEST, field="param")
        parsed[name] = _coerce(kinds.get(name), text)
    return parsed
