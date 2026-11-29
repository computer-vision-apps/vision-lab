"""M1: filters, thresholds, morphology, contours and perspective on images with known answers."""

from __future__ import annotations

import cv2
import numpy as np
import pytest

from vision_lab.analysis import synthetic
from vision_lab.core import filters, geometry
from vision_lab.core.contours import analyze_shapes
from vision_lab.core.morphology import morphology
from vision_lab.core.pixels import to_gray
from vision_lab.core.threshold import threshold_adaptive, threshold_global
from vision_lab.core.types import Image
from vision_lab.errors import ErrorCode, LabError


def _bgr(gray: Image) -> Image:
    return np.repeat(gray[..., None], 3, axis=2)


def _iou(a: Image, b: Image) -> float:
    inter = np.count_nonzero((a > 0) & (b > 0))
    union = np.count_nonzero((a > 0) | (b > 0))
    return inter / union if union else 1.0


# Scenario [ALG-04] (docs/test-scenarios.md)
def test_median_removes_salt_noise_that_box_blur_smears() -> None:
    flat = np.full((21, 21), 50, np.uint8)
    flat[10, 10] = 255
    img = _bgr(flat)
    assert filters.median_blur(img, 3).max() == 50
    assert filters.box_blur(img, 3).max() > 50
    assert filters.gaussian_blur(img, 5, 0).max() > 50


# Scenario [ALG-04] (docs/test-scenarios.md)
def test_sobel_finds_a_vertical_step_and_nothing_in_a_flat_field() -> None:
    step = np.zeros((20, 20), np.uint8)
    step[:, 10:] = 200
    magnitude, peak = filters.sobel_magnitude(_bgr(step), 3)
    assert peak == 800.0  # (1 + 2 + 1) * 200 across the step
    columns = np.flatnonzero(magnitude[10] > 0)
    assert columns.tolist() == [9, 10]
    flat, flat_peak = filters.sobel_magnitude(_bgr(np.full((8, 8), 9, np.uint8)), 3)
    assert flat_peak == 0.0
    assert not flat.any()


# Scenario [ALG-04] (docs/test-scenarios.md)
def test_canny_marks_the_step_and_rejects_an_inverted_range() -> None:
    step = np.zeros((20, 20), np.uint8)
    step[:, 10:] = 200
    edges = filters.canny_edges(_bgr(step), 50, 150, 3, l2_gradient=False, pre_blur=1)
    assert set(np.flatnonzero(edges.any(axis=0)).tolist()) <= {9, 10}
    with pytest.raises(LabError) as caught:
        filters.canny_edges(_bgr(step), 150, 150, 3, l2_gradient=False, pre_blur=1)
    assert caught.value.params["reason"] == "order"


# Scenario [ALG-04] (docs/test-scenarios.md)
def test_blurring_before_canny_cuts_false_edges_on_noise() -> None:
    noisy, _ = synthetic.lines_scene(14.0, 11)
    raw = filters.canny_edges(noisy, 50, 150, 3, l2_gradient=False, pre_blur=1)
    smoothed = filters.canny_edges(noisy, 50, 150, 3, l2_gradient=False, pre_blur=5)
    assert np.count_nonzero(smoothed) < np.count_nonzero(raw) / 2


# Scenario [ALG-05] (docs/test-scenarios.md)
def test_global_threshold_modes_on_a_ramp() -> None:
    ramp = synthetic.gradient_ramp()
    binary, used = threshold_global(ramp, "binary", 127)
    assert used == 127.0
    assert binary[0, 127] == 0
    assert binary[0, 128] == 255
    inverted, _ = threshold_global(ramp, "binary_inv", 127)
    assert inverted[0, 127] == 255
    assert inverted[0, 128] == 0
    assert threshold_global(ramp, "trunc", 100)[0].max() == 100
    assert threshold_global(ramp, "tozero", 100)[0][0, 99] == 0
    otsu, chosen = threshold_global(ramp, "otsu", 0)
    assert 100 < chosen < 156
    assert otsu[0, 255] == 255
    assert threshold_global(ramp, "triangle", 0)[1] >= 0


# Scenario [ALG-05] (docs/test-scenarios.md)
def test_adaptive_threshold_beats_global_under_uneven_lighting() -> None:
    """The failure case that motivates adaptive thresholding, as measured IoU against the ink mask."""
    picture, ink = synthetic.uneven_light_scene(3)
    otsu, _ = threshold_global(picture, "otsu", 0)
    best_global = max(_iou(otsu, ink), _iou(255 - otsu, ink))
    adaptive = threshold_adaptive(picture, "gaussian", 31, 10.0, invert=True)
    assert best_global < 0.45
    assert _iou(adaptive, ink) > 0.75
    assert threshold_adaptive(picture, "mean", 31, 10.0, invert=False).shape == to_gray(picture).shape


