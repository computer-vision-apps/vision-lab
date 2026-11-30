"""Session-scoped experiment store: bounded quotas, atomic writes, safe cleanup."""

from __future__ import annotations

import os
import re
import secrets
import shutil
import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Generator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

import cv2
import numpy as np

from vision_lab.config import Settings
from vision_lab.core.cvtypes import u8
from vision_lab.core.types import Image
from vision_lab.errors import ErrorCode, LabError, OperationCancelled
from vision_lab.service.experiment import Experiment, NewExperiment

Layer = Literal["source", "output"]
_ID = re.compile(r"[0-9a-f]{32}")
MAX_PENDING_PAYLOAD_BYTES = 100 * 1024 * 1024
BUSY_RETRY_SECONDS = 5


@dataclass(frozen=True)
class StoreStats:
    sessions: int
    experiments: int
    queued: int
    processing: int
    bytes_used: int
    pending_bytes: int


@dataclass
class _Session:
    dir_id: str
    last_seen: float
    experiments: OrderedDict[str, Experiment] = field(default_factory=OrderedDict)


class ExperimentStore:
    def __init__(self, root: Path, settings: Settings, clock: Callable[[], float] = time.monotonic) -> None:
        self._root = root.resolve()
        self._root.mkdir(parents=True, exist_ok=True)
        self._settings = settings
        self._clock = clock
        self._lock = threading.RLock()
        self._sessions: dict[str, _Session] = {}
        self._pending_bytes = 0

    @property
    def root(self) -> Path:
        return self._root

    def stats(self) -> StoreStats:
        """A consistent count of what the store holds, for metrics."""
        with self._lock:
            experiments = [e for s in self._sessions.values() for e in s.experiments.values()]
            return StoreStats(
                sessions=len(self._sessions), experiments=len(experiments),
                queued=sum(e.status == "queued" for e in experiments),
                processing=sum(e.status == "processing" for e in experiments),
                bytes_used=sum(e.bytes_used for e in experiments), pending_bytes=self._pending_bytes,
            )  # fmt: skip

    def probe_writable(self) -> None:
        """Write, read back and delete a tiny file in the store root. Raises OSError if the folder cannot be used."""
        probe = self._root / f".ready-probe-{os.getpid()}-{threading.get_ident()}"
        try:
            probe.write_bytes(b"ok")
            if probe.read_bytes() != b"ok":
                raise OSError("the scratch folder did not return what was written")
        finally:
            probe.unlink(missing_ok=True)

    # ---- sessions -----------------------------------------------------------------------------
    def resolve_session(self, token: str | None, *, create: bool = True) -> tuple[str, bool]:
        """Return (token, created). Unknown or missing tokens get a fresh session if capacity allows, or the empty
        token "" (no session) when `create` is false."""
        with self._lock:
            self._purge_locked()
            session = self._sessions.get(token) if token else None
            if session is not None and token is not None:
                session.last_seen = self._clock()
                return token, False
            if not create:
                return "", False
            if len(self._sessions) >= self._settings.max_sessions:
                raise LabError(ErrorCode.RESOURCE_LIMIT, what="sessions", limit=self._settings.max_sessions)
            fresh = secrets.token_urlsafe(24)
            self._sessions[fresh] = _Session(secrets.token_hex(8), self._clock())
            return fresh, True

    def _session(self, token: str) -> _Session:
        session = self._sessions.get(token)
        if session is None:
            raise LabError(ErrorCode.NOT_FOUND)
        session.last_seen = self._clock()
        return session

    # ---- experiments ----------------------------------------------------------------------------
    def create(self, token: str, spec: NewExperiment) -> Experiment:
        with self._lock:
            self._purge_locked()
            self._check_capacity_locked()  # under the lock, so two requests cannot both take the last slot
            session = self._session(token)
            if len(session.experiments) >= self._settings.max_experiments_per_session:
                limit = self._settings.max_experiments_per_session
                raise LabError(ErrorCode.RESOURCE_LIMIT, what="experiments", limit=limit)
            if self.total_bytes() >= self._settings.limits.max_store_bytes:
                raise LabError(ErrorCode.RESOURCE_LIMIT, what="storage", limit=self._settings.limits.max_store_bytes)
            experiment_id = secrets.token_hex(16)
            directory = self._root / session.dir_id / experiment_id
            directory.mkdir(parents=True)
            experiment = Experiment(id=experiment_id, spec=spec, directory=directory, touched=self._clock())
            session.experiments[experiment_id] = experiment
            return experiment

    def _check_capacity_locked(self) -> None:
        """Demo mode: refuse new work while too many jobs are queued or running across all sessions."""
        demo = self._settings.demo
        if demo is None:
            return
        experiments = (e for s in self._sessions.values() for e in s.experiments.values())
        active = sum(e.status in {"queued", "processing"} for e in experiments)
        if active >= demo.max_active_jobs:
            limit = demo.max_active_jobs
            raise LabError(ErrorCode.RESOURCE_LIMIT, what="busy", limit=limit, retryAfter=BUSY_RETRY_SECONDS)

    def get(self, token: str, experiment_id: str) -> Experiment:
        with self._lock:
            session = self._session(token)
            experiment = session.experiments.get(experiment_id) if _ID.fullmatch(experiment_id) else None
            if experiment is None:
                raise LabError(ErrorCode.NOT_FOUND)
            experiment.touched = self._clock()
            return experiment

    def list(self, token: str) -> list[Experiment]:
        with self._lock:
            return list(self._session(token).experiments.values())

    def delete(self, token: str, experiment_id: str) -> None:
        """Idempotent. A running experiment is cancelled and its worker removes the files on the way out."""
        with self._lock:
            session = self._sessions.get(token)
            experiment = session.experiments.pop(experiment_id, None) if session else None
        if experiment is not None:
            self._discard(experiment)

    def _discard(self, experiment: Experiment) -> None:
        with experiment.lock:
            experiment.deleted = True
            experiment.request_cancel()
            running = experiment.status in {"queued", "processing"}
        if not running:
            self.remove_files(experiment)

    def remove_files(self, experiment: Experiment) -> None:
        self._remove_tree(experiment.directory)
        experiment.bytes_used = 0

    def _remove_tree(self, path: Path) -> None:
        resolved = path.resolve()
        if resolved == self._root or self._root not in resolved.parents:
            raise RuntimeError("refusing to delete a path outside the experiment store")
        shutil.rmtree(resolved, ignore_errors=True)

    def purge_expired(self) -> None:
        with self._lock:
            self._purge_locked()

    def _purge_locked(self) -> None:
        now, ttl = self._clock(), self._settings.experiment_ttl_seconds
        for token in list(self._sessions):
            session = self._sessions[token]
            for experiment_id in list(session.experiments):
                experiment = session.experiments[experiment_id]
                if experiment.is_terminal() and now - experiment.touched > ttl:
                    del session.experiments[experiment_id]
                    self._discard(experiment)
            if not session.experiments and now - session.last_seen > ttl:
                del self._sessions[token]
                self._remove_tree_if_exists(self._root / session.dir_id)

    def _remove_tree_if_exists(self, path: Path) -> None:
        if path.exists():
            self._remove_tree(path)

    def total_bytes(self) -> int:
        with self._lock:
            return sum(e.bytes_used for s in self._sessions.values() for e in s.experiments.values())

    def cancel_all(self) -> None:
        """Ask every experiment to stop. Shutdown calls this *before* waiting for the workers, so a run that is in
        flight ends at its next checkpoint instead of being waited for until it finishes."""
        with self._lock:
            experiments = [e for s in self._sessions.values() for e in s.experiments.values()]
        for experiment in experiments:
            experiment.request_cancel()

    def close(self) -> None:
        """Cancel everything and delete the whole store directory (called at application shutdown)."""
        self.cancel_all()
        with self._lock:
            self._sessions.clear()
        if self._root.exists():
            shutil.rmtree(self._root, ignore_errors=True)

    # ---- bounded in-flight upload bytes ---------------------------------------------------------
    def reserve_payload(self, size: int) -> None:
        with self._lock:
            if self._pending_bytes + size > MAX_PENDING_PAYLOAD_BYTES:
                raise LabError(ErrorCode.RESOURCE_LIMIT, what="pending_uploads", limit=MAX_PENDING_PAYLOAD_BYTES)
            self._pending_bytes += size

    def release_payload(self, size: int) -> None:
        with self._lock:
            self._pending_bytes = max(0, self._pending_bytes - size)

    # ---- files ----------------------------------------------------------------------------------
    def write_bytes(self, experiment: Experiment, relative: str, data: bytes) -> Path:
        """Atomically write an owned file, enforcing the cancellation, per-experiment and store caps."""
        self._check_room(experiment, len(data))
        target = (experiment.directory / relative).resolve()
        if experiment.directory.resolve() not in target.parents:
            raise RuntimeError("path escapes the experiment directory")
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_name(target.name + ".tmp")
        temporary.write_bytes(data)
        os.replace(temporary, target)
        with experiment.lock:
            experiment.bytes_used += len(data)
        return target

    def write_array(self, experiment: Experiment, relative: str, array: Image) -> None:
        """Store a raw .npy so single pixels can be read without decoding the whole picture."""
        import io

        buffer = io.BytesIO()
        np.save(buffer, array, allow_pickle=False)
        self.write_bytes(experiment, relative, buffer.getvalue())

    def _check_room(self, experiment: Experiment, extra: int) -> None:
        if experiment.cancel_event.is_set() or experiment.deleted:
            raise OperationCancelled
        limits = self._settings.limits
        if experiment.bytes_used + extra > limits.max_experiment_bytes:
            raise LabError(ErrorCode.RESOURCE_LIMIT, what="experiment_bytes", limit=limits.max_experiment_bytes)
        if self.total_bytes() + extra > limits.max_store_bytes:
            raise LabError(ErrorCode.RESOURCE_LIMIT, what="storage", limit=limits.max_store_bytes)

    @staticmethod
    def layer_path(experiment: Experiment, layer: Layer, frame: int | None, suffix: str) -> Path:
        prefix = "s" if layer == "source" else "o"
        if frame is None:
            return experiment.directory / f"{layer}{suffix}"
        return experiment.directory / "frames" / f"{prefix}-{frame:04d}{suffix}"

    @contextmanager
    def open_layer(self, experiment: Experiment, layer: Layer, frame: int | None) -> Generator[Image, None, None]:
        """Yield a stored picture. Still images are memory-mapped; video frames are decoded from PNG."""
        if experiment.spec.kind == "image":
            stored = self.layer_path(experiment, layer, None, ".npy")
            if not stored.is_file():
                raise LabError(ErrorCode.NOT_FOUND)
            array = np.load(stored, mmap_mode="r", allow_pickle=False)
            try:
                yield array
            finally:
                del array  # release the mapping promptly: Windows cannot delete a mapped file
            return
        index = 0 if frame is None else frame
        path = self.layer_path(experiment, layer, index, ".png")
        if not path.is_file():
            raise LabError(ErrorCode.NOT_FOUND)
        # imdecode(fromfile) instead of imread: imread cannot open non-ASCII Windows paths in some builds.
        decoded = cv2.imdecode(np.fromfile(path, dtype=np.uint8), cv2.IMREAD_UNCHANGED)
        if decoded is None:
            raise LabError(ErrorCode.NOT_FOUND)
        yield u8(decoded)
