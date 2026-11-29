"""Scratch-folder ownership: remove what a killed server left behind.

A server that is killed (power loss, a crash, Task Manager, a test runner stopping it) never runs its shutdown cleanup,
so its experiment folder under the temp directory would stay forever. Each store folder therefore carries a marker
naming the process that owns it, and a starting server removes folders whose owner is gone.

This code deletes directories, so it is deliberately narrow: a folder is removed only if its name is exactly the one
this application's `mkdtemp` makes, it is a real directory (never a link), it holds a readable marker, and the process
named in the marker no longer exists (the process start time is compared too, so a reused process id does not keep a
dead owner's folder alive). Anything else is left for a human.
"""

from __future__ import annotations

import json
import os
import re
import shutil
from pathlib import Path

import psutil

STORE_PREFIX = "vision-lab-"
OWNER_FILE = ".owner.json"
_STORE_NAME = re.compile(rf"{re.escape(STORE_PREFIX)}[A-Za-z0-9_]{{8}}")
MAX_MARKER_BYTES = 1024
START_TIME_TOLERANCE_SECONDS = 1.0


def write_owner(root: Path) -> None:
    """Record this process as the owner of `root`, atomically."""
    marker = {"pid": os.getpid(), "startedAt": psutil.Process().create_time()}
    temporary = root / (OWNER_FILE + ".tmp")
    temporary.write_text(json.dumps(marker), encoding="utf-8")
    os.replace(temporary, root / OWNER_FILE)


def _read_owner(folder: Path) -> tuple[int, float] | None:
    try:
        marker_path = folder / OWNER_FILE
        if marker_path.stat().st_size > MAX_MARKER_BYTES:
            return None
        marker = json.loads(marker_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    pid, started = (marker.get("pid"), marker.get("startedAt")) if isinstance(marker, dict) else (None, None)
    if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0:
        return None
    if isinstance(started, bool) or not isinstance(started, int | float):
        return None
    return pid, float(started)


def _owner_is_running(pid: int, started: float) -> bool:
    try:
        return bool(abs(psutil.Process(pid).create_time() - started) < START_TIME_TOLERANCE_SECONDS)
    except psutil.Error:
        return False  # no such process (or it cannot be inspected and so cannot be shown to be the owner)


def sweep_stale(temp_root: Path) -> list[str]:
    """Remove store folders under `temp_root` whose owner has exited. Returns the names removed."""
    try:
        parent = temp_root.resolve(strict=True)
        entries = sorted(parent.iterdir())
    except OSError:
        return []
    removed = []
    for entry in entries:
        if not _STORE_NAME.fullmatch(entry.name) or entry.is_symlink() or entry.is_junction() or not entry.is_dir():
            continue
        owner = _read_owner(entry)
        if owner is None or _owner_is_running(*owner):
            continue
        if entry.resolve().parent != parent:  # any other redirection resolves somewhere else
            continue
        try:
            shutil.rmtree(entry)
        except OSError:
            continue  # in use or protected: try again at the next start
        removed.append(entry.name)
    return removed
