"""Readiness: can this server do its job right now?

Liveness (`/health/live`) only says the process answers. Readiness runs small, bounded checks of the things a request
would need, so a load balancer or container health check can stop sending work to a server that cannot finish it:
the samples and operators loaded, the scratch folder accepts a write, enough disk is free, the worker pool is running.
A check that raises counts as failed (never a 500), and details stay out of the response: only check names are sent.
"""

from __future__ import annotations

import logging
import shutil
import threading
from collections.abc import Callable
from dataclasses import dataclass

from vision_lab.core.operators import registry
from vision_lab.service.runner import ExperimentRunner
from vision_lab.service.samples import SampleCatalog
from vision_lab.service.store import ExperimentStore

LOG = logging.getLogger("vision_lab.health")
CHECK_NAMES = ("samples", "operators", "storage_writable", "disk_space", "workers")


@dataclass(frozen=True)
class Readiness:
    checks: dict[str, bool]
    samples: int
    operators: int

    @property
    def ready(self) -> bool:
        return all(self.checks.values())


class ReadinessMonitor:
    """Runs the checks and logs only when the set of failing checks changes, so a probe polling every few seconds
    does not flood the log while something stays broken."""

    def __init__(
        self, store: ExperimentStore, runner: ExperimentRunner, samples: SampleCatalog, *, min_free_bytes: int
    ) -> None:
        self._store = store
        self._runner = runner
        self._samples = samples
        self._min_free = min_free_bytes
        self._lock = threading.Lock()
        self._last_failing: tuple[str, ...] = ()

    def _disk_has_room(self) -> bool:
        return shutil.disk_usage(self._store.root).free >= self._min_free

    def _storage_accepts_writes(self) -> bool:
        self._store.probe_writable()
        return True

    def _checks(self) -> dict[str, Callable[[], bool]]:
        return {
            "samples": lambda: len(self._samples.all()) > 0,
            "operators": lambda: len(registry()) > 0,
            "storage_writable": self._storage_accepts_writes,
            "disk_space": self._disk_has_room,
            "workers": self._runner.is_running,
        }

    def check(self) -> Readiness:
        results: dict[str, bool] = {}
        for name, probe in self._checks().items():
            try:
                results[name] = bool(probe())
            except Exception:  # a broken check is a failed check, whatever it raised
                results[name] = False
        failing = tuple(name for name, ok in results.items() if not ok)
        with self._lock:
            changed = failing != self._last_failing
            self._last_failing = failing
        if changed and failing:
            LOG.warning("not ready: failing checks: %s", ", ".join(failing))
        elif changed:
            LOG.info("ready again")
        return Readiness(results, len(self._samples.all()), len(registry()))
