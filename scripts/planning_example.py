"""Print the worked purchase-planning example, or write it into docs/PURCHASE_PLANNING.md (--write)."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from smartshop.reporting.planning_example import planning_example_markdown  # noqa: E402

START, END = "<!-- planning-example:start -->", "<!-- planning-example:end -->"


def main() -> int:
    text = planning_example_markdown()
    if "--write" not in sys.argv:
        print(text)
        return 0
    doc = ROOT / "docs" / "PURCHASE_PLANNING.md"
    content = doc.read_text(encoding="utf-8")
    head, rest = content.split(START)
    _, tail = rest.split(END)
    doc.write_text(f"{head}{START}\n{text}{END}{tail}", encoding="utf-8")
    print(f"updated {doc}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
