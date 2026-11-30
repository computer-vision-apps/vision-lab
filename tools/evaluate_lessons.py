"""Measure every lesson on the real photos and on the synthetic samples, and write docs/evidence/lessons.{json,md}.

    python tools/download_models.py          (first, for the neural-network rows)
    python tools/evaluate_lessons.py [repeats]

Everything runs in this process through the same operator code the server uses. Timings are the median of `repeats`
runs after one warm-up, on this machine, one job at a time. Agreement between the hand-written NumPy code and OpenCV
is measured on every sample: grayscale, bilinear resize and the 3 x 3 kernel (largest difference in gray levels),
the four-point DLT (pixels), and NMS on the detector's boxes (same boxes kept or not). Real and synthetic samples are
reported in separate tables, because only the synthetic ones have a known right answer.
"""

from __future__ import annotations

import json
import os
import platform
import statistics
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from vision_lab import models
from vision_lab.config import Limits
from vision_lab.core.operators import OperatorSpec, get_operator
from vision_lab.core.types import Image
from vision_lab.errors import LabError
from vision_lab.io.images import decode_image
from vision_lab.io.video_source import probe_video, read_sampled_frames
from vision_lab.service.manifest import environment

ROOT = Path(__file__).resolve().parent.parent
SAMPLES = ROOT / "samples"
TARGET = ROOT / "docs" / "evidence" / "lessons"
LESSONS = ("hough_lines", "hough_circles", "keypoints_homography", "nn_classify", "nn_detect")
AGREEMENT = (("grayscale", {}), ("resize", {"scale": 0.5, "interpolation": "bilinear_numpy"}),
             ("convolve", {"kernel": "sharpen"}))  # fmt: skip
VIDEO_LESSONS = ("video_motion", "flow_lucas_kanade", "flow_farneback")


def timed(spec: OperatorSpec, picture: Image, params: dict[str, Any], repeats: int) -> tuple[dict[str, Any], float]:
    parameters = spec.validate(params)
    run = spec.run
    assert run is not None
    result = run(picture, parameters)  # warm-up (and the measurements we keep)
    samples = []
    for _ in range(repeats):
        started = time.perf_counter()
        run(picture, parameters)
        samples.append((time.perf_counter() - started) * 1000.0)
    return dict(result.measurements), round(statistics.median(samples), 2)


def image_row(entry: dict[str, Any], picture: Image, repeats: int) -> dict[str, Any]:
    row: dict[str, Any] = {"sample": entry["id"], "size": f"{picture.shape[1]}x{picture.shape[0]}"}
    for operator, params in AGREEMENT:
        measured, _ = timed(get_operator(operator), picture, params, 1)
        row[f"{operator}MaxDiff"] = measured["numpyVsOpenCV"]["maxAbsDiff"]
    for lesson in LESSONS:
        try:
            measured, median = timed(get_operator(lesson), picture, {}, repeats)
        except LabError as error:
            row[lesson] = {"skipped": error.code.value}
            continue
        row[lesson] = {"medianMs": median, **summary(lesson, measured)}
    outliers, _ = timed(get_operator("keypoints_homography"), picture, {"outliers": 200}, 1)
    naive, _ = timed(get_operator("keypoints_homography"), picture, {"outliers": 200, "method": "least_squares"}, 1)
    row["ransacWith200OutliersPx"] = outliers["cornerErrorPx"]
    row["leastSquaresWith200OutliersPx"] = naive["cornerErrorPx"]
    return row


def summary(lesson: str, m: dict[str, Any]) -> dict[str, Any]:
    if lesson == "hough_lines":
        return {"lines": m["lineCount"]}
    if lesson == "hough_circles":
        return {"circles": m["circleCount"]}
    if lesson == "keypoints_homography":
        return {"inliers": m["inliers"], "cornerErrorPx": m["cornerErrorPx"], "dltVsOpenCvPx": m["dltVsOpenCvPx"]}
    if lesson == "nn_classify":
        best = m["top5"][0]
        return {"top1": best["label"], "probability": round(best["probability"], 3)}
    return {"detections": m["boxesAfterNms"], "nmsNumpyMatchesOpenCV": m["nmsNumpyMatchesOpenCV"],
            "labels": sorted({d["label"] for d in m["detections"]})}  # fmt: skip


