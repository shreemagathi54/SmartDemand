"""Print the column-level schema reference, or write it into docs/DATABASE_DESIGN.md (--write)."""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from smartshop.config import AppPaths, DataMode  # noqa: E402
from smartshop.db.connection import connect  # noqa: E402
from smartshop.db.database import create_database  # noqa: E402
from smartshop.db.schema_doc import END, START, render_markdown  # noqa: E402


def generate() -> str:
    with tempfile.TemporaryDirectory() as d:
        conn = connect(create_database(Path(d) / "schema.db", DataMode.TEST, AppPaths(Path(d) / "data")))
        try:
            return render_markdown(conn)
        finally:
            conn.close()


def main() -> None:
    text = generate()
    if "--write" not in sys.argv:
        print(text)
        return
    doc = ROOT / "docs" / "DATABASE_DESIGN.md"
    content = doc.read_text(encoding="utf-8")
    head, rest = content.split(START, 1)
    _, tail = rest.split(END, 1)
    doc.write_text(head + START + "\n" + text + END + tail, encoding="utf-8")
    print(f"updated {doc}")


if __name__ == "__main__":
    main()
