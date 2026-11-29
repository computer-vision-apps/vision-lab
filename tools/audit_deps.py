"""Check every pinned dependency against the OSV vulnerability database (https://osv.dev).

    python tools/audit_deps.py                 exit 0 clean, 1 findings, 2 the audit could not run
    python tools/audit_deps.py --json out.json also write the findings as JSON

What is checked: the exact versions in backend/requirements*.lock.txt (PyPI) and package-lock.json (npm),
development and build tools included, because they parse untrusted files and run servers too.
What leaves the machine: package names and versions only, to api.osv.dev over HTTPS. Nothing else.
What this is not: a certification. It finds published advisories for pinned packages. It does not cover
native libraries bundled inside wheels (OpenCV ships its own codecs) or the Python and Node runtimes.

Every run also asks about one package version with a published advisory. If OSV does not report it,
the run fails as "could not run" instead of passing silently (a scanner that finds nothing proves nothing).
Triaged exceptions live in tools/audit-allowlist.json with a reason and an expiry date; see CONTRIBUTING.md.
"""

from __future__ import annotations

import json
import re
import sys
import urllib.error
import urllib.request
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
OSV = "https://api.osv.dev/v1"
PYTHON_LOCKS = {
    "runtime": "backend/requirements.lock.txt",
    "dev": "backend/requirements-dev.lock.txt",
    "build": "backend/requirements-build.lock.txt",
}
ALLOWLIST = ROOT / "tools" / "audit-allowlist.json"
CONTROL = ("PyPI", "pyyaml", "5.3")  # known advisories (for example CVE-2020-14343); proves the query path works
BATCH = 500
MAX_RESPONSE_BYTES = 4 * 1024 * 1024
MAX_DETAIL_LOOKUPS = 200
MAX_PAGES = 20
MIN_REASON_CHARS = 20  # an allow-list reason has to actually explain the decision
TIMEOUT_SECONDS = 30
_PIN = re.compile(r"^(?P<name>[A-Za-z0-9][A-Za-z0-9._-]*)==(?P<version>[^\s;\\]+)")

Transport = Callable[[str, dict[str, Any] | None], dict[str, Any]]


class AuditUnavailable(Exception):
    """The audit could not produce a trustworthy answer (network, bad response, failed control)."""


@dataclass(frozen=True)
class Package:
    ecosystem: str  # "PyPI" or "npm"
    name: str
    version: str
    scope: str  # runtime, dev or build


@dataclass(frozen=True)
class Finding:
    ecosystem: str
    package: str
    version: str
    scope: str
    id: str
    aliases: tuple[str, ...]
    summary: str
    fixed: tuple[str, ...]


def http_json(url: str, body: dict[str, Any] | None) -> dict[str, Any]:
    """POST `body` as JSON (or GET when it is None) and return the decoded object, reading a bounded amount."""
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(  # ruff: ignore[suspicious-url-open-usage] - fixed https host, see OSV
        url, data=data, headers={"Content-Type": "application/json"}
    )
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:  # ruff: ignore[suspicious-url-open-usage]
            raw = response.read(MAX_RESPONSE_BYTES + 1)
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        raise AuditUnavailable(f"request failed: {type(error).__name__}") from error
    if len(raw) > MAX_RESPONSE_BYTES:
        raise AuditUnavailable("response larger than the allowed size")
    try:
        decoded = json.loads(raw)
    except ValueError as error:
        raise AuditUnavailable("response was not JSON") from error
    if not isinstance(decoded, dict):
        raise AuditUnavailable("response was not a JSON object")
    return decoded


def python_packages(root: Path) -> list[Package]:
    """Every pin in the three lock files. A package in several locks is reported under the first scope."""
    found: dict[tuple[str, str], Package] = {}
    for scope, relative in PYTHON_LOCKS.items():
        for line in (root / relative).read_text(encoding="utf-8").splitlines():
            match = _PIN.match(line)
            if match is not None:
                name = re.sub(r"[-_.]+", "-", match["name"]).lower()
                found.setdefault((name, match["version"]), Package("PyPI", name, match["version"], scope))
    return list(found.values())


def npm_packages(root: Path) -> list[Package]:
    """Every installed package in package-lock.json (lockfile version 2 or 3), nested copies included."""
    lock = json.loads((root / "package-lock.json").read_text(encoding="utf-8"))
    found: dict[tuple[str, str], Package] = {}
    for path, entry in lock.get("packages", {}).items():
        if not path or entry.get("link") or "version" not in entry:
            continue  # the root project, workspace links and entries without a version are not registry packages
        name = entry.get("name") or path.rsplit("node_modules/", 1)[-1]
        scope = "dev" if entry.get("dev") or entry.get("devOptional") else "runtime"
        key = (name, str(entry["version"]))
        if key not in found or scope == "runtime":
            found[key] = Package("npm", name, str(entry["version"]), scope)
    return list(found.values())


def _vulnerability_ids(package: Package, first: dict[str, Any], transport: Transport) -> list[str]:
    ids = [str(v["id"]) for v in first.get("vulns", [])]
    token = first.get("next_page_token")
    for _ in range(MAX_PAGES):
        if not token:
            return ids
        query = {"package": {"name": package.name, "ecosystem": package.ecosystem}, "version": package.version}
        page = transport(f"{OSV}/query", {**query, "page_token": token})
        ids.extend(str(v["id"]) for v in page.get("vulns", []))
        token = page.get("next_page_token")
    raise AuditUnavailable(f"too many result pages for {package.name}")