def video_rows(entry: dict[str, Any], limits: Limits) -> list[dict[str, Any]]:
    path = SAMPLES / entry["file"]
    info = probe_video(path, limits)
    rows = []
    for lesson in VIDEO_LESSONS:
        spec = get_operator(lesson)
        assert spec.make_video is not None
        parameters = spec.validate({"every_nth": 3})
        processor = spec.make_video(parameters, info.width, info.height, info.fps)
        per_frame = []
        for index, frame in read_sampled_frames(path, info, 3, limits, should_stop=lambda: False):
            started = time.perf_counter()
            processor.process(frame, index)
            per_frame.append((time.perf_counter() - started) * 1000.0)
        busy = sum(per_frame) / 1000.0
        rows.append({"sample": entry["id"], "lesson": lesson, "frames": len(per_frame), "sourceFps": info.fps,
                     "medianMsPerFrame": round(statistics.median(per_frame), 2),
                     "processedFps": round(len(per_frame) / busy, 1)})  # fmt: skip
    return rows


def exposure_jump(entry: dict[str, Any], limits: Limits) -> dict[str, Any]:
    """The brightness-constancy failure on the real clip: a 40% darker exposure from frame 60 on."""
    path = SAMPLES / entry["file"]
    info = probe_video(path, limits)
    spec = get_operator("flow_lucas_kanade")
    assert spec.make_video is not None
    processor = spec.make_video(spec.validate({"every_nth": 3, "exposure": -40, "light_at": 60}), info.width,
                                info.height, info.fps)  # fmt: skip
    frames = [(index, processor.process(frame, index).measurements)
              for index, frame in read_sampled_frames(path, info, 3, limits, should_stop=lambda: False)]  # fmt: skip
    at = next(i for i, (index, _) in enumerate(frames) if index >= 60)  # ruff: ignore[magic-value-comparison] - light_at above
    window = [m for _, m in frames[at - 3 : at]]
    return {"sample": entry["id"], "jumpAtFrame": frames[at][0],
            "medianErrorBefore": round(statistics.median(float(m["medianTrackError"]) for m in window), 2),
            "medianErrorAtJump": frames[at][1]["medianTrackError"], "lostBefore": max(int(m["lost"]) for m in window),
            "lostAtJump": frames[at][1]["lost"], "trackedBeforeJump": frames[at - 1][1]["tracked"]}  # fmt: skip


