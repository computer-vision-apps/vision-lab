"""Small helpers shared by the evaluation suites: metrics and picture overlays."""

from __future__ import annotations

import base64

import cv2
import numpy as np

from vision_lab.core.cvtypes import u8
from vision_lab.core.pixels import as_bgr
from vision_lab.core.types import Image, JsonValue
from vision_lab.io.encode import encode_png

# Chosen to stay distinguishable with red-green colour-vision deficiency: white, orange and cyan.
HIT, FALSE_ALARM, MISS = (255, 255, 255), (0, 140, 255), (255, 255, 0)


def data_uri(img: Image) -> str:
    return "data:image/png;base64," + base64.b64encode(encode_png(img)).decode("ascii")


def ratio(numerator: int, denominator: int) -> float | None:
    """A rate, or None (not 0 or 1) when its denominator is zero and the rate is undefined."""
    return round(numerator / denominator, 4) if denominator > 0 else None


def f1(precision: float | None, recall: float | None) -> float | None:
    if precision is None or recall is None or precision + recall == 0:
        return None
    return round(2 * precision * recall / (precision + recall), 4)


def near(mask: Image, tolerance: int) -> Image:
    """Dilate a mask so 'within `tolerance` pixels' becomes a simple overlap test."""
    size = 2 * tolerance + 1
    return u8(cv2.dilate(mask, np.ones((size, size), np.uint8)))


def edge_metrics(predicted: Image, truth: Image, tolerance: int = 2) -> dict[str, JsonValue]:
    """Precision, recall and F1 of predicted edge pixels against ground truth, allowing `tolerance` pixels."""
    pred, gt = predicted > 0, truth > 0
    hits = int(np.count_nonzero(pred & (near(truth, tolerance) > 0)))
    found = int(np.count_nonzero(gt & (near(predicted, tolerance) > 0)))
    precision, recall = ratio(hits, int(pred.sum())), ratio(found, int(gt.sum()))
    return {"predicted": int(pred.sum()), "precision": precision, "recall": recall, "f1": f1(precision, recall)}


def edge_overlay(base: Image, predicted: Image, truth: Image, tolerance: int = 2) -> Image:
    """The picture dimmed, with correct edges white, false alarms orange and missed edges cyan."""
    canvas = (as_bgr(base).astype(np.float32) * 0.45).astype(np.uint8)
    pred, gt = predicted > 0, truth > 0
    canvas[gt & ~(near(predicted, tolerance) > 0)] = MISS
    canvas[pred & ~(near(truth, tolerance) > 0)] = FALSE_ALARM
    canvas[pred & (near(truth, tolerance) > 0)] = HIT
    return canvas
