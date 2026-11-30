"""The `vision-lab` command: one operation on one file, through the same pipeline the server uses.

Results are JSON on stdout; failures are the API's `{"error": {"code", "params"}}` shape on stderr.
"""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from vision_lab import cli
from vision_lab.assets import AssetLocations
from vision_lab.content import EMPTY, load_texts

from .conftest import REPO_ROOT, SAMPLES_DIR, submit, wait_for

PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
MODEL = REPO_ROOT / "public" / "vision-lab.model.json"
LINES = str(SAMPLES_DIR / "lines-noise.png")
CLIP = str(SAMPLES_DIR / "moving-blob.mp4")


class Cli:
    """Run the command in-process and decode what it printed."""

    def __init__(self, capsys: pytest.CaptureFixture[str]) -> None:
        self._capsys = capsys

    def __call__(self, *argv: str) -> tuple[int, Any, str]:
        status = cli.main(list(argv))
        captured = self._capsys.readouterr()
        return status, json.loads(captured.out) if captured.out.strip() else None, captured.err

    def error(self, *argv: str) -> tuple[int, dict[str, Any]]:
        status, output, err = self(*argv)
        assert output is None, "a failed command must not print a result"
        return status, json.loads(err)["error"]


@pytest.fixture
def run(capsys: pytest.CaptureFixture[str]) -> Cli:
    return Cli(capsys)


# Scenario [CLI-01] (docs/test-scenarios.md)
def test_a_picture_run_writes_the_png_and_the_same_manifest_the_server_produces(
    run: Cli, client: TestClient, tmp_path: Path
) -> None:
    out, manifest_file = tmp_path / "nested" / "edges.png", tmp_path / "run.json"
    status, result, _ = run(
        "run", "--op", "canny", "--in", LINES, "--out", str(out), "--param", "low=60", "--param", "pre_blur=5",
        "--param", "l2_gradient=true", "--repeats", "2", "--manifest", str(manifest_file),
    )  # fmt: skip
    assert status == 0
    assert out.read_bytes().startswith(PNG_MAGIC)
    assert result["status"] == "completed" and result["written"] == [str(out)]
    manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
    assert manifest == result["manifest"]
    assert manifest["input"]["source"] == "file"
    assert manifest["input"]["name"] == "lines-noise.png", "the manifest names the file, never its folder"
    assert manifest["operator"] == {
        "id": "canny",
        "parameters": {"low": 60, "high": 150, "aperture": 3, "l2_gradient": True, "pre_blur": 5},
    }
    assert manifest["timing"]["repeats"] == 2

    served = wait_for(
        client, submit(client, "canny", {"low": 60, "pre_blur": 5, "l2_gradient": True}, sample="lines-noise").json()["experimentId"]
    )
    assert served["result"]["outputDigest"] == manifest["result"]["outputArraySha256"], "one pipeline, one answer"
    assert served["input"]["sha256"] == manifest["input"]["sha256"]


# Scenario [CLI-02] (docs/test-scenarios.md)
def test_a_video_run_writes_frames_and_their_table(run: Cli, tmp_path: Path) -> None:
    out = tmp_path / "frames"
    status, result, _ = run("run", "--op", "video_motion", "--in", CLIP, "--out", str(out), "--param", "every_nth=6")
    assert status == 0
    frames = sorted(path.name for path in out.glob("frame-*.png"))
    table = json.loads((out / "frames.json").read_text(encoding="utf-8"))
    assert len(frames) == len(table) == result["manifest"]["result"]["measurements"]["sampledFrames"] > 3
    assert frames[0] == "frame-0000.png" and (out / frames[0]).read_bytes().startswith(PNG_MAGIC)
    assert [row["position"] for row in table] == list(range(len(table)))
    assert table[1]["index"] == 6 and table[1]["timeSeconds"] > 0
    assert not list(out.glob("*.tmp")), "exports are written atomically and leave no partial files"


