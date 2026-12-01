"""Print the worked forecasting example, or write it into docs/FORECASTING.md (--write)."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from smartshop.reporting.forecast_example import worked_example_markdown  # noqa: E402

START, END = "<!-- worked-example:start -->", "<!-- worked-example:end -->"


def main() -> int:
    text = worked_example_markdown()
    if "--write" not in sys.argv:
        print(text)
        return 0
    doc = ROOT / "docs" / "FORECASTING.md"
    content = doc.read_text(encoding="utf-8")
    head, rest = content.split(START)
    _, tail = rest.split(END)
    doc.write_text(f"{head}{START}\n{text}{END}{tail}", encoding="utf-8")
    print(f"updated {doc}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
