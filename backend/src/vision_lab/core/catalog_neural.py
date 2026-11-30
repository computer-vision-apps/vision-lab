"""Operators for the first neural-network lesson: an image classifier and an object detector, both ONNX on the CPU."""

from __future__ import annotations

import time
from dataclasses import dataclass

import cv2
import numpy as np

from vision_lab import models
from vision_lab.core import nn
from vision_lab.core.coco import COCO_CLASSES
from vision_lab.core.cvtypes import u8
from vision_lab.core.operators import OperatorSpec
from vision_lab.core.params import enum_param, float_param, p_float, p_str
from vision_lab.core.pixels import as_bgr
from vision_lab.core.types import Image, JsonValue, OperatorResult, Params

CLASSIFIER = "mobilenetv2"
DETECTOR = "yolox-nano"
PANEL_SIDE = 448  # each half of a lesson picture is drawn at this height (classifier) or longer side (detector)
MAX_REPORTED_DETECTIONS = 30
_CROP = (0, 220, 255)
_BEFORE = (0, 140, 255)
_AFTER = (0, 200, 0)


def _ms(started: float) -> float:
    return round((time.perf_counter() - started) * 1000.0, 3)


def _classifier_picture(img: Image, view: Image) -> Image:
    """Left: the whole picture squashed to the square the model resizes to, with the centre crop outlined.
    Right: the 224 x 224 crop the model actually sees, enlarged."""
    squashed = u8(cv2.resize(as_bgr(img), (PANEL_SIDE, PANEL_SIDE), interpolation=cv2.INTER_AREA))
    margin = round((nn.CLASSIFIER_RESIZE - nn.CLASSIFIER_CROP) / 2 * PANEL_SIDE / nn.CLASSIFIER_RESIZE)
    cv2.rectangle(squashed, (margin, margin), (PANEL_SIDE - margin, PANEL_SIDE - margin), _CROP, 2)
    seen = u8(cv2.resize(view, (PANEL_SIDE, PANEL_SIDE), interpolation=cv2.INTER_NEAREST))
    return u8(np.hstack([squashed, seen]))


def _run_classify(img: Image, _params: Params) -> OperatorResult:
    store = models.store()
    labels = store.labels("imagenet-labels")
    started = time.perf_counter()
    prepared = nn.classifier_input(img)
    preprocess_ms = _ms(started)
    started = time.perf_counter()
    logits = store.run(CLASSIFIER, prepared.tensor).ravel()
    inference_ms = _ms(started)
    started = time.perf_counter()
    top = nn.top_k(logits, labels)
    probabilities = nn.softmax(logits)
    measurements: dict[str, JsonValue] = {
        "model": CLASSIFIER,
        "preprocessSteps": prepared.steps,
        "logitRange": [round(float(logits.min()), 3), round(float(logits.max()), 3)],
        "probabilitySum": round(float(probabilities.sum()), 6),
        "top5": top,
        "preprocessMs": preprocess_ms,
        "inferenceMs": inference_ms,
        "postprocessMs": _ms(started),
    }
    return OperatorResult(_classifier_picture(img, prepared.view), measurements)


def _panel(img: Image) -> tuple[Image, float]:
    bgr = as_bgr(img)
    scale = min(1.0, PANEL_SIDE * 1.5 / max(bgr.shape[:2]))
    size = (max(1, round(bgr.shape[1] * scale)), max(1, round(bgr.shape[0] * scale)))
    return u8(cv2.resize(bgr, size, interpolation=cv2.INTER_AREA)), scale


def _draw(canvas: Image, boxes: np.ndarray, color: tuple[int, int, int], captions: list[str] | None) -> None:
    for index, (x1, y1, x2, y2) in enumerate(np.rint(boxes).astype(int)):
        cv2.rectangle(canvas, (int(x1), int(y1)), (int(x2), int(y2)), color, 1 if captions is None else 2)
        if captions is not None:
            cv2.putText(canvas, captions[index], (int(x1), max(int(y1) - 4, 10)), cv2.FONT_HERSHEY_SIMPLEX, 0.45,
                        color, 1, cv2.LINE_AA)  # fmt: skip


