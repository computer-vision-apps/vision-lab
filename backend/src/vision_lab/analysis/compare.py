"""NumPy-versus-OpenCV agreement tables: the same operation, written twice, compared pixel by pixel."""

from __future__ import annotations

from vision_lab.core import convolution as conv
from vision_lab.core import resize as rs
from vision_lab.core.diff import difference_stats
from vision_lab.core.types import Image, JsonValue

Row = list[JsonValue]


def _count(value: JsonValue) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError("expected an integer statistic")
    return value


def convolution_by_border(img: Image) -> list[Row]:
    """For every border rule: the worst disagreement over all preset kernels. Expected: zero everywhere."""
    rows: list[Row] = []
    for border in conv.BORDER_MODES:
        worst, differing = 0, 0
        for kernel in conv.KERNELS.values():
            mine = conv.to_uint8(conv.correlate3x3(img, kernel, border))  # type: ignore[arg-type]
            stats = difference_stats(mine, conv.opencv_correlate(img, kernel, border))  # type: ignore[arg-type]
            worst = max(worst, _count(stats["maxAbsDiff"]))
            differing += _count(stats["differingPixels"])
        rows.append([border, len(conv.KERNELS), worst, differing])
    return rows


def border_mismatch(img: Image) -> list[Row]:
    """Right kernel, wrong border rule: the disagreement the border rule exists to prevent."""
    rows: list[Row] = []
    for mine_border in ("zero", "replicate", "reflect101"):
        mine = conv.to_uint8(conv.correlate3x3(img, conv.KERNELS["sharpen"], mine_border))
        stats = difference_stats(mine, conv.opencv_correlate(img, conv.KERNELS["sharpen"], "reflect101"))
        rows.append(["sharpen", mine_border, "reflect101", stats["maxAbsDiff"], stats["meanAbsDiff"],
                     stats["differingPixels"]])  # fmt: skip
    return rows


def resize_agreement(img: Image) -> list[Row]:
    """NumPy nearest/bilinear against OpenCV at several scales. Nearest should be exact; bilinear within one level."""
    height, width = img.shape[:2]
    rows: list[Row] = []
    for nearest in (True, False):
        for scale in (0.5, 0.75, 1.5, 2.0, 4.0):
            out_w, out_h = max(1, round(width * scale)), max(1, round(height * scale))
            mine = rs.resize_nearest(img, out_w, out_h) if nearest else rs.resize_bilinear(img, out_w, out_h)
            stats = difference_stats(mine, rs.resize_opencv(img, out_w, out_h, nearest=nearest))
            rows.append(["nearest" if nearest else "bilinear", scale, out_w, out_h, stats["maxAbsDiff"],
                         stats["meanAbsDiff"], stats["differingPixels"]])  # fmt: skip
    return rows
