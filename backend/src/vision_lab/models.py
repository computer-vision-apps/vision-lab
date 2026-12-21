"""Pretrained models for the neural-network lesson: where they are, whether they are intact, and loading them.

Weights are never committed. `models/register.json` (committed) lists each file with its download URL, SHA-256,
size and license; `tools/download_models.py` fetches the files and checks them. At run time the model folder is
`VISION_LAB_MODELS_DIR`, or `models/` in a source checkout. A file is hashed once, on first use, and refused if the
hash differs from the register. A missing or damaged file is a stable error code, so the lesson can say what to run.
"""

from __future__ import annotations

import hashlib
import json
import stat
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from vision_lab.assets import checkout_root
from vision_lab.errors import ErrorCode, LabError

REGISTER_FILE = "register.json"
SESSION_THREADS = 2  # each model may use two CPU threads; the worker pool bounds how many run at once


@dataclass(frozen=True)
class ModelEntry:
    id: str
    file: str
    sha256: str
    bytes: int
    input_size: int
    labels: str | None  # id of the register entry holding the label list, or a built-in list name


def register_path() -> Path:
    """The committed register: next to the package in a wheel, `models/register.json` in a checkout."""
    bundled = Path(__file__).resolve().parent / "_assets" / "models" / REGISTER_FILE
    if bundled.is_file():
        return bundled
    root = checkout_root()
    if root is None:
        raise LabError(ErrorCode.MODEL_MISSING, model="register")
    return root / "models" / REGISTER_FILE


def default_directory() -> Path | None:
    root = checkout_root()
    return None if root is None else root / "models"


def load_register(path: Path) -> dict[str, ModelEntry]:
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    entries = {}
    for item in data["models"]:
        entries[item["id"]] = ModelEntry(
            id=item["id"], file=item["file"], sha256=item["sha256"], bytes=int(item["bytes"]),
            input_size=int(item.get("inputSize", 0)), labels=item.get("labels"),
        )  # fmt: skip
    return entries


class ModelStore:
    """Thread-safe cache of verified files and loaded `onnxruntime` sessions."""

    def __init__(self, directory: Path | None, register: dict[str, ModelEntry]) -> None:
        self.directory = directory
        self.register = register
        self._verified: dict[str, tuple[int, int, int]] = {}
        self._sessions: dict[str, Any] = {}
        self._lock = threading.Lock()

    def path(self, model_id: str) -> Path:
        """The verified file of one register entry, or LabError(model_missing / model_corrupt)."""
        entry = self.register.get(model_id)
        if entry is None or self.directory is None:
            raise LabError(ErrorCode.MODEL_MISSING, model=model_id)
        path = self.directory / entry.file
        with self._lock:
            try:
                info = path.stat()
            except FileNotFoundError as error:
                raise LabError(ErrorCode.MODEL_MISSING, model=model_id) from error
            if not stat.S_ISREG(info.st_mode):
                raise LabError(ErrorCode.MODEL_MISSING, model=model_id)
            signature = (info.st_size, info.st_mtime_ns, info.st_ino)
            if self._verified.get(model_id) == signature:
                return path
            self._sessions.pop(model_id, None)
            if info.st_size != entry.bytes or _sha256(path) != entry.sha256:
                raise LabError(ErrorCode.MODEL_CORRUPT, model=model_id)
            self._verified[model_id] = signature
        return path

    def available(self, model_id: str) -> bool:
        try:
            self.path(model_id)
        except LabError:
            return False
        return True

    def labels(self, model_id: str) -> list[str]:
        try:
            return self.path(model_id).read_text(encoding="utf-8").splitlines()
        except FileNotFoundError as error:
            raise LabError(ErrorCode.MODEL_MISSING, model=model_id) from error

    def run(self, model_id: str, tensor: np.ndarray) -> np.ndarray:
        """One forward pass on the CPU. Returns the model's first output as float32."""
        session = self._session(model_id)
        name = session.get_inputs()[0].name
        return np.asarray(session.run(None, {name: tensor})[0], dtype=np.float32)

    def _session(self, model_id: str) -> Any:
        path = self.path(model_id)
        with self._lock:
            if model_id not in self._sessions:
                import onnxruntime

                options = onnxruntime.SessionOptions()
                options.intra_op_num_threads = SESSION_THREADS
                options.inter_op_num_threads = 1
                self._sessions[model_id] = onnxruntime.InferenceSession(
                    str(path), sess_options=options, providers=["CPUExecutionProvider"]
                )
            return self._sessions[model_id]


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


_STORE: ModelStore | None = None
_STORE_LOCK = threading.Lock()


def configure(directory: Path | None) -> ModelStore:
    """Point the lesson at a model folder (None: the checkout's `models/`). Called at start-up and by tests."""
    global _STORE
    try:
        register = load_register(register_path())
    except (OSError, ValueError, KeyError, LabError):
        register = {}
    with _STORE_LOCK:
        _STORE = ModelStore(directory if directory is not None else default_directory(), register)
        return _STORE


def store() -> ModelStore:
    with _STORE_LOCK:
        current = _STORE
    return current if current is not None else configure(None)
