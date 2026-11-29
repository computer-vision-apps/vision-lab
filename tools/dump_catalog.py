"""Write tests/fixtures/catalog.json: everything the web app must have text for.

    python tools/dump_catalog.py            (rewrite the fixture)
    python tools/dump_catalog.py --check    (exit 1 if the committed fixture is stale)
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from vision_lab.analysis.evaluation import SUITES, run_suite
from vision_lab.core.operators import registry
from vision_lab.errors import PARAM_REASONS, RESOURCE_WHATS, ErrorCode

ROOT = Path(__file__).resolve().parent.parent
TARGET = ROOT / "tests" / "fixtures" / "catalog.json"


def build() -> dict[str, Any]:
    operators = [
        {
            "id": spec.id, "kind": spec.kind, "group": spec.group,
            "params": [
                {"name": p.name, "kind": p.kind, "default": p.default, "minimum": p.minimum, "maximum": p.maximum,
                 "step": p.step, "choices": list(p.choices), "odd": p.odd}
                for p in spec.params
            ],
        }
        for spec in registry().values()
    ]  # fmt: skip
    tables: dict[str, list[str]] = {}
    values: set[str] = set()
    gallery: list[str] = []
    for suite_id in SUITES:
        record = run_suite(suite_id)
        for table in record["tables"]:
            tables[table["id"]] = table["columns"]
            values.update(cell for row in table["rows"] for cell in row if isinstance(cell, str))
        gallery.extend(item["id"] for item in record["gallery"])
    manifest = json.loads((ROOT / "samples" / "manifest.json").read_text(encoding="utf-8"))
    return {
        "operators": operators,
        "groups": sorted({op["group"] for op in operators}),
        "samples": [s["id"] for s in manifest["samples"]],
        "errorCodes": [code.value for code in ErrorCode],
        "reasons": list(PARAM_REASONS),
        "whats": list(RESOURCE_WHATS),
        "suites": list(SUITES),
        "tables": tables,
        "tableValues": sorted(values),
        "gallery": gallery,
    }


def main(argv: list[str]) -> int:
    text = json.dumps(build(), indent=2) + "\n"
    if "--check" in argv:
        return 0 if TARGET.exists() and TARGET.read_text(encoding="utf-8") == text else 1
    TARGET.parent.mkdir(parents=True, exist_ok=True)
    TARGET.write_text(text, encoding="utf-8", newline="\n")
    print(f"wrote {TARGET}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
