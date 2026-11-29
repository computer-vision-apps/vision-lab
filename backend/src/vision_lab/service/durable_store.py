"""Owner-scoped job metadata and private artifacts. The single database lock orders storage operations."""

from __future__ import annotations

import logging
import re
import shutil
import sqlite3
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from time import time
from uuid import uuid4

from vision_lab.config import Settings
from vision_lab.errors import ConfigError, ErrorCode, LabError
from vision_lab.service.experiment import Experiment, NewExperiment
from vision_lab.service.job_database import open_jobs
from vision_lab.service.job_records import RESULT, SPEC, interrupted_result, result_json
from vision_lab.service.store import ExperimentStore

LOG = logging.getLogger("vision_lab.service")
JOB_ID = re.compile(r"[0-9a-f]{32}")


class DurableStore(ExperimentStore):
    """Reuse the pipeline's bounded, atomic artifact writes with accounting in SQLite."""

    def __init__(self, settings: Settings, clock: Callable[[], float] = time) -> None:
        profile = settings.service
        if profile is None:
            raise ConfigError("service settings are required")
        root = profile.directory.resolve()
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        artifacts = root / "artifacts"
        if artifacts.resolve() != artifacts or (root / "jobs.sqlite3").is_symlink():
            raise ConfigError("service storage must be inside DATA_DIR")
        super().__init__(artifacts, settings, clock)
        self.owner_bytes = profile.owner_bytes
        self.db = open_jobs(root)
        self.active: dict[str, Experiment] = {}
        try:
            self._recover()
        except BaseException:
            self.db.close()
            raise

    def _delete_files(self, job_id: str) -> bool:
        path = self.root / job_id
        if not JOB_ID.fullmatch(job_id) or path.resolve() != path:
            LOG.warning("refused unsafe artifact directory")
            return False
        try:
            shutil.rmtree(path)
        except FileNotFoundError:
            pass
        except OSError:
            LOG.warning("service artifact cleanup will be retried")
            return False
        return True

    def _recover(self) -> None:
        now = self._clock()
        with self.db:
            self.db.execute(
                "UPDATE jobs SET status='failed', result=?, expires=? WHERE status IN ('queued', 'processing')",
                (interrupted_result(now), now + self._settings.experiment_ttl_seconds),
            )
            self.db.execute("UPDATE jobs SET status='deleted' WHERE expires <= ?", (now,))
        self._recover_completed(now)
        self.sweep()
        for path in self.root.iterdir():
            if JOB_ID.fullmatch(path.name) and not self.db.execute(
                "SELECT 1 FROM jobs WHERE id = ?", (path.name,)
            ).fetchone():
                self._delete_files(path.name)

    def _recover_completed(self, now: float) -> None:
        for row in self.db.execute("SELECT id, spec, result FROM jobs WHERE status = 'completed'").fetchall():
            directory = self.root / row["id"]
            spec = SPEC.validate_json(row["spec"])
            result = RESULT.validate_json(row["result"])
            expected = (
                [directory / "output.png"] if spec.kind == "image"
                else [directory / "frames" / f"o-{index:04d}.png" for index in range(result.frame_count)]
            )
            if directory.resolve() != directory or any(not p.is_file() or p.resolve() != p for p in expected):
                with self.db:
                    self.db.execute(
                        "UPDATE jobs SET status='failed', result=?, expires=? WHERE id=?",
                        (interrupted_result(now), now + self._settings.experiment_ttl_seconds, row["id"]),
                    )

    def sweep(self) -> None:
        with self._lock, self.db:
            self.db.execute("UPDATE jobs SET status='deleted' WHERE expires <= ?", (self._clock(),))
            rows = self.db.execute("SELECT id, status FROM jobs WHERE status IN ('deleted','failed','cancelled')")
            for row in rows.fetchall():
                job_id = row["id"]
                if job_id not in self.active and self._delete_files(job_id):
                    if row["status"] == "deleted":
                        self.db.execute("DELETE FROM jobs WHERE id = ?", (job_id,))
                    else:
                        self.db.execute("UPDATE jobs SET bytes_used=0 WHERE id = ?", (job_id,))

    def rows(self, owner: str) -> list[sqlite3.Row]:
        with self._lock:
            return self.db.execute(
                "SELECT * FROM jobs WHERE owner=? AND status!='deleted' AND (expires IS NULL OR expires>?) "
                "ORDER BY created DESC, id",
                (owner, self._clock()),
            ).fetchall()

    def _owned_row(self, owner: str, job_id: str) -> sqlite3.Row:
        row: sqlite3.Row | None = self.db.execute(
            "SELECT * FROM jobs WHERE owner=? AND id=? AND status!='deleted' AND (expires IS NULL OR expires>?)",
            (owner, job_id, self._clock()),
        ).fetchone()
        if row is None:
            raise LabError(ErrorCode.NOT_FOUND)
        return row

    def read_row(self, owner: str, job_id: str) -> sqlite3.Row:
        with self._lock:
            return self._owned_row(owner, job_id)

    def output(self, owner: str, job_id: str, frame: int) -> bytes:
        with self._lock:
            row = self._owned_row(owner, job_id)
            if row["status"] != "completed":
                raise LabError(ErrorCode.NOT_FOUND)
            spec = SPEC.validate_json(row["spec"])
            if spec.kind == "video" and frame >= RESULT.validate_json(row["result"]).frame_count:
                raise LabError(ErrorCode.NOT_FOUND)
            directory = self.root / job_id
            path = directory / "output.png" if spec.kind == "image" else directory / "frames" / f"o-{frame:04d}.png"
            if path.resolve() != path:
                raise LabError(ErrorCode.NOT_FOUND)
            try:
                return path.read_bytes()
            except FileNotFoundError as exc:
                raise LabError(ErrorCode.NOT_FOUND) from exc

    def _sum(self, owner: str | None = None) -> int:
        if owner is None:
            return int(self.db.execute("SELECT coalesce(sum(bytes_used), 0) FROM jobs").fetchone()[0])
        row = self.db.execute("SELECT coalesce(sum(bytes_used), 0) FROM jobs WHERE owner=?", (owner,)).fetchone()
        return int(row[0])

    def admit(self, owner: str, spec: NewExperiment, key: str | None) -> tuple[str, Experiment | None]:
        encoded = SPEC.dump_json(spec).decode()
        with self._lock:
            self.sweep()
            return self._admit_locked(owner, spec, key, encoded)

    def _admit_locked(
        self, owner: str, spec: NewExperiment, key: str | None, encoded: str
    ) -> tuple[str, Experiment | None]:
        with self.db:
            existing = self.db.execute(
                "SELECT id, spec, status FROM jobs WHERE owner=? AND request_key=?", (owner, key)
            ).fetchone()
            if existing is not None:
                if existing["spec"] != encoded or existing["status"] == "deleted":
                    raise LabError(ErrorCode.IDEMPOTENCY_CONFLICT)
                return existing["id"], None
            global_limit = self._settings.max_sessions * self._settings.max_experiments_per_session
            if self.db.execute("SELECT count(*) FROM jobs").fetchone()[0] >= global_limit:
                raise LabError(ErrorCode.RESOURCE_LIMIT, what="experiments", limit=global_limit)
            count = self.db.execute("SELECT count(*) FROM jobs WHERE owner=?", (owner,)).fetchone()[0]
            limit = self._settings.max_experiments_per_session
            if count >= limit:
                raise LabError(ErrorCode.RESOURCE_LIMIT, what="experiments", limit=limit)
            if self._sum(owner) >= self.owner_bytes:
                raise LabError(ErrorCode.RESOURCE_LIMIT, what="storage", limit=self.owner_bytes)
            if self._sum() >= self._settings.limits.max_store_bytes:
                raise LabError(ErrorCode.RESOURCE_LIMIT, what="storage", limit=self._settings.limits.max_store_bytes)
            job_id, now = uuid4().hex, self._clock()
            job = Experiment(job_id, spec, self.root / job_id, created_at=datetime.fromtimestamp(now, UTC))
            self.db.execute(
                "INSERT INTO jobs(id,owner,status,spec,created,request_key) VALUES(?,?,'queued',?,?,?)",
                (job_id, owner, encoded, now, key),
            )
        self.active[job_id] = job
        return job_id, job

    def start(self, job: Experiment) -> None:
        with self._lock, self.db:
            self.db.execute("UPDATE jobs SET status='processing' WHERE id=? AND status='queued'", (job.id,))

    def finish(self, job: Experiment) -> None:
        with self._lock:
            try:
                with self.db:
                    self.db.execute(
                        "UPDATE jobs SET status=?,result=?,expires=? WHERE id=? AND status!='deleted'",
                        (job.status, result_json(job), self._clock() + self._settings.experiment_ttl_seconds, job.id),
                    )
            finally:
                self.active.pop(job.id)
        if job.status != "completed" or job.cancel_event.is_set():
            self.sweep()

    def delete_owned(self, owner: str, job_id: str) -> None:
        with self._lock, self.db:
            self._owned_row(owner, job_id)
            self.db.execute("UPDATE jobs SET status='deleted' WHERE id=? AND owner=?", (job_id, owner))
            if job_id in self.active:
                self.active[job_id].request_cancel()
        self.sweep()
        LOG.info("service experiment deleted")

    def delete_all_owned(self, owner: str) -> None:
        with self._lock, self.db:
            jobs = self.db.execute(
                "UPDATE jobs SET status='deleted' WHERE owner=? AND status!='deleted' RETURNING id", (owner,)
            ).fetchall()
            for row in jobs:
                job = self.active.get(row["id"])
                if job is not None:
                    job.request_cancel()
        self.sweep()
        LOG.info("service owner cleared experiment history")

    def write_bytes(self, experiment: Experiment, relative: str, data: bytes) -> Path:
        with self._lock:
            owner = self.db.execute("SELECT owner FROM jobs WHERE id=?", (experiment.id,)).fetchone()[0]
            if self._sum(owner) + len(data) > self.owner_bytes:
                raise LabError(ErrorCode.RESOURCE_LIMIT, what="storage", limit=self.owner_bytes)
            if self._sum() + len(data) > self._settings.limits.max_store_bytes:
                raise LabError(ErrorCode.RESOURCE_LIMIT, what="storage", limit=self._settings.limits.max_store_bytes)
            # Charge before writing so a failed write continues to occupy quota until cleanup.
            with self.db:
                self.db.execute("UPDATE jobs SET bytes_used=bytes_used+? WHERE id=?", (len(data), experiment.id))
            return super().write_bytes(experiment, relative, data)

    def cancel_active(self) -> None:
        with self._lock:
            for job in self.active.values():
                job.request_cancel()

    def close(self) -> None:
        self.db.close()
