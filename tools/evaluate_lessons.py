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
from datetime import datetime
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import psutil

from vision_lab import models
from vision_lab.config import Limits
from vision_lab.core.catalog_features import MATCH_OPERATOR, match_photographs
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
FRAME_STEP = 3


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
        return {"top1": best["label"], "probability": round(best["probability"], 3),
                "alternatives": [p["label"] for p in m["top5"][1:]]}
    return {"detections": m["boxesAfterNms"], "nmsNumpyMatchesOpenCV": m["nmsNumpyMatchesOpenCV"],
            "labels": sorted({d["label"] for d in m["detections"]})}  # fmt: skip


def p50_p95(values: list[float]) -> list[float]:
    return [round(float(value), 3) for value in np.percentile(values, [50, 95])]


def video_pass(spec: OperatorSpec, path: Path, limits: Limits) -> tuple[list[float], float, float]:
    """Measure the offline pass and operator-only elapsed time on each kept frame."""
    cpu_start, wall_start = time.process_time(), time.perf_counter()
    info = probe_video(path, limits)
    assert spec.make_video is not None
    processor = spec.make_video(spec.validate({"every_nth": FRAME_STEP}), info.width, info.height, info.fps)
    per_frame = []
    for index, frame in read_sampled_frames(path, info, FRAME_STEP, limits, should_stop=lambda: False):
        started = time.perf_counter()
        processor.process(frame, index)
        per_frame.append((time.perf_counter() - started) * 1000.0)
    return per_frame, time.process_time() - cpu_start, time.perf_counter() - wall_start


def pass_rates(frame_ms: list[float], wall_seconds: float) -> tuple[float, float]:
    """Kept frames per second during the operator alone and across the whole pass."""
    return len(frame_ms) * 1000 / sum(frame_ms), len(frame_ms) / wall_seconds


