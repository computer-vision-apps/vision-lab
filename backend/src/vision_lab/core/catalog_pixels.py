"""Operators about pixels, colour and size."""

from __future__ import annotations

from typing import cast

import numpy as np

from vision_lab.core import resize as rs
from vision_lab.core.diff import difference_stats
from vision_lab.core.operators import OperatorSpec
from vision_lab.core.params import enum_param, float_param, p_float, p_str
from vision_lab.core.pixels import Channel, channel_plane, to_gray, to_gray_opencv
from vision_lab.core.types import Image, JsonValue, OperatorResult, Params
from vision_lab.errors import ErrorCode, LabError

INTERPOLATIONS = ("nearest_numpy", "bilinear_numpy", "nearest_opencv", "bilinear_opencv")


def _run_identity(img: Image, _params: Params) -> OperatorResult:
    return OperatorResult(img.copy(), {})


def _run_grayscale(img: Image, params: Params) -> OperatorResult:
    mine, reference = to_gray(img), to_gray_opencv(img)
    chosen = mine if p_str(params, "method") == "numpy" else reference
    return OperatorResult(chosen, {"numpyVsOpenCV": difference_stats(mine, reference)})


def _run_channel(img: Image, params: Params) -> OperatorResult:
    plane = channel_plane(img, cast("Channel", p_str(params, "channel")))
    stats: dict[str, JsonValue] = {
        "min": int(plane.min()), "max": int(plane.max()), "mean": round(float(plane.mean()), 3),
    }  # fmt: skip
    return OperatorResult(plane, stats)


def _run_resize(img: Image, params: Params) -> OperatorResult:
    scale, mode = p_float(params, "scale"), p_str(params, "interpolation")
    in_h, in_w = img.shape[:2]
    out_w, out_h = max(1, round(in_w * scale)), max(1, round(in_h * scale))
    too_big = max(out_w, out_h) > rs.MAX_OUTPUT_SIDE or out_w * out_h > rs.MAX_OUTPUT_PIXELS
    if too_big:
        raise LabError(ErrorCode.DIMENSIONS_TOO_LARGE, width=out_w, height=out_h)
    nearest = mode.startswith("nearest")
    mine = rs.resize_nearest(img, out_w, out_h) if nearest else rs.resize_bilinear(img, out_w, out_h)
    reference = rs.resize_opencv(img, out_w, out_h, nearest=nearest)
    return OperatorResult(
        mine if mode.endswith("_numpy") else reference,
        {
            "inputSize": [in_w, in_h],
            "outputSize": [out_w, out_h],
            "numpyVsOpenCV": difference_stats(mine, reference),
        },
    )


def _run_crop(img: Image, params: Params) -> OperatorResult:
    x, y = p_float(params, "x"), p_float(params, "y")
    width, height = p_float(params, "width"), p_float(params, "height")
    for name, start, extent in (("width", x, width), ("height", y, height)):
        if start + extent > 1.0 + 1e-9:
            raise LabError(ErrorCode.INVALID_PARAMETER, name=name, reason="range")
    img_h, img_w = img.shape[:2]
    x0, y0 = min(int(x * img_w), img_w - 1), min(int(y * img_h), img_h - 1)
    x1, y1 = max(x0 + 1, round((x + width) * img_w)), max(y0 + 1, round((y + height) * img_h))
    return OperatorResult(np.ascontiguousarray(img[y0:y1, x0:x1]), {"box": [x0, y0, x1 - x0, y1 - y0]})


OPERATORS: tuple[OperatorSpec, ...] = (
    OperatorSpec("identity", "image", "pixels", (), _run_identity),
    OperatorSpec("grayscale", "image", "pixels", (enum_param("method", "numpy", ("numpy", "opencv")),), _run_grayscale),
    OperatorSpec(
        "channel", "image", "pixels", (enum_param("channel", "r", ("b", "g", "r", "h", "s", "v")),), _run_channel
    ),
    OperatorSpec(
        "resize",
        "image",
        "pixels",
        (float_param("scale", 0.5, 0.1, 8.0, step=0.05), enum_param("interpolation", "bilinear_numpy", INTERPOLATIONS)),
        _run_resize,
    ),
    OperatorSpec(
        "crop",
        "image",
        "pixels",
        (
            float_param("x", 0.25, 0.0, 0.95, step=0.01),
            float_param("y", 0.25, 0.0, 0.95, step=0.01),
            float_param("width", 0.5, 0.05, 1.0, step=0.01),
            float_param("height", 0.5, 0.05, 1.0, step=0.01),
        ),
        _run_crop,
    ),
)
