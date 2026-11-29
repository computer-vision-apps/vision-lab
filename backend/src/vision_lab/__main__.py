"""`python -m vision_lab`: the same entry point as the installed `vision-lab` command (see cli.py)."""

from __future__ import annotations

from vision_lab.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
