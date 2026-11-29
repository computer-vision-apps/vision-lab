"""Logging configuration: readable text for a person at a terminal, one JSON object per line for a log collector.

The JSON formatter copies only a fixed list of fields from a record. Anything else attached to a record (a cookie, a
header, request bytes) is dropped rather than printed, so a careless `extra=` can never put a secret in the logs.
"""

from __future__ import annotations

import json
import logging
import sys
import traceback
from datetime import UTC, datetime
from typing import Literal, override

LogFormat = Literal["text", "json"]
LOG_FORMATS: tuple[LogFormat, ...] = ("text", "json")
LOG_LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")
TEXT_FORMAT = "%(asctime)s %(levelname)s %(name)s %(message)s"
MAX_STACK_CHARS = 4000
# The only extra attributes that may appear in a JSON log line.
FIELDS = ("correlation_id", "method", "path", "status", "duration_ms", "experiment")


class JsonFormatter(logging.Formatter):
    @override
    def format(self, record: logging.LogRecord) -> str:
        entry: dict[str, object] = {
            "ts": datetime.fromtimestamp(record.created, UTC).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z",
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        for field in FIELDS:
            if hasattr(record, field):
                entry[field] = getattr(record, field)
        if record.exc_info and record.exc_info[0] is not None:
            entry["exc_type"] = record.exc_info[0].__name__
            stack = "".join(traceback.format_exception(*record.exc_info))
            entry["stack"] = stack if len(stack) <= MAX_STACK_CHARS else stack[:MAX_STACK_CHARS] + "\n[truncated]"
        return json.dumps(entry, ensure_ascii=False, default=str)


OWNED = "_vision_lab_handler"  # marks the handler this module installed, so it never removes anyone else's


def configure_logging(log_format: LogFormat, level: str) -> None:
    """Install one stderr handler in the chosen format. Safe to call again: it replaces only its own handler."""
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(JsonFormatter() if log_format == "json" else logging.Formatter(TEXT_FORMAT))
    setattr(handler, OWNED, True)
    root = logging.getLogger()
    root.handlers[:] = [existing for existing in root.handlers if not getattr(existing, OWNED, False)] + [handler]
    root.setLevel(level)
