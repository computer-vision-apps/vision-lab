"""The arithmetic around a neural network: preprocessing, softmax, IoU and non-maximum suppression.

Nothing here runs a network. These functions turn a picture into the tensor a model expects and turn the model's raw
numbers into an answer, and each step reports its numbers so the lesson can show them. IoU and NMS are written by hand
in NumPy and compared with OpenCV's `cv2.dnn.NMSBoxes`.

Box convention everywhere: float (x1, y1, x2, y2) in pixels, width = x2 - x1 (no "+1").
"""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np
from numpy.typing import NDArray

from vision_lab.core.cvtypes import u8
from vision_lab.core.pixels import as_bgr
from vision_lab.core.types import Image, JsonValue

Floats = NDArray[np.float32]
Boxes = NDArray[np.float32]  # shape (n, 4): x1, y1, x2, y2

IMAGENET_MEAN = (0.485, 0.456, 0.406)  # per RGB channel, for pictures scaled to 0..1
IMAGENET_STD = (0.229, 0.224, 0.225)
CLASSIFIER_RESIZE = 256
CLASSIFIER_CROP = 224
LETTERBOX_FILL = 114  # the gray YOLOX pads with
YOLOX_STRIDES = (8, 16, 32)


def _sample(values: NDArray[np.generic]) -> list[JsonValue]:
    """The three channel values at the centre of an HWC array, rounded for display."""
    height, width = values.shape[:2]
    pixel = values[height // 2, width // 2]
    return [round(float(v), 4) for v in np.atleast_1d(pixel)]


def _step(step: str, values: NDArray[np.generic], layout: str) -> dict[str, JsonValue]:
    return {"step": step, "shape": list(values.shape), "dtype": str(values.dtype), "layout": layout,
            "centerPixel": _sample(values)}  # fmt: skip


@dataclass
class Prepared:
    tensor: Floats  # NCHW float32, ready for the model
    view: Image  # the picture the model sees, as BGR uint8, for display
    steps: list[JsonValue]  # what each preprocessing step did, with the centre pixel's values


def classifier_input(picture: Image) -> Prepared:
    """MobileNet-style preprocessing: BGR -> RGB, resize to 256 x 256, centre crop 224 x 224, scale to 0..1,
    subtract the ImageNet mean and divide by its standard deviation per channel, then HWC -> NCHW."""
    bgr = as_bgr(picture)
    rgb = bgr[..., ::-1]
    resized = cv2.resize(rgb, (CLASSIFIER_RESIZE, CLASSIFIER_RESIZE), interpolation=cv2.INTER_LINEAR)
    margin = (CLASSIFIER_RESIZE - CLASSIFIER_CROP) // 2
    cropped = resized[margin : margin + CLASSIFIER_CROP, margin : margin + CLASSIFIER_CROP]
    scaled = cropped.astype(np.float32) / 255.0
    normalized = (scaled - np.array(IMAGENET_MEAN, np.float32)) / np.array(IMAGENET_STD, np.float32)
    tensor = np.ascontiguousarray(normalized.transpose(2, 0, 1)[np.newaxis], dtype=np.float32)
    steps: list[JsonValue] = [
        _step("decoded", bgr, "HWC BGR"), _step("rgb", rgb, "HWC RGB"), _step("resized", resized, "HWC RGB"),
        _step("cropped", cropped, "HWC RGB"), _step("scaled", scaled, "HWC RGB"),
        _step("normalized", normalized, "HWC RGB"),
        {"step": "nchw", "shape": list(tensor.shape), "dtype": "float32", "layout": "NCHW RGB",
         "centerPixel": [round(float(v), 4) for v in tensor[0, :, CLASSIFIER_CROP // 2, CLASSIFIER_CROP // 2]]},
    ]  # fmt: skip
    return Prepared(tensor, u8(np.ascontiguousarray(cropped[..., ::-1])), steps)


def softmax(logits: Floats) -> Floats:
    """exp(z_i) / sum_j exp(z_j), computed after subtracting max(z) so large logits cannot overflow."""
    shifted = np.exp(logits - np.max(logits))
    probabilities: Floats = (shifted / shifted.sum()).astype(np.float32)
    return probabilities


def top_k(logits: Floats, labels: list[str], k: int = 5) -> list[JsonValue]:
    probabilities = softmax(logits)
    order = np.argsort(-logits)[:k]
    return [
        {"rank": rank + 1, "classId": int(i), "label": labels[i] if i < len(labels) else str(i),
         "logit": round(float(logits[i]), 4), "probability": round(float(probabilities[i]), 6)}
        for rank, i in enumerate(order)
    ]  # fmt: skip


def letterbox(picture: Image, size: int) -> tuple[Image, float]:
    """Scale the picture to fit a size x size square without distortion and fill the rest with gray.

    YOLOX puts the picture in the top-left corner and pads right and bottom. Returns (square, scale factor).
    """
    bgr = as_bgr(picture)
    height, width = bgr.shape[:2]
    scale = min(size / height, size / width)
    resized = cv2.resize(bgr, (max(1, round(width * scale)), max(1, round(height * scale))),
                         interpolation=cv2.INTER_LINEAR)  # fmt: skip
    square = np.full((size, size, 3), LETTERBOX_FILL, dtype=np.uint8)
    square[: resized.shape[0], : resized.shape[1]] = resized
    return u8(square), scale


def detector_input(picture: Image, size: int) -> tuple[Prepared, float]:
    """YOLOX preprocessing: letterbox to size x size, keep BGR and 0..255 (no mean or std), HWC -> NCHW."""
    bgr = as_bgr(picture)
    square, scale = letterbox(bgr, size)
    tensor = np.ascontiguousarray(square.transpose(2, 0, 1)[np.newaxis], dtype=np.float32)
    steps: list[JsonValue] = [
        _step("decoded", bgr, "HWC BGR"), _step("letterboxed", square, "HWC BGR"),
        {"step": "nchw", "shape": list(tensor.shape), "dtype": "float32", "layout": "NCHW BGR",
         "centerPixel": [round(float(v), 4) for v in tensor[0, :, size // 2, size // 2]]},
    ]  # fmt: skip
    return Prepared(tensor, square, steps), scale


def yolox_decode(raw: Floats, size: int) -> tuple[Boxes, Floats, NDArray[np.int64]]:
    """Turn YOLOX's grid output (one row per cell per stride) into boxes, scores and class ids in input pixels.

    Each row is (dx, dy, log w, log h, objectness, 80 class probabilities). Centre = (cell + d) * stride,
    size = exp(log size) * stride, score = objectness * best class probability.
    """
    grids, strides = [], []
    for stride in YOLOX_STRIDES:
        cells = size // stride
        ys, xs = np.meshgrid(np.arange(cells), np.arange(cells), indexing="ij")
        grids.append(np.stack([xs, ys], axis=-1).reshape(-1, 2))
        strides.append(np.full((cells * cells, 1), stride))
    grid = np.concatenate(grids).astype(np.float32)
    stride_column = np.concatenate(strides).astype(np.float32)
    rows = raw.reshape(-1, raw.shape[-1])
    if len(rows) != len(grid):
        raise ValueError(f"expected {len(grid)} rows for a {size} px input, got {len(rows)}")
    centers = (rows[:, :2] + grid) * stride_column
    sizes = np.exp(rows[:, 2:4]) * stride_column
    boxes = np.hstack([centers - sizes / 2, centers + sizes / 2]).astype(np.float32)
    class_scores = rows[:, 5:]
    classes = np.argmax(class_scores, axis=1)
    scores = (rows[:, 4] * class_scores[np.arange(len(rows)), classes]).astype(np.float32)
    return boxes, scores, classes


# ---- IoU and NMS, by hand and by OpenCV ----------------------------------------------------------------------------
def iou(box: Boxes, others: Boxes) -> Floats:
    """Intersection over union of one box with each of `others`: overlap area / (area A + area B - overlap)."""
    left = np.maximum(box[0], others[:, 0])
    top = np.maximum(box[1], others[:, 1])
    right = np.minimum(box[2], others[:, 2])
    bottom = np.minimum(box[3], others[:, 3])
    overlap = np.clip(right - left, 0, None) * np.clip(bottom - top, 0, None)
    area = (box[2] - box[0]) * (box[3] - box[1])
    areas = (others[:, 2] - others[:, 0]) * (others[:, 3] - others[:, 1])
    union = area + areas - overlap
    return np.where(union > 0, overlap / np.where(union > 0, union, 1), 0.0).astype(np.float32)


def nms(boxes: Boxes, scores: Floats, iou_threshold: float) -> list[int]:
    """Greedy non-maximum suppression: keep the best box, drop every box overlapping it by more than the
    threshold, repeat with what is left. Returns the kept indices, best first."""
    order = list(np.argsort(-scores, kind="stable"))
    kept: list[int] = []
    while order:
        best = order.pop(0)
        kept.append(int(best))
        if not order:
            break
        overlaps = iou(boxes[best], boxes[order])
        order = [index for index, value in zip(order, overlaps, strict=True) if value <= iou_threshold]
    return kept


def nms_opencv(boxes: Boxes, scores: Floats, iou_threshold: float) -> list[int]:
    """The same suppression through `cv2.dnn.NMSBoxes` (which takes x, y, width, height)."""
    if len(boxes) == 0:
        return []
    xywh = [[float(x1), float(y1), float(x2 - x1), float(y2 - y1)] for x1, y1, x2, y2 in boxes]
    kept = cv2.dnn.NMSBoxes(xywh, [float(s) for s in scores], 0.0, iou_threshold)
    return [int(i) for i in np.asarray(kept).ravel()]


def nms_per_class(boxes: Boxes, scores: Floats, classes: NDArray[np.int64], iou_threshold: float) -> list[int]:
    """NMS run separately for each class, as detectors do: a car does not suppress an overlapping person."""
    kept: list[int] = []
    for label in np.unique(classes):
        members = np.flatnonzero(classes == label)
        kept.extend(int(members[i]) for i in nms(boxes[members], scores[members], iou_threshold))
    return sorted(kept, key=lambda i: -float(scores[i]))
