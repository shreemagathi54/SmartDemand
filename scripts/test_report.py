"""Run the whole test suite and write the ACTUAL results into the documentation (Phase 11).

    python scripts/test_report.py            run pytest, print the summary only
    python scripts/test_report.py --write    run pytest, then update
                                             docs/TESTING.md   (§ "Latest recorded run", between markers)
                                             docs/TEST_CASES.md (Actual / Status columns of the automated cases)

Nothing is typed in by hand: every number comes from pytest's JUnit XML of this run. A run with failures is
still written (the documents must show failures, not hide them), and the script exits with pytest's code.
"""

from __future__ import annotations

import platform
import re
import sqlite3
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RUN_START, RUN_END = "<!-- test-run:start -->", "<!-- test-run:end -->"
CASES_START, CASES_END = "<!-- automated-cases:start -->", "<!-- automated-cases:end -->"


def run_pytest(xml_path: Path) -> int:
    cmd = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", f"--junitxml={xml_path}"]
    return subprocess.run(cmd, cwd=ROOT).returncode


def parse(xml_path: Path) -> dict:
    root = ET.parse(xml_path).getroot()
    suite = root if root.tag == "testsuite" else root.find("testsuite")
    cases = []
    for tc in suite.iter("testcase"):
        outcome = "passed"
        for child in tc:
            if child.tag in ("failure", "error", "skipped"):
                outcome = {"failure": "failed", "error": "error", "skipped": "skipped"}[child.tag]
        file = tc.get("classname", "").replace(".", "/")
        cases.append({"file": f"{file}.py", "name": tc.get("name", ""), "outcome": outcome,
                      "time": float(tc.get("time", 0) or 0)})
    return {"tests": int(suite.get("tests", 0)), "failures": int(suite.get("failures", 0)),
            "errors": int(suite.get("errors", 0)), "skipped": int(suite.get("skipped", 0)),
            "time": float(suite.get("time", 0)), "cases": cases}


def run_section(r: dict, exit_code: int, command: str) -> str:
    passed = r["tests"] - r["failures"] - r["errors"] - r["skipped"]
    by_file: dict[str, list[dict]] = defaultdict(list)
    for c in r["cases"]:
        by_file[c["file"]].append(c)
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    lines = [
        f"Recorded {now} by `{command}` (exit code {exit_code}).", "",
        f"- Platform: {platform.system()} {platform.release()} ({platform.machine()}); "
        f"Python {platform.python_version()}; SQLite {sqlite3.sqlite_version}.",
        f"- **{r['tests']} tests executed: {passed} passed, {r['failures']} failed, {r['errors']} errors, "
        f"{r['skipped']} skipped** in {r['time']:.1f} s.", "",
        "| Test file | Tests | Passed | Failed / error | Skipped |", "|---|---|---|---|---|",
    ]
    for f in sorted(by_file):
        cs = by_file[f]
        n = {o: sum(c["outcome"] == o for c in cs) for o in ("passed", "failed", "error", "skipped")}
        lines.append(f"| {f} | {len(cs)} | {n['passed']} | {n['failed'] + n['error']} | {n['skipped']} |")
    bad = [c for c in r["cases"] if c["outcome"] in ("failed", "error")]
    skipped = [c for c in r["cases"] if c["outcome"] == "skipped"]
    lines += ["", "Failed or erroring tests: " + (", ".join(f"`{c['file']}::{c['name']}`" for c in bad) or "none") + ".",
              "Skipped tests: " + (", ".join(f"`{c['file']}::{c['name']}`" for c in skipped) or "none") + "."]
    return "\n".join(lines) + "\n"


def fill_cases(doc: str, r: dict, stamp: str) -> str:
    """Fill the last two columns (Actual, Status) of each automated case row from this run."""
    head, rest = doc.split(CASES_START, 1)
    body, tail = rest.split(CASES_END, 1)
    outcome_by_test: dict[tuple[str, str], list[str]] = defaultdict(list)
    for c in r["cases"]:
        outcome_by_test[(c["file"], c["name"].split("[", 1)[0])].append(c["outcome"])
    out = []
    for line in body.splitlines():
        m = re.search(r"`(tests/[^`:]+\.py)::([A-Za-z0-9_]+)`", line)
        if line.startswith("| TC-") and m:
            cells = line.rstrip().rstrip("|").split("|")
            got = outcome_by_test.get((m.group(1), m.group(2)), [])
            if not got:
                actual, status = "not run", "NOT RUN"
            else:
                ok = sum(o == "passed" for o in got)
                actual = f"{ok}/{len(got)} case(s) passed ({stamp})"
                status = "PASS" if ok == len(got) else ("SKIPPED" if all(o == "skipped" for o in got) else "FAIL")
            cells[-2], cells[-1] = f" {actual} ", f" {status} "
            line = "|".join(cells) + "|"
        out.append(line)
    return head + CASES_START + "\n".join(out) + CASES_END + tail


def main() -> int:
    with tempfile.TemporaryDirectory() as d:
        xml_path = Path(d) / "junit.xml"
        code = run_pytest(xml_path)
        if not xml_path.exists():
            print("pytest did not produce a report; nothing written")
            return code or 1
        r = parse(xml_path)
    command = "python scripts/test_report.py --write"
    section = run_section(r, code, command)
    print(section)
    if "--write" in sys.argv:
        testing = ROOT / "docs" / "TESTING.md"
        text = testing.read_text(encoding="utf-8")
        a, rest = text.split(RUN_START, 1)
        _, b = rest.split(RUN_END, 1)
        testing.write_text(a + RUN_START + "\n" + section + RUN_END + b, encoding="utf-8")
        cases = ROOT / "docs" / "TEST_CASES.md"
        stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        cases.write_text(fill_cases(cases.read_text(encoding="utf-8"), r, stamp), encoding="utf-8")
        print(f"updated {testing} and {cases}")
    return code


if __name__ == "__main__":
    sys.exit(main())
