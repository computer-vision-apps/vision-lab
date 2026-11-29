"""Numerical comparison of two same-shaped images."""

from __future__ import annotations

import numpy as np

from vision_lab.core.types import COLOR_NDIM, Image, JsonValue


def difference_stats(left: Image, right: Image) -> dict[str, JsonValue]:
    """Max/mean absolute difference and how many pixels differ at all."""
    if left.shape != right.shape:
        raise ValueError("images must have the same shape")
    delta = np.abs(left.astype(np.int16) - right.astype(np.int16))
    differing = delta.any(axis=-1) if delta.ndim == COLOR_NDIM else delta > 0
    return {
        "maxAbsDiff": int(delta.max()) if delta.size else 0,
        "meanAbsDiff": round(float(delta.mean()), 6) if delta.size else 0.0,
        "differingPixels": int(np.count_nonzero(differing)),
        "totalPixels": int(left.shape[0] * left.shape[1]),
    }
