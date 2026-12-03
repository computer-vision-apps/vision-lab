"""The in-memory record of one experiment. The worker thread writes it; request threads read it."""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from vision_lab.core.types import JsonValue, Params

Status = Literal["queued", "processing", "completed", "failed", "cancelled"]
Kind = Literal["image", "video"]
InputSource = Literal["sample", "upload", "file"]  # "file" is the command line reading a local file
TERMINAL: frozenset[str] = frozenset({"completed", "failed", "cancelled"})


@dataclass(frozen=True)
class ReferenceInput:
    sha256: str
    bytes: int


@dataclass(frozen=True)
class NewExperiment:
    kind: Kind
    operator: str
    parameters: Params
    repeats: int
    input_source: InputSource
    input_name: str
    input_sha256: str
    input_bytes: int
    reference: ReferenceInput | None = None


@dataclass
class FrameRef:
    index: int
    time_seconds: float
    measurements: dict[str, JsonValue]


@dataclass
class Experiment:
    id: str
    spec: NewExperiment
    directory: Path
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    status: Status = "queued"
    completed_at: datetime | None = None
    input_info: dict[str, JsonValue] = field(default_factory=dict)
    progress_done: int = 0
    progress_total: int = 0
    measurements: dict[str, JsonValue] = field(default_factory=dict)
    timing: dict[str, JsonValue] = field(default_factory=dict)
    output_digest: str | None = None
    frames: list[FrameRef] = field(default_factory=list)
    error: tuple[str, dict[str, Any]] | None = None
    bytes_used: int = 0
    touched: float = 0.0
    deleted: bool = False
    cancel_event: threading.Event = field(default_factory=threading.Event)
    lock: threading.RLock = field(default_factory=threading.RLock)

    def is_terminal(self) -> bool:
        with self.lock:
            return self.status in TERMINAL

    def request_cancel(self) -> None:
        self.cancel_event.set()

    def set_status(self, status: Status) -> None:
        with self.lock:
            self.status = status
            if status in TERMINAL:
                self.completed_at = datetime.now(UTC)

    def fail(self, code: str, params: dict[str, Any]) -> None:
        with self.lock:
            self.error = (code, dict(params))
        self.set_status("failed")

    def set_progress(self, done: int, total: int) -> None:
        with self.lock:
            self.progress_done, self.progress_total = done, total

    def snapshot(self) -> dict[str, Any]:
        """A consistent copy for the HTTP layer."""
        with self.lock:
            return {
                "id": self.id, "spec": self.spec, "status": self.status, "created_at": self.created_at,
                "completed_at": self.completed_at, "input_info": dict(self.input_info),
                "progress": (self.progress_done, self.progress_total), "measurements": dict(self.measurements),
                "timing": dict(self.timing), "output_digest": self.output_digest, "error": self.error,
                "frame_count": len(self.frames), "bytes_used": self.bytes_used,
            }  # fmt: skip
