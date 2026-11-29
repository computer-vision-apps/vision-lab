"""The secret scanner finds planted synthetic secrets (positive controls), ignores look-alikes (negative
controls), never prints the matched value, and reports the real repository clean."""

from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

from .conftest import REPO_ROOT

SCANNER = REPO_ROOT / "tools" / "scan_secrets.py"
spec = importlib.util.spec_from_file_location("scan_secrets", SCANNER)
assert spec is not None and spec.loader is not None
scan_secrets = importlib.util.module_from_spec(spec)
spec.loader.exec_module(scan_secrets)

# Assembled at run time so this file itself never contains a matching string.
POSITIVE = {
    "aws-access-key-id": "id = " + "AKIA" + "Q" * 16,
    "github-token": "token: " + "ghp_" + "a1" * 20,
    "slack-token": "xox" + "b-" + "1234567890-abcdef",
    "google-api-key": "AIza" + "B" * 35,
    "stripe-live-key": "sk" + "_live_" + "c" * 24,
    "jwt": "eyJ" + "a" * 12 + ".eyJ" + "b" * 12 + "." + "c" * 12,
    "credential-assignment": "pass" + 'word = "' + "hunter2hunter2" + '"',
    "url-credentials": "postgres://admin:" + "s3cret" + "@db.local/x",
    "private-key": "-----BEGIN " + "PRIVATE KEY-----",
}
NEGATIVE = [
    "AKIA_short",  # too short to be an access key id
    'password = ""',  # empty
    "password: ${{ secrets.DB }}",  # a reference, not a value
    "https://example.com/path?user=a",  # no credentials in the URL
    "ghp_tooShort",
    "token_count = 12345678",
]


@pytest.fixture
def planted(tmp_path: Path) -> Path:
    for rule, line in POSITIVE.items():
        (tmp_path / f"{rule}.txt").write_text(f"before\n{line}\nafter\n", encoding="utf-8")
    (tmp_path / "clean.txt").write_text("\n".join(NEGATIVE), encoding="utf-8")
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules" / "ignored.txt").write_text(POSITIVE["aws-access-key-id"], encoding="utf-8")
    (tmp_path / "picture.png").write_bytes(POSITIVE["jwt"].encode())
    return tmp_path


# Scenario [SEC-10] (docs/test-scenarios.md)
def test_every_rule_fires_on_its_positive_control_and_nowhere_else(planted: Path) -> None:
    findings = scan_secrets.scan(planted)
    assert sorted((path, line, rule) for path, line, rule in findings) == sorted(
        (f"{rule}.txt", 2, rule) for rule in POSITIVE
    )


# Scenario [SEC-10] (docs/test-scenarios.md)
def test_negative_controls_and_skipped_locations_stay_quiet(planted: Path) -> None:
    for rule in POSITIVE:
        (planted / f"{rule}.txt").unlink()
    assert scan_secrets.scan(planted) == []


# Scenario [SEC-10] (docs/test-scenarios.md)
def test_output_names_the_rule_but_never_the_secret(planted: Path) -> None:
    result = subprocess.run(
        [sys.executable, str(SCANNER), str(planted)], capture_output=True, text=True, check=False, timeout=60
    )
    assert result.returncode == 1
    assert "aws-access-key-id.txt:2: aws-access-key-id" in result.stdout
    assert all(secret.split()[-1] not in result.stdout for secret in POSITIVE.values())


# Scenario [SEC-10] (docs/test-scenarios.md)
def test_the_repository_itself_is_clean() -> None:
    assert scan_secrets.scan(REPO_ROOT) == []
