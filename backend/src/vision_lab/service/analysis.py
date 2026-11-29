"""Runs evaluation suites one at a time and keeps the latest result of each for export."""

from __future__ import annotations

import threading
from typing import Any

from vision_lab.analysis.evaluation import SUITES, run_suite
from vision_lab.errors import ErrorCode, LabError


class AnalysisService:
    def __init__(self) -> None:
        self._running = threading.Lock()
        self._results: dict[str, dict[str, Any]] = {}

    @staticmethod
    def suite_ids() -> list[str]:
        return list(SUITES)

    def has_result(self, suite_id: str) -> bool:
        return suite_id in self._results

    def run(self, suite_id: str) -> dict[str, Any]:
        """Run a suite. Only one runs at a time: a second request is refused, not queued behind CPU work."""
        if suite_id not in SUITES:
            raise LabError(ErrorCode.NOT_FOUND)
        if not self._running.acquire(blocking=False):
            raise LabError(ErrorCode.RESOURCE_LIMIT, what="analysis_busy", limit=1)
        try:
            result = run_suite(suite_id)
        finally:
            self._running.release()
        self._results[suite_id] = result
        return result

    def export(self, suite_id: str) -> dict[str, Any]:
        """The last result without embedded pictures (they are regenerated on demand)."""
        result = self._results.get(suite_id)
        if result is None:
            raise LabError(ErrorCode.NOT_FOUND)
        return {**result, "gallery": [{"id": item["id"]} for item in result["gallery"]]}
