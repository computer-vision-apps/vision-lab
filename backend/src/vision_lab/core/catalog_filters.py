"""Operators that smooth, sharpen or find edges."""

from __future__ import annotations

from typing import cast

from vision_lab.core import filters
from vision_lab.core.convolution import (
    BORDER_MODES,
    KERNELS,
    BorderMode,
    correlate3x3,
    opencv_correlate,
    to_uint8,
)
from vision_lab.core.diff import difference_stats
from vision_lab.core.operators import OperatorSpec
from vision_lab.core.params import bool_param, enum_param, float_param, int_param, p_bool, p_float, p_int, p_str
from vision_lab.core.types import Image, OperatorResult, Params


def _run_convolve(img: Image, params: Params) -> OperatorResult:
    kernel = KERNELS[p_str(params, "kernel")]
    border = cast("BorderMode", p_str(params, "border"))
    bias = p_int(params, "bias")
    applied = kernel[::-1, ::-1] if p_str(params, "mode") == "convolution" else kernel
    mine = to_uint8(correlate3x3(img, applied, border), bias)
    reference = opencv_correlate(img, applied, border, bias)
    return OperatorResult(
        mine,
        {
            "kernel": [[float(v) for v in row] for row in applied],
            "kernelSum": round(float(applied.sum()), 6),
            "numpyVsOpenCV": difference_stats(mine, reference),
        },
    )


def _run_box(img: Image, params: Params) -> OperatorResult:
    return OperatorResult(filters.box_blur(img, p_int(params, "ksize")), {})


def _run_gaussian(img: Image, params: Params) -> OperatorResult:
    return OperatorResult(filters.gaussian_blur(img, p_int(params, "ksize"), p_float(params, "sigma")), {})


def _run_median(img: Image, params: Params) -> OperatorResult:
    return OperatorResult(filters.median_blur(img, p_int(params, "ksize")), {})


def _run_sobel(img: Image, params: Params) -> OperatorResult:
    magnitude, peak = filters.sobel_magnitude(img, p_int(params, "ksize"))
    return OperatorResult(magnitude, {"peakMagnitude": round(peak, 3)})


def _run_canny(img: Image, params: Params) -> OperatorResult:
    edges = filters.canny_edges(
        img,
        p_int(params, "low"),
        p_int(params, "high"),
        p_int(params, "aperture"),
        l2_gradient=p_bool(params, "l2_gradient"),
        pre_blur=p_int(params, "pre_blur"),
    )
    count = int((edges > 0).sum())
    return OperatorResult(edges, {"edgePixels": count, "edgeFraction": round(count / edges.size, 6)})


_KSIZE = int_param("ksize", 5, 3, 31, odd=True)

OPERATORS: tuple[OperatorSpec, ...] = (
    OperatorSpec(
        "convolve",
        "image",
        "filters",
        (
            enum_param("kernel", "sharpen", tuple(KERNELS)),
            enum_param("border", "reflect101", BORDER_MODES),
            enum_param("mode", "correlation", ("correlation", "convolution")),
            int_param("bias", 0, 0, 128),
        ),
        _run_convolve,
    ),
    OperatorSpec("box_blur", "image", "filters", (_KSIZE,), _run_box),
    OperatorSpec(
        "gaussian_blur", "image", "filters", (_KSIZE, float_param("sigma", 0.0, 0.0, 20.0, step=0.1)), _run_gaussian
    ),
    OperatorSpec("median_blur", "image", "filters", (_KSIZE,), _run_median),
    OperatorSpec("sobel", "image", "filters", (int_param("ksize", 3, 3, 7, odd=True),), _run_sobel),
    OperatorSpec(
        "canny",
        "image",
        "filters",
        (
            int_param("low", 50, 0, 500),
            int_param("high", 150, 0, 1000),
            int_param("aperture", 3, 3, 7, odd=True),
            bool_param("l2_gradient", default=False),
            int_param("pre_blur", 1, 1, 15, odd=True),
        ),
        _run_canny,
    ),
)
