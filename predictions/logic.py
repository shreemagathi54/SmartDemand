from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from datetime import date
from typing import Any

import numpy as np

from common import core as validation
from common import repositories as audit
from common import repositories as sales_repo
from common.core import NotFoundError, ValidationError
from common.database import transaction
from common.files import parse_month
from common.scl.applied import trend_working, TrendWorking
from predictions import forecasting as q
from predictions import repository as repo
from predictions.forecasting import (ALGORITHM_VERSION, forecast_series, METHODS, NO_DATA, prepare_series, Settings, VariantForecast)


@dataclass(frozen=True)
class RunResult:
    run_id: int
    as_of_month: str
    variants: int
    tested: int
    untested: int
    no_data: int
    duplicate: bool = False         # True: this submission was already saved; run_id is the earlier run


def _existing_run(conn, run: dict[str, Any]) -> RunResult:
    c = repo.status_counts(conn, run["id"])
    return RunResult(run["id"], run["as_of_month"], run["variant_count"], c.get("TESTED", 0), c.get("UNTESTED", 0),
                     c.get(NO_DATA, 0), duplicate=True)


def current_month(today: date | None = None) -> str:
    t = today or date.today()
    return f"{t.year:04d}-{t.month:02d}"


def _observations(conn, variant_id: int) -> tuple[dict[str, float], dict[str, str]]:
    rows = sales_repo.monthly_series(conn, variant_id)
    return {r["month"]: float(r["quantity"]) for r in rows}, {r["month"]: r["source"] for r in rows}


def method_choices() -> list[dict[str, Any]]:
    return [{"code": m.code, "label": m.label, "min_history": m.min_history, "formula": m.formula}
            for m in sorted(METHODS.values(), key=lambda m: m.complexity)]


def run_forecast(conn, as_of_month: str | None = None, settings: Settings | None = None,
                 manual_methods: dict[int, tuple[str, str]] | None = None, variant_ids: list[int] | None = None,
                 note: str = "", today: date | None = None, submission_key: str | None = None) -> RunResult:
    """Forecast every non-discontinued variant (or a subset) and save the run.

    manual_methods: {variant_id: (method_code, reason)} to override the automatic choice.
    submission_key: one-time key of the form submission; a repeat returns the first run (duplicate=True).
    """
    key = validation.text("Submission key", submission_key, max_len=64) if submission_key else None
    if key and (prior := repo.find_run_by_submission(conn, key)):
        return _existing_run(conn, prior)
    settings = settings or Settings()
    this_month = current_month(today)
    try:
        as_of = parse_month(as_of_month) if as_of_month else this_month
    except ValueError as exc:
        raise ValidationError("Forecast month", str(exc)) from None
    if as_of > this_month:
        raise ValidationError("Forecast month", "cannot be later than the current month")
    manual_methods = manual_methods or {}
    for vid, (code, _) in manual_methods.items():
        if code not in METHODS:
            raise ValidationError("Method", f"unknown method '{code}' for variant {vid}")

    variants = repo.variants_for_forecasting(conn, variant_ids)
    if variant_ids and len(variants) != len(set(variant_ids)):
        raise NotFoundError("Some selected items do not exist or are discontinued (not forecast).")

    computed: list[tuple[dict, VariantForecast, dict[str, str]]] = []
    for v in variants:
        obs, sources = _observations(conn, v["id"])
        series = prepare_series(obs, as_of, settings.max_history, settings.missing_policy)
        code, reason = manual_methods.get(v["id"], (None, ""))
        try:
            vf = forecast_series(series, settings, code, reason)
        except ValueError as exc:
            raise ValidationError(f"Method for {v['sku']}", str(exc)) from None
        if v["status"] == "PAUSED":
            vf.flags.append(q.Flag("ITEM_PAUSED", q.WARNING, "The item is marked Temporarily Unavailable."))
        computed.append((v, vf, sources))

    snapshot = {v["sku"]: [[m, float(x), o] for m, x, o in zip(vf.series.months, vf.series.values, vf.series.origins)]
                for v, vf, _ in computed}
    fingerprint = hashlib.sha256(json.dumps({"as_of": as_of, "inputs": snapshot}, sort_keys=True).encode()).hexdigest()

    with transaction(conn):
        if key and (prior := repo.find_run_by_submission(conn, key)):     # re-check inside the write lock
            return _existing_run(conn, prior)
        run_id = repo.insert_run(conn, as_of, settings.horizon, settings.max_history, ALGORITHM_VERSION,
                                 settings.to_dict(), fingerprint, len(computed), note.strip()[:300], key)
        for v, vf, sources in computed:
            _save_variant(conn, run_id, v["id"], vf, sources)
        counts = {s: sum(1 for _, vf, _ in computed if vf.status == s) for s in ("TESTED", "UNTESTED", NO_DATA)}
        audit.record(conn, "forecast_run", run_id, "FORECAST",
                     after={"as_of_month": as_of, "algorithm_version": ALGORITHM_VERSION, "input_sha256": fingerprint,
                            "variants": len(computed), **counts,
                            "manual": {str(k): v[0] for k, v in manual_methods.items()}})
    return RunResult(run_id, as_of, len(computed), counts["TESTED"], counts["UNTESTED"], counts[NO_DATA])


