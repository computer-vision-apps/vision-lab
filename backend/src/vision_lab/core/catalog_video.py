"""Video operators. They run frame by frame under the experiment runner (see service/runner.py)."""

from __future__ import annotations

from vision_lab.core.flow import FarnebackProcessor, LucasKanadeProcessor
from vision_lab.core.operators import OperatorSpec, VideoProcessor
from vision_lab.core.params import float_param, int_param, p_float, p_int
from vision_lab.core.types import Params
from vision_lab.core.video import MotionProcessor, SampleProcessor

_EVERY_NTH = int_param("every_nth", 2, 1, 30)
_EXPOSURE = int_param("exposure", 0, -60, 60)
_LIGHT_AT = int_param("light_at", 60, 0, 3000)


def _make_sample(_params: Params, _width: int, _height: int, _fps: float) -> VideoProcessor:
    return SampleProcessor()


def _make_motion(params: Params, _width: int, _height: int, _fps: float) -> VideoProcessor:
    return MotionProcessor(
        p_int(params, "history"),
        p_float(params, "var_threshold"),
        p_int(params, "open_ksize"),
        p_int(params, "min_area"),
    )


def _light(params: Params) -> tuple[int, int]:
    return p_int(params, "exposure"), p_int(params, "light_at")


def _make_lucas_kanade(params: Params, _width: int, _height: int, _fps: float) -> VideoProcessor:
    return LucasKanadeProcessor(
        max_corners=p_int(params, "max_corners"), quality=p_float(params, "quality"),
        min_distance=p_int(params, "min_distance"), window=p_int(params, "window"), levels=p_int(params, "levels"),
        light=_light(params),
    )  # fmt: skip


def _make_farneback(params: Params, _width: int, _height: int, _fps: float) -> VideoProcessor:
    return FarnebackProcessor(
        p_int(params, "window"), p_int(params, "levels"), p_float(params, "max_px"), light=_light(params)
    )


OPERATORS: tuple[OperatorSpec, ...] = (
    OperatorSpec("video_sample", "video", "video", (_EVERY_NTH,), make_video=_make_sample),
    OperatorSpec(
        "video_motion",
        "video",
        "video",
        (
            _EVERY_NTH,
            int_param("history", 60, 10, 500),
            float_param("var_threshold", 16.0, 4.0, 100.0, step=0.5),
            int_param("open_ksize", 3, 1, 9, odd=True),
            int_param("min_area", 30, 1, 5000),
        ),
        make_video=_make_motion,
    ),
    OperatorSpec(
        "flow_lucas_kanade",
        "video",
        "flow",
        (
            _EVERY_NTH,
            int_param("max_corners", 150, 10, 1000),
            float_param("quality", 0.01, 0.001, 0.5, step=0.001),
            int_param("min_distance", 10, 1, 100),
            int_param("window", 21, 5, 61, odd=True),
            int_param("levels", 3, 0, 6),
            _EXPOSURE,
            _LIGHT_AT,
        ),
        make_video=_make_lucas_kanade,
    ),
    OperatorSpec(
        "flow_farneback",
        "video",
        "flow",
        (
            _EVERY_NTH,
            int_param("window", 15, 5, 61, odd=True),
            int_param("levels", 3, 1, 6),
            float_param("max_px", 8.0, 1.0, 50.0, step=0.5),
            _EXPOSURE,
            _LIGHT_AT,
        ),
        make_video=_make_farneback,
    ),
)
