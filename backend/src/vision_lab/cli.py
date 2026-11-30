"""The `vision-lab` command: start the server, or run one operation on a file without a browser.

    vision-lab                      start the server (same as `vision-lab serve` and `python -m vision_lab`)
    vision-lab run --op canny --in photo.png --out edges.png --param low=60 --manifest run.json
    vision-lab operators            the catalog as JSON
    vision-lab check-samples        verify the built-in samples against their recorded checksums
    vision-lab version

Results are JSON on standard output. Failures are the same `{"error": {"code", "params"}}` shape the HTTP API
returns, on standard error, with exit status 1 (the work failed) or 2 (bad usage or configuration). The help
sentences come from the content file, like every other authored sentence in this project.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import uvicorn

from vision_lab import __version__, models
from vision_lab.api.app import create_app
from vision_lab.assets import discover
from vision_lab.config import Settings, load_settings
from vision_lab.content import Texts, language_from_environment, load_texts
from vision_lab.core.operators import describe_operators, get_operator
from vision_lab.errors import ConfigError, ErrorCode, LabError
from vision_lab.logging_setup import configure_logging
from vision_lab.service.intake import settings_from_text
from vision_lab.service.local import LocalRequest, run_local
from vision_lab.service.manifest import environment
from vision_lab.service.samples import SampleCatalog

LOG = logging.getLogger("vision_lab")
EXIT_OK, EXIT_FAILED, EXIT_USAGE = 0, 1, 2
DEFAULT_REPEATS = 5


def _emit(value: Any) -> None:
    sys.stdout.write(json.dumps(value, indent=2) + "\n")


def _fail(error: LabError) -> int:
    sys.stderr.write(json.dumps({"error": {"code": error.code.value, "params": error.params}}) + "\n")
    return EXIT_FAILED


def _language(argv: Sequence[str]) -> str | None:
    """`--lang` has to be known before the parser exists, because the parser's help is built from it."""
    for index, argument in enumerate(argv):
        if argument == "--lang" and index + 1 < len(argv):
            return argv[index + 1].lower()
        if argument.startswith("--lang="):
            return argument.partition("=")[2].lower()
    return language_from_environment(os.environ)


def build_parser(t: Texts) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="vision-lab", description=t("cli.description"))
    parser.add_argument("--lang", metavar="CODE", help=t("cli.lang"))
    commands = parser.add_subparsers(dest="command", metavar="COMMAND")

    serve = commands.add_parser("serve", help=t("cli.serve"), description=t("cli.serve"))
    serve.add_argument("--host", help=t("cli.serve.host"))
    serve.add_argument("--port", type=int, help=t("cli.serve.port"))

    run = commands.add_parser("run", help=t("cli.run"), description=t("cli.run"))
    run.add_argument("--op", required=True, metavar="ID", help=t("cli.run.op"))
    run.add_argument("--in", dest="source", required=True, type=Path, metavar="FILE", help=t("cli.run.in"))
    run.add_argument("--out", required=True, type=Path, metavar="PATH", help=t("cli.run.out"))
    run.add_argument("--param", action="append", default=[], metavar="NAME=VALUE", help=t("cli.run.param"))
    run.add_argument("--repeats", type=int, default=DEFAULT_REPEATS, help=t("cli.run.repeats", default=DEFAULT_REPEATS))
    run.add_argument("--manifest", type=Path, metavar="FILE", help=t("cli.run.manifest"))
    run.add_argument("--overwrite", action="store_true", help=t("cli.run.overwrite"))

    commands.add_parser("operators", help=t("cli.operators"), description=t("cli.operators"))
    check = commands.add_parser("check-samples", help=t("cli.checkSamples"), description=t("cli.checkSamples"))
    check.add_argument("--samples-dir", type=Path, metavar="DIR", help=t("cli.checkSamples.dir"))
    commands.add_parser("version", help=t("cli.version"), description=t("cli.version"))
    return parser


def _settings(overrides: dict[str, str]) -> Settings:
    return load_settings({**os.environ, **overrides}, Path.cwd())


