"""Wall-clock, CPU and memory measurement for experiments.

All numbers are measured on the machine running the lab, in this process. CPU time and resident
memory are process-wide, so concurrent experiments inflate each other: the manifest says so.
"""

from __future__ import annotations

import statistics
import threading
import time
from collections.abc import Callable
from types import TracebackType

import psutil

from vision_lab.core.types import JsonValue
from vision_lab.errors import ErrorCode, LabError

_SAMPLE_INTERVAL_SECONDS = 0.01


class ResourceMonitor:
    """Context manager that samples resident memory on a side thread and records the peak."""

    def __init__(self) -> None:
        self._process = psutil.Process()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._poll, name="rss-monitor", daemon=True)
        self.start_rss = 0
        self.peak_rss = 0
        self._cpu_start = 0.0
        self.cpu_seconds = 0.0

    def _poll(self) -> None:
        while not self._stop.wait(_SAMPLE_INTERVAL_SECONDS):
            self.peak_rss = max(self.peak_rss, self._process.memory_info().rss)

    def __enter__(self) -> ResourceMonitor:
        self.start_rss = self.peak_rss = self._process.memory_info().rss
        self._cpu_start = time.process_time()
        self._thread.start()
        return self

    def __exit__(
        self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None
    ) -> None:
        self._stop.set()
        self._thread.join(timeout=1.0)
        self.peak_rss = max(self.peak_rss, self._process.memory_info().rss)
        self.cpu_seconds = time.process_time() - self._cpu_start

    def summary(self) -> dict[str, JsonValue]:
        mib = 1024 * 1024
        return {
            "cpuSeconds": round(self.cpu_seconds, 4),
            "rssStartMb": round(self.start_rss / mib, 2),
            "rssPeakMb": round(self.peak_rss / mib, 2),
        }


class CpuBudget:
    """The CPU time one job may use, counted on the worker thread that runs it (`time.thread_time`).

    A single OpenCV or onnxruntime call cannot be interrupted, so the budget is checked between calls: after each
    timing repeat and after each video frame. Helper threads inside those libraries are not counted. 0 = no limit.
    """

    def __init__(self, seconds: float) -> None:
        self.seconds = seconds
        self._start = time.thread_time()

    def check(self) -> None:
        if self.seconds > 0 and time.thread_time() - self._start > self.seconds:
            raise LabError(ErrorCode.RESOURCE_LIMIT, what="cpu_time", limit=round(self.seconds))


def measure[T](
    function: Callable[[], T], repeats: int, budget: CpuBudget | None = None
) -> tuple[T, dict[str, JsonValue]]:
    """Run `function` once as warm-up, then `repeats` timed runs. Returns the last result and the stats."""
    samples: list[float] = []
    check = budget.check if budget is not None else (lambda: None)
    with ResourceMonitor() as monitor:
        started = time.perf_counter()
        result = function()
        warmup_ms = (time.perf_counter() - started) * 1000.0
        for _ in range(repeats):
            check()
            started = time.perf_counter()
            result = function()
            samples.append((time.perf_counter() - started) * 1000.0)
    stats: dict[str, JsonValue] = {
        "repeats": repeats,
        "warmupMs": round(warmup_ms, 3),
        "samplesMs": [round(s, 3) for s in samples],
        "medianMs": round(statistics.median(samples), 3),
        "minMs": round(min(samples), 3),
        "maxMs": round(max(samples), 3),
        "meanMs": round(statistics.fmean(samples), 3),
    }
    stats.update(monitor.summary())
    return result, stats
