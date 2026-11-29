"""Bounded video input: probe the container, enforce limits, then stream sampled frames.

OpenCV can only open a path, so the upload is written to an owned scratch directory and removed in
`finally`. Declared frame counts and durations come from container metadata and can lie, so the
limits are enforced again while frames are actually read.
"""

from __future__ import annotations

import math
import time
from collections.abc import Callable, Generator
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from pathlib import Path

import cv2

from vision_lab.config import Limits
from vision_lab.core.cvtypes import u8
from vision_lab.core.types import Image
from vision_lab.errors import ErrorCode, LabError, OperationCancelled

MAX_FPS = 120.0
READ_TIME_BUDGET_SECONDS = 60.0


@dataclass(frozen=True)
class VideoInfo:
    width: int
    height: int
    fps: float
    frames: int

    @property
    def duration(self) -> float:
        return self.frames / self.fps


def probe_video(path: Path, limits: Limits) -> VideoInfo:
    """Read container properties (no frame decode) and apply the size, rate and length limits."""
    capture = cv2.VideoCapture(str(path))
    try:
        if not capture.isOpened():
            raise LabError(ErrorCode.UNSUPPORTED_CODEC)
        width = int(capture.get(cv2.CAP_PROP_FRAME_WIDTH))
        height = int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT))
        fps = float(capture.get(cv2.CAP_PROP_FPS))
        frames = int(capture.get(cv2.CAP_PROP_FRAME_COUNT))
    finally:
        capture.release()
    if width <= 0 or height <= 0 or frames <= 0 or not (0.0 < fps <= MAX_FPS) or not math.isfinite(fps):
        raise LabError(ErrorCode.UNSUPPORTED_CODEC)
    if max(width, height) > limits.max_video_side:
        raise LabError(ErrorCode.DIMENSIONS_TOO_LARGE, width=width, height=height)
    info = VideoInfo(width, height, fps, frames)
    if info.duration > limits.max_video_seconds or frames > limits.max_video_frames:
        raise LabError(ErrorCode.DURATION_TOO_LONG, seconds=round(info.duration, 2), frames=frames)
    return info


@contextmanager
def scratch_media(directory: Path, data: bytes, extension: str) -> Generator[Path, None, None]:
    """Write the upload to an owned scratch file and always remove it afterwards."""
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"upload.{extension}"
    try:
        path.write_bytes(data)
        yield path
    finally:
        _unlink_with_retry(path)
        with suppress(OSError):  # not empty or already gone: the experiment directory is removed wholesale anyway
            directory.rmdir()


def _unlink_with_retry(path: Path, attempts: int = 10, delay: float = 0.02) -> None:
    """Delete a file that a codec may still be releasing (Windows refuses while a handle is open)."""
    for attempt in range(attempts):
        try:
            path.unlink(missing_ok=True)
            return
        except PermissionError:
            if attempt == attempts - 1:
                raise
            time.sleep(delay)


def read_sampled_frames(
    path: Path, info: VideoInfo, every_nth: int, limits: Limits, *, should_stop: Callable[[], bool]
) -> Generator[tuple[int, Image], None, None]:
    """Yield (source_frame_index, frame) for every `every_nth` frame, stopping on cancel or limit breach."""
    capture = cv2.VideoCapture(str(path))
    started = time.monotonic()
    index = 0
    try:
        while True:
            if should_stop():
                raise OperationCancelled
            ok, frame = capture.read()
            if not ok:
                break
            if index >= limits.max_video_frames or time.monotonic() - started > READ_TIME_BUDGET_SECONDS:
                raise LabError(ErrorCode.DURATION_TOO_LONG, frames=index)
            if index % every_nth == 0:
                yield index, u8(frame)
            index += 1
    finally:
        capture.release()
    if index == 0:
        raise LabError(ErrorCode.UNSUPPORTED_CODEC)
    if index < info.frames * 0.5:
        raise LabError(ErrorCode.CORRUPT_MEDIA)  # the container promised far more frames than it delivered
