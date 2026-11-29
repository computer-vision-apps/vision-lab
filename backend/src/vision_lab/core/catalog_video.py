"""Video operators. They run frame by frame under the experiment runner (see service/runner.py)."""

from __future__ import annotations

from vision_lab.core.operators import OperatorSpec, VideoProcessor
from vision_lab.core.params import float_param, int_param, p_float, p_int
from vision_lab.core.types import Params
from vision_lab.core.video import MotionProcessor, SampleProcessor

_EVERY_NTH = int_param("every_nth", 2, 1, 30)


def _make_sample(_params: Params, _width: int, _height: int, _fps: float) -> VideoProcessor:
    return SampleProcessor()


def _make_motion(params: Params, _width: int, _height: int, _fps: float) -> VideoProcessor:
    return MotionProcessor(
        p_int(params, "history"),
        p_float(params, "var_threshold"),
        p_int(params, "open_ksize"),
        p_int(params, "min_area"),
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
)