def _detections(boxes: np.ndarray, scores: np.ndarray, classes: np.ndarray, kept: list[int]) -> list[JsonValue]:
    rows: list[JsonValue] = []
    for i in kept[:MAX_REPORTED_DETECTIONS]:
        x1, y1, x2, y2 = (round(float(v), 1) for v in boxes[i])
        rows.append({"label": COCO_CLASSES[int(classes[i])], "score": round(float(scores[i]), 4),
                     "box": [x1, y1, round(x2 - x1, 1), round(y2 - y1, 1)]})  # fmt: skip
    return rows


@dataclass
class _Found:
    boxes: np.ndarray  # above the confidence threshold, in the original picture's pixels
    scores: np.ndarray
    classes: np.ndarray
    kept: list[int]  # what per-class NMS keeps, best first
    numpy_matches_opencv: bool  # class-agnostic NMS: the hand-written version against cv2.dnn.NMSBoxes


def _postprocess(raw: np.ndarray, size: int, *, scale: float, confidence: float, overlap: float) -> _Found:
    boxes, scores, classes = nn.yolox_decode(raw, size)
    boxes /= scale  # back to the original picture's pixels
    candidates = np.flatnonzero(scores >= confidence)
    boxes, scores, classes = boxes[candidates], scores[candidates], classes[candidates]
    same = sorted(nn.nms(boxes, scores, overlap)) == sorted(nn.nms_opencv(boxes, scores, overlap))
    return _Found(boxes, scores, classes, nn.nms_per_class(boxes, scores, classes, overlap), same)


def _detector_picture(img: Image, found: _Found) -> Image:
    """Left: every box above the confidence threshold. Right: the boxes NMS keeps, with class and confidence."""
    before, factor = _panel(img)
    after = before.copy()
    _draw(before, found.boxes * factor, _BEFORE, None)
    captions = [f"{COCO_CLASSES[int(found.classes[i])]} {found.scores[i]:.2f}" for i in found.kept]
    _draw(after, found.boxes[found.kept] * factor, _AFTER, captions)
    return u8(np.hstack([before, after]))


def _run_detect(img: Image, params: Params) -> OperatorResult:
    store = models.store()
    size = store.register[DETECTOR].input_size if DETECTOR in store.register else 416
    started = time.perf_counter()
    prepared, scale = nn.detector_input(img, size)
    preprocess_ms = _ms(started)
    started = time.perf_counter()
    raw = store.run(DETECTOR, prepared.tensor)
    inference_ms = _ms(started)
    started = time.perf_counter()
    confidence, overlap = p_float(params, "confidence"), p_float(params, "iou")
    found = _postprocess(raw, size, scale=scale, confidence=confidence, overlap=overlap)
    postprocess_ms = _ms(started)
    picture = prepared.view if p_str(params, "show") == "network_input" else _detector_picture(img, found)
    measurements: dict[str, JsonValue] = {
        "model": DETECTOR,
        "preprocessSteps": prepared.steps,
        "letterboxScale": round(scale, 5),
        "gridRows": int(raw.reshape(-1, raw.shape[-1]).shape[0]),
        "boxesAboveConfidence": len(found.boxes),
        "boxesAfterNms": len(found.kept),
        "nmsNumpyMatchesOpenCV": found.numpy_matches_opencv,
        "detections": _detections(found.boxes, found.scores, found.classes, found.kept),
        "preprocessMs": preprocess_ms,
        "inferenceMs": inference_ms,
        "postprocessMs": postprocess_ms,
    }
    return OperatorResult(picture, measurements)


OPERATORS: tuple[OperatorSpec, ...] = (
    OperatorSpec("nn_classify", "image", "neural", (), _run_classify, models=(CLASSIFIER, "imagenet-labels")),
    OperatorSpec(
        "nn_detect",
        "image",
        "neural",
        (
            float_param("confidence", 0.3, 0.01, 0.99, step=0.01),
            float_param("iou", 0.45, 0.05, 0.95, step=0.05),
            enum_param("show", "before_after", ("before_after", "network_input")),
        ),
        _run_detect,
        models=(DETECTOR,),
    ),
)
