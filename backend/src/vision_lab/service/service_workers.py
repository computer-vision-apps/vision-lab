"""Admission slots bound uploads before parsing and remain held until the worker exits."""

from __future__ import annotations

import logging
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from threading import Lock

from vision_lab.config import Settings
from vision_lab.errors import ConfigError, ErrorCode, LabError, OperationCancelled
from vision_lab.service.durable_store import DurableStore
from vision_lab.service.experiment import Experiment
from vision_lab.service.pipelines import run_experiment
from vision_lab.service.store import MAX_PENDING_PAYLOAD_BYTES

LOG = logging.getLogger("vision_lab.service")
PER_OWNER_UPLOADS = 2


class ServiceWorkers:
    def __init__(self, store: DurableStore, settings: Settings) -> None:
        self.store = store
        self.limits = settings.limits
        self.slots = MAX_PENDING_PAYLOAD_BYTES // self.limits.max_body_bytes
        if self.slots < 1:
            raise ConfigError("service request body exceeds the global upload budget")
        self.pool = ThreadPoolExecutor(max_workers=settings.workers, thread_name_prefix="lab-service")
        self._lock = Lock()
        self._pending: dict[str, int] = {}
        self._used = 0

    def reserve(self, owner: str) -> Callable[[], None]:
        with self._lock:
            if self._used >= self.slots or self._pending.get(owner, 0) >= PER_OWNER_UPLOADS:
                raise LabError(ErrorCode.RESOURCE_LIMIT, what="pending_uploads", limit=self.slots)
            self._used += 1
            self._pending[owner] = self._pending.get(owner, 0) + 1

        def release() -> None:
            with self._lock:
                self._used -= 1
                remaining = self._pending[owner] - 1
                if remaining:
                    self._pending[owner] = remaining
                else:
                    del self._pending[owner]

        return release

    def submit(self, job: Experiment, data: bytes, fmt: str, release: Callable[[], None]) -> None:
        try:
            self.pool.submit(self._run, job, data, fmt, release)
        except RuntimeError:
            job.fail(ErrorCode.PROCESSING_FAILED.value, {})
            self.store.finish(job)
            raise

    def _run(self, job: Experiment, data: bytes, fmt: str, release: Callable[[], None]) -> None:
        try:
            if job.cancel_event.is_set():
                raise OperationCancelled
            self.store.start(job)
            run_experiment(job, data, fmt, store=self.store, limits=self.limits)
            job.set_status("cancelled" if job.cancel_event.is_set() else "completed")
        except OperationCancelled:
            job.set_status("cancelled")
        except LabError as exc:
            job.fail(exc.code.value, dict(exc.params))
        except Exception:
            LOG.exception("service experiment failed")
            job.fail(ErrorCode.PROCESSING_FAILED.value, {})
        finally:
            try:
                self.store.finish(job)
            except Exception:
                LOG.exception("could not persist service experiment outcome")
            finally:
                release()

    def close(self) -> None:
        self.store.cancel_active()
        self.pool.shutdown(wait=True)