def markdown(record: dict[str, Any]) -> str:
    env = record["environment"]
    lines = [
        "# Lessons on real and synthetic samples",
        "",
        f"Generated by `python tools/evaluate_lessons.py {record['repeats']}` on {record['date']}: "
        f"{env['machine']}, {env['cpu']}, Python {env['python']}, OpenCV {env['opencv']}, NumPy {env['numpy']}, "
        f"onnxruntime {env['onnxruntime']}. Median of {record['repeats']} runs after a warm-up, one job at a time.",
        "",
    ]
    for origin in ("real", "synthetic"):
        rows = [r for r in record["images"] if r["origin"] == origin]
        lines += [f"## {origin.capitalize()} pictures: NumPy against OpenCV", "",
                  "| sample | size | grayscale | resize (bilinear) | 3x3 kernel | DLT vs OpenCV (px) |",
                  "|---|---|---|---|---|---|"]  # fmt: skip
        lines += [f"| {r['sample']} | {r['size']} | {r['grayscaleMaxDiff']} | {r['resizeMaxDiff']} | "
                  f"{r['convolveMaxDiff']} | {r['keypoints_homography'].get('dltVsOpenCvPx', '-')} |" for r in rows]
        lines += ["", "Columns 3 to 5: the largest difference between the two results, in gray levels "
                  "(0 = identical).",
                  "", f"## {origin.capitalize()} pictures: lessons", "",
                  "| sample | Hough lines | Hough circles | keypoints: inliers, corner error "
                  "| RANSAC / least squares with 200 wrong pairs (px) | classifier top 1 | detector "
                  "| slowest lesson (ms) |",
                  "|---|---|---|---|---|---|---|---|"]  # fmt: skip
        for r in rows:
            kp, cls, det = r["keypoints_homography"], r["nn_classify"], r["nn_detect"]
            slowest = max((r[k]["medianMs"], k) for k in LESSONS if "medianMs" in r[k])
            lines.append(
                f"| {r['sample']} | {r['hough_lines']['lines']} | {r['hough_circles']['circles']} | "
                f"{kp['inliers']}, {kp['cornerErrorPx']} | {r['ransacWith200OutliersPx']} / "
                f"{r['leastSquaresWith200OutliersPx']} | {cls.get('top1', '-')} ({cls.get('probability', '-')}) | "
                f"{det.get('detections', '-')} boxes, NMS match: {det.get('nmsNumpyMatchesOpenCV', '-')} | "
                f"{slowest[0]} ({slowest[1]}) |"
            )
        lines.append("")
    lines += ["## Video", "", "| sample | lesson | frames processed | clip fps | median ms per frame | processed fps |",
              "|---|---|---|---|---|---|"]  # fmt: skip
    lines += [f"| {r['sample']} | {r['lesson']} | {r['frames']} | {r['sourceFps']} | {r['medianMsPerFrame']} | "
              f"{r['processedFps']} |" for r in record["videos"]]
    jump = record["exposureJump"]
    lines += ["", "Processed fps is how fast this computer worked on the kept frames; it is not the clip's frame rate.",
              "", "## Brightness constancy breaking (Lucas-Kanade, exposure 40% darker from frame 60)", "",
              f"On `{jump['sample']}`: median matching error {jump['medianErrorBefore']} in the three kept frames "
              f"before the jump, {jump['medianErrorAtJump']} at frame {jump['jumpAtFrame']}; points lost per frame "
              f"at most {jump['lostBefore']} before, {jump['lostAtJump']} at the jump (of "
              f"{jump['trackedBeforeJump']} tracked).", ""]  # fmt: skip
    return "\n".join(lines)


def main(argv: list[str]) -> int:
    repeats = int(argv[1]) if len(argv) > 1 else 5
    limits = Limits()
    models.configure(Path(os.environ["VISION_LAB_MODELS_DIR"]) if "VISION_LAB_MODELS_DIR" in os.environ else None)
    manifest = json.loads((SAMPLES / "manifest.json").read_text(encoding="utf-8"))
    images, videos, jump = [], [], {}
    for entry in manifest["samples"]:
        origin = entry.get("origin", "synthetic")
        if entry["kind"] == "image":
            picture = decode_image((SAMPLES / entry["file"]).read_bytes(), limits)
            images.append({"origin": origin, **image_row(entry, picture, repeats)})
            print(f"{entry['id']:22s} done", flush=True)
        elif entry["id"] in {"motorway-clip", "moving-blob"}:
            videos += video_rows(entry, limits)
            if origin == "real":
                jump = exposure_jump(entry, limits)
    import onnxruntime

    record = {
        "date": datetime.now(UTC).strftime("%Y-%m-%d"), "repeats": repeats,
        "environment": {**environment(), "machine": platform.platform(terse=True),
                        "cpu": os.environ.get("VISION_LAB_CPU_NAME", platform.processor()),
                        "onnxruntime": onnxruntime.__version__, "cv2Threads": cv2.getNumThreads(),
                        "numpy": np.__version__},
        "images": images, "videos": videos, "exposureJump": jump,
    }  # fmt: skip
    TARGET.with_suffix(".json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8", newline="\n")
    TARGET.with_suffix(".md").write_text(markdown(record), encoding="utf-8", newline="\n")
    print(f"wrote {TARGET.with_suffix('.json')} and {TARGET.with_suffix('.md')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
