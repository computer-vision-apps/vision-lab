"""Packaging tools and container files: the refusals that keep a bad package from being built or shipped.

These tests exercise the failure paths with synthetic folders and zip files. That a wheel really installs and runs
is proved by tools/verify_wheel.py (run by `check.mjs --package` and CI). That the image really builds and runs is
proved by tools/verify_container.sh, which needs a Docker engine and so is not part of this suite (run on 2026-11-23
in WSL2; the CI job that runs it has never run). The Dockerfile tests below are static policy checks and say nothing
about whether `docker build` succeeds; tests/unit/webStage.test.ts checks the one stage that broke the first build.
"""

from __future__ import annotations

import importlib.util
import re
import sys
import zipfile
from pathlib import Path
from types import ModuleType

import pytest

from .conftest import REPO_ROOT


def load_tool(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, REPO_ROOT / "tools" / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


build_package = load_tool("build_package")
BuildError = build_package.BuildError


@pytest.fixture
def tree(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A fake repository root with a fresh web build, samples and a content file."""
    (tmp_path / "public").mkdir()
    (tmp_path / "public" / build_package.CONTENT_FILE).write_text('{"v": 1}', encoding="utf-8")
    (tmp_path / "dist").mkdir()
    (tmp_path / "dist" / "index.html").write_text("<html>", encoding="utf-8")
    (tmp_path / "dist" / build_package.CONTENT_FILE).write_text('{"v": 1}', encoding="utf-8")
    (tmp_path / "samples").mkdir()
    (tmp_path / "samples" / "manifest.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(build_package, "ROOT", tmp_path)
    return tmp_path


def test_a_fresh_build_and_samples_are_accepted(tree: Path) -> None:
    build_package.check_inputs(tree / "dist", tree / "samples")


# Scenario [PKG-02] (docs/test-scenarios.md)
def test_a_missing_or_stale_web_build_is_refused(tree: Path) -> None:
    (tree / "dist" / build_package.CONTENT_FILE).write_text('{"v": 0}', encoding="utf-8")
    with pytest.raises(BuildError, match="stale"):
        build_package.check_inputs(tree / "dist", tree / "samples")
    (tree / "dist" / build_package.CONTENT_FILE).unlink()
    with pytest.raises(BuildError, match="stale"):
        build_package.check_inputs(tree / "dist", tree / "samples")
    (tree / "dist" / "index.html").unlink()
    with pytest.raises(BuildError, match="npm run build"):
        build_package.check_inputs(tree / "dist", tree / "samples")


# Scenario [PKG-02] (docs/test-scenarios.md)
def test_missing_samples_are_refused(tree: Path) -> None:
    (tree / "samples" / "manifest.json").unlink()
    with pytest.raises(BuildError, match=r"samples/manifest\.json"):
        build_package.check_inputs(tree / "dist", tree / "samples")


def make_wheel(path: Path, extra: dict[str, bytes] | None = None, *, drop: str | None = None) -> Path:
    files: dict[str, bytes] = {name: b"x" for name in build_package.REQUIRED}
    files["vision_lab/_assets/samples/shapes.png"] = b"picture"
    files["vision_lab-0.1.0.dist-info/entry_points.txt"] = b"[console_scripts]\nvision-lab = vision_lab.cli:main\n"
    files.update(extra or {})
    if drop:
        del files[drop]
    with zipfile.ZipFile(path, "w") as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    return path


@pytest.fixture
def samples(tmp_path: Path) -> Path:
    folder = tmp_path / "fixtures"
    folder.mkdir()
    (folder / "shapes.png").write_bytes(b"picture")
    return folder


# Scenario [PKG-01] (docs/test-scenarios.md)
def test_a_complete_wheel_passes_inspection(tmp_path: Path, samples: Path) -> None:
    counts = build_package.inspect(make_wheel(tmp_path / "w.whl"), samples)
    assert counts["samples"] == 2 and counts["web"] == 2


# Scenario [PKG-02] (docs/test-scenarios.md)
@pytest.mark.parametrize("missing", list(build_package.REQUIRED))
def test_a_wheel_missing_any_required_file_is_refused(missing: str, tmp_path: Path, samples: Path) -> None:
    wheel = make_wheel(tmp_path / "w.whl", drop=missing)
    with pytest.raises(BuildError, match="wheel contents are wrong"):
        build_package.inspect(wheel, samples)


# Scenario [PKG-02] (docs/test-scenarios.md)
@pytest.mark.parametrize(
    "unwanted", ["vision_lab/__pycache__/x.pyc", "tests/test_x.py", "vision_lab/.env", "a/app.js.map"]
)
def test_a_wheel_carrying_caches_tests_env_files_or_source_maps_is_refused(
    unwanted: str, tmp_path: Path, samples: Path
) -> None:
    with pytest.raises(BuildError, match="wheel contents are wrong"):
        build_package.inspect(make_wheel(tmp_path / "w.whl", {unwanted: b"x"}), samples)


# Scenario [PKG-02] (docs/test-scenarios.md)
def test_a_fixture_that_changed_inside_the_wheel_or_a_missing_command_is_refused(tmp_path: Path, samples: Path) -> None:
    changed = make_wheel(tmp_path / "a.whl", {"vision_lab/_assets/samples/shapes.png": b"different"})
    with pytest.raises(BuildError, match=r"shapes\.png changed"):
        build_package.inspect(changed, samples)
    no_command = make_wheel(tmp_path / "b.whl", {"vision_lab-0.1.0.dist-info/entry_points.txt": b"[console_scripts]\n"})
    with pytest.raises(BuildError, match="not registered"):
        build_package.inspect(no_command, samples)


# Scenario [PKG-08] (docs/test-scenarios.md)
def test_the_wheel_version_comes_from_the_one_authoritative_place() -> None:
    import json

    from vision_lab import __version__

    web = json.loads((REPO_ROOT / "package.json").read_text(encoding="utf-8"))["version"]
    assert build_package.version() == __version__ == web, "one product version in pyproject, package.json and code"
    dockerfile = (REPO_ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert f"vision_lab-{__version__}-py3-none-any.whl" in dockerfile, "the Dockerfile must name the current wheel"
    assert f'org.opencontainers.image.version="{__version__}"' in dockerfile


# ---- static policy checks on the container files (they do not prove the image builds) -----------------------


@pytest.fixture
def dockerfile() -> str:
    return (REPO_ROOT / "Dockerfile").read_text(encoding="utf-8")


# Scenario [PKG-09] (docs/test-scenarios.md)
def test_every_base_image_is_pinned_by_digest(dockerfile: str) -> None:
    bases = re.findall(r"^FROM\s+(\S+)", dockerfile, flags=re.MULTILINE)
    assert len(bases) == 4  # web app, models, wheel, runtime
    for base in bases:
        assert re.fullmatch(r"[\w./:-]+@sha256:[0-9a-f]{64}", base), f"{base} is not pinned by digest"
        assert ":latest" not in base


# Scenario [PKG-09] (docs/test-scenarios.md)
def test_the_runtime_stage_is_unprivileged_checked_and_minimal(dockerfile: str) -> None:
    runtime = dockerfile.split("AS runtime", 1)[1]
    assert "USER 10001:10001" in runtime
    assert "--require-hashes -r /tmp/requirements.lock.txt" in runtime, "hash-checked runtime lock only"
    assert "requirements-dev" not in runtime and "pytest" not in runtime
    assert "--no-deps" in runtime, "the wheel is installed without resolving anything outside the lock"
    assert re.search(r"^HEALTHCHECK .*\n?.*/health/ready", runtime, flags=re.MULTILINE), "readiness, not liveness"
    assert 'ENTRYPOINT ["vision-lab"]' in runtime
    assert "VISION_LAB_BIND_SCOPE=container" in runtime
    assert not re.search(r"^\s*(ADD|sudo)\b", dockerfile, flags=re.MULTILINE)


# Scenario [PKG-09] (docs/test-scenarios.md)
def compose_services() -> dict[str, str]:
    """The text of each service block in compose.yaml."""
    text = (REPO_ROOT / "compose.yaml").read_text(encoding="utf-8")
    body = text.split("\nservices:\n", 1)[1].split("\nnetworks:\n", 1)[0]
    blocks: dict[str, str] = {}
    name = ""
    for line in body.splitlines():
        match = re.match(r"^  ([a-z-]+):\s*$", line)
        if match:
            name = match[1]
            blocks[name] = ""
        elif name:
            blocks[name] += line + "\n"
    return blocks


def published(block: str) -> list[str]:
    return re.findall(r'^\s+-\s*"([\d.:]+(?:/udp)?)"\s*$', block, flags=re.MULTILINE)


# Scenario [PKG-09] (docs/test-scenarios.md)
def test_compose_publishes_on_loopback_only_and_locks_the_container_down() -> None:
    services = compose_services()
    assert set(services) == {"vision-lab", "demo", "caddy"}
    for name in ("vision-lab", "demo"):  # the app itself is published on the host's loopback address only
        assert published(services[name]) == ["127.0.0.1:8000:8000"], f"{name}: never publish the app beyond the host"
        for required in ("read_only: true", "cap_drop: [ALL]", "no-new-privileges:true", "pids_limit", "mem_limit"):
            assert required in services[name], f"{name}: {required}"
    # Only the HTTPS proxy faces the internet, and only when the demo profile is started on purpose.
    assert "profiles: [demo]" in services["demo"] and "profiles: [demo]" in services["caddy"]
    assert "profiles" not in services["vision-lab"]
    assert published(services["caddy"]) == ["80:80", "443:443", "443:443/udp"]
    assert re.search(r"caddy:[\w.-]+@sha256:[0-9a-f]{64}", services["caddy"]), "pin the proxy image by digest"
    assert "VISION_LAB_MODE: demo" in services["demo"] and "VISION_LAB_TRUSTED_PROXIES" in services["demo"]


# Scenario [PKG-09] (docs/test-scenarios.md)
def test_dockerignore_keeps_secrets_and_local_state_out_of_the_build_context() -> None:
    lines = (REPO_ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()
    for required in (".git", ".venv", "node_modules", ".env", ".env.*", "*.pem", "*.key"):
        assert required in lines
    assert "!.env.example" in lines


# Scenario [PKG-09] (docs/test-scenarios.md)
def test_the_container_workflow_publishes_nothing() -> None:
    text = (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert not re.search(r"docker\s+(push|login)|packages:\s*write|id-token:\s*write", text)


# Scenario [PKG-09] (docs/test-scenarios.md)
def test_the_container_script_is_the_single_definition_and_ci_runs_exactly_it() -> None:
    script = (REPO_ROOT / "tools" / "verify_container.sh").read_text(encoding="utf-8")
    assert script.startswith("#!/usr/bin/env bash") and "set -euo pipefail" in script
    # The first real run (2026-11-23, WSL2) printed "stopped cleanly in -2s": the wall clock stepped backwards, so the
    # grace-period check measured nothing. Elapsed time must come from a clock that cannot step.
    assert "date +%s" not in script and "/proc/uptime" in script
    for flag in ("--read-only", "--cap-drop ALL", "no-new-privileges:true", "127.0.0.1:${PORT}:8000"):
        assert flag in script, flag
    assert "tools/smoke_http.py" in script and "docker stop" in script
    assert "docker push" not in script and "docker login" not in script
    assert "\r" not in script, "a shell script with CRLF line endings does not run on Linux"
    ci = (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert "bash tools/verify_container.sh" in ci
    assert "docker run" not in ci, "CI must not carry its own copy of the checks"
