"""Time every operator through the real pipeline on this machine and write docs/evidence/benchmark.json.

    python tools/benchmark.py [repeats]

Runs in-process against the real app (decode, operator, timing, storage), on the 320x240 "shapes" sample
and on a generated 1920x1080 picture, plus both video operators on the 120-frame sample clip. Numbers are
wall-clock on this one machine; they vary between runs and say nothing about other hardware.
"""

from __future__ import annotations

import json
import os
import platform
import sys
import time
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import psutil
from fastapi.testclient import TestClient

from vision_lab.analysis import synthetic
from vision_lab.api.app import create_app
from vision_lab.config import Settings
from vision_lab.core import convolution as conv
from vision_lab.core.operators import registry
from vision_lab.io.encode import encode_png
from vision_lab.service.manifest import environment
from vision_lab.service.timing import measure

ROOT = Path(__file__).resolve().parent.parent
TARGET = ROOT / "docs" / "evidence" / "benchmark.json"


def wait(client: TestClient, experiment_id: str) -> dict[str, Any]:
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        body: dict[str, Any] = client.get(f"/api/v1/experiments/{experiment_id}").json()
        if body["status"] in {"completed", "failed", "cancelled"}:
            return body
        time.sleep(0.02)
    raise TimeoutError(experiment_id)


def submit(client: TestClient, request: dict[str, Any], upload: bytes | None) -> dict[str, Any]:
    files: dict[str, Any] = {"request": (None, json.dumps(request))}
    if upload is not None:
        files["file"] = ("bench.png", upload, "image/png")
    created = client.post("/api/v1/experiments", files=files)
    created.raise_for_status()
    done = wait(client, created.json()["experimentId"])
    client.delete(f"/api/v1/experiments/{done['experimentId']}")  # stay under the per-session quota
    return done


def full_hd_png() -> bytes:
    return encode_png(cv2.resize(synthetic.shapes_scene(), (1920, 1080), interpolation=cv2.INTER_NEAREST))


def image_rows(client: TestClient, repeats: int) -> list[dict[str, Any]]:
    rows = []
    big = full_hd_png()
    for spec in registry().values():
        if spec.kind != "image":
            continue
        for label, upload in (("320x240", None), ("1920x1080", big)):
            request = {"operator": spec.id, "parameters": {}, "repeats": repeats}
            if upload is None:
                request["sampleId"] = "shapes"
            done = submit(client, request, upload)
            timing = done["result"]["timing"] if done["result"] else {}
            rows.append(
                {
                    "operator": spec.id,
                    "input": label,
                    "status": done["status"],
                    **{k: timing.get(k) for k in ("medianMs", "minMs", "maxMs", "rssPeakMb")},
                }
            )
    return rows


def video_rows(client: TestClient) -> list[dict[str, Any]]:
    rows = []
    for operator in ("video_sample", "video_motion"):
        done = submit(
            client,
            {"operator": operator, "parameters": {"every_nth": 2}, "repeats": 1, "sampleId": "moving-blob"},
            None,
        )
        timing = done["result"]["timing"]
        keys = (
            "processedFrames",
            "sourceFps",
            "processedFps",
            "endToEndFps",
            "videoSecondsPerWallSecond",
            "medianMs",
            "p95Ms",
            "wallSeconds",
            "rssPeakMb",
        )
        rows.append(
            {"operator": operator, "input": "160x120, 120 frames @ 30 fps, every 2nd", **{k: timing[k] for k in keys}}
        )
    return rows


def numpy_vs_opencv(repeats: int) -> dict[str, Any]:
    """The hand-written NumPy correlation against cv2.filter2D on the same 1080p picture (same output)."""
    picture = cv2.resize(synthetic.shapes_scene(), (1920, 1080), interpolation=cv2.INTER_NEAREST)
    kernel = conv.KERNELS["sharpen"]
    _, mine = measure(lambda: conv.to_uint8(conv.correlate3x3(picture, kernel, "reflect101")), repeats)
    _, theirs = measure(lambda: conv.opencv_correlate(picture, kernel, "reflect101"), repeats)
    return {
        "picture": "1920x1080x3",
        "kernel": "sharpen",
        "numpyMedianMs": mine["medianMs"],
        "opencvMedianMs": theirs["medianMs"],
    }


def main(argv: list[str]) -> int:
    repeats = int(argv[1]) if len(argv) > 1 else 10
    client = TestClient(
        create_app(Settings(workers=1)), base_url="http://127.0.0.1:8000", headers={"X-Vision-Lab-Client": "web"}
    )
    with client:
        images, videos = image_rows(client, repeats), video_rows(client)
    record = {
        "schemaVersion": 1,
        "measuredAt": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "repeatsPerImageOperator": repeats,
        "machine": {
            **environment(),
            "processor": platform.processor(),
            "logicalCpus": os.cpu_count(),
            "ramGb": round(psutil.virtual_memory().total / 1024**3, 1),
        },
        "images": images,
        "videos": videos,
        "numpyVsOpenCV": numpy_vs_opencv(repeats),
    }
    TARGET.parent.mkdir(parents=True, exist_ok=True)
    TARGET.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8", newline="\n")
    for row in images:
        print(f"{row['operator']:20s} {row['input']:10s} median {row['medianMs']} ms  [{row['status']}]")
    for row in videos:
        print(f"{row['operator']:20s} {row['processedFps']} fps processed, {row['endToEndFps']} end-to-end")
    print(json.dumps(record["numpyVsOpenCV"]))
    print(f"wrote {TARGET}")
    return 0 if all(r["status"] == "completed" for r in images) else 1


if __name__ == "__main__":
    np.seterr(all="ignore")
    raise SystemExit(main(sys.argv))