# Scenario [CLI-02] (docs/test-scenarios.md)
def test_overwriting_a_frame_folder_replaces_its_own_frames_and_nothing_else(run: Cli, tmp_path: Path) -> None:
    out = tmp_path / "frames"
    assert run("run", "--op", "video_sample", "--in", CLIP, "--out", str(out), "--param", "every_nth=5")[0] == 0
    first = len(list(out.glob("frame-*.png")))
    (out / "notes.txt").write_text("mine", encoding="utf-8")

    status, error = run.error("run", "--op", "video_sample", "--in", CLIP, "--out", str(out), "--param", "every_nth=20")
    assert (status, error) == (1, {"code": "invalid_request", "params": {"field": "out"}})
    assert len(list(out.glob("frame-*.png"))) == first, "a refused run changes nothing"

    args = ("run", "--op", "video_sample", "--in", CLIP, "--out", str(out), "--param", "every_nth=20", "--overwrite")
    assert run(*args)[0] == 0
    assert 0 < len(list(out.glob("frame-*.png"))) < first, "no frame from the earlier, longer run remains"
    assert (out / "notes.txt").read_text(encoding="utf-8") == "mine"


# Scenario [CLI-03] (docs/test-scenarios.md)
def test_an_existing_picture_is_kept_unless_overwrite_is_given(run: Cli, tmp_path: Path) -> None:
    out = tmp_path / "result.png"
    out.write_bytes(b"precious")
    args = ("run", "--op", "grayscale", "--in", LINES, "--out", str(out))
    assert run.error(*args) == (1, {"code": "invalid_request", "params": {"field": "out"}})
    assert out.read_bytes() == b"precious"
    assert run(*args, "--overwrite")[0] == 0
    assert out.read_bytes().startswith(PNG_MAGIC)


# Scenario [CLI-03] (docs/test-scenarios.md)
def test_a_folder_is_never_replaced_by_a_file_or_the_reverse(run: Cli, tmp_path: Path) -> None:
    folder, file = tmp_path / "folder", tmp_path / "file.png"
    folder.mkdir()
    file.write_bytes(b"x")
    assert run.error("run", "--op", "grayscale", "--in", LINES, "--out", str(folder), "--overwrite")[1]["params"] == {"field": "out"}
    assert run.error("run", "--op", "video_sample", "--in", CLIP, "--out", str(file), "--overwrite")[1]["params"] == {"field": "out"}
    assert file.read_bytes() == b"x"


# Scenario [CLI-04] (docs/test-scenarios.md)
@pytest.mark.parametrize(
    ("argv", "expected"),
    [
        (["--op", "nope", "--in", LINES], {"code": "unknown_operator", "params": {"operator": "nope"}}),
        (["--op", "sobel", "--in", LINES, "--param", "ksize=4"], {"code": "invalid_parameter", "params": {"name": "ksize", "reason": "odd"}}),
        (["--op", "sobel", "--in", LINES, "--param", "ksize=big"], {"code": "invalid_parameter", "params": {"name": "ksize", "reason": "type"}}),
        (["--op", "sobel", "--in", LINES, "--param", "ksize=3.5"], {"code": "invalid_parameter", "params": {"name": "ksize", "reason": "type"}}),
        (["--op", "sobel", "--in", LINES, "--param", "kzise=3"], {"code": "invalid_parameter", "params": {"name": "kzise", "reason": "unknown"}}),
        (["--op", "canny", "--in", LINES, "--param", "l2_gradient=yes"], {"code": "invalid_parameter", "params": {"name": "l2_gradient", "reason": "type"}}),
        (["--op", "grayscale", "--in", LINES, "--param", "method=magic"], {"code": "invalid_parameter", "params": {"name": "method", "reason": "choice"}}),
        (["--op", "sobel", "--in", LINES, "--param", "ksize"], {"code": "invalid_request", "params": {"field": "param"}}),
        (["--op", "sobel", "--in", LINES, "--param", "=3"], {"code": "invalid_request", "params": {"field": "param"}}),
        (["--op", "sobel", "--in", LINES, "--param", "ksize=3", "--param", "ksize=5"], {"code": "invalid_request", "params": {"field": "param"}}),
        (["--op", "sobel", "--in", LINES, "--repeats", "0"], {"code": "invalid_parameter", "params": {"name": "repeats", "reason": "range"}}),
        (["--op", "sobel", "--in", LINES, "--repeats", "21"], {"code": "invalid_parameter", "params": {"name": "repeats", "reason": "range"}}),
        (["--op", "sobel", "--in", "does-not-exist.png"], {"code": "invalid_request", "params": {"field": "in"}}),
        (["--op", "video_motion", "--in", LINES], {"code": "unsupported_media_type", "params": {"expected": "video", "got": "image"}}),
        (["--op", "sobel", "--in", CLIP], {"code": "unsupported_media_type", "params": {"expected": "image", "got": "video"}}),
    ],
)  # fmt: skip
def test_failures_are_the_same_codes_the_api_returns_and_write_nothing(
    run: Cli, tmp_path: Path, argv: list[str], expected: dict[str, Any]
) -> None:
    out = tmp_path / "out.png"
    assert run.error("run", *argv, "--out", str(out)) == (1, expected)
    assert not out.exists()


