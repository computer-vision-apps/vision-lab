"""The work of one experiment: decode, run the operator, store derived pictures, record measurements."""

from __future__ import annotations

import hashlib
import math
import time
from contextlib import closing

import numpy as np

from vision_lab.config import Limits
from vision_lab.core.catalog_features import match_photographs
from vision_lab.core.operators import OperatorSpec, get_operator
from vision_lab.core.params import p_int
from vision_lab.core.pixels import image_info
from vision_lab.core.types import Image, JsonValue, OperatorResult
from vision_lab.errors import ErrorCode, LabError, OperationCancelled
from vision_lab.io.encode import encode_png
from vision_lab.io.images import decode_image
from vision_lab.io.video_source import probe_video, read_sampled_frames, scratch_media
from vision_lab.service.experiment import Experiment, FrameRef
from vision_lab.service.store import ExperimentStore
from vision_lab.service.timing import CpuBudget, ResourceMonitor, measure


def array_digest(array: Image) -> str:
    """SHA-256 over shape, dtype and pixel bytes: stable across PNG encoders, unlike file hashes."""
    digest = hashlib.sha256(f"{array.shape}|{array.dtype}".encode())
    digest.update(np.ascontiguousarray(array).tobytes())
    return digest.hexdigest()


def run_image(
    experiment: Experiment, spec: OperatorSpec, payload: bytes, *, store: ExperimentStore, limits: Limits,
    reference: bytes | None = None,
) -> None:
    if spec.run is None:
        raise LabError(ErrorCode.UNKNOWN_OPERATOR, operator=spec.id)
    image = decode_image(payload, limits)
    second = decode_image(reference, limits) if reference is not None else None
    experiment.input_info = image_info(image)
    run = spec.run
    parameters = experiment.spec.parameters
    budget = CpuBudget(limits.max_job_cpu_seconds)

    def process() -> OperatorResult:
        if experiment.cancel_event.is_set():
            raise OperationCancelled
        return run(image, parameters) if second is None else match_photographs(image, second, parameters)

    result, timing = measure(process, experiment.spec.repeats, budget)
    if experiment.cancel_event.is_set():
        raise OperationCancelled
    store.write_array(experiment, "source.npy", image)
    store.write_bytes(experiment, "source.png", encode_png(image))
    store.write_array(experiment, "output.npy", result.output)
    store.write_bytes(experiment, "output.png", encode_png(result.output))
    experiment.measurements = result.measurements
    experiment.timing = timing
    experiment.output_digest = array_digest(result.output)


MIN_PERCENTILE_SAMPLES = 20  # fewer samples than this make a 95th percentile meaningless


def _percentile(values: list[float], q: float) -> float | None:
    return round(float(np.percentile(values, q)), 3) if len(values) >= MIN_PERCENTILE_SAMPLES else None


def _video_timing(
    per_frame_ms: list[float], wall: float, monitor: ResourceMonitor, *, fps: float, every: int
) -> dict[str, JsonValue]:
    processed = len(per_frame_ms)
    busy = sum(per_frame_ms) / 1000.0
    covered_seconds = processed * every / fps
    timing: dict[str, JsonValue] = {
        "processedFrames": processed,
        "sampledEvery": every,
        "sourceFps": round(fps, 3),
        "wallSeconds": round(wall, 4),
        "processingSeconds": round(busy, 4),
        "processedFps": round(processed / busy, 2) if busy > 0 else None,
        "endToEndFps": round(processed / wall, 2) if wall > 0 else None,
        "videoSecondsPerWallSecond": round(covered_seconds / wall, 2) if wall > 0 else None,
        "medianMs": round(float(np.median(per_frame_ms)), 3) if per_frame_ms else None,
        "p95Ms": _percentile(per_frame_ms, 95),
        "maxMs": round(max(per_frame_ms), 3) if per_frame_ms else None,
    }
    timing.update(monitor.summary())
    return timing


def run_video(
    experiment: Experiment, spec: OperatorSpec, payload: bytes, fmt: str, *, store: ExperimentStore, limits: Limits
) -> None:
    if spec.make_video is None:
        raise LabError(ErrorCode.UNKNOWN_OPERATOR, operator=spec.id)
    every = p_int(experiment.spec.parameters, "every_nth")
    with scratch_media(experiment.directory / "scratch", payload, fmt) as path:
        info = probe_video(path, limits)
        expected = math.ceil(info.frames / every)
        if expected > limits.max_stored_frames:
            limit = limits.max_stored_frames
            raise LabError(ErrorCode.RESOURCE_LIMIT, what="stored_frames", limit=limit, needed=expected)
        experiment.input_info = {
            "width": info.width, "height": info.height, "channels": 3, "dtype": "uint8",
            "fps": round(info.fps, 3), "frames": info.frames, "durationSeconds": round(info.duration, 3),
        }  # fmt: skip
        experiment.set_progress(0, expected)
        processor = spec.make_video(experiment.spec.parameters, info.width, info.height, info.fps)
        digest, per_frame_ms = hashlib.sha256(), []
        budget = CpuBudget(limits.max_job_cpu_seconds)
        frames = read_sampled_frames(path, info, every, limits, should_stop=experiment.cancel_event.is_set)
        # closing(): on cancel or error the generator must release the video file *before* the scratch copy is
        # deleted, otherwise Windows refuses to delete a file that OpenCV still has open.
        with closing(frames), ResourceMonitor() as monitor:
            started = time.perf_counter()
            for position, (index, frame) in enumerate(frames):
                tick = time.perf_counter()
                result = processor.process(frame, index)
                per_frame_ms.append((time.perf_counter() - tick) * 1000.0)
                store.write_bytes(experiment, f"frames/s-{position:04d}.png", encode_png(frame))
                store.write_bytes(experiment, f"frames/o-{position:04d}.png", encode_png(result.output))
                digest.update(array_digest(result.output).encode())
                with experiment.lock:
                    experiment.frames.append(FrameRef(index, round(index / info.fps, 4), result.measurements))
                experiment.set_progress(position + 1, expected)
                budget.check()
            wall = time.perf_counter() - started
    experiment.timing = _video_timing(per_frame_ms, wall, monitor, fps=info.fps, every=every)
    experiment.measurements = {**processor.summary(), "sampledFrames": len(per_frame_ms)}
    experiment.output_digest = digest.hexdigest()


def run_experiment(
    experiment: Experiment, payload: bytes, fmt: str, *, store: ExperimentStore, limits: Limits,
    reference: bytes | None = None,
) -> None:
    """Do the work of one experiment. The server's worker pool and the command line both call this."""
    spec = get_operator(experiment.spec.operator)
    if experiment.spec.kind == "image":
        run_image(experiment, spec, payload, store=store, limits=limits, reference=reference)
    else:
        run_video(experiment, spec, payload, fmt, store=store, limits=limits)
