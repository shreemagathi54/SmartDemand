"""Print the worked SCL Lab examples, or write it into docs/SCL_METHODS_LAB.md (--write)."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from smartshop.reporting.scl_examples import scl_examples_markdown  # noqa: E402

START, END = "<!-- scl-examples:start -->", "<!-- scl-examples:end -->"


def main() -> int:
    text = scl_examples_markdown()
    if "--write" not in sys.argv:
        print(text)
        return 0
    doc = ROOT / "docs" / "SCL_METHODS_LAB.md"
    content = doc.read_text(encoding="utf-8")
    head, rest = content.split(START)
    _, tail = rest.split(END)
    doc.write_text(f"{head}{START}\n{text}{END}{tail}", encoding="utf-8")
    print(f"updated {doc}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
