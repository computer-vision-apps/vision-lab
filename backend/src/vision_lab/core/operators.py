"""Operator registry: one typed description of every named transformation.

The HTTP layer, the experiment runner and the web app all start from this catalog, so the
parameter names, ranges and defaults exist in exactly one place.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Literal, Protocol

from vision_lab.core.params import ParamSpec, validate_parameters
from vision_lab.core.types import Image, JsonValue, OperatorResult, Params
from vision_lab.errors import ErrorCode, LabError

ImageRunner = Callable[[Image, Params], OperatorResult]


class VideoProcessor(Protocol):
    """Stateful per-frame processor; one instance handles one video from start to finish."""

    def process(self, frame: Image, index: int) -> OperatorResult: ...

    def summary(self) -> dict[str, JsonValue]: ...


VideoFactory = Callable[[Params, int, int, float], VideoProcessor]  # params, width, height, source fps


@dataclass(frozen=True)
class OperatorSpec:
    id: str
    kind: Literal["image", "video"]
    group: str
    params: tuple[ParamSpec, ...]
    run: ImageRunner | None = None
    make_video: VideoFactory | None = None
    models: tuple[str, ...] = ()  # register ids of pretrained files this operator needs (see vision_lab/models.py)

    def validate(self, raw: Mapping[str, object]) -> Params:
        return validate_parameters(self.params, raw)


def all_operators() -> dict[str, OperatorSpec]:
    """Build the registry. Imports are local so the catalogs can import this module's types."""
    from vision_lab.core import (
        catalog_features,
        catalog_filters,
        catalog_neural,
        catalog_pixels,
        catalog_shapes,
        catalog_video,
    )

    registry: dict[str, OperatorSpec] = {}
    for catalog in (catalog_pixels, catalog_filters, catalog_shapes, catalog_features, catalog_neural, catalog_video):
        for spec in catalog.OPERATORS:
            if spec.id in registry:
                raise RuntimeError(f"duplicate operator id {spec.id}")
            registry[spec.id] = spec
    return registry


_REGISTRY: dict[str, OperatorSpec] | None = None


def registry() -> dict[str, OperatorSpec]:
    global _REGISTRY
    if _REGISTRY is None:
        _REGISTRY = all_operators()
    return _REGISTRY


def get_operator(operator_id: str) -> OperatorSpec:
    spec = registry().get(operator_id)
    if spec is None:
        raise LabError(ErrorCode.UNKNOWN_OPERATOR, operator=operator_id[:40])
    return spec


def describe_operators() -> list[dict[str, JsonValue]]:
    """The catalog as plain JSON: the one shape the API, the command line and the contract fixture share."""
    described: list[dict[str, JsonValue]] = []
    for spec in registry().values():
        params: list[JsonValue] = [
            {
                "name": p.name, "kind": p.kind, "default": p.default, "minimum": p.minimum, "maximum": p.maximum,
                "step": p.step, "choices": list(p.choices), "odd": p.odd,
            }
            for p in spec.params
        ]  # fmt: skip
        described.append({"id": spec.id, "kind": spec.kind, "group": spec.group, "params": params})
    return described