def _save_variant(conn, run_id: int, variant_id: int, vf: VariantForecast, sources: dict[str, str]) -> None:
    repo.insert_variant(conn, run_id, variant_id, vf.status, vf.series.n, vf.selection_mode,
                        [asdict(f) for f in vf.flags], vf.method_details, vf.range_note, vf.explanation)
    repo.insert_inputs(conn, run_id, variant_id,
                       [(m, float(x), o, sources.get(m, "NONE"))
                        for m, x, o in zip(vf.series.months, vf.series.values, vf.series.origins)])
    if vf.status == NO_DATA:
        return
    codes = list(vf.evaluations) or [vf.method]
    for code in codes:
        ev = vf.evaluations.get(code)
        mt = ev.metrics if ev else None
        repo.insert_evaluation(conn, run_id, variant_id, code, mt and mt.mae, mt and mt.rmse, mt and mt.wape,
                               mt and mt.bias, mt.n_origins if mt else 0, mt.n_errors if mt else 0,
                               ev.skill_vs_naive if ev else None, code == vf.method,
                               vf.reason if code == vf.method else "")
    for f in vf.forecasts:
        repo.insert_result(conn, run_id, variant_id, f.month, f.quantity, f.range_low, f.range_high)


# ---------------------------------------------------------------- reading
def list_runs(conn) -> list[dict[str, Any]]:
    return repo.list_runs(conn)


def latest_run_id(conn) -> int | None:
    runs = repo.list_runs(conn)
    return runs[0]["id"] if runs else None


def get_run(conn, run_id: int) -> dict[str, Any]:
    run = repo.get_run(conn, run_id)
    if run is None:
        raise NotFoundError(f"Forecast run {run_id} does not exist.")
    return run


def run_summary(conn, run_id: int) -> list[dict[str, Any]]:
    get_run(conn, run_id)
    return repo.run_summary(conn, run_id)


def variant_detail(conn, run_id: int, variant_id: int) -> dict[str, Any]:
    row = repo.variant_row(conn, run_id, variant_id)
    if row is None:
        raise NotFoundError(f"Run {run_id} has no forecast for item {variant_id}.")
    return {**row, "inputs": repo.inputs(conn, run_id, variant_id),
            "evaluations": repo.evaluations(conn, run_id, variant_id),
            "forecasts": repo.results(conn, run_id, variant_id)}


def trend_numerics(conn, run_id: int, variant_id: int) -> TrendWorking | None:
    """How the TREND line for this item's saved history is computed and checked: Gauss-Seidel solves the
    least-squares normal equations, Jacobi solves them again independently, and the power / inverse power
    methods give the largest / smallest eigenvalue of XᵀX (its condition number). None below 4 months."""
    inputs = variant_detail(conn, run_id, variant_id)["inputs"]
    if len(inputs) < METHODS["TREND"].min_history:
        return None
    return trend_working(np.array([float(i["quantity"]) for i in inputs]))


def reproduce(conn, run_id: int, variant_id: int) -> dict[str, Any]:
    """Re-compute a saved forecast from its stored input snapshot and settings; report any difference."""
    run = get_run(conn, run_id)
    detail = variant_detail(conn, run_id, variant_id)
    if run["algorithm_version"] != ALGORITHM_VERSION:
        return {"matches": False, "reason": f"saved with algorithm {run['algorithm_version']}, "
                                            f"current is {ALGORITHM_VERSION}"}
    s = run["settings"]
    settings = Settings(**{k: s[k] for k in Settings.__dataclass_fields__})
    # all stored months, including assumed zeros, so the window is rebuilt exactly as saved
    obs = {r["month"]: r["quantity"] for r in detail["inputs"]}
    series = prepare_series(obs, run["as_of_month"], settings.max_history, settings.missing_policy)
    chosen = next((e for e in detail["evaluations"] if e["is_chosen"]), None)
    manual = chosen["method"] if detail["selection_mode"] == "MANUAL" else None
    vf = forecast_series(series, settings, manual)
    recomputed = [(f.month, f.quantity, f.range_low, f.range_high) for f in vf.forecasts]
    saved = [(r["target_month"], r["forecast_qty"], r["range_low"], r["range_high"]) for r in detail["forecasts"]]
    same_inputs = [(m, float(x)) for m, x in zip(series.months, series.values)] == \
                  [(r["month"], r["quantity"]) for r in detail["inputs"]]
    ok = same_inputs and recomputed == saved and (vf.method == (chosen["method"] if chosen else None))
    return {"matches": ok, "saved": saved, "recomputed": recomputed, "method": vf.method,
            "reason": "identical" if ok else "differs"}
