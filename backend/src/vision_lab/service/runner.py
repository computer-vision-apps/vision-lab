"""Bounded worker pool that runs experiments and guarantees cleanup on every exit path."""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime

from vision_lab.config import Settings
from vision_lab.errors import ErrorCode, LabError, OperationCancelled
from vision_lab.service.experiment import Experiment
from vision_lab.service.metrics import Metrics
from vision_lab.service.pipelines import run_experiment
from vision_lab.service.store import ExperimentStore

LOG = logging.getLogger("vision_lab.runner")


class ExperimentRunner:
    def __init__(self, store: ExperimentStore, settings: Settings, metrics: Metrics | None = None) -> None:
        self._metrics = metrics
        self._store = store
        self._limits = settings.limits
        self._closed = False
        self._pool = ThreadPoolExecutor(max_workers=settings.workers, thread_name_prefix="lab-worker")

    def submit(self, experiment: Experiment, payload: bytes, fmt: str, *, reference: bytes | None = None) -> None:
        """Queue the job after the caller reserves space for both inputs."""
        self._pool.submit(self._execute, experiment, payload, fmt, reference=reference)

    @staticmethod
    def _seconds_since_created(experiment: Experiment) -> float:
        end = experiment.completed_at or datetime.now(UTC)
        return max(0.0, (end - experiment.created_at).total_seconds())

    def is_running(self) -> bool:
        """True while the pool accepts work (it stops accepting at shutdown)."""
        return not self._closed

    def shutdown(self) -> None:
        self._closed = True
        self._pool.shutdown(wait=True, cancel_futures=True)

    def _execute(self, experiment: Experiment, payload: bytes, fmt: str, *, reference: bytes | None = None) -> None:
        size = len(payload) + len(reference or b"")
        try:
            if experiment.cancel_event.is_set():
                raise OperationCancelled
            experiment.set_status("processing")
            run_experiment(experiment, payload, fmt, store=self._store, limits=self._limits, reference=reference)
            experiment.set_status("completed")
        except OperationCancelled:
            experiment.set_status("cancelled")
            self._store.remove_files(experiment)  # a cancelled run keeps no derived pictures
        except LabError as error:
            self._fail(experiment, error.code.value, dict(error.params))
        except Exception:
            LOG.exception("experiment crashed", extra={"experiment": experiment.id})
            self._fail(experiment, ErrorCode.PROCESSING_FAILED.value, {})
        finally:
            if self._metrics is not None:
                self._metrics.job_finished(
                    experiment.spec.kind, experiment.status, self._seconds_since_created(experiment)
                )
            self._store.release_payload(size)
            if experiment.deleted:
                self._store.remove_files(experiment)

    def _fail(self, experiment: Experiment, code: str, params: dict[str, object]) -> None:
        experiment.fail(code, params)
        self._store.remove_files(experiment)
