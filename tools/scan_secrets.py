"""Scan the working tree for credentials. Reports path, line and rule id only: never the matched value.

    python tools/scan_secrets.py [directory]      (exit 1 when anything is found)

A small, dependency-free pattern scanner. It is not a certification: it only finds what its rules describe,
and it is checked against synthetic positive and negative controls in backend/tests/test_scan_secrets.py.
"""

from __future__ import annotations

import re
import sys
from collections.abc import Iterator
from pathlib import Path

RULES: dict[str, re.Pattern[str]] = {
    "private-key": re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP |ENCRYPTED )?PRIVATE KEY-----"),
    "aws-access-key-id": re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
    "github-token": re.compile(r"\bgh[pousr]_[A-Za-z0-9]{36,}\b"),
    "slack-token": re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}"),
    "google-api-key": re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b"),
    "stripe-live-key": re.compile(r"\b(?:sk|rk)_live_[0-9A-Za-z]{16,}\b"),
    "jwt": re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}"),
    "credential-assignment": re.compile(
        r"(?i)\b(?:password|passwd|secret|api[_-]?key|access[_-]?token)\b\s*[:=]\s*[\"'][^\"'\s]{8,}[\"']"
    ),
    "url-credentials": re.compile(r"\b[a-z][a-z0-9+.-]*://[^/\s:@\"']+:[^/\s:@\"']{3,}@"),
}
SKIP_DIRS = {
    ".git",
    "node_modules",
    ".venv",
    "dist",
    "coverage",
    "htmlcov",
    "test-results",
    "playwright-report",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
}
SKIP_SUFFIXES = {".png", ".jpg", ".jpeg", ".mp4", ".webm", ".ico", ".pyc"}
MAX_BYTES = 2 * 1024 * 1024


def files(root: Path) -> Iterator[Path]:
    for path in sorted(root.rglob("*")):
        if any(part in SKIP_DIRS for part in path.relative_to(root).parts):
            continue
        if path.is_file() and path.suffix.lower() not in SKIP_SUFFIXES and path.stat().st_size <= MAX_BYTES:
            yield path


def scan(root: Path) -> list[tuple[str, int, str]]:
    """Return (relative path, line number, rule id) for every match."""
    findings = []
    for path in files(root):
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue  # binary or non-UTF-8 content is outside this scanner's scope
        for number, line in enumerate(text.splitlines(), start=1):
            findings.extend(
                (path.relative_to(root).as_posix(), number, rule) for rule, rx in RULES.items() if rx.search(line)
            )
    return findings


def main(argv: list[str]) -> int:
    root = Path(argv[1]) if len(argv) > 1 else Path(__file__).resolve().parent.parent
    findings = scan(root)
    for path, line, rule in findings:
        print(f"{path}:{line}: {rule}")
    print(f"scanned {sum(1 for _ in files(root))} files with {len(RULES)} rules: {len(findings)} finding(s)")
    return 1 if findings else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
