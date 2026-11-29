"""The dependency audit: finds a planted advisory (positive control), stays quiet on clean input (negative
control), refuses to call an unverifiable run "clean", and treats its allow-list as something that can rot.

No test here touches the network: the OSV transport is replaced with a fake built from OSV's documented shapes.
The live run is recorded in docs/architecture.md section 16.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from .conftest import REPO_ROOT

spec = importlib.util.spec_from_file_location("audit_deps", REPO_ROOT / "tools" / "audit_deps.py")
assert spec is not None and spec.loader is not None
audit_deps = importlib.util.module_from_spec(spec)
sys.modules["audit_deps"] = audit_deps  # dataclasses resolve annotations through sys.modules
spec.loader.exec_module(audit_deps)

Package, Finding, AuditUnavailable = audit_deps.Package, audit_deps.Finding, audit_deps.AuditUnavailable
CONTROL_NAME = audit_deps.CONTROL[1]
TODAY = date(2026, 11, 16)


class FakeOsv:
    """Answers like api.osv.dev: `vulnerable` maps a package name to the advisory ids it should report."""

    def __init__(self, vulnerable: dict[str, list[str]], *, control: bool = True, pages: dict[str, list[str]] | None = None):
        self.vulnerable = {**vulnerable, **({CONTROL_NAME: ["GHSA-control"]} if control else {})}
        self.pages = pages or {}
        self.calls: list[tuple[str, Any]] = []

    def __call__(self, url: str, body: dict[str, Any] | None) -> dict[str, Any]:
        self.calls.append((url, body))
        if url.endswith("/querybatch"):
            assert body is not None
            return {"results": [self._result(q["package"]["name"]) for q in body["queries"]]}
        if url.endswith("/query"):
            assert body is not None
            return {"vulns": [{"id": i} for i in self.pages[body["package"]["name"]]]}
        identifier = url.rsplit("/", 1)[-1]
        return {
            "id": identifier, "aliases": [f"CVE-for-{identifier}"], "summary": f"summary of {identifier}",
            "affected": [
                {"package": {"name": "leftpad"}, "ranges": [{"events": [{"introduced": "0"}, {"fixed": "2.0.0"}]}]},
                {"package": {"name": "other"}, "ranges": [{"events": [{"fixed": "9.9.9"}]}]},
            ],
        }  # fmt: skip

    def _result(self, name: str) -> dict[str, Any]:
        ids = self.vulnerable.get(name)
        if not ids:
            return {}
        result: dict[str, Any] = {"vulns": [{"id": i} for i in ids]}
        if name in self.pages:
            result["next_page_token"] = "more"
        return result


CLEAN = [Package("PyPI", "fastapi", "1.0", "runtime"), Package("npm", "react", "19.0.0", "runtime")]
BAD = Package("npm", "leftpad", "1.0.0", "dev")


# Scenario [PKG-05] (docs/test-scenarios.md)
def test_a_planted_advisory_is_found_with_its_fix_and_clean_packages_are_not() -> None:
    osv = FakeOsv({"leftpad": ["GHSA-aaaa"]})
    findings = audit_deps.audit([*CLEAN, BAD], osv)
    assert findings == [
        Finding("npm", "leftpad", "1.0.0", "dev", "GHSA-aaaa", ("CVE-for-GHSA-aaaa",), "summary of GHSA-aaaa", ("2.0.0",))
    ]
    assert audit_deps.audit(CLEAN, FakeOsv({})) == []


# Scenario [PKG-05] (docs/test-scenarios.md)
def test_a_clean_answer_is_not_trusted_when_the_known_vulnerable_control_is_missed() -> None:
    with pytest.raises(AuditUnavailable, match="positive control"):
        audit_deps.audit(CLEAN, FakeOsv({}, control=False))


# Scenario [PKG-05] (docs/test-scenarios.md)
def test_a_malformed_or_short_batch_answer_is_an_error_not_a_pass() -> None:
    with pytest.raises(AuditUnavailable, match="does not match"):
        audit_deps.audit(CLEAN, lambda url, body: {"results": []})
    with pytest.raises(AuditUnavailable, match="does not match"):
        audit_deps.audit(CLEAN, lambda url, body: {})


def test_large_inputs_are_sent_in_bounded_batches() -> None:
    osv = FakeOsv({})
    many = [Package("npm", f"pkg-{i}", "1.0.0", "dev") for i in range(audit_deps.BATCH + 7)]
    assert audit_deps.audit(many, osv) == []
    sizes = [len(body["queries"]) for url, body in osv.calls if url.endswith("/querybatch")]
    assert sizes == [audit_deps.BATCH, 8]  # 507 packages plus the control


def test_extra_result_pages_are_followed_and_runaway_paging_is_refused() -> None:
    osv = FakeOsv({"leftpad": ["GHSA-aaaa"]}, pages={"leftpad": ["GHSA-bbbb"]})
    assert [f.id for f in audit_deps.audit([BAD], osv)] == ["GHSA-aaaa", "GHSA-bbbb"]

    def endless(url: str, body: dict[str, Any] | None) -> dict[str, Any]:
        if url.endswith("/querybatch"):
            assert body is not None
            return {"results": [{"vulns": [{"id": "X"}], "next_page_token": "t"} for _ in body["queries"]]}
        return {"vulns": [], "next_page_token": "t"}

    with pytest.raises(AuditUnavailable, match="too many result pages"):
        audit_deps.audit([BAD], endless)


def test_too_many_distinct_advisories_stop_the_run() -> None:
    osv = FakeOsv({"leftpad": [f"GHSA-{i}" for i in range(audit_deps.MAX_DETAIL_LOOKUPS + 1)]})
    with pytest.raises(AuditUnavailable, match="triage them directly"):
        audit_deps.audit([BAD], osv)


def finding(identifier: str = "GHSA-aaaa", package: str = "leftpad") -> Any:
    return Finding("npm", package, "1.0.0", "dev", identifier, ("CVE-2026-1",), "s", ())


def entry(identifier: str, package: str = "leftpad", expires: str = "2027-01-01") -> dict[str, str]:
    return {"id": identifier, "package": package, "reason": "not reachable: only used by the lint step", "expires": expires}


def test_allow_list_matches_by_id_or_alias_and_only_for_the_named_package() -> None:
    assert audit_deps.apply_allowlist([finding()], [entry("GHSA-aaaa")], TODAY) == ([], [])
    assert audit_deps.apply_allowlist([finding()], [entry("CVE-2026-1")], TODAY) == ([], [])
    remaining, problems = audit_deps.apply_allowlist([finding()], [entry("GHSA-aaaa", package="rightpad")], TODAY)
    assert remaining == [finding()]
    assert problems == ["allow-list entry GHSA-aaaa for rightpad matches nothing; remove it"]


# Scenario [PKG-05] (docs/test-scenarios.md)
def test_an_expired_entry_allows_nothing_and_a_stale_entry_is_reported() -> None:
    remaining, problems = audit_deps.apply_allowlist([finding()], [entry("GHSA-aaaa", expires="2026-11-15")], TODAY)
    assert (remaining, problems) == ([finding()], [])
    assert audit_deps.apply_allowlist([finding()], [entry("GHSA-aaaa", expires="2026-11-16")], TODAY) == ([], [])
    assert audit_deps.apply_allowlist([], [entry("GHSA-zzzz")], TODAY)[1] != []


@pytest.mark.parametrize(
    "content",
    [
        "[]",
        '{"schemaVersion": 2, "entries": []}',
        '{"schemaVersion": 1, "entries": [{"id": "X", "package": "p", "expires": "2027-01-01"}]}',
        '{"schemaVersion": 1, "entries": [{"id": "X", "package": "p", "expires": "2027-01-01", "reason": "ok"}]}',
        '{"schemaVersion": 1, "entries": ["X"]}',
    ],
)
def test_a_malformed_allow_list_or_an_unexplained_entry_is_refused(content: str, tmp_path: Path) -> None:
    path = tmp_path / "allow.json"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(AuditUnavailable):
        audit_deps.load_allowlist(path)


def test_a_bad_expiry_date_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "allow.json"
    path.write_text(json.dumps({"schemaVersion": 1, "entries": [entry("X", expires="soon")]}), encoding="utf-8")
    with pytest.raises(ValueError, match="Invalid isoformat"):
        audit_deps.load_allowlist(path)


def test_the_committed_allow_list_is_valid() -> None:
    assert isinstance(audit_deps.load_allowlist(audit_deps.ALLOWLIST), list)


def test_the_real_lock_files_are_read_with_scopes() -> None:
    python = audit_deps.python_packages(REPO_ROOT)
    scopes = {p.name: p.scope for p in python}
    assert scopes["fastapi"] == "runtime"
    assert scopes["pytest"] == "dev"
    assert scopes["setuptools"] == "build"
    assert all(p.ecosystem == "PyPI" and p.version for p in python)
    npm = {p.name: p.scope for p in audit_deps.npm_packages(REPO_ROOT)}
    assert npm["react"] == "runtime"
    assert npm["vitest"] == "dev"


def test_npm_lock_parsing_handles_nested_copies_links_and_the_root(tmp_path: Path) -> None:
    lock = {
        "packages": {
            "": {"name": "app", "version": "1.0.0"},
            "node_modules/a": {"version": "1.0.0"},
            "node_modules/@scope/b": {"version": "2.0.0", "dev": True},
            "node_modules/a/node_modules/c": {"version": "3.0.0", "devOptional": True},
            "node_modules/c": {"version": "3.0.0"},
            "node_modules/linked": {"link": True, "resolved": "packages/linked"},
            "node_modules/aliased": {"name": "real-name", "version": "4.0.0"},
            "packages/linked": {"name": "linked"},
        }
    }
    (tmp_path / "package-lock.json").write_text(json.dumps(lock), encoding="utf-8")
    found = {(p.name, p.version): p.scope for p in audit_deps.npm_packages(tmp_path)}
    assert found == {
        ("a", "1.0.0"): "runtime", ("@scope/b", "2.0.0"): "dev", ("c", "3.0.0"): "runtime", ("real-name", "4.0.0"): "runtime",
    }  # fmt: skip


def run_main(monkeypatch: pytest.MonkeyPatch, transport: Any, argv: list[str], tmp_path: Path) -> int:
    """Run main() against a fake OSV and an empty allow-list, so the committed exceptions cannot change the outcome."""
    empty = tmp_path / "empty-allowlist.json"
    empty.write_text('{"schemaVersion": 1, "entries": []}', encoding="utf-8")
    monkeypatch.setattr(audit_deps, "ALLOWLIST", empty)
    monkeypatch.setattr(audit_deps, "http_json", transport)
    return int(audit_deps.main(["audit_deps.py", *argv]))


# Scenario [PKG-05] (docs/test-scenarios.md)
def test_main_exits_0_when_clean_1_on_a_finding_and_2_when_it_could_not_run(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    assert run_main(monkeypatch, FakeOsv({}), [], tmp_path) == 0
    assert "0 finding(s)" in capsys.readouterr().out

    report = tmp_path / "audit.json"
    assert run_main(monkeypatch, FakeOsv({"fastapi": ["GHSA-aaaa"]}), ["--json", str(report)], tmp_path) == 1
    assert "fastapi==" in capsys.readouterr().out
    assert json.loads(report.read_text(encoding="utf-8"))["findings"][0]["id"] == "GHSA-aaaa"

    def offline(url: str, body: dict[str, Any] | None) -> dict[str, Any]:
        raise AuditUnavailable("request failed: URLError")

    assert run_main(monkeypatch, offline, [], tmp_path) == 2
    assert "could not run" in capsys.readouterr().err


class FakeResponse:
    def __init__(self, payload: bytes) -> None:
        self.payload = payload

    def __enter__(self) -> FakeResponse:
        return self

    def __exit__(self, *args: object) -> None:
        return None

    def read(self, amount: int) -> bytes:
        return self.payload[:amount]


@pytest.mark.parametrize(
    ("payload", "message"),
    [
        (b"x" * (audit_deps.MAX_RESPONSE_BYTES + 1), "larger than the allowed size"),
        (b"not json", "not JSON"),
        (b"[1, 2]", "not a JSON object"),
    ],
)
def test_http_responses_are_bounded_and_validated(monkeypatch: pytest.MonkeyPatch, payload: bytes, message: str) -> None:
    monkeypatch.setattr(audit_deps.urllib.request, "urlopen", lambda request, timeout: FakeResponse(payload))
    with pytest.raises(AuditUnavailable, match=message):
        audit_deps.http_json("https://api.osv.dev/v1/querybatch", {"queries": []})


def test_http_sends_json_and_network_errors_become_unavailable(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, Any] = {}

    def opener(request: Any, timeout: float) -> FakeResponse:
        seen.update(method=request.get_method(), body=request.data, timeout=timeout)
        return FakeResponse(b'{"results": []}')

    monkeypatch.setattr(audit_deps.urllib.request, "urlopen", opener)
    assert audit_deps.http_json("https://api.osv.dev/v1/querybatch", {"queries": []}) == {"results": []}
    assert seen == {"method": "POST", "body": b'{"queries": []}', "timeout": audit_deps.TIMEOUT_SECONDS}

    def broken(request: Any, timeout: float) -> FakeResponse:
        raise audit_deps.urllib.error.URLError("no route")

    monkeypatch.setattr(audit_deps.urllib.request, "urlopen", broken)
    with pytest.raises(AuditUnavailable, match="request failed: URLError"):
        audit_deps.http_json("https://api.osv.dev/v1/vulns/X", None)
