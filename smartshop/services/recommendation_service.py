"""Purchase recommendations: gather inputs, run the pure optimiser, validate, save, override.

* Temporary plan values (budget, capacity, review period, GST on/off, cost basis, per-item price,
  safety stock and lead time) live only in the plan's settings; shop_settings is never changed.
* Every saved line keeps a snapshot of its inputs, so overrides are re-validated against exactly
  what the plan was based on.
* The optimiser's plan is re-checked by the independent validator before saving; a violation is a
  bug and nothing is saved.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from datetime import date
from typing import Any

from smartshop.core import validation as v
from smartshop.core.errors import NotFoundError, SmartShopError, ValidationError
from smartshop.db.connection import transaction
from smartshop.db.repositories import audit
from smartshop.db.repositories import recommendations as repo
from smartshop.db.repositories import settings as settings_repo
from smartshop.db.repositories import suppliers as sup_repo
from smartshop.optimization import ALGORITHM_VERSION
from smartshop.optimization.allocator import build_plan
from smartshop.optimization.costing import EXCL, INCL, unit_budget_paise
from smartshop.optimization.model import Offer, Plan, PlanItem, PlanSettings
from smartshop.optimization.validator import Violation, validate
from smartshop.services import forecast_service as fs

HARD_VIOLATIONS = {"NO_SUPPLIER", "NOT_ACTIVE", "NEGATIVE", "UNKNOWN_ITEM"}


class OverrideViolationError(SmartShopError):
    def __init__(self, message: str, violations: list[Violation]):
        super().__init__(message)
        self.violations = violations


@dataclass
class PlanOptions:
    """Values for THIS plan only. None = use the saved shop setting / supplier data."""
    budget_paise: int | None = None
    storage_capacity_litres: float | None = None
    review_period_months: int | None = None
    include_gst: bool = True
    cost_basis: str = "ESTIMATED"
    unit_price_overrides: dict[int, tuple[int, str, int]] = field(default_factory=dict)   # vid: (paise, basis, gst_bp)
    safety_stock_overrides: dict[int, int] = field(default_factory=dict)
    lead_time_overrides: dict[int, int] = field(default_factory=dict)
    forecast_run_id: int | None = None
    note: str = ""


@dataclass(frozen=True)
class PlanResult:
    run_id: int
    lines: int
    buying: int
    unmet: int
    total_budget_paise: int
    total_litres: float
    duplicate: bool = False         # True: this submission was already saved; run_id is the earlier plan


COST_SOURCE_PREFIX = (("ESTIMATE_PRICE_LIST", "Estimate (price list)"), ("ACTUAL_LAST_PURCHASE", "Actual: last purchase"),
                      ("PLAN_OVERRIDE", "Owner's price for this plan"))


def cost_source_label(source: str | None) -> str:
    """'ACTUAL_LAST_PURCHASE #4 (2026-09-01)' -> 'Actual: last purchase #4 (2026-09-01)' (keeps the detail).
    Used by the Stock Optimizer page and the plan report, so both say the same words."""
    if not source:
        return "—"
    for code, words in COST_SOURCE_PREFIX:
        if source.startswith(code):
            return words + source[len(code):]
    return source


# ---------------------------------------------------------------- inputs
def _choose_offer(offers: list[dict], include_gst: bool) -> dict | None:
    usable = [o for o in offers if o["is_usable"]]
    pool = usable or offers
    if not pool:
        return None
    key = lambda o: (-o["is_preferred"], unit_budget_paise(o["unit_cost_paise"], o["gst_rate_bp"],  # noqa: E731
                                                           INCL if o["price_includes_gst"] else EXCL, include_gst), o["id"])
    return sorted(pool, key=key)[0]


def gather_inputs(conn, opts: PlanOptions) -> tuple[list[PlanItem], PlanSettings, float, dict, list[str]]:
    shop = settings_repo.get_settings(conn)
    budget = shop["default_budget_paise"] if opts.budget_paise is None else v.integer("Budget (paise)", opts.budget_paise, minimum=0)
    capacity = shop["storage_capacity_litres"] if opts.storage_capacity_litres is None else float(opts.storage_capacity_litres)
    if capacity < 0:
        raise ValidationError("Storage capacity", "cannot be negative")
    review = shop["review_period_months"] if opts.review_period_months is None else \
        v.integer("Review period (months)", opts.review_period_months, minimum=1, maximum=6)
    if opts.cost_basis not in ("ESTIMATED", "LAST_ACTUAL"):
        raise ValidationError("Cost basis", "must be ESTIMATED or LAST_ACTUAL")
    settings = PlanSettings(budget, capacity, review, bool(opts.include_gst), opts.cost_basis)

    run_id = opts.forecast_run_id or fs.latest_run_id(conn)
    if run_id is None:
        raise ValidationError("Forecast", "run a forecast first (Predictions page); purchases are planned from it")
    run = fs.get_run(conn, run_id)
    notes = []
    if run["as_of_month"] != fs.current_month():
        notes.append(f"Forecast run #{run_id} was made for {run['as_of_month']}, not the current month; "
                     "consider running a new forecast.")
    forecasts = {r["variant_id"]: tuple(f["forecast_qty"] for f in r["forecasts"]) for r in fs.run_summary(conn, run_id)}

    offers_by_variant: dict[int, list[dict]] = {}
    for o in sup_repo.all_offers(conn):
        offers_by_variant.setdefault(o["variant_id"], []).append(o)
    actuals = repo.last_actual_costs(conn) if opts.cost_basis == "LAST_ACTUAL" else {}

    items = []
    for row in repo.variants_for_planning(conn):
        vid = row["id"]
        o = _choose_offer(offers_by_variant.get(vid, []), settings.include_gst)
        offer = None
        if o:
            price, basis, gst, source = (o["unit_cost_paise"], INCL if o["price_includes_gst"] else EXCL,
                                         o["gst_rate_bp"], "ESTIMATE_PRICE_LIST")
            if opts.cost_basis == "LAST_ACTUAL":
                a = actuals.get((vid, o["supplier_id"]))
                if a:
                    price, basis, gst = a["actual_unit_cost_paise"], EXCL, a["gst_rate_bp"]
                    source = f"ACTUAL_LAST_PURCHASE #{a['purchase_id']} ({a['order_date']})"
                else:
                    source = "ESTIMATE_PRICE_LIST (no purchase history from this supplier)"
            if vid in opts.unit_price_overrides:
                p, b, g = opts.unit_price_overrides[vid]
                price = v.integer("Plan price (paise)", p, minimum=0)
                basis = b if b in (EXCL, INCL) else EXCL
                gst = v.integer("Plan GST (basis points)", g, minimum=0, maximum=10000)
                source = "PLAN_OVERRIDE"
            lead = opts.lead_time_overrides.get(vid, o["lead_time_days"])
            offer = Offer(o["id"], o["supplier_name"], price, gst, basis, o["pack_size"], o["min_order_packs"],
                          v.integer("Lead time (days)", lead, minimum=0, maximum=365), bool(o["is_usable"]), source)
        safety = v.integer("Safety stock", opts.safety_stock_overrides.get(vid, row["safety_stock"]), minimum=0)
        items.append(PlanItem(vid, row["sku"], row["status"], forecasts.get(vid, ()), max(0, row["stock"]),
                              row["on_order"], safety, row["storage_litres_per_unit"], offer))
        if row["stock"] < 0:
            notes.append(f"{row['sku']}: recorded stock is {row['stock']} (below zero); treated as 0 — do a stock count.")
    used = sum((i.stock + i.on_order) * i.storage_litres_per_unit for i in items)
    return items, settings, used, run, notes


def _item_snapshot(i: PlanItem) -> dict[str, Any]:
    return asdict(i)


def _item_from_snapshot(d: dict[str, Any]) -> PlanItem:
    offer = Offer(**d["offer"]) if d.get("offer") else None
    return PlanItem(d["variant_id"], d["sku"], d["status"], tuple(d["forecast"]), d["stock"], d["on_order"],
                    d["safety_stock"], d["storage_litres_per_unit"], offer)


# ---------------------------------------------------------------- create
def _existing_plan(conn, run_id: int) -> PlanResult:
    plan = get_plan(conn, run_id)
    return PlanResult(run_id, len(plan["lines"]), sum(1 for ln in plan["lines"] if ln["original_packs"]),
                      len(plan["unmet"]), plan["totals"]["original_budget_paise"], plan["totals"]["original_litres"],
                      duplicate=True)


def create_plan(conn, opts: PlanOptions | None = None, submission_key: str | None = None) -> PlanResult:
    """submission_key: one-time key of the form submission; a repeat returns the first plan (duplicate=True)."""
    key = v.text("Submission key", submission_key, max_len=64) if submission_key else None
    if key and (prior := repo.find_run_by_submission(conn, key)):
        return _existing_plan(conn, prior["id"])
    opts = opts or PlanOptions()
    items, settings, used, frun, notes = gather_inputs(conn, opts)
    plan: Plan = build_plan(items, settings, used)
    plan.notes = notes + plan.notes
    violations = validate(items, {ln.item.variant_id: ln.packs for ln in plan.lines}, settings, used)
    if violations:      # would be a bug in the allocator: never save a plan that breaks a constraint
        raise RuntimeError("Internal check failed; plan not saved: " + "; ".join(x.message for x in violations))
    plan_settings = {**settings.to_dict(), "forecast_run_id": frun["id"], "forecast_as_of": frun["as_of_month"],
                     "unit_price_overrides": {str(k): list(x) for k, x in opts.unit_price_overrides.items()},
                     "safety_stock_overrides": {str(k): x for k, x in opts.safety_stock_overrides.items()},
                     "lead_time_overrides": {str(k): x for k, x in opts.lead_time_overrides.items()},
                     "algorithm_version": ALGORITHM_VERSION}
    fingerprint = hashlib.sha256(json.dumps({"settings": plan_settings, "items": [_item_snapshot(i) for i in items]},
                                            sort_keys=True).encode()).hexdigest()
    with transaction(conn):
        if key and (prior := repo.find_run_by_submission(conn, key)):     # re-check inside the write lock
            return _existing_plan(conn, prior["id"])
        run_id = repo.insert_run(conn, frun["id"], settings.budget_paise, plan.storage_free,
                                 int(settings.review_period_months), ALGORITHM_VERSION, plan_settings, fingerprint,
                                 settings.include_gst, settings.cost_basis, settings.storage_capacity_litres, used,
                                 plan.notes, opts.note.strip()[:300], key)
        for ln in plan.lines:
            o = ln.item.offer
            repo.insert_line(conn, run_id, ln.item.variant_id, o.offer_id if o else None, ln.urgency, ln.target_qty,
                             ln.packs, o.pack_size if o else None, o.unit_price_paise if o else None,
                             o.gst_bp if o else None, o.price_basis if o else None, o.cost_source if o else "",
                             o.min_order_packs if o else None, ln.item.storage_litres_per_unit, ln.priority,
                             ln.need_qty, ln.protect_qty, ln.packs_wanted, ln.reason_code, ln.explanation,
                             {**_item_snapshot(ln.item), "demand_cover": ln.demand_cover, "demand_lead": ln.demand_lead,
                              "cover_months": ln.cover_months, "steps": ln.steps})
        audit.record(conn, "recommendation_run", run_id, "PLAN",
                     after={"budget_paise": settings.budget_paise, "total_budget_paise": plan.total_budget_paise,
                            "storage_free": plan.storage_free, "litres": plan.total_litres,
                            "unmet_items": len(plan.unmet), "forecast_run_id": frun["id"], "sha256": fingerprint})
    return PlanResult(run_id, len(plan.lines), sum(1 for ln in plan.lines if ln.packs), len(plan.unmet),
                      plan.total_budget_paise, plan.total_litres)


# ---------------------------------------------------------------- reading
def get_plan(conn, run_id: int) -> dict[str, Any]:
    run = repo.get_run(conn, run_id)
    if run is None:
        raise NotFoundError(f"Plan {run_id} does not exist.")
    lines = repo.plan_lines(conn, run_id)
    items = [_item_from_snapshot(ln["inputs"]) for ln in lines]
    s = run["settings"]
    settings = PlanSettings(s["budget_paise"], s["storage_capacity_litres"], s["review_period_months"],
                            s["include_gst"], s["cost_basis"])
    effective = {ln["variant_id"]: ln["effective_packs"] for ln in lines}
    run["lines"] = lines
    run["totals"] = {
        "original_budget_paise": sum(ln["original_budget_paise"] for ln in lines),
        "effective_budget_paise": sum(ln["effective_budget_paise"] for ln in lines),
        "original_cash_paise": sum(ln["original_cash_paise"] for ln in lines),
        "effective_cash_paise": sum(ln["effective_cash_paise"] for ln in lines),
        "effective_gst_paise": sum(ln["effective_gst_paise"] for ln in lines),
        "original_litres": sum(ln["original_litres"] for ln in lines),
        "effective_litres": sum(ln["effective_litres"] for ln in lines),
    }
    run["effective_violations"] = [x.message for x in validate(items, effective, settings, run["storage_used_before"])]
    run["unmet"] = [ln for ln in lines if ln["need_qty"] > ln["original_qty"]]
    return run


def list_plans(conn) -> list[dict[str, Any]]:
    return repo.list_runs(conn)


# ---------------------------------------------------------------- owner decisions
def set_override(conn, line_id: int, packs: int, reason: str, accept_violations: bool = False) -> list[str]:
    """Owner's quantity for one line (in packs). The original line is never changed."""
    packs = v.integer("Packs", packs, minimum=0, maximum=100_000)
    reason = v.text("Reason", reason, max_len=300)
    with transaction(conn):
        line = repo.get_line(conn, line_id)
        if line is None:
            raise NotFoundError(f"Recommendation line {line_id} does not exist.")
        if line["run_status"] != "DRAFT":
            raise ValidationError("Plan", f"plan is {line['run_status'].lower()}; overrides are only allowed on a draft")
        plan = get_plan(conn, line["run_id"])
        items = [_item_from_snapshot(ln["inputs"]) for ln in plan["lines"]]
        effective = {ln["variant_id"]: ln["effective_packs"] for ln in plan["lines"]}
        effective[line["variant_id"]] = packs
        s = plan["settings"]
        settings = PlanSettings(s["budget_paise"], s["storage_capacity_litres"], s["review_period_months"],
                                s["include_gst"], s["cost_basis"])
        violations = validate(items, effective, settings, plan["storage_used_before"])
        hard = [x for x in violations if x.code in HARD_VIOLATIONS and x.variant_id == line["variant_id"]]
        if hard:
            raise OverrideViolationError("Override refused: " + "; ".join(x.message for x in hard), hard)
        if violations and not accept_violations:
            raise OverrideViolationError(
                "Override would break plan limits: " + "; ".join(x.message for x in violations)
                + ". Tick 'accept' to record it anyway (the violation is stored with the override).", violations)
        before = repo.get_override(conn, line_id)
        repo.upsert_override(conn, line_id, packs, reason, [x.message for x in violations])
        audit.record(conn, "recommendation_override", line_id, "OVERRIDE",
                     before={"packs": before["override_packs"], "reason": before["reason"]} if before
                     else {"packs": line["recommended_packs"], "original": True},
                     after={"packs": packs, "accepted_violations": [x.message for x in violations]}, reason=reason)
    return [x.message for x in violations]


