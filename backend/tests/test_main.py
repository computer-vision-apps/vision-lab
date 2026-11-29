"""Starting the server: `python -m vision_lab`, `vision-lab` and `vision-lab serve` are the same entry point.

It refuses bad configuration before anything listens, and starts loopback-only with quiet headers.
"""

from __future__ import annotations

import subprocess
import sys
from typing import Any

import pytest

from vision_lab import __main__ as launcher
from vision_lab import cli

HOST_AND_PORT = ("VISION_LAB_HOST", "VISION_LAB_PORT", "VISION_LAB_BIND_SCOPE")


@pytest.fixture
def started(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """Replace uvicorn.run with a recorder and start from a clean environment."""
    calls: dict[str, Any] = {}
    monkeypatch.setattr(cli.uvicorn, "run", lambda app, **kwargs: calls.update(app=app, **kwargs))
    for name in HOST_AND_PORT:
        monkeypatch.delenv(name, raising=False)
    return calls


# Scenario [CLI-06] (docs/test-scenarios.md)
def test_the_module_entry_point_is_the_command_line() -> None:
    assert launcher.main is cli.main


# Scenario [CLI-05] (docs/test-scenarios.md)
def test_bad_configuration_exits_with_a_message_and_starts_nothing(
    started: dict[str, Any], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("VISION_LAB_HOST", "0.0.0.0")
    assert cli.main([]) == 2
    assert "configuration error: VISION_LAB_HOST must be a loopback address" in capsys.readouterr().err
    assert started == {}


# Scenario [SEC-09] (docs/test-scenarios.md)
@pytest.mark.parametrize("argv", [[], ["serve"]])
def test_good_configuration_serves_on_loopback(
    argv: list[str], started: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("VISION_LAB_PORT", "8123")
    assert cli.main(argv) == 0
    assert (started["host"], started["port"]) == ("127.0.0.1", 8123)
    assert started["server_header"] is False and started["access_log"] is False
    assert started["app"].title == "Vision Lab"


# Scenario [CLI-05] (docs/test-scenarios.md)
def test_serve_flags_replace_the_environment_for_one_run(
    started: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("VISION_LAB_PORT", "8123")
    assert cli.main(["serve", "--host", "localhost", "--port", "8456"]) == 0
    assert (started["host"], started["port"]) == ("localhost", 8456)


# Scenario [CLI-05] (docs/test-scenarios.md)
def test_serve_flags_are_validated_like_the_environment(
    started: dict[str, Any], capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli.main(["serve", "--host", "192.168.1.20"]) == 2
    assert "loopback" in capsys.readouterr().err
    assert started == {}


# Scenario [SEC-09] (docs/test-scenarios.md)
def test_container_scope_listens_on_all_interfaces_and_says_what_that_means(
    started: dict[str, Any], monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setenv("VISION_LAB_HOST", "0.0.0.0")
    monkeypatch.setenv("VISION_LAB_BIND_SCOPE", "container")
    with caplog.at_level("WARNING", logger="vision_lab"):
        assert cli.main(["serve"]) == 0
    assert started["host"] == "0.0.0.0"
    assert "published port is now the only network boundary" in caplog.text


# Scenario [SEC-09] (docs/test-scenarios.md)
def test_loopback_scope_logs_no_exposure_warning(
    started: dict[str, Any], caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level("WARNING", logger="vision_lab"):
        assert cli.main(["serve"]) == 0
    assert "network boundary" not in caplog.text


# Scenario [CLI-06] (docs/test-scenarios.md)
def test_python_dash_m_runs_the_same_command_line() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "vision_lab", "version"], capture_output=True, text=True, check=False, timeout=60
    )
    assert result.returncode == 0
    assert '"name": "vision-lab"' in result.stdout