# Scenario [CLI-01] (docs/test-scenarios.md)
def test_numbers_are_read_as_the_type_the_setting_declares(run: Cli, tmp_path: Path) -> None:
    status, result, _ = run(
        "run", "--op", "resize", "--in", LINES, "--out", str(tmp_path / "small.png"), "--param", "scale=0.25",
        "--param", "interpolation=nearest_numpy", "--repeats", "1",
    )  # fmt: skip
    assert status == 0
    assert result["manifest"]["operator"]["parameters"]["scale"] == 0.25
    status, result, _ = run(
        "run", "--op", "sobel", "--in", LINES, "--out", str(tmp_path / "sobel.png"), "--param", "ksize=5.0", "--repeats", "1"
    )
    assert status == 0, "5.0 is an integer value, exactly as the API accepts it"
    assert result["manifest"]["operator"]["parameters"]["ksize"] == 5


# Scenario [CLI-04] (docs/test-scenarios.md)
def test_limits_from_the_environment_apply_before_the_file_is_read(
    run: Cli, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("VISION_LAB_MAX_IMAGE_BYTES", "1024")
    monkeypatch.setenv("VISION_LAB_MAX_VIDEO_BYTES", "2048")
    read: list[Path] = []
    monkeypatch.setattr(Path, "read_bytes", lambda self: read.append(self) or b"")
    status, error = run.error("run", "--op", "sobel", "--in", LINES, "--out", str(tmp_path / "o.png"))
    assert (status, error) == (1, {"code": "payload_too_large", "params": {"limit": 2048}})
    assert read == [], "the size comes from the file system, not from reading the bytes"


# Scenario [CLI-04] (docs/test-scenarios.md)
def test_a_file_of_the_wrong_type_is_refused_whatever_it_is_called(run: Cli, tmp_path: Path) -> None:
    disguised = tmp_path / "holiday.png"
    disguised.write_text("just text", encoding="utf-8")
    assert run.error("run", "--op", "sobel", "--in", str(disguised), "--out", str(tmp_path / "o.png")) == (
        1,
        {"code": "unsupported_media_type", "params": {}},
    )


# Scenario [CLI-03] (docs/test-scenarios.md)
def test_an_unwritable_manifest_path_is_reported_as_an_output_problem(run: Cli, tmp_path: Path) -> None:
    blocker = tmp_path / "blocker"
    blocker.write_text("a file where a folder is needed", encoding="utf-8")
    status, error = run.error(
        "run", "--op", "sobel", "--in", LINES, "--out", str(tmp_path / "o.png"), "--manifest", str(blocker / "m.json")
    )
    assert (status, error) == (1, {"code": "invalid_request", "params": {"field": "out"}})


# Scenario [CLI-06] (docs/test-scenarios.md)
def test_operators_prints_the_catalog_the_web_app_is_tested_against(run: Cli) -> None:
    status, listed, _ = run("operators")
    fixture = json.loads((REPO_ROOT / "tests" / "fixtures" / "catalog.json").read_text(encoding="utf-8"))
    assert status == 0
    assert listed == fixture["operators"]


# Scenario [CLI-06] (docs/test-scenarios.md)
def test_check_samples_verifies_checksums_and_fails_closed(run: Cli, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    status, result, _ = run("check-samples")
    assert status == 0
    assert result["status"] == "ok"
    assert result["samples"] == [e["id"] for e in json.loads((SAMPLES_DIR / "manifest.json").read_text(encoding="utf-8"))["samples"]]
    assert Path(result["directory"]) == SAMPLES_DIR

    tampered = tmp_path / "samples"
    shutil.copytree(SAMPLES_DIR, tampered)
    with (tampered / "shapes.png").open("ab") as handle:
        handle.write(b"\x00")
    assert cli.main(["check-samples", "--samples-dir", str(tampered)]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "configuration error: sample shapes does not match its recorded checksum" in captured.err


# Scenario [CLI-06] (docs/test-scenarios.md)
def test_check_samples_says_so_when_there_is_nothing_to_check(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    nothing = AssetLocations(samples=None, web=None, content=None)
    monkeypatch.setattr("vision_lab.cli.discover", lambda: nothing)
    monkeypatch.setattr("vision_lab.config.discover", lambda: nothing)
    assert cli.main(["check-samples"]) == 2
    assert "configuration error: no sample fixtures were found" in capsys.readouterr().err


# Scenario [CLI-06] (docs/test-scenarios.md)
def test_version_reports_the_app_and_its_libraries(run: Cli) -> None:
    status, result, _ = run("version")
    assert status == 0
    assert result["name"] == "vision-lab"
    assert re.fullmatch(r"\d+\.\d+\.\d+", result["version"])
    assert {"python", "numpy", "opencv", "platform"} <= set(result)


# ---- help text comes from the content file, in the chosen language ------------------------------------------


def help_text(capsys: pytest.CaptureFixture[str], *argv: str) -> str:
    with pytest.raises(SystemExit) as stopped:
        cli.main([*argv, "--help"])
    assert stopped.value.code == 0
    return " ".join(capsys.readouterr().out.split())


def messages(language: str) -> dict[str, str]:
    model = json.loads(MODEL.read_text(encoding="utf-8"))
    return {key: text for key, text in model["locales"][language]["messages"].items() if key.startswith("cli.")}


# Scenario [LANG-07] (docs/test-scenarios.md)
def test_help_is_english_by_default_and_spanish_on_request(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ("LC_ALL", "LC_MESSAGES", "LANG"):
        monkeypatch.delenv(name, raising=False)
    english, spanish = messages("en"), messages("es")
    assert english["cli.description"] in help_text(capsys)
    assert spanish["cli.description"] in help_text(capsys, "--lang", "es")
    assert spanish["cli.run.out"] in help_text(capsys, "--lang=ES", "run")
    assert english["cli.description"] in help_text(capsys, "--lang", "xx"), "an unknown language uses the default"
    monkeypatch.setenv("LANG", "es_ES.UTF-8")
    assert spanish["cli.serve"] in help_text(capsys, "serve")
    monkeypatch.setenv("LC_ALL", "C")
    assert spanish["cli.serve"] in help_text(capsys, "serve"), "the C locale names no language, so LANG still decides"
    assert english["cli.run.repeats"].replace("{default}", "5") in help_text(capsys, "run", "--lang", "en")


# Scenario [LANG-07] (docs/test-scenarios.md)
def test_every_help_sentence_is_in_the_content_file_and_none_is_unused() -> None:
    source = (REPO_ROOT / "backend" / "src" / "vision_lab" / "cli.py").read_text(encoding="utf-8")
    asked = set(re.findall(r'\bt\("(cli\.[A-Za-z.]+)"', source))
    assert asked, "the command line must take its help text from the content file"
    assert asked == set(messages("en")) == set(messages("es"))


# Scenario [CLI-06] (docs/test-scenarios.md)
def test_help_sentences_use_only_plain_placeholders_argparse_can_print() -> None:
    for language in ("en", "es"):
        for key, text in messages(language).items():
            assert "%" not in text, f"{language} {key}: argparse treats % as a format character"
            assert "'" not in text, f"{language} {key}: an apostrophe is an escape in the message syntax"
            assert re.sub(r"\{[A-Za-z]+\}", "", text).count("{") == 0, f"{language} {key}: only {{name}} placeholders"


# Scenario [CLI-06] (docs/test-scenarios.md)
def test_help_text_can_never_stop_the_command_from_working(tmp_path: Path) -> None:
    assert load_texts(None, "en") is EMPTY
    assert load_texts(tmp_path / "missing.json", "en") is EMPTY
    for content in ("not json", "[]", '{"locales": 5}'):
        path = tmp_path / "model.json"
        path.write_text(content, encoding="utf-8")
        assert load_texts(path, "en") is EMPTY
    big = tmp_path / "big.json"
    big.write_text('{"locales": {}, "pad": "' + "x" * 2_000_001 + '"}', encoding="utf-8")
    assert load_texts(big, "en") is EMPTY
    assert EMPTY("cli.anything") == "", "missing text is empty, never a raw key"


# Scenario [LANG-07] (docs/test-scenarios.md)
def test_a_missing_translation_falls_back_to_the_default_language(tmp_path: Path) -> None:
    path = tmp_path / "model.json"
    model = {
        "defaultLocale": "en",
        "locales": {
            "en": {"messages": {"cli.a": "A {n}", "cli.b": "B"}},
            "es": {"messages": {"cli.a": "Á {n}", "cli.c": 7}},
            "broken": {"messages": "nope"},
        },
    }
    path.write_text(json.dumps(model), encoding="utf-8")
    spanish = load_texts(path, "es")
    assert (spanish.language, spanish("cli.a", n=3), spanish("cli.b"), spanish("cli.c")) == ("es", "Á 3", "B", "")
    assert spanish("cli.a") == "Á ", "an unfilled placeholder is dropped, not shown"
    assert load_texts(path, None).language == "en"
    assert load_texts(path, "broken")("cli.b") == "B"


# Scenario [LES-02] (docs/test-scenarios.md)
def test_the_new_lessons_run_from_the_command_line(run: Cli, tmp_path: Path) -> None:
    status, result, _ = run(
        "run", "--op", "keypoints_homography", "--in", str(SAMPLES_DIR / "chess-boards.jpg"),
        "--out", str(tmp_path / "pairs.png"), "--param", "outliers=50", "--param", "method=ransac", "--repeats", "1",
    )  # fmt: skip
    assert status == 0, result
    measurements = result["manifest"]["result"]["measurements"]
    assert measurements["addedOutliers"] == 50 and measurements["dltWithinTolerance"] is True
    status, result, _ = run(
        "run", "--op", "hough_circles", "--in", str(SAMPLES_DIR / "coins.jpg"), "--out", str(tmp_path / "c.png"),
        "--repeats", "1",
    )  # fmt: skip
    assert status == 0 and result["manifest"]["result"]["measurements"]["circleCount"] > 0


# Scenario [NN-04] (docs/test-scenarios.md)
def test_a_lesson_without_its_model_fails_with_the_model_code(run: Cli, tmp_path: Path) -> None:
    from vision_lab import models

    models.configure(tmp_path)
    try:
        status, error = run.error("run", "--op", "nn_detect", "--in", LINES, "--out", str(tmp_path / "d.png"))
    finally:
        models.configure(None)
    assert status == 1
    assert error == {"code": "model_missing", "params": {"model": "yolox-nano"}}