def clear_override(conn, line_id: int, reason: str) -> None:
    reason = v.text("Reason", reason, max_len=300)
    with transaction(conn):
        line = repo.get_line(conn, line_id)
        if line is None:
            raise NotFoundError(f"Recommendation line {line_id} does not exist.")
        if line["run_status"] != "DRAFT":
            raise ValidationError("Plan", f"plan is {line['run_status'].lower()}; overrides are only allowed on a draft")
        before = repo.get_override(conn, line_id)
        if before is None:
            raise ValidationError("Override", "this line has no override")
        repo.delete_override(conn, line_id)
        audit.record(conn, "recommendation_override", line_id, "CLEAR",
                     before={"packs": before["override_packs"], "reason": before["reason"]}, reason=reason)


def finalise(conn, run_id: int) -> None:
    with transaction(conn):
        plan = get_plan(conn, run_id)
        if plan["status"] != "DRAFT":
            raise ValidationError("Plan", f"plan is already {plan['status'].lower()}")
        accepted = {m for ln in plan["lines"] for m in ln["override_violations"]}
        unaccepted = [m for m in plan["effective_violations"] if m not in accepted]
        if unaccepted:
            raise ValidationError("Plan", "cannot finalise with violations nobody accepted: " + "; ".join(unaccepted))
        repo.set_status(conn, run_id, "FINALISED")
        audit.record(conn, "recommendation_run", run_id, "FINALISE",
                     after={"effective_budget_paise": plan["totals"]["effective_budget_paise"],
                            "accepted_violations": plan["effective_violations"]})


def discard(conn, run_id: int, reason: str) -> None:
    reason = v.text("Reason", reason, max_len=300)
    with transaction(conn):
        plan = get_plan(conn, run_id)
        if plan["status"] != "DRAFT":
            raise ValidationError("Plan", f"plan is already {plan['status'].lower()}")
        repo.set_status(conn, run_id, "DISCARDED")
        audit.record(conn, "recommendation_run", run_id, "DISCARD", reason=reason)
