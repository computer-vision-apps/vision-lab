"""The web app's text and the backend's codes/catalog must stay in step."""

from __future__ import annotations

import re
import subprocess
import sys

from vision_lab.errors import PARAM_REASONS, RESOURCE_WHATS, ErrorCode

from .conftest import REPO_ROOT

SRC = REPO_ROOT / "backend" / "src" / "vision_lab"


# Scenario [PKG-07] (docs/test-scenarios.md)
def test_catalog_fixture_matches_the_running_backend() -> None:
    """tests/fixtures/catalog.json feeds the frontend content tests; regenerate it when this fails."""
    result = subprocess.run(
        [sys.executable, str(REPO_ROOT / "tools" / "dump_catalog.py"), "--check"],
        cwd=REPO_ROOT, capture_output=True, text=True, check=False, timeout=120,
    )  # fmt: skip
    assert result.returncode == 0, "stale fixture: run `python tools/dump_catalog.py` and commit the result"


# Scenario [SEC-12] (docs/test-scenarios.md)
def test_error_param_values_used_in_code_are_all_declared() -> None:
    text = "\n".join(path.read_text(encoding="utf-8") for path in SRC.rglob("*.py"))
    reasons = set(re.findall(r'reason="(\w+)"', text)) | set(re.findall(r'_bad\([^,]+,\s*"(\w+)"\)', text))
    whats = set(re.findall(r'what="(\w+)"', text))
    assert reasons <= set(PARAM_REASONS), reasons - set(PARAM_REASONS)
    assert whats <= set(RESOURCE_WHATS), whats - set(RESOURCE_WHATS)
    assert set(PARAM_REASONS) - reasons <= set(), "a declared reason is never raised"


# Scenario [SEC-12] (docs/test-scenarios.md)
def test_every_error_code_has_an_http_status_and_a_unique_value() -> None:
    from vision_lab.errors import HTTP_STATUS

    assert set(HTTP_STATUS) == set(ErrorCode)
    assert len({c.value for c in ErrorCode}) == len(ErrorCode)
    assert all(400 <= status < 600 for status in HTTP_STATUS.values())
