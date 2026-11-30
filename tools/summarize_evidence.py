"""Render docs/evidence/RESULTS.md from evaluation.json, benchmark.json and load.json (no hand-typed numbers).

python tools/summarize_evidence.py
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

EVIDENCE = Path(__file__).resolve().parent.parent / "docs" / "evidence"


def cell(value: Any) -> str:
    if value is None:
        return "n/a"
    return f"{value:g}" if isinstance(value, float) else str(value)


def markdown(columns: list[str], rows: list[list[Any]]) -> list[str]:
    head = ["| " + " | ".join(columns) + " |", "|" + "---|" * len(columns)]
    return head + ["| " + " | ".join(cell(v) for v in row) + " |" for row in rows]


def evaluation_section(evaluation: dict[str, Any]) -> list[str]:
    lines = ["## Evaluation suites (synthetic scenes with known ground truth)", ""]
    for suite in evaluation["suites"]:
        env = suite["environment"]
        lines += [f"### {suite['suite']}", "", f"OpenCV {env['opencv']}, NumPy {env['numpy']}, Python {env['python']}; "
                  f"finished in {suite['elapsedSeconds']} s.", ""]  # fmt: skip
        for table in suite["tables"]:
            lines += [f"**{table['id']}**", "", *markdown(table["columns"], table["rows"]), ""]
    return lines


def benchmark_section(bench: dict[str, Any]) -> list[str]:
    m = bench["machine"]
    lines = [
        "## Benchmark (this one machine; wall-clock; varies run to run)", "",
        f"Measured {bench['measuredAt']}: {m['processor']}, {m['logicalCpus']} logical CPUs, {m['ramGb']} GB RAM, "
        f"{m['platform']}, Python {m['python']}, OpenCV {m['opencv']}, NumPy {m['numpy']}. "
        f"Each image operator: 1 warm-up run then {bench['repeatsPerImageOperator']} timed runs, default settings, "
        "through the real pipeline (decode, operator, PNG encode, store).", "",
    ]  # fmt: skip
    by_operator: dict[str, dict[str, Any]] = {}
    for row in bench["images"]:
        by_operator.setdefault(row["operator"], {})[row["input"]] = row
    rows = [
        [op, d["320x240"]["medianMs"], d["1920x1080"]["medianMs"], d["1920x1080"]["rssPeakMb"]]
        for op, d in by_operator.items()
    ]
    lines += [*markdown(["operator", "320x240 median ms", "1920x1080 median ms", "1080p peak RSS MB"], rows), ""]
    video_keys = ["operator", "processedFrames", "sourceFps", "processedFps", "endToEndFps"]
    video_keys += ["videoSecondsPerWallSecond", "medianMs", "p95Ms"]
    video = [[v[k] for k in video_keys] for v in bench["videos"]]
    cols = [
        "operator",
        "frames",
        "clip fps",
        "processed fps (busy)",
        "end-to-end fps",
        "video s per wall s",
        "median ms",
        "p95 ms",
    ]
    lines += ["**Video** (160x120 clip, 120 frames at 30 fps, every 2nd frame kept)", "", *markdown(cols, video), ""]
    n = bench["numpyVsOpenCV"]
    lines += [
        f"**Hand-written NumPy vs cv2.filter2D** ({n['picture']}, {n['kernel']} kernel, identical output): "
        f"NumPy {n['numpyMedianMs']} ms, OpenCV {n['opencvMedianMs']} ms "
        f"({n['numpyMedianMs'] / n['opencvMedianMs']:.0f}x slower).", "",
    ]  # fmt: skip
    return lines


def load_section(load: dict[str, Any]) -> list[str]:
    m, c = load["machine"], load["config"]
    lines = [
        "## Load test (real server over HTTP; this one machine; wall-clock)",
        "",
        f"Measured {load['generatedAtUtc']} by `python tools/load_test.py`: {m['description']}; Python {m['python']}, "
        f"OpenCV {m['opencv']}. {c['server']}; {c['workers']} worker threads. Each simulated user is a separate "
        f"anonymous session on one keep-alive connection doing create, poll, delete in a loop; {c['runsPerClient']} "
        "runs per user, one timed repetition per run. Latency is from the create request to the finished status, so it "
        "includes upload, decode, the operator, writing the results and polling (20 ms steps). Percentiles are "
        "nearest-rank: with this few runs p99 is the slowest run. Memory is the resident memory of the server's whole "
        "process tree (pages shared between processes are counted for each). Failures are listed, not hidden.",
        "",
        f"Cross-check: the client started {load['metricsCrossCheck']['clientCountedRuns']} jobs and the server's own "
        f"`/metrics` counted {load['metricsCrossCheck']['serverCountedJobs']}; "
        f"shutdown after the test: {load['shutdown']}.",
        "",
        "**Cheap endpoints** (sequential, one connection)",
        "",
        *markdown(
            ["endpoint", "n", "p50 ms", "p95 ms", "p99 ms"],
            [[path, v["n"], v["p50"], v["p95"], v["p99"]] for path, v in load["apiOverhead"].items()],
        ),
        "",
        "**Jobs under concurrency**",
        "",
        *markdown(
            ["operation", "input", "users", "completed / started", "p50 ms", "p95 ms", "p99 ms", "jobs per second",
             "server memory peak MB", "failures"],
            [
                [
                    r["scenario"], r["input"], r["concurrentUsers"], f"{r['completed']} / {r['runs']}",
                    r["totalLatencyMs"]["p50"], r["totalLatencyMs"]["p95"], r["totalLatencyMs"]["p99"],
                    r["throughputPerSecond"], r["serverRssPeakMb"], r["failures"] or "none",
                ]
                for r in load["scenarios"]
            ],
        ),
        "",
    ]  # fmt: skip
    return lines


def sample_section() -> list[str]:
    manifest = json.loads((EVIDENCE.parent.parent / "samples" / "manifest.json").read_text(encoding="utf-8"))
    rows = [
        [s["id"], s.get("origin", "synthetic"), s["kind"], f"{s['width']}x{s['height']}", s["bytes"], s["sha256"],
         s["license"] if s.get("origin") == "real" else "project-generated (MIT)", s.get("author") or s["source"]]
        for s in manifest["samples"]
    ]  # fmt: skip
    return [
        "## Sample register",
        "",
        "Synthetic samples are generated by `tools/generate_samples.py`; real ones are imported from Wikimedia",
        "Commons by `tools/import_real_samples.py`, which records each file's author, license and attribution in the",
        "manifest.",
        "",
        *markdown(["id", "origin", "kind", "size", "bytes", "sha256", "license", "author or generator"], rows),
        "",
    ]


def main() -> int:
    evaluation = json.loads((EVIDENCE / "evaluation.json").read_text(encoding="utf-8"))
    bench = json.loads((EVIDENCE / "benchmark.json").read_text(encoding="utf-8"))
    load_file = EVIDENCE / "load.json"
    load = json.loads(load_file.read_text(encoding="utf-8")) if load_file.exists() else None
    lines = ["# Measured results", "", "Generated by `python tools/summarize_evidence.py` from the raw JSON beside it. "
             "Nothing here is typed by hand.", ""]  # fmt: skip
    sections = [
        *lines,
        *sample_section(),
        *evaluation_section(evaluation),
        *benchmark_section(bench),
        *(load_section(load) if load else []),
    ]
    text = "\n".join(sections) + "\n"
    (EVIDENCE / "RESULTS.md").write_text(text, encoding="utf-8", newline="\n")
    print(f"wrote {EVIDENCE / 'RESULTS.md'} ({len(text.splitlines())} lines)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
