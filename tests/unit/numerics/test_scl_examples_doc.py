"""docs/SCL_METHODS_LAB.md §8 must be exactly what the numerics code produces today."""

from smartshop.numerics import lab
from smartshop.reporting.scl_examples import CASES, scl_examples_markdown


def test_doc_matches_code(project_root):
    doc = (project_root / "docs" / "SCL_METHODS_LAB.md").read_text(encoding="utf-8")
    block = doc.split("<!-- scl-examples:start -->\n")[1].split("<!-- scl-examples:end -->")[0]
    assert block == scl_examples_markdown(), "Run: python scripts/scl_examples.py --write"


def test_doc_examples_cover_every_method_and_failure_statuses():
    methods = {m for _, m, _ in CASES}
    assert methods == set(lab.METHODS)
    statuses = {lab.run(m, p).status for _, m, p in CASES}
    assert {"CONVERGED", "COMPUTED", "DIVERGED", "NOT_CONVERGED", "FAILED"} <= statuses
