"""The three lock files and pyproject.toml must agree, and the runtime lock must not carry development tools.

    requirements.lock.txt        what a production install gets (runtime only)
    requirements-dev.lock.txt    runtime plus the test, lint and type tools
    requirements-build.lock.txt  the build backend, for building the wheel without network-resolved tools
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

import pytest

from .conftest import REPO_ROOT

BACKEND = REPO_ROOT / "backend"
_PIN = re.compile(r"^(?P<name>[A-Za-z0-9][A-Za-z0-9._-]*)==(?P<version>[^\s;\\]+)")
_HASH = re.compile(r"--hash=sha256:[0-9a-f]{64}\b")
LOCKS = ("requirements.lock.txt", "requirements-dev.lock.txt", "requirements-build.lock.txt")


def canonical(name: str) -> str:
    """PEP 503 normalisation, so `pydantic_core` and `pydantic-core` compare equal."""
    return re.sub(r"[-_.]+", "-", name).lower()


def read_lock(file_name: str) -> dict[str, tuple[str, int]]:
    """Return {package: (version, number of sha256 hashes listed for it)}."""
    pins: dict[str, tuple[str, int]] = {}
    current: str | None = None
    for line in (BACKEND / file_name).read_text(encoding="utf-8").splitlines():
        match = _PIN.match(line)
        if match is not None:
            current = canonical(match["name"])
            assert current not in pins, f"{current} is pinned twice in {file_name}"
            pins[current] = (match["version"], 0)
        if current is not None:
            version, hashes = pins[current]
            pins[current] = (version, hashes + len(_HASH.findall(line)))
    return pins


def project() -> dict[str, object]:
    with (BACKEND / "pyproject.toml").open("rb") as handle:
        return tomllib.load(handle)


def declared(requirements: list[str]) -> dict[str, str]:
    pins = {}
    for requirement in requirements:
        match = _PIN.match(requirement)
        assert match is not None, f"{requirement!r} must be an exact `name==version` pin"
        pins[canonical(match["name"])] = match["version"]
    return pins


def versions(file_name: str) -> dict[str, str]:
    return {name: version for name, (version, _) in read_lock(file_name).items()}


# Scenario [PKG-04] (docs/test-scenarios.md)
@pytest.mark.parametrize("file_name", LOCKS)
def test_every_pin_is_hash_locked_and_the_file_is_portable(file_name: str) -> None:
    pins = read_lock(file_name)
    assert pins, f"{file_name} pins nothing"
    assert [name for name, (_, hashes) in pins.items() if hashes == 0] == []
    text = (BACKEND / file_name).read_text(encoding="utf-8")
    assert "\r" not in text, "lock files use LF line endings"
    assert not re.search(r"[A-Za-z]:[\\/]|/Users/|/home/", text), "no machine paths in shared files"


# Scenario [PKG-04] (docs/test-scenarios.md)
def test_runtime_lock_covers_the_declared_dependencies_and_nothing_from_the_dev_set() -> None:
    data = project()["project"]
    assert isinstance(data, dict)
    runtime = versions("requirements.lock.txt")
    for name, version in declared(data["dependencies"]).items():
        assert runtime.get(name) == version, name
    dev_only = declared(data["optional-dependencies"]["dev"])
    assert sorted(set(dev_only) & set(runtime)) == [], "a production install must not ship test or lint tools"


# Scenario [PKG-04] (docs/test-scenarios.md)
def test_dev_lock_is_the_runtime_lock_plus_the_dev_tools() -> None:
    data = project()["project"]
    assert isinstance(data, dict)
    runtime, dev = versions("requirements.lock.txt"), versions("requirements-dev.lock.txt")
    assert {name: dev.get(name) for name in runtime} == runtime, "both locks must pin the same runtime versions"
    for name, version in declared(data["optional-dependencies"]["dev"]).items():
        assert dev.get(name) == version, name


# Scenario [PKG-04] (docs/test-scenarios.md)
def test_build_lock_pins_exactly_the_build_backend() -> None:
    build_system = project()["build-system"]
    assert isinstance(build_system, dict)
    assert versions("requirements-build.lock.txt") == declared(build_system["requires"])


# Scenario [PKG-04] (docs/test-scenarios.md)
def test_no_stale_single_lock_instructions_remain() -> None:
    """The install commands in the README, the contributor guide and CI must use the hashed locks."""
    for relative in ("README.md", "CONTRIBUTING.md", ".github/workflows/ci.yml"):
        text = Path(REPO_ROOT / relative).read_text(encoding="utf-8")
        for line in text.splitlines():
            if "pip install" in line and ".lock.txt" in line:
                assert "--require-hashes" in line, f"{relative}: {line.strip()}"
