"""docs/PURCHASE_PLANNING.md §8 must be exactly what the optimiser produces today."""

from smartshop.reporting.planning_example import ITEMS, SETTINGS, STORAGE_USED, planning_example_markdown
from smartshop.optimization.allocator import build_plan


def test_doc_matches_optimiser(project_root):
    doc = (project_root / "docs" / "PURCHASE_PLANNING.md").read_text(encoding="utf-8")
    block = doc.split("<!-- planning-example:start -->\n")[1].split("<!-- planning-example:end -->")[0]
    assert block == planning_example_markdown(), "Run: python scripts/planning_example.py --write"


def test_example_hand_checks():
    plan = build_plan(ITEMS, SETTINGS, STORAGE_USED)
    by = {ln.item.sku: ln for ln in plan.lines}
    assert (by["GP-BLU-05"].excl_paise, by["GP-BLU-05"].gst_paise) == (51000, 9180)       # 60 × 8.50, 18 %
    assert (by["NB-172-RL"].cash_paise, by["NB-172-RL"].gst_paise) == (172032, 18432)     # 48 × 35.84 incl 12 %
    assert SETTINGS.budget_paise - plan.total_cash_paise == 3628                          # ₹36.28 left < 1 pack ₹100.30
    assert by["CRAY-24"].reason_code == "NO_SUPPLIER" and by["GP-BLK-05"].reason_code == "ITEM_PAUSED"
