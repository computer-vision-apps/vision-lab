"""`.env.example` is documentation, so it can drift from the code. These tests pin it to what the loader really does."""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping
from pathlib import Path

from vision_lab.config import PREFIX, load_settings

from .conftest import REPO_ROOT

ENV_EXAMPLE = REPO_ROOT / ".env.example"
# `NAME=value` sets a documented default; `# NAME=value` documents an optional variable that has no default value.
_ASSIGNMENT = re.compile(rf"^(?P<optional>#\s*)?(?P<name>{PREFIX}[A-Z0-9_]+)=(?P<value>.*)$")


def documented() -> tuple[dict[str, str], set[str]]:
    """Return (variables the file sets, every variable name the file mentions as an assignment)."""
    active: dict[str, str] = {}
    names: set[str] = set()
    for line in ENV_EXAMPLE.read_text(encoding="utf-8").splitlines():
        match = _ASSIGNMENT.match(line.strip())
        if match is None:
            continue
        assert match["name"] not in names, f"{match['name']} is documented twice"
        names.add(match["name"])
        if not match["optional"]:
            active[match["name"]] = match["value"]
    return active, names


class RecordingEnv(Mapping[str, str]):
    """An empty environment that remembers every variable name the loader asked for."""

    def __init__(self) -> None:
        self.asked: set[str] = set()

    def __getitem__(self, key: str) -> str:
        self.asked.add(key)
        raise KeyError(key)

    def __iter__(self) -> Iterator[str]:
        return iter(())

    def __len__(self) -> int:
        return 0


# Scenario [PKG-06] (docs/test-scenarios.md)
def test_the_file_documents_exactly_the_variables_the_loader_reads(tmp_path: Path) -> None:
    env = RecordingEnv()
    load_settings(env, tmp_path)
    _, names = documented()
    assert names == env.asked, "update .env.example and the README table together with config.py"


# Scenario [PKG-06] (docs/test-scenarios.md)
def test_every_documented_value_is_the_real_default(tmp_path: Path) -> None:
    active, _ = documented()
    assert active, "the example file must set the defaults it documents"
    assert load_settings(active, tmp_path) == load_settings({}, tmp_path)


# Scenario [PKG-06] (docs/test-scenarios.md)
def test_the_file_says_it_is_not_read() -> None:
    # Rulebook section 5: say whether `.env` is read. A reader who copies this file must learn it has no effect.
    assert "does NOT read a .env file" in ENV_EXAMPLE.read_text(encoding="utf-8")
