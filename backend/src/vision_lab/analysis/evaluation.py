"""Evaluation suites: deterministic experiments against synthetic scenes whose ground truth is known."""

from __future__ import annotations

import math
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import cv2
import numpy as np

from vision_lab.analysis import compare, overlay, synthetic
from vision_lab.core import filters, geometry
from vision_lab.core.pixels import to_gray
from vision_lab.core.threshold import threshold_adaptive, threshold_global
from vision_lab.core.types import Image, JsonValue
from vision_lab.core.video import MotionProcessor
from vision_lab.errors import ErrorCode, LabError
from vision_lab.service.manifest import environment

Row = list[JsonValue]
NOISE_LEVELS = (0.0, 6.0, 12.0, 18.0, 24.0)
MOTION_HISTORIES = (15, 30, 60, 200)
DETECTION_RADIUS = 8.0  # a centroid within this many pixels of the true centre counts as found (disc radius is 10)
WARMUP_FRAMES = 10
GALLERY_NOISE = 12.0  # the noise level whose overlays are shown as pictures
DARK_INK_CUTOFF = 127


@dataclass
class Suite:
    tables: list[dict[str, Any]] = field(default_factory=list)
    gallery: list[dict[str, str]] = field(default_factory=list)

    def table(self, table_id: str, columns: list[str], rows: list[Row]) -> None:
        self.tables.append({"id": table_id, "columns": columns, "rows": rows})

    def picture(self, picture_id: str, img: Image) -> None:
        self.gallery.append({"id": picture_id, "dataUri": overlay.data_uri(img)})


def _edges() -> Suite:
    suite, rows = Suite(), list[Row]()
    for sigma in NOISE_LEVELS:
        scene, mask = synthetic.lines_scene(sigma, 11)
        truth = synthetic.edge_ground_truth(mask)
        for name, blur in (("canny_raw", 1), ("canny_blur5", 5)):
            edges = filters.canny_edges(scene, 50, 150, 3, l2_gradient=False, pre_blur=blur)
            metrics = overlay.edge_metrics(edges, truth)
            rows.append([sigma, name, metrics["predicted"], metrics["precision"], metrics["recall"], metrics["f1"]])
            if math.isclose(sigma, GALLERY_NOISE):
                suite.picture(f"edges_{name}", overlay.edge_overlay(scene, edges, truth))
    suite.table("edges_by_noise", ["noise", "detector", "predicted", "precision", "recall", "f1"], rows)
    return suite


def _iou(predicted: Image, truth: Image) -> Row:
    pred, gt = predicted > 0, truth > 0
    inter, union = int(np.count_nonzero(pred & gt)), int(np.count_nonzero(pred | gt))
    return [overlay.ratio(inter, union), overlay.ratio(inter, int(pred.sum())), overlay.ratio(inter, int(gt.sum()))]


def _thresholds() -> Suite:
    suite, rows = Suite(), []
    scenes = {"even": synthetic.even_light_scene(3), "uneven": synthetic.uneven_light_scene(3)}
    for scene_name, (img, ink) in scenes.items():
        gray = to_gray(img)
        fixed = np.where(gray < DARK_INK_CUTOFF, 255, 0).astype(np.uint8)
        otsu = threshold_global(img, "otsu", 0)[0]
        candidates = {
            "global_fixed_127": fixed,
            "global_otsu": 255 - otsu,  # ink is dark, so flip Otsu's bright-foreground output
            "adaptive_mean": threshold_adaptive(img, "mean", 31, 10.0, invert=True),
            "adaptive_gaussian": threshold_adaptive(img, "gaussian", 31, 10.0, invert=True),
        }
        for method, result in candidates.items():
            rows.append([scene_name, method, *_iou(result, ink)])
            if scene_name == "uneven" and method in {"global_otsu", "adaptive_gaussian"}:
                suite.picture(f"threshold_{method}", result)
    suite.table("threshold_by_scene", ["scene", "method", "iou", "precision", "recall"], rows)
    return suite


def _convolution() -> Suite:
    suite = Suite()
    scene, _ = synthetic.lines_scene(14.0, 11)
    by_border = compare.convolution_by_border(scene)
    suite.table("convolution_by_border", ["border", "kernels", "max_diff", "differing_pixels"], by_border)
    columns = ["kernel", "numpy_border", "opencv_border", "max_diff", "mean_diff", "differing_pixels"]
    suite.table("convolution_border_mismatch", columns, compare.border_mismatch(scene))
    return suite


def _resize() -> Suite:
    suite = Suite()
    columns = ["method", "scale", "width", "height", "max_diff", "mean_diff", "differing_pixels"]
    suite.table("resize_agreement", columns, compare.resize_agreement(synthetic.shapes_scene()))
    return suite


