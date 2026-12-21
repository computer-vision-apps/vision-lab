"""Neural-network lesson: preprocessing, softmax, IoU, NMS against OpenCV, model files and graceful absence."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterator
from pathlib import Path
from typing import override

import numpy as np
import pytest
from fastapi.testclient import TestClient

from vision_lab import models
from vision_lab.core import nn
from vision_lab.core.coco import COCO_CLASSES
from vision_lab.core.operators import get_operator
from vision_lab.errors import ErrorCode, LabError

from .conftest import REPO_ROOT, submit, wait_for

BOXES = np.array(
    [[10, 10, 110, 110], [20, 20, 120, 120], [200, 200, 260, 260], [205, 195, 265, 255], [12, 8, 108, 112],
     [400, 10, 450, 60], [0, 0, 5, 5]],
    dtype=np.float32,
)  # fmt: skip
SCORES = np.array([0.9, 0.8, 0.75, 0.7, 0.6, 0.5, 0.4], dtype=np.float32)


# Scenario [NN-01] (docs/testing.md)
def test_softmax_is_a_stable_probability_distribution() -> None:
    probabilities = nn.softmax(np.array([2.0, 1.0, 0.1], np.float32))
    assert np.isclose(probabilities.sum(), 1.0)
    assert np.allclose(probabilities, [0.659001, 0.242433, 0.098566], atol=1e-6)  # the worked example in learning.md
    huge = nn.softmax(np.array([1000.0, 999.0], np.float32))  # exp(1000) overflows without the max shift
    assert np.all(np.isfinite(huge)) and np.isclose(huge[0], 0.731059, atol=1e-6)


def test_top_k_orders_by_logit_and_names_classes() -> None:
    ranked = nn.top_k(np.array([0.1, 3.0, 2.0, -1.0], np.float32), ["a", "b", "c"], k=3)
    assert [row["label"] for row in ranked] == ["b", "c", "a"]  # type: ignore[index]
    assert ranked[0]["rank"] == 1 and ranked[0]["classId"] == 1  # type: ignore[index]
    assert nn.top_k(np.array([0.0, 5.0], np.float32), [], k=1)[0]["label"] == "1"  # type: ignore[index]


# Scenario [NN-02] (docs/testing.md)
def test_iou_of_known_boxes() -> None:
    box = np.array([0, 0, 10, 10], np.float32)
    others = np.array([[0, 0, 10, 10], [5, 0, 15, 10], [20, 20, 30, 30], [0, 0, 0, 0]], np.float32)
    assert np.allclose(nn.iou(box, others), [1.0, 50 / 150, 0.0, 0.0])
    assert np.isclose(nn.iou(np.array([0, 0, 4, 4], np.float32), np.array([[2, 2, 6, 6]], np.float32))[0], 4 / 28)


# Scenario [NN-02] (docs/testing.md)
@pytest.mark.parametrize("threshold", [0.1, 0.3, 0.45, 0.5, 0.7, 0.9])
def test_numpy_nms_keeps_exactly_what_opencv_keeps(threshold: float) -> None:
    mine = nn.nms(BOXES, SCORES, threshold)
    assert sorted(mine) == sorted(nn.nms_opencv(BOXES, SCORES, threshold))
    assert mine == sorted(mine, key=lambda i: -SCORES[i])  # best first


def test_nms_on_fixed_boxes_and_edge_cases() -> None:
    assert nn.nms(BOXES, SCORES, 0.45) == [0, 2, 5, 6]  # 1 and 4 overlap box 0; 3 overlaps box 2
    assert nn.nms(BOXES[:0], SCORES[:0], 0.5) == [] and nn.nms_opencv(BOXES[:0], SCORES[:0], 0.5) == []
    assert nn.nms(BOXES[:1], SCORES[:1], 0.5) == [0]


def test_nms_per_class_never_lets_one_class_suppress_another() -> None:
    classes = np.array([2, 7, 2, 2, 2, 2, 2])  # box 1 (a truck) overlaps box 0 (a car)
    assert sorted(nn.nms_per_class(BOXES, SCORES, classes, 0.45)) == [0, 1, 2, 5, 6]


# Scenario [NN-03] (docs/testing.md)
def test_classifier_preprocessing_matches_the_formula() -> None:
    picture = np.zeros((300, 400, 3), np.uint8)
    picture[:] = (30, 60, 90)  # BGR
    prepared = nn.classifier_input(picture)
    assert prepared.tensor.shape == (1, 3, 224, 224) and prepared.tensor.dtype == np.float32
    expected = (np.array([90, 60, 30]) / 255.0 - np.array(nn.IMAGENET_MEAN)) / np.array(nn.IMAGENET_STD)  # RGB order
    assert np.allclose(prepared.tensor[0, :, 0, 0], expected, atol=1e-5)
    assert [step["step"] for step in prepared.steps] == [  # type: ignore[index]
        "decoded", "rgb", "resized", "cropped", "scaled", "normalized", "nchw",
    ]  # fmt: skip
    assert prepared.steps[1]["centerPixel"] == [90.0, 60.0, 30.0]  # type: ignore[index]
    assert prepared.view.shape == (224, 224, 3) and prepared.view[0, 0].tolist() == [30, 60, 90]


# Scenario [NN-03] (docs/testing.md)
def test_letterbox_keeps_the_aspect_ratio_and_pads_with_gray() -> None:
    picture = np.full((200, 400, 3), 255, np.uint8)
    square, scale = nn.letterbox(picture, 416)
    assert square.shape == (416, 416, 3) and scale == pytest.approx(416 / 400)
    assert square[0, 0].tolist() == [255, 255, 255]  # the picture sits in the top-left corner
    assert square[415, 0].tolist() == [114, 114, 114]  # the bottom is padding
    prepared, _ = nn.detector_input(picture, 416)
    assert prepared.tensor.shape == (1, 3, 416, 416) and float(prepared.tensor.max()) == 255.0  # no normalisation


def test_yolox_decoding_places_a_box_from_one_grid_cell() -> None:
    raw = np.zeros((3549, 85), np.float32)
    row = 52 * 3 + 2  # stride 8, cell (x=2, y=3)
    raw[row, :4] = [0.5, 0.5, np.log(4.0), np.log(2.0)]
    raw[row, 4] = 0.9
    raw[row, 5 + 2] = 0.8  # class 2 = car
    boxes, scores, classes = nn.yolox_decode(raw[np.newaxis], 416)
    assert np.allclose(boxes[row], [20 - 16, 28 - 8, 20 + 16, 28 + 8])  # centre (2.5, 3.5) * 8, size (32, 16)
    assert np.isclose(scores[row], 0.72) and classes[row] == 2 and COCO_CLASSES[2] == "car"
    with pytest.raises(ValueError, match="expected 3549 rows"):
        nn.yolox_decode(raw[:10], 416)


# ---- model files -------------------------------------------------------------------------------------------------
@pytest.fixture
def model_dir(tmp_path: Path) -> Iterator[Path]:
    """An empty model folder for the duration of one test; the default store is restored afterwards."""
    models.configure(tmp_path)
    yield tmp_path
    models.configure(None)


# Scenario [NN-04] (docs/testing.md)
def test_a_missing_model_is_a_stable_code_before_anything_is_queued(model_dir: Path, client: TestClient) -> None:
    response = submit(client, "nn_classify", {}, sample="shapes")
    assert response.status_code == 503
    assert response.json()["error"]["code"] == ErrorCode.MODEL_MISSING.value
    assert response.json()["error"]["params"]["model"] == "mobilenetv2"
    assert client.get("/api/v1/experiments").json() == []  # nothing was queued
    assert submit(client, "nn_detect", {}, sample="shapes").json()["error"]["params"]["model"] == "yolox-nano"


# Scenario [NN-04] (docs/testing.md)
def test_a_changed_model_file_is_refused(model_dir: Path) -> None:
    entry = models.store().register["yolox-nano"]
    (model_dir / entry.file).write_bytes(b"x" * entry.bytes)  # right size, wrong bytes
    with pytest.raises(LabError) as caught:
        models.store().path("yolox-nano")
    assert caught.value.code == ErrorCode.MODEL_CORRUPT
    assert not models.store().available("yolox-nano")
    with pytest.raises(LabError):
        models.store().path("not-a-model")


def test_a_verified_file_is_hashed_once(model_dir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    data = b"label\n"
    store = models.ModelStore(model_dir, {"labels": models.ModelEntry("labels", "l.txt", hashlib.sha256(data).hexdigest(),
                                                                       len(data), 0, None)})  # fmt: skip
    (model_dir / "l.txt").write_bytes(data)
    assert store.labels("labels") == ["label"]
    monkeypatch.setattr(models, "_sha256", lambda _path: "changed")
    assert store.available("labels")  # cached: not re-hashed on every request
    assert models.ModelStore(None, store.register).available("labels") is False


def test_missing_labels_after_verification_are_refused_before_queueing(model_dir: Path, client: TestClient) -> None:
    store = models.store()
    for name in ("mobilenetv2", "imagenet-labels"):
        data = b"fixture asset"
        store.register[name] = models.ModelEntry(name, name, hashlib.sha256(data).hexdigest(), len(data), 0, None)
        (model_dir / name).write_bytes(data)
        assert store.available(name)
    (model_dir / store.register["imagenet-labels"].file).unlink()
    response = submit(client, "nn_classify", {}, sample="shapes")
    assert response.status_code == 503
    assert response.json()["error"]["params"]["model"] == "imagenet-labels"
    assert client.get("/api/v1/experiments").json() == []


def test_the_register_lists_pinned_https_sources_with_licenses() -> None:
    data = json.loads((REPO_ROOT / "models" / "register.json").read_text(encoding="utf-8"))
    for entry in data["models"]:
        assert entry["url"].startswith("https://") and len(entry["sha256"]) == 64 and entry["bytes"] > 0
        assert entry["license"] == "Apache-2.0" and entry["licenseUrl"].startswith("https://")
        assert "ultralytics" not in json.dumps(entry).lower().replace("not an ultralytics", "")
    assert set(models.load_register(REPO_ROOT / "models" / "register.json")) == {
        "mobilenetv2", "imagenet-labels", "yolox-nano",
    }  # fmt: skip


# ---- the operators, with a fake model (no download needed) ---------------------------------------------------------
class FakeStore(models.ModelStore):
    def __init__(self) -> None:
        super().__init__(None, {"yolox-nano": models.ModelEntry("yolox-nano", "y.onnx", "0" * 64, 1, 416, None)})

    @override
    def labels(self, model_id: str) -> list[str]:
        return [f"class {i}" for i in range(1000)]

    @override
    def run(self, model_id: str, tensor: np.ndarray) -> np.ndarray:
        if model_id == "mobilenetv2":
            logits = np.zeros((1, 1000), np.float32)
            logits[0, 281], logits[0, 282] = 9.0, 7.0
            return logits
        raw = np.zeros((1, 3549, 85), np.float32)
        for row, cls in ((10, 2), (11, 2), (500, 7)):  # two overlapping cars and a truck
            raw[0, row, :4] = [0.5, 0.5, np.log(3.0), np.log(3.0)]
            raw[0, row, 4], raw[0, row, 5 + cls] = 0.9, 0.9 - row / 10000
        return raw


@pytest.fixture
def fake_models(monkeypatch: pytest.MonkeyPatch) -> FakeStore:
    fake = FakeStore()
    monkeypatch.setattr(models, "store", lambda: fake)
    return fake


# Scenario [NN-05] (docs/testing.md)
def test_classify_reports_preprocessing_logits_probabilities_and_timing(fake_models: FakeStore) -> None:
    spec = get_operator("nn_classify")
    result = spec.run(np.full((120, 160, 3), 100, np.uint8), spec.validate({}))  # type: ignore[misc]
    m = result.measurements
    assert m["top5"][0]["label"] == "class 281" and m["probabilitySum"] == 1.0  # type: ignore[index]
    assert m["top5"][0]["probability"] > m["top5"][1]["probability"]  # type: ignore[index]
    assert len(m["preprocessSteps"]) == 7 and m["logitRange"] == [0.0, 9.0]  # type: ignore[arg-type]
    assert all(m[k] >= 0 for k in ("preprocessMs", "inferenceMs", "postprocessMs"))  # type: ignore[operator]
    assert result.output.shape == (448, 896, 3)


# Scenario [NN-05] (docs/testing.md)
def test_detect_shows_boxes_before_and_after_nms(fake_models: FakeStore) -> None:
    spec = get_operator("nn_detect")
    picture = np.full((208, 416, 3), 80, np.uint8)
    result = spec.run(picture, spec.validate({"confidence": 0.3, "iou": 0.45}))  # type: ignore[misc]
    m = result.measurements
    assert m["gridRows"] == 3549 and m["boxesAboveConfidence"] == 3
    assert m["boxesAfterNms"] == 2  # the second car is suppressed; the truck is another class and stays
    assert [d["label"] for d in m["detections"]] == ["car", "truck"]  # type: ignore[union-attr, index]
    assert m["nmsNumpyMatchesOpenCV"] is True
    assert result.output.shape == (208, 832, 3)  # before | after, side by side
    network = spec.run(picture, spec.validate({"show": "network_input"}))  # type: ignore[misc]
    assert network.output.shape == (416, 416, 3)
    strict = spec.run(picture, spec.validate({"confidence": 0.95}))  # type: ignore[misc]
    assert strict.measurements["boxesAboveConfidence"] == 0 and strict.measurements["detections"] == []


# ---- the real models, when they have been downloaded ------------------------------------------------------------------
REAL = models.configure(None)


@pytest.mark.skipif(
    not (REAL.available("mobilenetv2") and REAL.available("yolox-nano")),
    reason="models not downloaded (python tools/download_models.py)",
)
def test_the_real_models_classify_the_cat_and_find_cars(client: TestClient) -> None:
    body = wait_for(client, submit(client, "nn_classify", {}, sample="cat", repeats=1).json()["experimentId"])
    assert body["status"] == "completed", body
    assert "cat" in body["result"]["measurements"]["top5"][0]["label"] or "tabby" in str(body["result"]["measurements"])
    body = wait_for(client, submit(client, "nn_detect", {}, sample="motorway-day", repeats=1).json()["experimentId"])
    assert body["status"] == "completed", body
    assert "car" in {d["label"] for d in body["result"]["measurements"]["detections"]}
