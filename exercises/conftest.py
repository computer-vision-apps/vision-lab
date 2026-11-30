"""Exercise tests run only when asked for with `-m exercise`; anywhere else they are skipped, not failed."""

from __future__ import annotations

import pytest

ASKED = "exercise"


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    if ASKED in (config.getoption("-m") or ""):
        return
    skip = pytest.mark.skip(reason="exercises run only on request: python -m pytest exercises -m exercise")
    for item in items:
        if ASKED in item.keywords:
            item.add_marker(skip)