def serve(args: argparse.Namespace) -> int:
    overrides = {"VISION_LAB_HOST": args.host, "VISION_LAB_PORT": None if args.port is None else str(args.port)}
    settings = _settings({name: value for name, value in overrides.items() if value is not None})
    configure_logging(settings.log_format, settings.log_level)
    app = create_app(settings)
    web = "serving the built web app" if settings.static_dir else "API only (no built web app was found)"
    if settings.service is not None:
        web = "serving the authenticated loopback API"
    if settings.demo is not None:
        web += f"; PUBLIC DEMO for {', '.join(settings.demo.allowed_hosts)}"
    LOG.info("http://%s:%d  %s", settings.host, settings.port, web)
    if settings.bind_scope == "container":
        LOG.warning(
            "listening on %s for a container: the published port is now the only network boundary; "
            "publish it on 127.0.0.1 unless a reverse proxy with authentication is in front",
            settings.host,
        )
    uvicorn.run(
        app, host=settings.host, port=settings.port, access_log=False, server_header=False,
        proxy_headers=settings.service is None and settings.demo is None,  # demo: ClientAddressMiddleware decides
        log_config=None,  # uvicorn's own formatting would bypass the chosen log format
    )  # fmt: skip
    return EXIT_OK


def _read_input(path: Path, largest: int) -> bytes:
    """Read the input file, refusing one that is larger than any accepted media before reading it."""
    try:
        if path.stat().st_size > largest:
            raise LabError(ErrorCode.PAYLOAD_TOO_LARGE, limit=largest)
        return path.read_bytes()
    except OSError as error:
        raise LabError(ErrorCode.INVALID_REQUEST, field="in") from error


def run(args: argparse.Namespace) -> int:
    settings = _settings({})
    if settings.models_dir is not None:
        models.configure(settings.models_dir)
    limits = settings.limits
    spec = get_operator(args.op)
    data = _read_input(args.source, max(limits.max_image_bytes, limits.max_video_bytes))
    request = LocalRequest(
        data=data, input_name=args.source.name, operator=spec.id, parameters=settings_from_text(spec, args.param),
        repeats=args.repeats, destination=args.out, overwrite=args.overwrite,
    )  # fmt: skip
    try:
        manifest, written = run_local(request, limits)
        if args.manifest is not None:
            args.manifest.parent.mkdir(parents=True, exist_ok=True)
            args.manifest.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n")
    except OSError as error:
        raise LabError(ErrorCode.INVALID_REQUEST, field="out") from error
    _emit({"status": "completed", "written": [str(path) for path in written], "manifest": manifest})
    return EXIT_OK


def operators(_args: argparse.Namespace) -> int:
    _emit(describe_operators())
    return EXIT_OK


def check_samples(args: argparse.Namespace) -> int:
    directory = args.samples_dir or _settings({}).samples_dir or discover().samples
    if directory is None:
        raise ConfigError("no sample fixtures were found; pass --samples-dir or set VISION_LAB_SAMPLES_DIR")
    catalog = SampleCatalog.load(directory)  # raises ConfigError on any size or checksum mismatch
    _emit({"status": "ok", "directory": str(directory), "samples": [sample.id for sample in catalog.all()]})
    return EXIT_OK


def version(_args: argparse.Namespace) -> int:
    _emit({"name": "vision-lab", "version": __version__, **environment()})
    return EXIT_OK


COMMANDS: dict[str | None, Callable[[argparse.Namespace], int]] = {
    None: serve, "serve": serve, "run": run, "operators": operators, "check-samples": check_samples,
    "version": version,
}  # fmt: skip


def main(argv: Sequence[str] | None = None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    parser = build_parser(load_texts(discover().content, _language(arguments)))
    args = parser.parse_args(arguments)
    if args.command is None:
        args.host = args.port = None  # the bare command is `serve` with everything from the environment
    try:
        return COMMANDS[args.command](args)
    except ConfigError as error:
        sys.stderr.write(f"configuration error: {error}\n")
        return EXIT_USAGE
    except LabError as error:
        return _fail(error)