def query(packages: list[Package], transport: Transport) -> dict[Package, list[str]]:
    """Ask OSV about every package (in bounded batches). Returns only the packages that have advisories."""
    hits: dict[Package, list[str]] = {}
    for start in range(0, len(packages), BATCH):
        chunk = packages[start : start + BATCH]
        queries = [{"package": {"name": p.name, "ecosystem": p.ecosystem}, "version": p.version} for p in chunk]
        results = transport(f"{OSV}/querybatch", {"queries": queries}).get("results")
        if not isinstance(results, list) or len(results) != len(chunk):
            raise AuditUnavailable("the batch answer does not match the question")
        for package, result in zip(chunk, results, strict=True):
            ids = _vulnerability_ids(package, result or {}, transport)
            if ids:
                hits[package] = ids
    return hits


def _fixed_versions(detail: dict[str, Any], package: Package) -> tuple[str, ...]:
    fixed = []
    for affected in detail.get("affected", []):
        if str(affected.get("package", {}).get("name", "")).lower() != package.name.lower():
            continue
        for item in affected.get("ranges", []):
            fixed.extend(str(event["fixed"]) for event in item.get("events", []) if "fixed" in event)
    return tuple(dict.fromkeys(fixed))


def describe(hits: dict[Package, list[str]], transport: Transport) -> list[Finding]:
    details: dict[str, dict[str, Any]] = {}
    findings = []
    for package, ids in hits.items():
        for vulnerability_id in ids:
            if vulnerability_id not in details:
                if len(details) >= MAX_DETAIL_LOOKUPS:
                    raise AuditUnavailable("more advisories than this tool will look up; triage them directly")
                details[vulnerability_id] = transport(f"{OSV}/vulns/{vulnerability_id}", None)
            detail = details[vulnerability_id]
            findings.append(
                Finding(
                    package.ecosystem, package.name, package.version, package.scope, vulnerability_id,
                    tuple(str(a) for a in detail.get("aliases", [])),
                    str(detail.get("summary") or detail.get("details", ""))[:140].replace("\n", " "),
                    _fixed_versions(detail, package),
                )
            )  # fmt: skip
    return findings


def load_allowlist(path: Path) -> list[dict[str, str]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    entries = data.get("entries") if isinstance(data, dict) and data.get("schemaVersion") == 1 else None
    if not isinstance(entries, list):
        raise AuditUnavailable("audit-allowlist.json must be {schemaVersion: 1, entries: [...]}")
    for entry in entries:
        missing = {"id", "package", "reason", "expires"} - set(entry) if isinstance(entry, dict) else {"entry"}
        if missing or len(str(entry["reason"]).strip()) < MIN_REASON_CHARS:
            raise AuditUnavailable("every allow-list entry needs id, package, expires and a real reason")
        date.fromisoformat(str(entry["expires"]))
    return entries


def apply_allowlist(
    findings: Iterable[Finding], entries: list[dict[str, str]], today: date
) -> tuple[list[Finding], list[str]]:
    """Return (findings that still fail, problems with the allow-list itself). Expired entries allow nothing."""
    used: set[int] = set()
    remaining = []
    for finding in findings:
        names = {finding.id, *finding.aliases}
        match = next(
            (i for i, e in enumerate(entries) if e["id"] in names and e["package"].lower() == finding.package.lower()),
            None,
        )
        if match is None:
            remaining.append(finding)
            continue
        used.add(match)
        if date.fromisoformat(entries[match]["expires"]) < today:
            remaining.append(finding)
    problems = [
        f"allow-list entry {e['id']} for {e['package']} matches nothing; remove it"
        for i, e in enumerate(entries)
        if i not in used
    ]
    return remaining, problems


def audit(packages: list[Package], transport: Transport) -> list[Finding]:
    """Findings for `packages`. Raises AuditUnavailable unless the known-vulnerable control was detected."""
    control = Package(CONTROL[0], CONTROL[1], CONTROL[2], "control")
    hits = query([*packages, control], transport)
    if control not in hits:
        raise AuditUnavailable("the positive control was not detected, so a clean result cannot be trusted")
    del hits[control]
    return describe(hits, transport)


def report(findings: list[Finding], problems: list[str], counts: dict[str, int]) -> None:
    print(f"checked {counts['PyPI']} PyPI and {counts['npm']} npm packages against OSV; positive control detected")
    for f in sorted(findings, key=lambda f: (f.ecosystem, f.package, f.id)):
        fixed = ", ".join(f.fixed) or "no fixed version listed"
        print(f"  {f.ecosystem} {f.package}=={f.version} [{f.scope}] {f.id}: {f.summary} (fixed in: {fixed})")
    for problem in problems:
        print(f"  {problem}")
    print(f"{len(findings)} finding(s), {len(problems)} allow-list problem(s)")


def main(argv: list[str]) -> int:
    try:
        packages = python_packages(ROOT) + npm_packages(ROOT)
        entries = load_allowlist(ALLOWLIST)
        findings, problems = apply_allowlist(audit(packages, http_json), entries, date.today())
    except (AuditUnavailable, OSError, ValueError, KeyError) as error:
        print(f"dependency audit could not run: {error}", file=sys.stderr)
        return 2
    counts = {eco: sum(p.ecosystem == eco for p in packages) for eco in ("PyPI", "npm")}
    report(findings, problems, counts)
    if "--json" in argv:
        target = Path(argv[argv.index("--json") + 1])
        payload = {"checked": counts, "findings": [asdict(f) for f in findings], "allowlistProblems": problems}
        target.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8", newline="\n")
    return 1 if findings or problems else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
