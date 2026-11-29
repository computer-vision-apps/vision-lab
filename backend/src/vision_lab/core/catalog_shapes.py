"""Operators about regions: thresholds, morphology, contours and perspective."""

from __future__ import annotations

from vision_lab.core.contours import analyze_shapes
from vision_lab.core.geometry import Corners, perspective_warp
from vision_lab.core.morphology import OPERATIONS, SHAPES, morphology
from vision_lab.core.operators import OperatorSpec
from vision_lab.core.params import bool_param, enum_param, float_param, int_param, p_bool, p_float, p_int, p_str
from vision_lab.core.threshold import ADAPTIVE_METHODS, GLOBAL_MODES, threshold_adaptive, threshold_global
from vision_lab.core.types import Image, OperatorResult, Params

_CORNER_NAMES = ("tl_x", "tl_y", "tr_x", "tr_y", "br_x", "br_y", "bl_x", "bl_y")
_CORNER_DEFAULTS = (0.1, 0.1, 0.9, 0.1, 0.9, 0.9, 0.1, 0.9)


def _run_threshold_global(img: Image, params: Params) -> OperatorResult:
    output, used = threshold_global(img, p_str(params, "mode"), p_int(params, "value"))
    return OperatorResult(output, {"thresholdUsed": round(used, 3), "whitePixels": int((output > 0).sum())})


def _run_threshold_adaptive(img: Image, params: Params) -> OperatorResult:
    output = threshold_adaptive(
        img,
        p_str(params, "method"),
        p_int(params, "block_size"),
        p_float(params, "offset"),
        invert=p_bool(params, "invert"),
    )
    return OperatorResult(output, {"whitePixels": int((output > 0).sum())})


def _run_morphology(img: Image, params: Params) -> OperatorResult:
    output = morphology(
        img,
        p_str(params, "operation"),
        p_str(params, "shape"),
        p_int(params, "ksize"),
        iterations=p_int(params, "iterations"),
        binarize=p_bool(params, "binarize"),
    )
    return OperatorResult(output, {"whitePixels": int((output > 0).sum())})


def _run_contours(img: Image, params: Params) -> OperatorResult:
    picture, measurements = analyze_shapes(
        img, p_int(params, "threshold"), p_int(params, "min_area"), invert=p_bool(params, "invert")
    )
    return OperatorResult(picture, measurements)


def _run_perspective(img: Image, params: Params) -> OperatorResult:
    values = [p_float(params, name) for name in _CORNER_NAMES]
    corners: Corners = [(values[i], values[i + 1]) for i in range(0, 8, 2)]
    warped, measurements = perspective_warp(img, corners, p_float(params, "aspect"))
    return OperatorResult(warped, measurements)


OPERATORS: tuple[OperatorSpec, ...] = (
    OperatorSpec(
        "threshold_global",
        "image",
        "regions",
        (enum_param("mode", "otsu", tuple(GLOBAL_MODES)), int_param("value", 127, 0, 255)),
        _run_threshold_global,
    ),
    OperatorSpec(
        "threshold_adaptive",
        "image",
        "regions",
        (
            enum_param("method", "gaussian", tuple(ADAPTIVE_METHODS)),
            int_param("block_size", 31, 3, 99, odd=True),
            float_param("offset", 10.0, -30.0, 30.0, step=0.5),
            bool_param("invert", default=False),
        ),
        _run_threshold_adaptive,
    ),
    OperatorSpec(
        "morphology",
        "image",
        "regions",
        (
            enum_param("operation", "open", tuple(OPERATIONS)),
            enum_param("shape", "rect", tuple(SHAPES)),
            int_param("ksize", 3, 1, 21, odd=True),
            int_param("iterations", 1, 1, 5),
            bool_param("binarize", default=True),
        ),
        _run_morphology,
    ),
    OperatorSpec(
        "contours",
        "image",
        "regions",
        (int_param("threshold", 0, 0, 255), bool_param("invert", default=False), int_param("min_area", 50, 0, 100_000)),
        _run_contours,
    ),
    OperatorSpec(
        "perspective",
        "image",
        "geometry",
        (
            *(float_param(n, v, 0.0, 1.0, step=0.01) for n, v in zip(_CORNER_NAMES, _CORNER_DEFAULTS, strict=True)),
            float_param("aspect", 0.0, 0.0, 5.0, step=0.01),
        ),
        _run_perspective,
    ),
)