# Scenario [ALG-05] (docs/test-scenarios.md)
def test_morphology_operations_on_a_speck_and_a_pinhole() -> None:
    block = np.zeros((30, 30), np.uint8)
    block[8:22, 8:22] = 255
    specked = block.copy()
    specked[2, 2] = 255
    holed = block.copy()
    holed[15, 15] = 0
    opened = morphology(_bgr(specked), "open", "rect", 3, iterations=1, binarize=False)
    assert opened[2, 2] == 0
    assert opened[15, 15] == 255
    closed = morphology(_bgr(holed), "close", "rect", 3, iterations=1, binarize=False)
    assert closed[15, 15] == 255
    area = int(np.count_nonzero(block))
    assert np.count_nonzero(morphology(_bgr(block), "erode", "rect", 3, iterations=1, binarize=False)) < area
    assert np.count_nonzero(morphology(_bgr(block), "dilate", "ellipse", 3, iterations=1, binarize=False)) > area
    ring = morphology(_bgr(block), "gradient", "cross", 3, iterations=1, binarize=True)
    assert ring[15, 15] == 0
    assert ring.max() == 255


# Scenario [ALG-06] (docs/test-scenarios.md)
def test_contours_count_measure_and_filter_blobs() -> None:
    img = np.zeros((60, 100), np.uint8)
    img[5:25, 5:35] = 255  # 30 x 20
    img[30:50, 50:90] = 255  # 40 x 20
    img[2:4, 90:92] = 255  # tiny
    picture, info = analyze_shapes(_bgr(img), 0, 0, invert=False)
    assert info["shapeCount"] == 3
    assert picture.shape == (60, 100, 3)
    shapes = info["shapes"]
    assert isinstance(shapes, list) and shapes[0]["bbox"] == [50, 30, 40, 20]  # type: ignore[call-overload]
    assert shapes[0]["area"] == 39 * 19 and shapes[0]["centroid"] == [69.5, 39.5]  # type: ignore[call-overload]
    assert shapes[0]["perimeter"] == 2 * (39 + 19)  # type: ignore[call-overload]
    _, filtered = analyze_shapes(_bgr(img), 0, 100, invert=False)
    assert filtered["shapeCount"] == 2
    _, inverted = analyze_shapes(_bgr(img), 128, 0, invert=True)
    assert inverted["shapeCount"] == 1  # the black background is one big region


# Scenario [ALG-06] (docs/test-scenarios.md)
def test_contour_report_is_bounded() -> None:
    img = np.zeros((200, 200), np.uint8)
    for row in range(0, 200, 8):
        for col in range(0, 200, 8):
            img[row : row + 3, col : col + 3] = 255
    _, info = analyze_shapes(_bgr(img), 0, 0, invert=False)
    assert info["shapeCount"] == 625
    assert info["reported"] == 100


# Scenario [ALG-07] (docs/test-scenarios.md)
def test_perspective_rectifies_the_card_but_cannot_know_its_true_aspect_ratio() -> None:
    """Rectified content matches the flat card; the *shape* of the output needs a hint.

    Measured: automatic sizing gives 311x181 (ratio 1.72) for a card that is really 4:3. Resizing the
    result to 320x240 would hide that in a pixel comparison, so the size itself is what is asserted.
    """
    scene = synthetic.card_scene()
    auto, auto_info = geometry.perspective_warp(scene.picture, scene.corners_norm)
    auto_w, auto_h = auto_info["outputSize"]  # type: ignore[misc]
    assert abs(auto_w / auto_h - 4 / 3) > 0.3
    hinted, info = geometry.perspective_warp(scene.picture, scene.corners_norm, 4 / 3)
    width, height = info["outputSize"]  # type: ignore[misc]
    assert abs(width / height - 4 / 3) < 0.01
    for candidate in (auto, hinted):
        resized = cv2.resize(candidate, (320, 240), interpolation=cv2.INTER_AREA)
        assert float(np.abs(resized.astype(int) - scene.flat_card.astype(int)).mean()) < 8
    assert len(info["homography"]) == 3  # type: ignore[arg-type]


# Scenario [ALG-07] (docs/test-scenarios.md)
@pytest.mark.parametrize(
    ("corners", "reason"),
    [
        ([(0.1, 0.1), (0.1, 0.9), (0.9, 0.9), (0.9, 0.1)], "order"),  # anticlockwise
        ([(0.1, 0.1), (0.9, 0.9), (0.9, 0.1), (0.1, 0.9)], "order"),  # bow-tie
        ([(0.1, 0.1), (0.9, 0.1), (0.5, 0.3), (0.1, 0.9)], "order"),  # concave
        ([(0.5, 0.5), (0.52, 0.5), (0.52, 0.52), (0.5, 0.52)], "degenerate"),
    ],
)
def test_bad_corners_are_rejected(corners: list[tuple[float, float]], reason: str) -> None:
    with pytest.raises(LabError) as caught:
        geometry.perspective_warp(np.zeros((100, 100, 3), np.uint8), corners)
    assert caught.value.code is ErrorCode.INVALID_PARAMETER
    assert caught.value.params["reason"] == reason


# Scenario [ALG-07] (docs/test-scenarios.md)
def test_warp_output_is_capped() -> None:
    big = np.zeros((4000, 4000, 3), np.uint8)
    _, info = geometry.perspective_warp(big, [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)])
    assert max(info["outputSize"]) == geometry.MAX_WARP_SIDE  # type: ignore[type-var]
