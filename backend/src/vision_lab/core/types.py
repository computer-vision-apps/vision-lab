"""Shared type aliases for the pure algorithm layer."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from numpy.typing import NDArray

Image = NDArray[np.uint8]
FloatImage = NDArray[np.float64]

GRAY_NDIM = 2  # (height, width)
COLOR_NDIM = 3  # (height, width, channels)

JsonValue = None | bool | int | float | str | list["JsonValue"] | dict[str, "JsonValue"]
ParamValue = bool | int | float | str
Params = dict[str, ParamValue]


@dataclass
class OperatorResult:
    """What an operator hands back: the derived picture and numbers that explain it."""

    output: Image
    measurements: dict[str, JsonValue] = field(default_factory=dict)