def _perspective() -> Suite:
    suite, rows = Suite(), list[Row]()
    scene = synthetic.card_scene()
    for label, aspect in (("auto", 0.0), ("hinted", 4 / 3)):
        warped, _ = geometry.perspective_warp(scene.picture, scene.corners_norm, aspect)
        height, width = warped.shape[:2]
        resized = cv2.resize(warped, (320, 240), interpolation=cv2.INTER_AREA)
        error = float(np.abs(resized.astype(int) - scene.flat_card.astype(int)).mean())
        rows.append([label, width, height, round(width / height, 3), round(4 / 3, 3), round(error, 2)])
        suite.picture(f"perspective_{label}", warped)
    suite.table("perspective_shape", ["mode", "width", "height", "ratio", "true_ratio", "content_error"], rows)
    return suite


Trace = tuple[float | None, float | None, float | None]  # found x, found y, distance from the true centre


@dataclass
class _Tally:
    """Counts how often the tracker found the disc, separately while it moves and while it stands still."""

    moving: int = 0
    moving_found: int = 0
    still: int = 0
    still_found: int = 0
    false_detections: int = 0
    first_lost: int | None = None
    errors: list[float] = field(default_factory=list)

    def record(self, index: int, *, still: bool, distance: float | None) -> None:
        hit = distance is not None and distance <= DETECTION_RADIUS
        if still:
            self.still += 1
            self.still_found += int(hit)
            if not hit and self.first_lost is None:
                self.first_lost = index
        else:
            self.moving += 1
            self.moving_found += int(hit)
        self.false_detections += int(distance is not None and not hit)
        if hit and distance is not None:
            self.errors.append(distance)

    def row(self, history: int) -> Row:
        mean = round(float(np.mean(self.errors)), 3) if self.errors else None
        return [history, mean, self.moving_found, self.moving, self.still_found, self.still,
                self.false_detections, self.first_lost]  # fmt: skip


def _track(history: int, clip: synthetic.BlobClip) -> tuple[Row, list[Trace]]:
    processor = MotionProcessor(history, 16.0, 3, 30)
    start, end = clip.still_range
    tally, trace = _Tally(), list[Trace]()
    for index, frame in enumerate(clip.frames):
        found = processor.process(frame, index).measurements.get("centroid")
        if isinstance(found, list):
            truth = clip.centers[index]
            distance = float(np.hypot(found[0] - truth[0], found[1] - truth[1]))  # type: ignore[operator]
            trace.append((float(found[0]), float(found[1]), distance))  # type: ignore[arg-type]
        else:
            distance = None
            trace.append((None, None, None))
        if index >= WARMUP_FRAMES:
            tally.record(index, still=start <= index < end, distance=distance)
    return tally.row(history), trace


def _trace_rows(clip: synthetic.BlobClip, trace: list[Trace]) -> list[Row]:
    rows: list[Row] = []
    for index in range(0, len(clip.frames), 4):
        x, y, error = trace[index]
        missing = x is None or y is None or error is None
        found: Row = [None, None, None] if missing else [round(x, 1), round(y, 1), round(error, 2)]  # type: ignore[arg-type]
        rows.append([index, clip.centers[index][0], clip.centers[index][1], *found])
    return rows


def _motion() -> Suite:
    suite, rows = Suite(), []
    clip = synthetic.blob_clip()
    traces: dict[int, list[Trace]] = {}
    for history in MOTION_HISTORIES:
        row, traces[history] = _track(history, clip)
        rows.append(row)
    columns = ["history", "mean_error_px", "moving_found", "moving_frames", "still_found", "still_frames",
               "false_detections", "first_lost_frame"]  # fmt: skip
    suite.table("motion_by_history", columns, rows)
    suite.table("motion_trace_history_30", ["frame", "true_x", "true_y", "found_x", "found_y", "error_px"],
                _trace_rows(clip, traces[30]))  # fmt: skip
    return suite


SUITES: dict[str, Callable[[], Suite]] = {
    "edges": _edges,
    "thresholds": _thresholds,
    "convolution": _convolution,
    "resize": _resize,
    "perspective": _perspective,
    "motion": _motion,
}


def run_suite(suite_id: str) -> dict[str, Any]:
    """Run one suite and return a JSON-ready record (deterministic numbers; only elapsedSeconds varies)."""
    builder = SUITES.get(suite_id)
    if builder is None:
        raise LabError(ErrorCode.NOT_FOUND)
    started = time.perf_counter()
    suite = builder()
    return {
        "suite": suite_id,
        "generatedAtUtc": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "elapsedSeconds": round(time.perf_counter() - started, 3),
        "environment": environment(),
        "tables": suite.tables,
        "gallery": suite.gallery,
    }
