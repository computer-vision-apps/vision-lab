"""Structured logs: one JSON object per line, correlation IDs, nothing sensitive, configured from the environment."""

from __future__ import annotations

import io
import json
import logging
import sys
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from vision_lab import cli
from vision_lab.config import load_settings
from vision_lab.errors import ConfigError
from vision_lab.logging_setup import MAX_STACK_CHARS, OWNED, JsonFormatter, configure_logging


def render(message: str, *args: object, level: int = logging.INFO, **extra: object) -> dict[str, Any]:
    record = logging.LogRecord("vision_lab.test", level, __file__, 1, message, args, None)
    for name, value in extra.items():
        setattr(record, name, value)
    line = JsonFormatter().format(record)
    assert "\n" not in line, "one record is exactly one line"
    return json.loads(line)  # type: ignore[no-any-return]


# Scenario [OPS-03] (docs/test-scenarios.md)
def test_a_record_becomes_one_json_line_with_the_standard_fields() -> None:
    entry = render("hello %s", "world", level=logging.WARNING)
    assert entry["level"] == "WARNING" and entry["logger"] == "vision_lab.test" and entry["message"] == "hello world"
    assert entry["ts"].endswith("Z") and "T" in entry["ts"]


# Scenario [OPS-03] (docs/test-scenarios.md)
def test_only_known_fields_are_copied_from_a_record_so_nothing_sensitive_can_slip_in() -> None:
    entry = render("x", correlation_id="abc12345", method="GET", path="/api/v1/samples", status=200, duration_ms=1.5,
                   cookie="vl_session=topsecret", authorization="Bearer hunter2", body=b"raw upload bytes")  # fmt: skip
    assert entry["correlation_id"] == "abc12345" and entry["status"] == 200 and entry["duration_ms"] == 1.5
    assert not {"cookie", "authorization", "body"} & set(entry)
    assert "topsecret" not in json.dumps(entry) and "hunter2" not in json.dumps(entry)


# Scenario [OPS-03] (docs/test-scenarios.md)
def test_line_breaks_and_quotes_in_a_message_cannot_forge_a_second_log_line() -> None:
    entry = render('line one\n{"level": "CRITICAL", "message": "forged"}')
    assert entry["level"] == "INFO"
    assert entry["message"].startswith("line one\n")


# Scenario [OPS-03] (docs/test-scenarios.md)
def test_an_exception_adds_its_type_and_a_bounded_stack() -> None:
    try:
        raise ValueError("boom " + "x" * (MAX_STACK_CHARS * 2))
    except ValueError:
        record = logging.LogRecord("vision_lab.test", logging.ERROR, __file__, 1, "failed", (), sys.exc_info())
    entry = json.loads(JsonFormatter().format(record))
    assert entry["exc_type"] == "ValueError"
    assert len(entry["stack"]) <= MAX_STACK_CHARS + 20
    assert entry["stack"].endswith("[truncated]")


# Scenario [OPS-03] (docs/test-scenarios.md)
def test_requests_are_logged_with_method_path_status_duration_and_the_correlation_id(client: TestClient) -> None:
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(JsonFormatter())
    logger = logging.getLogger("vision_lab.http")
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    try:
        response = client.get("/api/v1/samples?token=hunter2", headers={"Cookie": "vl_session=topsecret"})
    finally:
        logger.removeHandler(handler)
    entry = json.loads(stream.getvalue().strip().splitlines()[-1])
    assert (entry["method"], entry["path"], entry["status"]) == ("GET", "/api/v1/samples", 200)
    assert entry["correlation_id"] == response.headers["x-request-id"]
    assert isinstance(entry["duration_ms"], float) and entry["duration_ms"] >= 0
    assert "hunter2" not in stream.getvalue() and "topsecret" not in stream.getvalue()


@pytest.fixture
def clean_root_logger() -> Any:
    root = logging.getLogger()
    before, level = list(root.handlers), root.level
    yield root
    root.handlers[:] = before
    root.setLevel(level)


# Scenario [OPS-03] (docs/test-scenarios.md)
def test_configure_logging_installs_one_handler_in_the_chosen_format(clean_root_logger: logging.Logger) -> None:
    foreign = logging.NullHandler()  # someone else's handler (a host application, a test runner) must survive
    clean_root_logger.addHandler(foreign)

    def ours() -> list[logging.Handler]:
        return [h for h in clean_root_logger.handlers if getattr(h, OWNED, False)]

    configure_logging("json", "WARNING")
    assert len(ours()) == 1 and isinstance(ours()[0].formatter, JsonFormatter)
    assert clean_root_logger.level == logging.WARNING
    configure_logging("text", "DEBUG")
    assert len(ours()) == 1, "configuring twice must not duplicate every line"
    assert not isinstance(ours()[0].formatter, JsonFormatter)
    assert clean_root_logger.level == logging.DEBUG
    assert foreign in clean_root_logger.handlers


# Scenario [OPS-03] (docs/test-scenarios.md)
def test_log_settings_come_from_the_environment_and_are_validated(tmp_path: Path) -> None:
    default = load_settings({}, tmp_path)
    assert (default.log_format, default.log_level) == ("text", "INFO")
    chosen = load_settings({"VISION_LAB_LOG_FORMAT": "json", "VISION_LAB_LOG_LEVEL": "debug"}, tmp_path)
    assert (chosen.log_format, chosen.log_level) == ("json", "DEBUG")
    for name, value in (("LOG_FORMAT", "xml"), ("LOG_FORMAT", ""), ("LOG_LEVEL", "LOUD"), ("LOG_LEVEL", "")):
        with pytest.raises(ConfigError, match=f"VISION_LAB_{name}"):
            load_settings({f"VISION_LAB_{name}": value}, tmp_path)


# Scenario [OPS-03] (docs/test-scenarios.md)
def test_serving_configures_logging_from_the_settings_and_leaves_uvicorn_to_it(
    monkeypatch: pytest.MonkeyPatch, clean_root_logger: logging.Logger
) -> None:
    calls: dict[str, Any] = {}
    monkeypatch.setattr(cli.uvicorn, "run", lambda app, **kwargs: calls.update(kwargs))
    monkeypatch.setenv("VISION_LAB_LOG_FORMAT", "json")
    for name in ("VISION_LAB_HOST", "VISION_LAB_PORT", "VISION_LAB_BIND_SCOPE"):
        monkeypatch.delenv(name, raising=False)
    assert cli.main(["serve"]) == 0
    installed = [h for h in clean_root_logger.handlers if getattr(h, OWNED, False)]
    assert len(installed) == 1 and isinstance(installed[0].formatter, JsonFormatter)
    assert calls["log_config"] is None, "uvicorn's own log formatting would bypass the JSON format"
