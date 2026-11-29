"""Prove the built wheel runs on its own: clean virtual environment, runtime lock only, outside the checkout.

    python tools/verify_wheel.py            (after `npm run build` and `python tools/build_package.py`)
    python tools/verify_wheel.py --keep     (leave the temporary environment in place to look at it)

What it does, in a fresh temporary folder that is removed afterwards:
  1. checks the wheel against its .sha256 file;
  2. creates a virtual environment and installs backend/requirements.lock.txt with --require-hashes, then the
     wheel with --no-deps (so nothing outside the lock can be pulled in);
  3. confirms the package is imported from that environment, not from this repository, and that no test or
     lint tool was installed;
  4. runs the `vision-lab` command from an empty working directory: version, check-samples, operators, run;
  5. starts `vision-lab serve` on a free loopback port, waits for readiness with a deadline, runs
     tools/smoke_http.py against it, and stops it gracefully (only the process this script started).
Exit 0 when everything passed, 1 otherwise. Nothing here is mocked.
"""

# Scenario [PKG-01] (docs/test-scenarios.md): this tool is the proof.

from __future__ import annotations

import hashlib
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import smoke_http

ROOT = Path(__file__).resolve().parent.parent
RELEASE = ROOT / "release"
RUNTIME_LOCK = ROOT / "backend" / "requirements.lock.txt"
READY_DEADLINE_SECONDS = 60
STOP_DEADLINE_SECONDS = 20
DEV_ONLY = ("pytest", "ruff", "mypy", "coverage")
HTTP_OK = 200
WINDOWS = os.name == "nt"


class VerifyError(Exception):
    pass


def run(command: list[str], *, cwd: Path, env: dict[str, str], timeout: int = 900) -> str:
    """Run a command (argument array, no shell) and return its stdout, or raise with the end of its stderr."""
    result = subprocess.run(command, cwd=cwd, env=env, capture_output=True, text=True, check=False, timeout=timeout)
    if result.returncode != 0:
        tail = (result.stderr or result.stdout).strip()[-1500:]
        raise VerifyError(f"`{' '.join(command[1:4])}…` exited {result.returncode}: {tail}")
    return result.stdout


def clean_environment() -> dict[str, str]:
    """The caller's environment without anything that could point the new install back at this checkout."""
    drop = ("VISION_LAB_", "PYTHON", "VIRTUAL_ENV", "PIP_")
    return {name: value for name, value in os.environ.items() if not name.upper().startswith(drop)}


def find_wheel() -> Path:
    wheels = sorted(RELEASE.glob("vision_lab-*.whl"))
    if len(wheels) != 1:
        raise VerifyError(f"expected exactly one wheel in release/, found {len(wheels)}: build it first")
    wheel = wheels[0]
    recorded = wheel.with_name(wheel.name + ".sha256").read_text(encoding="utf-8").split()[0]
    if hashlib.sha256(wheel.read_bytes()).hexdigest() != recorded:
        raise VerifyError("the wheel does not match its .sha256 file")
    return wheel


def install(wheel: Path, venv: Path, env: dict[str, str]) -> Path:
    run([sys.executable, "-m", "venv", str(venv)], cwd=venv.parent, env=env)
    python = venv / ("Scripts/python.exe" if WINDOWS else "bin/python")
    pip = [str(python), "-m", "pip", "install", "--quiet", "--disable-pip-version-check"]
    run([*pip, "--require-hashes", "-r", str(RUNTIME_LOCK)], cwd=venv.parent, env=env)
    run([*pip, "--no-deps", str(wheel)], cwd=venv.parent, env=env)
    run([str(python), "-m", "pip", "check"], cwd=venv.parent, env=env)
    return python


def check_isolation(python: Path, venv: Path, work: Path, env: dict[str, str]) -> None:
    probe = (
        "import importlib.util, json, vision_lab; "
        f"print(json.dumps([vision_lab.__file__, [n for n in {DEV_ONLY!r} if importlib.util.find_spec(n)]]))"
    )
    location, dev_tools = json.loads(run([str(python), "-c", probe], cwd=work, env=env))
    if venv.resolve() not in Path(location).resolve().parents:
        raise VerifyError(f"the package was imported from {location}, not from the new environment")
    if ROOT.resolve() in Path(location).resolve().parents:
        raise VerifyError("the package was imported from the source checkout")
    if dev_tools:
        raise VerifyError(f"development tools were installed by the runtime lock: {dev_tools}")


