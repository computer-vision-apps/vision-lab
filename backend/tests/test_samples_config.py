"""M0/M1: fixtures have provenance and checksums; configuration fails closed."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
from pathlib import Path

import numpy as np
import pytest

from vision_lab.analysis import synthetic
from vision_lab.api.app import create_app
from vision_lab.assets import AssetLocations, checkout_root, discover
from vision_lab.config import MIB, Limits, Settings, load_settings
from vision_lab.core.operators import get_operator
from vision_lab.errors import ConfigError, ErrorCode, LabError
from vision_lab.io.images import decode_image
from vision_lab.service.samples import SampleCatalog

from .conftest import REPO_ROOT, SAMPLES_DIR


def manifest() -> dict:
    return json.loads((SAMPLES_DIR / "manifest.json").read_text(encoding="utf-8"))


# Scenario [GAL-04] (docs/test-scenarios.md)
def test_every_fixture_matches_its_recorded_checksum_and_has_provenance() -> None:
    data = manifest()
    ids = [entry["id"] for entry in data["samples"]]
    assert len(ids) == len(set(ids))
    assert data["schemaVersion"] == 2
    for entry in data["samples"]:
        raw = (SAMPLES_DIR / entry["file"]).read_bytes()
        assert re.fullmatch(r"[a-z0-9][a-z0-9.-]*", entry["file"]), "file names must be plain and safe"
        assert len(raw) == entry["bytes"]
        assert hashlib.sha256(raw).hexdigest() == entry["sha256"]
        assert entry["origin"] in {"synthetic", "real"}
        if entry["origin"] == "synthetic":
            assert entry["license"].startswith("project-generated")
            assert entry["source"].startswith(("synthetic.", "tools/"))


REAL_LICENSES = re.compile(r"(CC0|Public domain|CC BY \d\.\d)")
METADATA_MARKERS = (b"Exif\x00\x00", b"http://ns.adobe.com/xap", b"ICC_PROFILE", b"GPS")


# Scenario [GAL-08] (docs/test-scenarios.md)
def test_real_photos_are_freely_licensed_credited_small_and_free_of_metadata() -> None:
    real = [entry for entry in manifest()["samples"] if entry["origin"] == "real"]
    assert 8 <= sum(entry["kind"] == "image" for entry in real) <= 12
    assert any(entry["kind"] == "video" for entry in real)
    for entry in real:
        assert REAL_LICENSES.fullmatch(entry["license"]), entry["id"]
        assert entry["author"] and entry["licenseUrl"].startswith("https://"), entry["id"]
        assert entry["license"] in entry["attribution"] and entry["author"] in entry["attribution"]
        assert entry["source"].startswith("https://commons.wikimedia.org/wiki/File:"), entry["id"]
        assert re.fullmatch(r"[0-9a-f]{40}", entry["originalSha1"]), entry["id"]
        assert entry["bytes"] <= 2_000_000, entry["id"]
        if entry["file"].endswith(".jpg"):
            raw = (SAMPLES_DIR / entry["file"]).read_bytes()
            assert raw.startswith(b"\xff\xd8"), entry["id"]
            assert not any(marker in raw for marker in METADATA_MARKERS), f"{entry['id']} still carries metadata"


# Scenario [GAL-08] (docs/test-scenarios.md)
def test_a_real_photo_without_credit_or_with_an_unknown_origin_is_refused(tmp_path: Path) -> None:
    directory = copy_of_samples(tmp_path)
    position = next(i for i, e in enumerate(manifest()["samples"]) if e["origin"] == "real")
    rewrite_manifest(directory, lambda data: data["samples"][position].pop("author"))
    with pytest.raises(ConfigError, match="needs an author, an attribution and a license URL"):
        SampleCatalog.load(directory)
    rewrite_manifest(directory, lambda data: data["samples"][0].update(origin="borrowed"))
    with pytest.raises(ConfigError, match="unknown origin"):
        SampleCatalog.load(directory)


def copy_of_samples(tmp_path: Path) -> Path:
    target = tmp_path / "samples"
    shutil.copytree(SAMPLES_DIR, target)
    return target


def rewrite_manifest(directory: Path, change: object) -> None:
    data = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    change(data)  # type: ignore[operator]
    (directory / "manifest.json").write_text(json.dumps(data), encoding="utf-8")


# Scenario [GAL-04] (docs/test-scenarios.md)
def test_a_changed_fixture_is_refused_by_name_and_the_server_does_not_start(tmp_path: Path) -> None:
    """Startup fails closed, and the message says which sample is wrong (it used to say only 'unusable')."""
    directory = copy_of_samples(tmp_path)
    assert len(SampleCatalog.load(directory).all()) == len(manifest()["samples"])
    original = (directory / "lines-noise.png").read_bytes()
    (directory / "lines-noise.png").write_bytes(original[:-1] + bytes([original[-1] ^ 1]))  # same size, one bit
    with pytest.raises(ConfigError, match="sample lines-noise does not match its recorded checksum"):
        SampleCatalog.load(directory)
    with pytest.raises(ConfigError, match="sample lines-noise does not match"):
        create_app(Settings(samples_dir=directory))
    (directory / "lines-noise.png").write_bytes(original + b"\x00")  # right prefix, wrong size
    with pytest.raises(ConfigError, match="sample lines-noise does not match"):
        SampleCatalog.load(directory)


# Scenario [GAL-04] (docs/test-scenarios.md)
def test_a_missing_fixture_or_a_broken_manifest_is_refused(tmp_path: Path) -> None:
    directory = copy_of_samples(tmp_path)
    (directory / "shapes.png").unlink()
    with pytest.raises(ConfigError, match="sample manifest unusable: FileNotFoundError"):
        SampleCatalog.load(directory)
    for content in ("not json", "{}", '{"samples": 5}', '{"samples": [{"id": "x"}]}'):
        (directory / "manifest.json").write_text(content, encoding="utf-8")
        with pytest.raises(ConfigError, match="sample manifest unusable"):
            SampleCatalog.load(directory)
    with pytest.raises(ConfigError, match="sample manifest unusable: FileNotFoundError"):
        SampleCatalog.load(tmp_path / "nowhere")


# Scenario [GAL-04] (docs/test-scenarios.md)
@pytest.mark.parametrize("name", ["../secret.png", "sub/shapes.png", "C:\\x.png", ".hidden", "Shapes.PNG", ""])
def test_a_manifest_cannot_point_outside_its_folder(name: str, tmp_path: Path) -> None:
    directory = copy_of_samples(tmp_path)
    rewrite_manifest(directory, lambda data: data["samples"][0].update(file=name))
    with pytest.raises(ConfigError, match="unsafe sample file name"):
        SampleCatalog.load(directory)


# Scenario [GAL-05] (docs/test-scenarios.md)
def test_suggested_runs_name_real_operators_with_valid_parameters() -> None:
    for entry in manifest()["samples"]:
        spec = get_operator(entry["suggested"]["operator"])
        assert spec.validate(entry["suggested"]["parameters"]) is not None  # raises LabError when invalid


# Scenario [GAL-04] (docs/test-scenarios.md)
def test_committed_pictures_equal_a_fresh_generation(limits: Limits) -> None:
    """Determinism: regenerating a scene reproduces the committed pixels (compared decoded, not as PNG bytes)."""
    lines, _ = synthetic.lines_scene(14.0, 11)
    uneven, _ = synthetic.uneven_light_scene(3)
    fresh = {
        "shapes": synthetic.shapes_scene(), "lines-noise": lines, "uneven-light": uneven,
        "card-perspective": synthetic.card_scene().picture, "tiny-pattern": synthetic.tiny_pattern(),
        "gradient-ramp": synthetic.gradient_ramp(),
    }  # fmt: skip
    for name, picture in fresh.items():
        committed = decode_image((SAMPLES_DIR / f"{name}.png").read_bytes(), limits)
        assert np.array_equal(committed, picture), name


# Scenario [GAL-04] (docs/test-scenarios.md)
def test_generators_are_deterministic_and_seed_sensitive() -> None:
    a, _ = synthetic.lines_scene(10.0, 1)
    b, _ = synthetic.lines_scene(10.0, 1)
    c, _ = synthetic.lines_scene(10.0, 2)
    assert np.array_equal(a, b)
    assert not np.array_equal(a, c)
    assert np.array_equal(synthetic.lines_scene(0.0, 1)[0], synthetic.lines_scene(0.0, 99)[0])  # no noise, no seed effect
    clip = synthetic.blob_clip(frame_count=10)
    assert len(clip.frames) == len(clip.centers) == 10
    assert clip.fps == 30.0


def test_blob_stands_still_in_the_declared_range() -> None:
    clip = synthetic.blob_clip()
    start, end = clip.still_range
    assert len({clip.centers[i] for i in range(start, end)}) == 1
    assert clip.centers[start - 1] != clip.centers[start] or clip.centers[end] != clip.centers[end - 1]


NOTHING_FOUND = AssetLocations(samples=None, web=None, content=None)


# Scenario [PKG-06] (docs/test-scenarios.md)
def test_defaults_and_overrides(tmp_path: Path) -> None:
    settings = load_settings({}, tmp_path, NOTHING_FOUND)
    assert (settings.host, settings.port, settings.workers, settings.bind_scope) == ("127.0.0.1", 8000, 2, "loopback")
    assert settings.static_dir is None and settings.samples_dir is None
    assert settings.limits.max_body_bytes == 25 * MIB + 64 * 1024
    custom = load_settings({"VISION_LAB_PORT": "9001", "VISION_LAB_MAX_IMAGE_BYTES": "2048", "VISION_LAB_WORKERS": "4"}, tmp_path)
    assert (custom.port, custom.limits.max_image_bytes, custom.workers) == (9001, 2048, 4)


# Scenario [SEC-09] (docs/test-scenarios.md)
@pytest.mark.parametrize("host", ["127.0.0.1", "localhost", "::1", "127.0.0.5"])
def test_loopback_hosts_are_accepted(host: str, tmp_path: Path) -> None:
    assert load_settings({"VISION_LAB_HOST": host}, tmp_path).host == host


# Scenario [SEC-09] (docs/test-scenarios.md)
@pytest.mark.parametrize("host", ["0.0.0.0", "192.168.1.20", "example.com", "::", ""])
def test_non_loopback_hosts_are_refused(host: str, tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="loopback"):
        load_settings({"VISION_LAB_HOST": host}, tmp_path)


# Scenario [CLI-05] (docs/test-scenarios.md)
@pytest.mark.parametrize(
    ("name", "value"),
    [("PORT", "0"), ("PORT", "70000"), ("PORT", "abc"), ("WORKERS", "99"), ("MAX_IMAGE_SIDE", "1"), ("MAX_VIDEO_SECONDS", "0")],
)
def test_bad_numbers_are_refused_at_startup(name: str, value: str, tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match=f"VISION_LAB_{name}"):
        load_settings({f"VISION_LAB_{name}": value}, tmp_path)


# Scenario [PKG-03] (docs/test-scenarios.md)
@pytest.mark.parametrize(
    ("variable", "marker", "attribute"),
    [("STATIC_DIR", "index.html", "static_dir"), ("SAMPLES_DIR", "manifest.json", "samples_dir")],
)
def test_explicit_directories_must_exist_and_hold_their_marker_file(
    variable: str, marker: str, attribute: str, tmp_path: Path
) -> None:
    """A directory the operator names explicitly is never silently ignored: a typo must stop the start."""
    name = f"VISION_LAB_{variable}"
    (tmp_path / "empty").mkdir()
    for wrong in ("missing", "empty"):
        with pytest.raises(ConfigError, match=f"{name} must be a directory that contains {marker}"):
            load_settings({name: wrong}, tmp_path, NOTHING_FOUND)
    (tmp_path / "good").mkdir()
    (tmp_path / "good" / marker).write_text("x", encoding="utf-8")
    relative = load_settings({name: "good"}, tmp_path, NOTHING_FOUND)
    absolute = load_settings({name: str(tmp_path / "good")}, tmp_path / "elsewhere", NOTHING_FOUND)
    assert getattr(relative, attribute) == getattr(absolute, attribute) == (tmp_path / "good").resolve()
    assert getattr(load_settings({name: "  "}, tmp_path, NOTHING_FOUND), attribute) is None, "blank means unset"


# Scenario [PKG-03] (docs/test-scenarios.md)
def test_unset_directories_use_the_discovered_defaults(tmp_path: Path) -> None:
    found = AssetLocations(samples=tmp_path / "s", web=tmp_path / "w", content=None)
    settings = load_settings({}, tmp_path, found)
    assert (settings.samples_dir, settings.static_dir) == (tmp_path / "s", tmp_path / "w")


# Scenario [PKG-03] (docs/test-scenarios.md)
def test_this_checkout_is_discovered_from_the_package_location() -> None:
    assert checkout_root() == REPO_ROOT
    found = discover()
    assert found.samples == SAMPLES_DIR
    assert found.content == REPO_ROOT / "public" / "vision-lab.model.json"
    assert load_settings({}, REPO_ROOT).samples_dir == SAMPLES_DIR


def make_layout(root: Path, *, bundled: bool, checkout: bool) -> Path:
    """Build a fake install under `root` and return its package directory."""
    package = root / "backend" / "src" / "vision_lab" if checkout else root / "site-packages" / "vision_lab"
    package.mkdir(parents=True)
    if checkout:
        (root / "backend" / "pyproject.toml").write_text("[project]", encoding="utf-8")
        for folder, marker in (("samples", "manifest.json"), ("dist", "index.html"), ("public", "vision-lab.model.json")):
            (root / folder).mkdir()
            (root / folder / marker).write_text("checkout", encoding="utf-8")
    if bundled:
        for folder, markers in (("samples", ["manifest.json"]), ("web", ["index.html", "vision-lab.model.json"])):
            (package / "_assets" / folder).mkdir(parents=True)
            for marker in markers:
                (package / "_assets" / folder / marker).write_text("bundled", encoding="utf-8")
    return package


# Scenario [PKG-03] (docs/test-scenarios.md)
def test_an_installed_wheel_uses_only_what_it_bundles(tmp_path: Path) -> None:
    package = make_layout(tmp_path, bundled=True, checkout=False)
    assert checkout_root(package) is None
    assert discover(package) == AssetLocations(
        samples=package / "_assets" / "samples", web=package / "_assets" / "web",
        content=package / "_assets" / "web" / "vision-lab.model.json",
    )  # fmt: skip


# Scenario [PKG-03] (docs/test-scenarios.md)
def test_a_checkout_uses_the_repository_folders_and_the_source_content_file(tmp_path: Path) -> None:
    package = make_layout(tmp_path, bundled=False, checkout=True)
    assert checkout_root(package) == tmp_path
    assert discover(package) == AssetLocations(
        samples=tmp_path / "samples", web=tmp_path / "dist", content=tmp_path / "public" / "vision-lab.model.json"
    )
    (tmp_path / "dist" / "index.html").unlink()
    assert discover(package).web is None, "no build yet means API only, not an error"


# Scenario [PKG-03] (docs/test-scenarios.md)
def test_bundled_files_win_over_a_surrounding_checkout(tmp_path: Path) -> None:
    package = make_layout(tmp_path, bundled=True, checkout=True)
    assert discover(package).samples == package / "_assets" / "samples"
    assert discover(package).web == package / "_assets" / "web"


# Scenario [PKG-03] (docs/test-scenarios.md)
def test_an_install_with_nothing_bundled_finds_nothing_rather_than_guessing(tmp_path: Path) -> None:
    package = make_layout(tmp_path, bundled=False, checkout=False)
    (tmp_path / "site-packages" / "samples").mkdir()  # a look-alike folder next to the package is not trusted
    (tmp_path / "site-packages" / "samples" / "manifest.json").write_text("{}", encoding="utf-8")
    assert discover(package) == NOTHING_FOUND
    lookalike = tmp_path / "x" / "backend" / "src" / "vision_lab"
    lookalike.mkdir(parents=True)
    assert checkout_root(lookalike) is None, "the right folder names without pyproject.toml are not a checkout"


# Scenario [PKG-03] (docs/test-scenarios.md)
def test_the_server_refuses_to_start_without_sample_fixtures(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("vision_lab.api.app.discover", lambda: NOTHING_FOUND)
    with pytest.raises(ConfigError, match="no sample fixtures were found"):
        create_app(Settings())


# Scenario [SEC-09] (docs/test-scenarios.md)
@pytest.mark.parametrize("host", ["0.0.0.0", "::", "172.17.0.2"])
def test_container_scope_accepts_a_non_loopback_address_only_when_asked(host: str, tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="loopback"):
        load_settings({"VISION_LAB_HOST": host}, tmp_path, NOTHING_FOUND)
    settings = load_settings({"VISION_LAB_HOST": host, "VISION_LAB_BIND_SCOPE": "container"}, tmp_path, NOTHING_FOUND)
    assert (settings.host, settings.bind_scope) == (host, "container")


# Scenario [SEC-09] (docs/test-scenarios.md)
@pytest.mark.parametrize(
    ("env", "message"),
    [
        ({"VISION_LAB_BIND_SCOPE": "public"}, "BIND_SCOPE must be loopback or container"),
        ({"VISION_LAB_BIND_SCOPE": ""}, "BIND_SCOPE must be loopback or container"),
        ({"VISION_LAB_BIND_SCOPE": "container", "VISION_LAB_HOST": "example.com"}, "HOST must be an IP address"),
        ({"VISION_LAB_BIND_SCOPE": "container", "VISION_LAB_HOST": ""}, "HOST must be an IP address"),
    ],
)
def test_bind_scope_is_validated(env: dict[str, str], message: str, tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match=message):
        load_settings(env, tmp_path, NOTHING_FOUND)


# Scenario [SEC-12] (docs/test-scenarios.md)
def test_lab_error_maps_codes_to_http_statuses() -> None:
    assert LabError(ErrorCode.PAYLOAD_TOO_LARGE, limit=1).status == 413
    assert LabError(ErrorCode.UNKNOWN_SAMPLE).status == 404
    assert REPO_ROOT.name == "vision-lab"