def video_rows(entry: dict[str, Any], limits: Limits, repeats: int) -> list[dict[str, Any]]:
    path = SAMPLES / entry["file"]
    info = probe_video(path, limits)
    rows = []
    for lesson in VIDEO_LESSONS:
        spec = get_operator(lesson)
        video_pass(spec, path, limits)  # warm-up
        psutil.cpu_percent()
        runs = [video_pass(spec, path, limits) for _ in range(repeats)]
        system_cpu = psutil.cpu_percent()
        operator_rates, end_to_end_rates = zip(*(pass_rates(frames, wall) for frames, _, wall in runs), strict=True)
        frame_count = len(runs[0][0])
        assert all(len(frames) == frame_count for frames, _, _ in runs)
        rows.append({
            "sample": entry["id"], "sha256": entry["sha256"], "lesson": lesson,
            "size": [info.width, info.height], "sourceFrames": info.frames, "sourceFps": info.fps,
            "framesPerRun": frame_count, "step": FRAME_STEP, "repeats": repeats, "systemCpuPercent": system_cpu,
            "frameMsP50P95": p50_p95([value for frames, _, _ in runs for value in frames]),
            "cpuSecondsP50P95": p50_p95([cpu for _, cpu, _ in runs]),
            "passSecondsP50P95": p50_p95([wall for _, _, wall in runs]),
            "operatorFpsP50P95": p50_p95(list(operator_rates)),
            "passFpsP50P95": p50_p95(list(end_to_end_rates)),
            "trials": [{"frames": len(frames), "operatorWallMs": sum(frames), "cpuSeconds": cpu, "wallSeconds": wall}
                       for frames, cpu, wall in runs],
        })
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
    lines += ["## Video", "",
              "| Sample | Lesson | Size | Source frames at fps | Kept frames per pass (passes) | System CPU "
              "| Operator ms/frame p50/p95 | Process CPU s p50/p95 | Pass wall s p50/p95 "
              "| Operator fps p50/p95 | Pass fps p50/p95 |",
              "|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in record["videos"]:
        metrics = ("frameMsP50P95", "cpuSecondsP50P95", "passSecondsP50P95", "operatorFpsP50P95", "passFpsP50P95")
        percentiles = " | ".join(" / ".join(map(str, r[key])) for key in metrics)
        width, height = r["size"]
        lines.append(f"| {r['sample']} | {r['lesson']} | {width} x {height} | {r['sourceFrames']} at {r['sourceFps']} "
                     f"| {r['framesPerRun']} ({r['repeats']}) | {r['systemCpuPercent']}% | {percentiles} |")
    jump = record["exposureJump"]
    lines += ["", "Each pass starts a fresh operator and keeps every third frame. Operator fps divides kept frames by "
              "time inside the operator. End-to-end pass fps includes probing and decoding through the final processed "
              "frame. Browser, HTTP and saving PNGs are outside this offline command. Process CPU sums CPU time across "
              "this process's threads. System CPU includes other workloads. Percentiles use linear interpolation. "
              "Pass percentiles describe these few runs and vary with host load.",
              "", "## Brightness constancy breaking (Lucas-Kanade, exposure 40% darker from frame 60)", "",
              f"On `{jump['sample']}`: median matching error {jump['medianErrorBefore']} in the three kept frames "
              f"before the jump, {jump['medianErrorAtJump']} at frame {jump['jumpAtFrame']}; points lost per frame "
              f"at most {jump['lostBefore']} before, {jump['lostAtJump']} at the jump (of "
              f"{jump['trackedBeforeJump']} tracked).", ""]  # fmt: skip
    lines += ["## Two separate photographs", "",
              "| First photo | Second photo | Inliers / matches | Fit |",
              "|---|---|---|---|"]
    for row in record["pairs"]:
        measurements = row["measurements"]
        verdict = "aligned" if measurements["alignmentFound"] else "too few reliable matches"
        lines.append(f"| {row['source']} | {row['reference']} | {measurements['inliers']} / "
                     f"{measurements['matchesAfterRatioTest']} | {verdict} |")
    lines += ["", "These examples were selected from the gallery after inspecting the inputs. "
              "The evaluation has no independently annotated correspondences or classification reference labels. "
              "The generated-view transform and exposure step are program-derived.", ""]
    return "\n".join(lines)


def photo_pairs(entries: list[dict[str, Any]], limits: Limits) -> list[dict[str, Any]]:
    photos = {entry["id"]: entry for entry in entries}
    source = photos["strawberries-iso12800"]
    a = decode_image((SAMPLES / source["file"]).read_bytes(), limits)
    parameters = get_operator(MATCH_OPERATOR).validate({})
    rows = []
    for reference_id in ("strawberries-iso125", "cat"):
        reference = photos[reference_id]
        b = decode_image((SAMPLES / reference["file"]).read_bytes(), limits)
        results = match_photographs(a, b, parameters)
        rows.append({"source": source["id"], "sourceSha256": source["sha256"], "reference": reference_id,
                     "referenceSha256": reference["sha256"], "measurements": results.measurements})
    return rows


def main(argv: list[str]) -> int:
    repeats = int(argv[1]) if len(argv) > 1 else 5
    if repeats < 1:
        raise ValueError("repeats must be positive")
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
            videos += video_rows(entry, limits, repeats)
            if origin == "real":
                jump = exposure_jump(entry, limits)
    import onnxruntime

    record = {
        "date": datetime.now().astimezone().date().isoformat(), "repeats": repeats,
        "revision": os.environ.get("VISION_LAB_EVAL_REVISION"),
        "environment": {**environment(), "machine": platform.platform(terse=True),
                        "cpu": os.environ.get("VISION_LAB_CPU_NAME", platform.processor()),
                        "onnxruntime": onnxruntime.__version__, "cv2Threads": cv2.getNumThreads(),
                        "numpy": np.__version__},
        "images": images, "videos": videos, "exposureJump": jump, "pairs": photo_pairs(manifest["samples"], limits),
    }  # fmt: skip
    TARGET.with_suffix(".json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8", newline="\n")
    TARGET.with_suffix(".md").write_text(markdown(record), encoding="utf-8", newline="\n")
    print(f"wrote {TARGET.with_suffix('.json')} and {TARGET.with_suffix('.md')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