def check_command_line(command: Path, work: Path, env: dict[str, str], expected_version: str) -> dict[str, Any]:
    cli = [str(command)]
    version = json.loads(run([*cli, "version"], cwd=work, env=env))
    if version["version"] != expected_version:
        raise VerifyError(f"installed version {version['version']} is not the wheel's {expected_version}")
    samples = json.loads(run([*cli, "check-samples"], cwd=work, env=env))
    operators = json.loads(run([*cli, "operators"], cwd=work, env=env))
    source = Path(samples["directory"]) / "lines-noise.png"
    out, manifest_file = work / "edges.png", work / "run.json"
    arguments = ["run", "--op", "canny", "--in", str(source), "--out", str(out), "--manifest", str(manifest_file)]
    result = json.loads(run([*cli, *arguments, "--param", "pre_blur=5"], cwd=work, env=env))
    if not out.read_bytes().startswith(smoke_http.PNG_MAGIC) or not manifest_file.is_file():
        raise VerifyError("`vision-lab run` did not write a PNG and a manifest")
    spanish = run([*cli, "--lang", "es", "--help"], cwd=work, env=env)
    if "servidor" not in spanish:
        raise VerifyError("the bundled content file was not used for the Spanish help text")
    return {
        "version": version["version"], "python": version["python"], "opencv": version["opencv"],
        "samples": len(samples["samples"]), "operators": len(operators),
        "cliDigest": result["manifest"]["result"]["outputArraySha256"],
    }  # fmt: skip


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def wait_ready(base_url: str, process: subprocess.Popen[bytes]) -> None:
    deadline = time.monotonic() + READY_DEADLINE_SECONDS
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise VerifyError(f"the server exited early with status {process.returncode}")
        try:
            with urllib.request.urlopen(f"{base_url}/health/ready", timeout=2) as response:  # ruff: ignore[suspicious-url-open-usage] - loopback URL built here
                if response.status == HTTP_OK:
                    return
        except (urllib.error.URLError, OSError):
            time.sleep(0.2)
    raise VerifyError(f"the server was not ready within {READY_DEADLINE_SECONDS}s")


def stop(process: subprocess.Popen[bytes]) -> str:
    """Ask the server to shut down the way Ctrl+C would, and only force it if it does not."""
    if process.poll() is not None:
        return f"already exited ({process.returncode})"
    process.send_signal(signal.CTRL_BREAK_EVENT if WINDOWS else signal.SIGINT)
    try:
        process.wait(timeout=STOP_DEADLINE_SECONDS)
        return "graceful"
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=STOP_DEADLINE_SECONDS)
        return "forced after the graceful request timed out"


def check_server(command: Path, work: Path, env: dict[str, str]) -> dict[str, Any]:
    port = free_port()
    base_url = f"http://127.0.0.1:{port}"
    log = (work / "server.log").open("wb")
    flags = subprocess.CREATE_NEW_PROCESS_GROUP if WINDOWS else 0  # so the break signal reaches only this server
    process = subprocess.Popen(
        [str(command), "serve", "--port", str(port)], cwd=work, env=env, stdout=log, stderr=subprocess.STDOUT,
        creationflags=flags,
    )  # fmt: skip
    try:
        wait_ready(base_url, process)
        observed = smoke_http.run(base_url)
    except (smoke_http.SmokeFailure, VerifyError, OSError, ValueError, KeyError) as error:
        stop(process)
        log.close()
        tail = (work / "server.log").read_text(encoding="utf-8", errors="replace")[-1500:]
        raise VerifyError(f"{type(error).__name__}: {error}\n--- server log ---\n{tail}") from error
    observed["shutdown"] = stop(process)
    log.close()
    return observed


def expected_version(wheel: Path) -> str:
    return wheel.name.split("-")[1]


def main(argv: list[str]) -> int:
    scratch = Path(tempfile.mkdtemp(prefix="vision-lab-verify-"))
    try:
        wheel = find_wheel()
        env = clean_environment()
        work = scratch / "work"  # an empty folder that is not the repository
        work.mkdir()
        python = install(wheel, scratch / "venv", env)
        check_isolation(python, scratch / "venv", work, env)
        command = python.with_name("vision-lab.exe" if WINDOWS else "vision-lab")
        observed = check_command_line(command, work, env, expected_version(wheel))
        observed.update(check_server(command, work, env))
    except (VerifyError, OSError, subprocess.TimeoutExpired) as error:
        print(f"wheel verification FAILED: {error}", file=sys.stderr)
        return 1
    finally:
        if "--keep" in argv:
            print(f"kept {scratch}")
        else:
            shutil.rmtree(scratch, ignore_errors=True)  # the folder this run created with mkdtemp, nothing else
    print(f"wheel verification passed for {wheel.name}")
    print(json.dumps(observed, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
