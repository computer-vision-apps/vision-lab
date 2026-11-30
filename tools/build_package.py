"""Build the installable wheel: the Python package with the sample fixtures and the built web app inside it.

    npm run build                       (first: produces dist/)
    python tools/build_package.py       (writes release/vision_lab-<version>-py3-none-any.whl and its .sha256)

The source tree is never modified. The package source is copied to a temporary folder, the fixtures and the
web build are staged there under `vision_lab/_assets/`, and the wheel is built from that copy. The build
backend comes from backend/requirements-build.lock.txt (hash-pinned), so no tool is resolved from the network
at build time. The wheel is then opened and checked: required files present, nothing unexpected inside.
"""

from __future__ import annotations

import hashlib
import shutil
import subprocess
import sys
import tempfile
import tomllib
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
OUTPUT = ROOT / "release"
CONTENT_FILE = "vision-lab.model.json"
REQUIRED = (
    "vision_lab/__init__.py",
    "vision_lab/cli.py",
    "vision_lab/py.typed",
    "vision_lab/_assets/samples/manifest.json",
    "vision_lab/_assets/web/index.html",
    f"vision_lab/_assets/web/{CONTENT_FILE}",
    "vision_lab/_assets/models/register.json",
)
FORBIDDEN_PARTS = ("__pycache__", "tests/", ".env", ".map")  # caches, tests, env files, source maps
MAX_WHEEL_BYTES = 20 * 1024 * 1024


class BuildError(Exception):
    pass


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def version() -> str:
    with (BACKEND / "pyproject.toml").open("rb") as handle:
        return str(tomllib.load(handle)["project"]["version"])


def check_inputs(web: Path, samples: Path) -> None:
    """Refuse to package a missing or stale web build: the bundled text must be the text in the repository."""
    if not (web / "index.html").is_file():
        raise BuildError("dist/index.html is missing: run `npm run build` first")
    if not (samples / "manifest.json").is_file():
        raise BuildError("samples/manifest.json is missing")
    built, source = web / CONTENT_FILE, ROOT / "public" / CONTENT_FILE
    if not built.is_file() or sha256(built) != sha256(source):
        raise BuildError("dist/ is stale (its content file differs from public/): run `npm run build` again")


def stage(target: Path, web: Path, samples: Path) -> None:
    """Copy the package source into `target` and add the assets the wheel must carry."""
    shutil.copy2(BACKEND / "pyproject.toml", target / "pyproject.toml")
    ignore = shutil.ignore_patterns("__pycache__", "*.pyc", "*.egg-info", "_assets")
    shutil.copytree(BACKEND / "src", target / "src", ignore=ignore)
    assets = target / "src" / "vision_lab" / "_assets"
    shutil.copytree(samples, assets / "samples")
    shutil.copytree(web, assets / "web")
    (assets / "models").mkdir()
    shutil.copy2(ROOT / "models" / "register.json", assets / "models" / "register.json")  # the list, never weights


def build(staged: Path, output: Path) -> Path:
    command = [
        sys.executable, "-m", "pip", "wheel", "--no-deps", "--no-build-isolation", "--disable-pip-version-check",
        "--quiet", "--wheel-dir", str(output), str(staged),
    ]  # fmt: skip
    result = subprocess.run(command, capture_output=True, text=True, check=False, timeout=600)
    if result.returncode != 0:
        hint = "install the build backend first: pip install --require-hashes -r backend/requirements-build.lock.txt"
        raise BuildError(f"pip wheel failed ({hint}):\n{result.stderr.strip()[-2000:]}")
    wheels = sorted(output.glob("vision_lab-*.whl"))
    if len(wheels) != 1:
        raise BuildError(f"expected exactly one wheel in {output}, found {len(wheels)}")
    return wheels[0]


def inspect(wheel: Path, samples: Path) -> dict[str, int]:
    """Open the built wheel and check what is really inside it."""
    if wheel.stat().st_size > MAX_WHEEL_BYTES:
        raise BuildError("the wheel is larger than expected; something unintended was bundled")
    with zipfile.ZipFile(wheel) as archive:
        names = archive.namelist()
        missing = [name for name in REQUIRED if name not in names]
        unwanted = [name for name in names if any(part in name for part in FORBIDDEN_PARTS)]
        if missing or unwanted:
            raise BuildError(f"wheel contents are wrong: missing {missing}, unwanted {unwanted[:5]}")
        for fixture in samples.iterdir():
            packed = archive.read(f"vision_lab/_assets/samples/{fixture.name}")
            if hashlib.sha256(packed).hexdigest() != sha256(fixture):
                raise BuildError(f"{fixture.name} changed while being packaged")
        entry_points = next(name for name in names if name.endswith(".dist-info/entry_points.txt"))
        if "vision-lab = vision_lab.cli:main" not in archive.read(entry_points).decode():
            raise BuildError("the vision-lab command is not registered in the wheel")
    return {
        "files": len(names),
        "samples": sum(name.startswith("vision_lab/_assets/samples/") for name in names),
        "web": sum(name.startswith("vision_lab/_assets/web/") for name in names),
    }


def main() -> int:
    web, samples = ROOT / "dist", ROOT / "samples"
    try:
        check_inputs(web, samples)
        if OUTPUT.exists():
            for old in OUTPUT.glob("vision_lab-*.whl*"):
                old.unlink()  # only this tool's own earlier output; never a recursive delete
        OUTPUT.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="vision-lab-build-") as scratch:
            stage(Path(scratch), web, samples)
            wheel = build(Path(scratch), OUTPUT)
        counts = inspect(wheel, samples)
    except BuildError as error:
        print(f"package build failed: {error}", file=sys.stderr)
        return 1
    expected = f"vision_lab-{version()}-py3-none-any.whl"
    if wheel.name != expected:
        print(f"package build failed: built {wheel.name}, expected {expected}", file=sys.stderr)
        return 1
    digest = sha256(wheel)
    checksum = wheel.with_name(wheel.name + ".sha256")
    checksum.write_text(f"{digest}  {wheel.name}\n", encoding="utf-8", newline="\n")
    print(f"built {wheel.relative_to(ROOT).as_posix()} ({wheel.stat().st_size:,} bytes)")
    print(f"  {counts['files']} files: {counts['samples']} sample files, {counts['web']} web files")
    print(f"  sha256 {digest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
