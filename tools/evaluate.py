"""Run every evaluation suite and write the evidence file used by the docs.

    python tools/evaluate.py [output.json]      (default: docs/evidence/evaluation.json)

Pictures are left out of the file (they are regenerated on demand); numbers are kept exactly as measured.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from vision_lab.analysis.evaluation import SUITES, run_suite

ROOT = Path(__file__).resolve().parent.parent


def main(argv: list[str]) -> int:
    target = Path(argv[1]) if len(argv) > 1 else ROOT / "docs" / "evidence" / "evaluation.json"
    results = []
    for suite_id in SUITES:
        record = run_suite(suite_id)
        record["gallery"] = [{"id": item["id"]} for item in record["gallery"]]
        results.append(record)
        print(f"== {suite_id} ({record['elapsedSeconds']} s)")
        for table in record["tables"]:
            print(f"-- {table['id']}: {' | '.join(table['columns'])}")
            for row in table["rows"]:
                print("   " + " | ".join("n/a" if cell is None else str(cell) for cell in row))
    target.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps({"schemaVersion": 1, "suites": results}, indent=2) + "\n"
    target.write_text(text, encoding="utf-8", newline="\n")
    print(f"wrote {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
