"""A server that is killed (power loss, crash, Task Manager, a test runner) cannot run its shutdown cleanup.

Each store folder therefore carries an owner marker, and the next server start removes folders whose owner is gone.
Negative controls matter as much as the positive one here, because this code deletes directories.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import psutil
import pytest

from vision_lab.service import scratch
from vision_lab.service.scratch import OWNER_FILE, sweep_stale, write_owner


def make_store(parent: Path, name: str, owner: dict[str, object] | str | None) -> Path:
    folder = parent / name
    (folder / "session" / "experiment").mkdir(parents=True)
    (folder / "session" / "experiment" / "output.png").write_bytes(b"x")
    if isinstance(owner, dict):
        (folder / OWNER_FILE).write_text(json.dumps(owner), encoding="utf-8")
    elif isinstance(owner, str):
        (folder / OWNER_FILE).write_text(owner, encoding="utf-8")
    return folder


def finished_process_pid() -> int:
    """The pid of a process that has run and exited, so no process owns it now."""
    child = subprocess.run([sys.executable, "-c", "import os; print(os.getpid())"], capture_output=True, text=True, check=True)
    return int(child.stdout)


def alive_owner() -> dict[str, object]:
    return {"pid": os.getpid(), "startedAt": psutil.Process().create_time()}


# Scenario [STO-05] (docs/test-scenarios.md)
def test_a_folder_whose_owner_has_exited_is_removed_with_everything_in_it(tmp_path: Path) -> None:
    dead = make_store(tmp_path, "vision-lab-abcd1234", {"pid": finished_process_pid(), "startedAt": 1.0})
    assert sweep_stale(tmp_path) == ["vision-lab-abcd1234"]
    assert not dead.exists()


# Scenario [STO-05] (docs/test-scenarios.md)
def test_a_folder_owned_by_a_running_process_is_kept(tmp_path: Path) -> None:
    mine = make_store(tmp_path, "vision-lab-abcd1234", alive_owner())
    assert sweep_stale(tmp_path) == []
    assert (mine / "session" / "experiment" / "output.png").is_file()


# Scenario [STO-05] (docs/test-scenarios.md)
def test_a_reused_process_id_does_not_keep_a_dead_owners_folder_alive(tmp_path: Path) -> None:
    """The pid exists (it is this very test process) but it started at a different time, so it is not the owner."""
    stale = make_store(tmp_path, "vision-lab-abcd1234", {"pid": os.getpid(), "startedAt": psutil.Process().create_time() - 3600})
    assert sweep_stale(tmp_path) == ["vision-lab-abcd1234"]
    assert not stale.exists()


# Scenario [STO-06] (docs/test-scenarios.md)
@pytest.mark.parametrize(
    "owner",
    [None, "not json", "[]", '{"pid": "x", "startedAt": 1}', '{"pid": 1}', '{"pid": true, "startedAt": 1}', '{"pid": -4, "startedAt": 1}'],
)
def test_a_folder_without_a_readable_marker_is_never_touched(owner: str | None, tmp_path: Path) -> None:
    """No marker means it is not provably ours (or an older version's): leave it for a human."""
    folder = make_store(tmp_path, "vision-lab-abcd1234", owner)
    assert sweep_stale(tmp_path) == []
    assert (folder / "session").is_dir()


# Scenario [STO-06] (docs/test-scenarios.md)
@pytest.mark.parametrize("name", ["vision-lab-run-abcd1234", "vision-lab-abcd123", "vision-lab-abcd12345", "other-abcd1234", "vision-lab-abc.1234"])
def test_only_folders_with_this_applications_exact_name_pattern_are_considered(name: str, tmp_path: Path) -> None:
    folder = make_store(tmp_path, name, {"pid": finished_process_pid(), "startedAt": 1.0})
    assert sweep_stale(tmp_path) == []
    assert folder.exists()


# Scenario [STO-06] (docs/test-scenarios.md)
def test_the_random_part_may_contain_underscores_as_tempfile_makes_them(tmp_path: Path) -> None:
    make_store(tmp_path, "vision-lab-_vhg2eu6", {"pid": finished_process_pid(), "startedAt": 1.0})
    assert sweep_stale(tmp_path) == ["vision-lab-_vhg2eu6"]


# Scenario [STO-06] (docs/test-scenarios.md)
def test_plain_files_with_a_matching_name_are_left_alone(tmp_path: Path) -> None:
    file = tmp_path / "vision-lab-abcd1234"
    file.write_text("a file, not a store", encoding="utf-8")
    assert sweep_stale(tmp_path) == []
    assert file.read_text(encoding="utf-8") == "a file, not a store"


# Scenario [STO-06] (docs/test-scenarios.md)
def test_a_link_with_a_matching_name_is_not_followed_and_its_target_survives(tmp_path: Path) -> None:
    target = make_store(tmp_path / "elsewhere", "precious", {"pid": finished_process_pid(), "startedAt": 1.0})
    link = tmp_path / "vision-lab-abcd1234"
    try:
        link.symlink_to(target, target_is_directory=True)
    except OSError:
        pytest.skip("this account may not create symbolic links")
    assert sweep_stale(tmp_path) == []
    assert (target / "session" / "experiment" / "output.png").is_file()


# Scenario [STO-06] (docs/test-scenarios.md)
@pytest.mark.skipif(os.name != "nt", reason="junctions are a Windows feature")
def test_a_junction_with_a_matching_name_is_not_followed_and_its_target_survives(tmp_path: Path) -> None:
    """Unlike symbolic links, junctions need no privilege, so this guard is exercised on every Windows machine."""
    target = make_store(tmp_path / "elsewhere", "precious", {"pid": finished_process_pid(), "startedAt": 1.0})
    junction = tmp_path / "vision-lab-abcd1234"
    subprocess.run(["cmd", "/c", "mklink", "/J", str(junction), str(target)], check=True, capture_output=True)
    try:
        assert junction.is_junction()
        assert sweep_stale(tmp_path) == []
        assert (target / "session" / "experiment" / "output.png").is_file()
    finally:
        os.rmdir(junction)  # removes the link itself, never the target


# Scenario [STO-06] (docs/test-scenarios.md)
def test_one_unremovable_folder_does_not_stop_the_sweep(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    first = make_store(tmp_path, "vision-lab-aaaaaaaa", {"pid": finished_process_pid(), "startedAt": 1.0})
    second = make_store(tmp_path, "vision-lab-bbbbbbbb", {"pid": finished_process_pid(), "startedAt": 1.0})
    real = scratch.shutil.rmtree

    def stubborn(path: Path, *args: object, **kwargs: object) -> None:
        if Path(path).name == "vision-lab-aaaaaaaa":
            raise PermissionError("still open")
        real(path, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(scratch.shutil, "rmtree", stubborn)
    assert sweep_stale(tmp_path) == ["vision-lab-bbbbbbbb"]
    assert first.exists() and not second.exists()


# Scenario [STO-06] (docs/test-scenarios.md)
def test_an_oversized_marker_is_not_read_and_its_folder_is_kept(tmp_path: Path) -> None:
    padding = " " * (scratch.MAX_MARKER_BYTES + 1)
    folder = make_store(tmp_path, "vision-lab-abcd1234", '{"pid": 999999, "startedAt": 1}' + padding)
    assert sweep_stale(tmp_path) == []
    assert folder.exists()


# Scenario [STO-06] (docs/test-scenarios.md)
def test_a_folder_that_resolves_outside_the_temp_folder_is_never_removed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Any redirection the link checks do not recognise (a mount point, say) is caught by resolving the path."""
    folder = make_store(tmp_path, "vision-lab-abcd1234", {"pid": finished_process_pid(), "startedAt": 1.0})
    elsewhere = tmp_path / "elsewhere"
    real_resolve = Path.resolve

    def redirected(self: Path, strict: bool = False) -> Path:
        return elsewhere / self.name if self.name == "vision-lab-abcd1234" else real_resolve(self, strict=strict)

    monkeypatch.setattr(Path, "resolve", redirected)
    assert sweep_stale(tmp_path) == []
    assert folder.exists()


# Scenario [STO-06] (docs/test-scenarios.md)
def test_a_missing_temp_folder_is_not_an_error(tmp_path: Path) -> None:
    assert sweep_stale(tmp_path / "does-not-exist") == []


# Scenario [STO-05] (docs/test-scenarios.md)
def test_write_owner_records_this_process_and_replaces_atomically(tmp_path: Path) -> None:
    write_owner(tmp_path)
    marker = json.loads((tmp_path / OWNER_FILE).read_text(encoding="utf-8"))
    assert marker["pid"] == os.getpid()
    assert abs(marker["startedAt"] - psutil.Process().create_time()) < 0.01
    assert not list(tmp_path.glob("*.tmp"))


# Scenario [STO-05] (docs/test-scenarios.md)
def test_starting_the_server_sweeps_dead_stores_keeps_live_ones_and_marks_its_own(make_client, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    dead = make_store(tmp_path, "vision-lab-deadbeef", {"pid": finished_process_pid(), "startedAt": 1.0})
    live = make_store(tmp_path, "vision-lab-cafe1234", alive_owner())
    unmarked = make_store(tmp_path, "vision-lab-feedf00d", None)
    client = make_client()
    assert not dead.exists()
    assert live.exists() and unmarked.exists()
    own = client.app.state.lab.store._root
    assert own.parent == tmp_path.resolve() and (own / OWNER_FILE).is_file()
    client.__exit__(None, None, None)
    assert not own.exists(), "a graceful shutdown still removes its own folder"
    client.__enter__()
