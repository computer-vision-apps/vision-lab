"""Where the sample fixtures, the built web app and the content file live.

There are two layouts, and nothing else is guessed:

* **Installed wheel.** `tools/build_package.py` puts the fixtures and the built web app inside the package
  under `_assets/`, so an installed copy needs no repository and no Node.js.
* **Source checkout** (editable install). The files stay where the repository keeps them: `samples/`,
  `dist/` (after `npm run build`) and `public/vision-lab.model.json`.

Explicit settings (`VISION_LAB_SAMPLES_DIR`, `VISION_LAB_STATIC_DIR`) override both and are validated in
`config.py`. A bundled copy wins over a checkout so that an installed package can never serve stale files
from whatever directory happens to be around it.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
BUNDLED_DIR = PACKAGE_DIR / "_assets"
CONTENT_FILE = "vision-lab.model.json"


@dataclass(frozen=True)
class AssetLocations:
    samples: Path | None  # directory holding manifest.json and the fixtures
    web: Path | None  # directory holding the built web app (index.html)
    content: Path | None  # the content file with every authored sentence, en + es


def checkout_root(package_dir: Path = PACKAGE_DIR) -> Path | None:
    """The repository root when this package runs from `backend/src/vision_lab` in a checkout, else None."""
    if package_dir.parent.name != "src" or package_dir.parent.parent.name != "backend":
        return None
    root = package_dir.parents[2]
    return root if (root / "backend" / "pyproject.toml").is_file() else None


def _dir_with(directory: Path, marker: str) -> Path | None:
    return directory if (directory / marker).is_file() else None


def _file(path: Path) -> Path | None:
    return path if path.is_file() else None


def discover(package_dir: Path = PACKAGE_DIR) -> AssetLocations:
    """Find the default locations: bundled first, then the source checkout. Missing parts are None."""
    bundled = package_dir / "_assets"
    samples = _dir_with(bundled / "samples", "manifest.json")
    web = _dir_with(bundled / "web", "index.html")
    content = _file(bundled / "web" / CONTENT_FILE)
    root = checkout_root(package_dir)
    if root is not None:
        samples = samples or _dir_with(root / "samples", "manifest.json")
        web = web or _dir_with(root / "dist", "index.html")
        content = content or _file(root / "public" / CONTENT_FILE)  # the source of truth, never a stale build
    return AssetLocations(samples=samples, web=web, content=content)
