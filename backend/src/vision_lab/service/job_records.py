"""Serialize portable experiment metadata without storing Python objects or absolute paths."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from pydantic import TypeAdapter

from vision_lab.service.experiment import Experiment, NewExperiment
from vision_lab.service.manifest import build_manifest

SPEC = TypeAdapter(NewExperiment)


@dataclass(frozen=True)
class JobResult:
    completed_at: datetime
    input_info: dict[str, Any]
    progress: tuple[int, int]
    measurements: dict[str, Any]
    timing: dict[str, Any]
    output_digest: str | None
    error: tuple[str, dict[str, Any]] | None
    frame_count: int
    manifest: dict[str, Any] | None = None


RESULT = TypeAdapter(JobResult)


def result_json(job: Experiment) -> str:
    snapshot = job.snapshot()
    data = {name: snapshot[name] for name in JobResult.__dataclass_fields__ if name != "manifest"}
    if job.status == "completed":
        data["manifest"] = build_manifest(snapshot)
    return RESULT.dump_json(RESULT.validate_python(data)).decode()


def interrupted_result(now: float) -> str:
    result = JobResult(
        datetime.fromtimestamp(now, UTC), {}, (0, 0), {}, {}, None, ("processing_failed", {"reason": "interrupted"}), 0
    )
    return RESULT.dump_json(result).decode()


def job_snapshot(row: sqlite3.Row) -> dict[str, Any]:
    snapshot = {
        "id": row["id"],
        "status": row["status"],
        "spec": SPEC.validate_json(row["spec"]),
        "created_at": datetime.fromtimestamp(row["created"], UTC),
        "completed_at": None,
        "input_info": {},
        "progress": (0, 0),
        "measurements": {},
        "timing": {},
        "output_digest": None,
        "error": None,
        "frame_count": 0,
        "bytes_used": row["bytes_used"],
    }
    if row["result"] is not None:
        snapshot.update(json.loads(row["result"]))
        snapshot["completed_at"] = datetime.fromisoformat(snapshot["completed_at"])
    return snapshot
