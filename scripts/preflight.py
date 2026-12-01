"""Run start-up checks and print a readable report.

Usage (from the project folder):  python scripts/preflight.py
Exit code: 0 = all PASS/WARN, 1 = at least one FAIL.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from smartshop import APP_NAME, __version__  # noqa: E402
from smartshop.preflight import FAIL, overall_status, run_all  # noqa: E402


def main() -> int:
    print(f"{APP_NAME} v{__version__} — preflight checks")
    results = run_all()
    for r in results:
        print(f"  [{r.status}] {r.name}: {r.message}")
    status = overall_status(results)
    print(f"Overall: {status}")
    return 1 if status == FAIL else 0


if __name__ == "__main__":
    raise SystemExit(main())
