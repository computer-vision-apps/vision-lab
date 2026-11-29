"""Run one operator on one file, synchronously, through the same pipeline the server uses.

The command line calls this. It builds a throwaway experiment store, so the limits, the atomic writes, the
measurements and the manifest are exactly the ones an HTTP experiment gets; nothing is re-implemented here.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from vision_lab.config import Limits, Settings
from vision_lab.errors import ErrorCode, LabError
from vision_lab.service.experiment import Experiment
from vision_lab.service.intake import checked_media, new_experiment, validated_request
from vision_lab.service.manifest import build_manifest
from vision_lab.service.pipelines import run_experiment
from vision_lab.service.store import ExperimentStore

MAX_INPUT_NAME = 120
FRAMES_FILE = "frames.json"
_OWN_FRAME = re.compile(r"frame-\d{4,}\.png")  # the only names this module writes into an output folder


@dataclass(frozen=True)
class LocalRequest:
    data: bytes
    input_name: str  # a file name for the manifest; never a path
    operator: str
    parameters: Mapping[str, object]
    repeats: int
    destination: Path  # a PNG file for a picture, a folder for a video
    overwrite: bool = False


def _atomic_write(target: Path, data: bytes) -> None:
    temporary = target.with_name(target.name + ".tmp")
    temporary.write_bytes(data)
    os.replace(temporary, target)


def _refuse_existing(destination: Path, *, overwrite: bool, is_folder: bool) -> None:
    """Never clobber the caller's files by accident, and never write a folder over a file or the reverse."""
    if not destination.exists():
        return
    wrong_type = destination.is_dir() != is_folder
    occupied = destination.is_dir() and any(destination.iterdir())
    if wrong_type or (not overwrite and (occupied or not is_folder)):
        raise LabError(ErrorCode.INVALID_REQUEST, field="out")


def _remove_previous_frames(destination: Path) -> None:
    """With --overwrite, drop frames from an earlier run so a shorter result is not mixed with an older one.

    Only files this module names itself are removed; anything else in the folder is left alone.
    """
    for entry in destination.iterdir():
        if entry.is_file() and (_OWN_FRAME.fullmatch(entry.name) or entry.name == FRAMES_FILE):
            entry.unlink()


def _export_frames(experiment: Experiment, destination: Path) -> list[Path]:
    destination.mkdir(parents=True, exist_ok=True)
    _remove_previous_frames(destination)
    written, table = [], []
    with experiment.lock:
        frames = list(experiment.frames)
    for position, frame in enumerate(frames):
        source = ExperimentStore.layer_path(experiment, "output", position, ".png")
        target = destination / f"frame-{position:04d}.png"
        _atomic_write(target, source.read_bytes())
        written.append(target)
        table.append(
            {"position": position, "index": frame.index, "timeSeconds": frame.time_seconds,
             "measurements": frame.measurements}
        )  # fmt: skip
    listing = destination / FRAMES_FILE
    _atomic_write(listing, (json.dumps(table, indent=2) + "\n").encode())
    return [*written, listing]


def _export(experiment: Experiment, destination: Path) -> list[Path]:
    if experiment.spec.kind == "video":
        return _export_frames(experiment, destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    _atomic_write(destination, ExperimentStore.layer_path(experiment, "output", None, ".png").read_bytes())
    return [destination]


def run_local(request: LocalRequest, limits: Limits) -> tuple[dict[str, Any], list[Path]]:
    """Validate, run and export. Returns (manifest, files written) or raises LabError with a stable code."""
    spec, parameters = validated_request(request.operator, request.parameters, request.repeats, limits)
    fmt = checked_media(request.data, spec, limits)
    _refuse_existing(request.destination, overwrite=request.overwrite, is_folder=spec.kind == "video")
    with tempfile.TemporaryDirectory(prefix="vision-lab-run-") as scratch:
        store = ExperimentStore(Path(scratch) / "store", Settings(limits=limits))
        try:
            session, _ = store.resolve_session(None)
            new = new_experiment(
                request.data, spec, parameters, repeats=request.repeats, source="file",
                name=request.input_name[:MAX_INPUT_NAME],
            )  # fmt: skip
            experiment = store.create(session, new)
            experiment.set_status("processing")
            run_experiment(experiment, request.data, fmt, store=store, limits=limits)
            experiment.set_status("completed")
            written = _export(experiment, request.destination)
            manifest = build_manifest(experiment.snapshot())
        finally:
            store.close()
    return manifest, written
