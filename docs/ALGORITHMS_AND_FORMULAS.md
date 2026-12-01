# Algorithms and Formulas

Every formula used by the Smart Demand Prediction & Optimization System, as implemented:

- the formula and the code that implements it;
- the assumptions;
- a sample calculation;
- where the method is suitable, and where it is not.

**Where the numbers come from.** Every sample calculation below either comes from an automated test (the test
is named) or was recomputed with the project's own functions while this document was written (marked
"computed with `function`"). Longer worked examples are generated from the code and kept in sync by tests:

- [FORECASTING.md §9](FORECASTING.md#9-worked-example-synthetic-data-generated-by-the-engine);
- [PURCHASE_PLANNING.md §8](PURCHASE_PLANNING.md#8-worked-example-synthetic-generated-by-the-optimiser);
- [SCL_METHODS_LAB.md §8](SCL_METHODS_LAB.md#8-worked-examples-generated-from-the-code).

All data in this document is synthetic.

## Contents

1. [Notation and units](#1-notation-and-units)
2. [Money and GST](#2-money-and-gst)
3. [The monthly sales series](#3-the-monthly-sales-series)
4. [Data-quality checks](#4-data-quality-checks)
5. [Forecasting methods](#5-forecasting-methods)
6. [Holdout evaluation and error metrics](#6-holdout-evaluation-and-error-metrics)
7. [Method selection and the past-error range](#7-method-selection-and-the-past-error-range)
8. [Stock calculations](#8-stock-calculations)
9. [Purchase targets and urgency](#9-purchase-targets-and-urgency)
10. [Purchase optimisation: constraints and allocation](#10-purchase-optimisation-constraints-and-allocation)
11. [SCL numerical methods](#11-scl-numerical-methods)
12. [Which method for which task](#12-which-method-for-which-task)

## 1. Notation and units

| Symbol | Meaning | Unit / type |
|---|---|---|
| y₁ … yₙ | monthly sales of one item, oldest first, n ≤ 12 complete months | units (integers ≥ 0) |
| F, F(n+k) | forecast for a future month | units (may be fractional) |
| e = F − A | forecast error (forecast minus actual) | units |
| p | price per unit | integer paise (₹1 = 100 paise) |
| r | GST rate | integer basis points (18 % = 1800) |
| q | quantity | whole units |
| P | packs | whole packs |
| S | safety stock | units |
| L | lead time | days → months by ÷ 30.4375 |
| R | review period (time between purchase decisions) | months, 1–6 |
| B, C | budget, storage capacity | paise, litres |

**Rounding rule for money:** "half up" to the nearest paisa, done with integers:
`round_half_up(n / d) = (2n + d) div (2d)` (`optimization/costing.py::round_half_up_div`).

## 2. Money and GST

Implemented in `smartshop/optimization/costing.py`, `smartshop/core/money.py` and the view `v_recommendation_line`.
A test compares the SQL and Python versions on 120 random cases.

**Line cost.** GST is computed once per line (quantity × price), never per unit:

| Price basis | Excluding GST | GST | Cash (what leaves the shop) |
|---|---|---|---|
| EXCL (GST added on top) | excl = q·p | GST = round(excl · r / 10000) | excl + GST |
| INCL (GST already inside) | cash − GST | GST = round(cash · r / (10000 + r)) | cash = q·p |

The amount checked against the budget is the cash amount when the plan includes GST, and the amount excluding GST
otherwise.

**Sample calculations:**

| Case | Calculation | Source |
|---|---|---|
| 10 × ₹8.50 at 18 %, price excludes GST | excl = 8500 p; GST = round(8500 × 1800 / 10000) = 1530 p; cash = 10030 p = **₹100.30** | `test_exclusive_price_adds_gst` |
| 10 × ₹10.03 at 18 %, price includes GST | cash = 10030 p; GST = round(10030 × 1800 / 11800) = 1530 p; excl = **₹85.00** | `test_inclusive_price_contains_gst` |
| 3 × ₹0.05 at 5 % | per unit, 0.25 p would round to 0 each time; per line, 0.75 p rounds to **1 p** | `test_gst_rounded_per_line_not_per_unit` |
| 48 × ₹35.84 at 12 %, price includes GST | cash = 172032 p; GST = round(172032 × 1200 / 11200) = 18432 p; excl = 153600 p | computed with `line_cost` |

**Why integers?** Binary floating point cannot store 0.10 exactly, so 0.10 + 0.20 ≠ 0.30 in floats. Stored as
paise, 10 + 20 = 30 exactly. This is checked in SQLite by `test_money_round_trip_through_the_database`.

**Display.** `format_inr` uses Indian digit grouping: 12345678 paise → **₹1,23,456.78**
(`test_format_inr_indian_grouping`).

## 3. The monthly sales series

Implemented in `smartshop/forecasting/series.py`, the view `v_monthly_sales` and `sales_service`.

1. **One source per item-month (D-006).** The month's figure is either the sum of its active (non-voided) dated
   sales, or the owner's monthly total, never both. Both the service and database triggers refuse the second
   source. Without this rule, 42 units from bills plus a typed total of 40 would count as 82.
2. **Complete months only.** A forecast made in October uses history up to September and forecasts October,
   November and December. A half-finished month would look like a sudden drop.
3. **At most the latest 12 complete months** (D-007).
4. **Missing months** after the first recorded month are treated as **0** and listed in the
   `ASSUMED_ZERO_MONTHS` warning (D-041). A setting (`missing_policy`) can instead use only the latest unbroken
   run of recorded months.
5. **Discontinued items are not forecast.** Paused items are forecast with a flag.

## 4. Data-quality checks

Implemented in `smartshop/forecasting/quality.py`. Flags describe the data; **they never change it**.

| Flag | Rule | Severity |
|---|---|---|
| NO_DATA | no complete month recorded (no forecast is made) | WARNING |
| INSUFFICIENT_HISTORY | n < 6 | WARNING |
| ASSUMED_ZERO_MONTHS | some months had no record and were set to 0 | WARNING |
| NEGATIVE_CLIPPED | a negative quantity was treated as 0 (cannot occur under this database's rules) | WARNING |
| ALL_ZERO | every month is 0 (no further checks) | WARNING |
| INTERMITTENT | ≥ 50 % of months are 0 (needs n ≥ 4) | WARNING |
| NO_RECENT_SALES | the last 3 complete months are 0 (needs n ≥ 3) | WARNING |
| OUTLIERS | \|modified z-score\| > 3.5, unusually high **or** low (needs n ≥ 4) | WARNING |
| HIGH_VARIABILITY | sample standard deviation (n − 1) / mean > 1 (needs n ≥ 4) | WARNING |
| GAP_EXCLUDED, CURRENT_MONTH_EXCLUDED, OLDER_HISTORY_IGNORED | information about months left out | INFO |

**Modified z-score** (robust outlier test):

    z_i = 0.6745 × (y_i − median(y)) / MAD,   MAD = median(|y_i − median(y)|)

*Why it is suitable.* It uses medians. One huge month cannot hide itself by inflating the spread, which can
happen with the ordinary z-score on 12 points. The threshold 3.5 is the value recommended by Iglewicz and Hoaglin
for the modified z-score. If MAD = 0, all z-scores are 0 (no outlier can be measured).

*Where it is not suitable.* With fewer than 4 months there is no meaningful "normal" level, so the check is skipped.

**Sample (computed with `modified_z_scores`).** Synthetic series 52, 48, 55, 60, 58, 63, 61, **95**, 70, 66, 64,
69:

- median = 62;
- MAD = 5.5;
- z for 95 = 0.6745 × 33 / 5.5 = **4.05**, and |4.05| > 3.5 → flagged as an outlier, **but kept**;
- every other z-score lies between −1.72 and 0.98.

## 5. Forecasting methods

Implemented in `smartshop/forecasting/methods.py`. Forecasts are never negative.

| Code | Formula | Needs | Suitable for | Not suitable for |
|---|---|---|---|---|
| NAIVE | F = yₙ | 1 month | a baseline every method must beat; random-walk-like demand | noisy demand, where one odd month carries straight into the forecast |
| MEAN | F = (y₁ + … + yₙ) / n | 1 | steady demand with no change in level | any trend or level shift: it lags behind |
| MA3 | F = (yₙ₋₂ + yₙ₋₁ + yₙ) / 3 | 3 | steady demand with slow changes | trends (lags by about 1 month); spikes inside the last 3 months |
| SES | Lₜ = α·yₜ + (1 − α)·Lₜ₋₁, L₁ = y₁; F = Lₙ | 3 | a level that drifts; recent months matter more | trend or seasonality: the forecast is flat |
| TREND | least squares y ≈ a + b·t; F(n+k) = a + b·(n + k − 1), clipped at 0 | 4 | steady growth or decline | short or noisy series, where it extrapolates noise; curved patterns |

**Least squares for TREND** (t = 0 … n−1):

    b = Σ (t − t̄)(y_t − ȳ) / Σ (t − t̄)²,      a = ȳ − b·t̄

*Sample (computed with `run_method("TREND", …)`).* y = 10, 12, 15, 17:

- t̄ = 1.5, ȳ = 13.5;
- Σ(t − t̄)(y − ȳ) = 5.25 + 0.75 + 0.75 + 5.25 = 12, and Σ(t − t̄)² = 5;
- **b = 2.4**, a = 13.5 − 2.4 × 1.5 = **9.9**;
- forecasts for t = 4, 5, 6: **19.5, 21.9, 24.3**.

**SES smoothing constant.** α ∈ {0.1, 0.2, …, 0.9} is chosen on the training data only, by the smallest sum of
squared one-step errors Σ (yₜ − Lₜ₋₁)². Ties go to the smaller α.

*Sample (computed with `run_method("SES", …)`).* y = 10, 20, 10, 14, 16:

- the best α is **0.3**;
- levels 10 → 13 → 12.1 → 12.67 → **13.669**;
- one-step SSE = 10² + 3² + 1.9² + 3.33² = 123.70;
- forecast 13.669 for each of the 3 months.

Hand check from the tests, with α = 0.5 on 10, 20, 10: levels 10, 15, 12.5 (`test_ses_levels_by_hand`).

**Known answers checked by tests** (`test_naive_mean_ma3_known_values`, `test_trend_reproduces_a_perfect_line`):

| Input | Method | Answer |
|---|---|---|
| [3, 6, 9] | NAIVE | 9 |
| [3, 6, 9] | MEAN | 6 |
| [3, 6, 9] | MA3 | 6 |
| [1, …, 6] | MA3 | 5 |
| a perfect line 1, 3, …, 15 | TREND | 17, 19, 21 (error < 10⁻⁹) |

**Methods deliberately not used** (D-007, D-040):

| Method | Why not |
|---|---|
| Seasonal models | 12 months show each calendar month only once, so a seasonal pattern cannot be told apart from a one-off. |
| Holt, ARIMA, machine learning | They tune several parameters, which over-fits ≤ 12 points. They would also need extra libraries. |
| Interpolation (§11.3) | It passes exactly through past points. A forecast lies outside the data, which would be extrapolation. A test forbids `forecasting` from importing `numerics`. |

## 6. Holdout evaluation and error metrics

Implemented in `smartshop/forecasting/evaluation.py`.

**Rolling-origin holdout ("backtesting").**

- For each origin t = 4, 5, …, n − 1, fit the method on months 1 … t **only**, forecast the next 1–3 months, and
  record each error e = F − A.
- **No leakage:** the predicted months are never in the fitting data. `test_no_leakage_methods_never_see_test_months`
  puts the value 1000 after month 4 and checks that no fit ever sees it.
- All methods use the same origins, so their scores are comparable.

With n = 12, there are 8 origins and 21 errors: 3 per origin for origins 4–9, then 2, then 1.

| Metric | Formula | Meaning | Undefined when |
|---|---|---|---|
| MAE | (1/m) Σ \|eᵢ\| | average miss in units — **the main score** | untested |
| RMSE | √((1/m) Σ eᵢ²) | like MAE, but large misses weigh more | untested |
| Bias | (1/m) Σ eᵢ | > 0 over-forecasts, < 0 under-forecasts | untested |
| WAPE | Σ \|eᵢ\| / Σ Aᵢ | miss as a share of units sold | nothing was sold (Σ A = 0) → shown blank |
| Skill | 1 − MAE / MAE(NAIVE) | > 0 means better than "last month repeated" | NAIVE made no error |

**MAPE is not used.** It divides by each month's sales, which are often 0 for a small shop's items.

**Sample (`test_metrics_hand_computed`).** Three errors −1, +2, 0, with actuals 11, 10, 14:

- MAE = 3/3 = **1**;
- RMSE = √(5/3) = **1.29**;
- bias = 1/3 = **0.33**;
- WAPE = 3/35 = **8.6 %**.

## 7. Method selection and the past-error range

Implemented in `smartshop/forecasting/engine.py` (D-042, D-043).

**Selection rule:**

1. **n < 6 → untested rule.** No fair test is possible. Use MA3 (n ≥ 3) or MEAN (n < 3), with status
   **UNTESTED**, no error figures and no range.
2. **Otherwise the lowest MAE wins.** All five methods are tested.
3. **Near-ties go to the simplest.** Methods within **5 %** of the lowest MAE are treated as equally good, and the
   simplest is chosen. The simplicity order is NAIVE < MEAN < MA3 < SES < TREND.
4. **Exception for systematic lag.** A method whose errors are almost all in one direction (|bias| ≥ 75 % of its
   MAE) is not preferred on simplicity grounds.
5. **Manual choice.** The owner may pick a method manually. The scores stay visible, and the explanation names
   the method the automatic rule would have chosen.

**Past-error range.** Shown only when the method was tested with **≥ 8** past errors and the history is not all
zero:

    residuals rᵢ = Aᵢ − Fᵢ;   range = [F + P10(r), F + P90(r)], never below 0

P10 and P90 are the 10th and 90th percentiles from `numpy.percentile`, which uses linear interpolation. This is
**not a confidence interval**. With about 21 dependent errors from one item, no probability claim would be
honest. It describes how wrong similar forecasts were before.

**Sample (generated worked example, [FORECASTING.md §9](FORECASTING.md)).** The chosen method is MA3 with
forecast 66.33:

- P10 = −9.33 and P90 = +34.33;
- range = **57.00 to 100.67**;
- the upper side is wide because one past month (95) was a spike.

## 8. Stock calculations

**Current stock** = Σ `stock_movement.qty_change` (view `v_variant_stock`). The ledger is append-only.

**Movements:**

| Movement | Effect on stock |
|---|---|
| OPENING | + |
| SALE | − (manual sales only, optional) |
| PURCHASE_RECEIPT | + |
| ADJUSTMENT | ± with a reason |
| RECONCILIATION | counted − system, as of the count date |

**On order** = Σ quantity on purchases with status ORDERED (view `v_on_order`).

**Stock count reconciliation.** difference = counted − ledger stock as of the count date. A non-zero difference
needs a reason and creates one RECONCILIATION movement (`test_stock_count_reconciles_difference_with_reason`).

**Dashboard status** (`services/dashboard_service.py::stock_status`, D-058). The first rule that matches wins:

| Status | Rule |
|---|---|
| Out of stock | stock ≤ 0 |
| Below safety stock | stock + on order < S |
| No forecast | the latest run has no forecast for the item |
| May run short next month | stock + on order < F₁ + S, where F₁ is the **first** forecast month of the latest run |
| OK | otherwise |

F₁ is the current calendar month when the forecast is up to date. The page labels it "next month" (CHANGELOG
"Known issues", UI-01).

Example: stock 18, on order 0, S = 30 → "Below safety stock" (18 < 30).

## 9. Purchase targets and urgency

Implemented in `smartshop/optimization/targets.py` (D-045).

| Quantity | Formula |
|---|---|
| lead (months) | L / 30.4375 (average days per month = 365.25 / 12) |
| cover (months) | lead + R |
| demand over m months | D(m) = Σₖ Fₖ · min(1, m − k), k = 0, 1, …; beyond the 3 forecast months the last month is repeated |
| target | ⌈D(cover) + S⌉ |
| available | stock + on order (negative recorded stock treated as 0, with a warning) |
| need | max(0, target − available) |
| protect | max(0, ⌈D(lead) + S − available⌉) — units needed to stay ≥ S until a new order can arrive |
| cover need | min(need, max(protect, ⌈D(cover) − available⌉)) — units needed not to sell out before the next order |
| packs wanted | max(minimum order, ⌈need / pack size⌉) |

**Urgency** (checked in this order; the first match wins):

| Urgency | Rule |
|---|---|
| NONE | need = 0 |
| CRITICAL | available ≤ S now, or protect > 0 |
| HIGH | available < D(cover) |
| NORMAL | otherwise (only the buffer at the end of the cover period is short) |

**Priority order:** urgency, then larger share missing (need ÷ target), then higher average monthly forecast, then
SKU. The last key makes the order deterministic.

**Sample (`test_target_need_and_protect_by_hand`).** Forecast 60/month, stock 25, on order 0, S = 10, lead time
15 days, pack of 12, R = 1:

| Step | Calculation |
|---|---|
| lead | 15 / 30.4375 = 0.4928 months |
| cover | 1.4928 months |
| D(cover) | 60 × 1.4928 = 89.57 |
| target | ⌈89.57 + 10⌉ = **100** |
| need | 100 − 25 = **75** |
| packs | max(1, ⌈75 / 12⌉) = **7** packs = 84 units (9 more than needed, because of the pack size) |
| protect | ⌈29.57 + 10 − 25⌉ = **15** > 0 → **CRITICAL** |

Fractional months, computed with `demand_over`: forecasts 50, 70, 90 over 2.5 months → 50 + 70 + 0.5 × 90 = **165**.

## 10. Purchase optimisation: constraints and allocation

### 10.1 The problem stated formally

For each item i, choose a whole number of packs Pᵢ. Then:

- quantity qᵢ = Pᵢ × packᵢ;
- litres vᵢ = qᵢ × litres per unit;
- cost cᵢ = the budget amount of `line_cost(qᵢ, pᵢ, rᵢ, basis)`.

**Constraints:**

| Constraint | Formula |
|---|---|
| Budget | Σ cᵢ ≤ B |
| Storage | Σ vᵢ ≤ C − (space already used by stock and open orders) |
| Pack size | qᵢ is a multiple of packᵢ (by construction) |
| Minimum order | Pᵢ = 0 or Pᵢ ≥ minimum packsᵢ |
| Availability | Pᵢ = 0 if the item is paused or discontinued, or if it has no available offer from an active supplier |

**Goals, in order of importance:**

1. protect CRITICAL items (no drop below safety stock before delivery);
2. cover demand until the next order;
3. rebuild the safety buffer;
4. spend less for the same result.

Choosing integer packs under two limits (money and space) is a **two-constraint integer knapsack problem**, which
is NP-hard in general. An exact solver would need an optimisation library, and its answer could not be explained
line by line to a shop owner (D-046).

### 10.2 The allocation algorithm (priority, three passes)

Implemented in `smartshop/optimization/allocator.py`.

1. Assess every item (§9) and sort the items by priority.
2. **Protect pass.** In priority order, raise each item to the packs needed for `protect`.
3. **Cover pass.** In priority order, raise each item to the packs needed for `cover need`.
4. **Buffer pass.** In priority order, raise each item to the full target.

In every step, the item gets the **largest number of whole packs that fits both** the remaining budget and the
remaining storage, and never a quantity between 0 and the minimum order. Each line records what stopped it,
using these reason codes:

| Reason code | Meaning |
|---|---|
| FULL_TARGET | the need was met in full |
| PARTIAL_BUDGET / PARTIAL_STORAGE | some packs were bought before the budget or storage ran out |
| NONE_BUDGET / NONE_STORAGE | nothing was bought: not even one valid order fits |
| MIN_ORDER_BLOCKED | a smaller quantity would fit, but the supplier's minimum order does not |
| NO_SUPPLIER | no available offer from an active supplier |
| ITEM_PAUSED / ITEM_DISCONTINUED | the item is not bought because of its status |
| NO_NEED / NO_FORECAST | nothing is needed |

**Complexity.** Each pass visits every item once and tries at most `packs wanted` values, so the work is
O(N × P_max). The 500-item test plans in **0.07 s** (Phase 10 probe). Together with the 500-item forecast, the
total is 1.23 s (`test_performance.py`).

**Independent validator** (`optimization/validator.py`). It re-computes totals from the raw inputs, not from the
allocator, and reports:

- BUDGET and STORAGE violations;
- MIN_ORDER, NO_SUPPLIER and NOT_ACTIVE violations;
- UNKNOWN_ITEM and NEGATIVE pack counts.

A plan that fails the validator is never saved. Owner overrides are validated the same way. A violating override
is stored only if the owner explicitly accepts the stated violation (D-049).

### 10.3 How good is it? (measured, never called optimal)

The allocator was compared with exhaustive search on 500 random small plans (2–5 items, seed 2026;
`scripts/optimizer_vs_exhaustive.py`):

| Result (algorithm 1.1.0) | Plans |
|---|---|
| Same as the exhaustive best | **394 / 500 (78.8 %)** |
| Worse at protecting CRITICAL items | 29 |
| Worse on unmet CRITICAL + HIGH need | 63 |
| Same needs met, but spends more | 14 |
| Largest extra unmet urgent units in one plan | 34 |
| Plans breaking a constraint | 0 (also 0 in 200 larger random plans) |

`test_reported_statistics_are_reproducible` re-computes the run and asserts 394/500 and the largest gap of 34. The
other counts (29, 63, 14) are printed by the script with the same seed. The remaining gap is built into any
fixed priority rule: an expensive urgent item is served first, even when two cheaper urgent items could have been
covered with the same money. The owner can correct such cases with an override.

**Sample.** The generated plan in [PURCHASE_PLANNING.md §8](PURCHASE_PLANNING.md) spends ₹2,463.72 of a ₹2,500.00
budget and uses 20.60 L of 30 L free, with no validator violations.

**Cost basis.** Each plan uses either:

- **ESTIMATED** (the supplier price list), or
- **LAST_ACTUAL** (the most recent price actually paid to that supplier for that item, ignoring cancelled orders;
  falls back to the price list, and says so, when there is no purchase).

## 11. SCL numerical methods

Implemented in `smartshop/numerics/`, with the single entry point `lab.run(method, params)`. The full derivations
and generated examples are in [SCL_METHODS_LAB.md](SCL_METHODS_LAB.md).

**What every method returns:**

- a status: CONVERGED, COMPUTED, NOT_CONVERGED, DIVERGED or FAILED;
- steps showing the formula, the substitution and the result;
- an iteration or difference table;
- warnings.

An answer is shown **only** when the status is CONVERGED or COMPUTED. Iterative answers are rounded to
d = ⌈−log₁₀(tolerance)⌉ decimals.

### 11.1 Linear systems Ax = b: Jacobi and Gauss-Seidel

Split A = D + L + U (diagonal, strictly lower, strictly upper):

    Jacobi:        x_i(k+1) = ( b_i − Σ_{j≠i} a_ij x_j(k) ) / a_ii                    T_J  = −D⁻¹(L + U)
    Gauss-Seidel:  x_i(k+1) = ( b_i − Σ_{j<i} a_ij x_j(k+1) − Σ_{j>i} a_ij x_j(k) ) / a_ii    T_GS = −(D + L)⁻¹U

**Stopping criterion.** Stop when max_i |x_i(k) − x_i(k−1)| < tol, or when the iteration limit is reached.

**Convergence.** Both methods converge for every x₀ **if and only if ρ(T) < 1**. The page computes ρ(T) before
iterating. Two sufficient (not necessary) tests are also reported:

- strict diagonal dominance;
- for Gauss-Seidel, a symmetric positive-definite A.

**Error estimate.** ‖x − x*‖ ≲ ρ/(1 − ρ) × (last change). When this exceeds half a unit in the last shown decimal,
a warning says the last digit may be off.

**Residual check.** r = max |A·x − b| is shown. Since Phase 10 (QA-02), a warning appears when
r > 10³ · tol · max(1, max |b|). This catches the case where the iterations stopped changing but A·x does not
reproduce b, which happens for a badly scaled A.

**Sample (`test_jacobi_first_iteration_by_hand`, `test_gauss_seidel_first_iteration_by_hand`).**
A = [[4, 1, 2], [3, 5, 1], [1, 1, 3]], b = (4, 7, 3), x₀ = 0:

| Method | First iteration | Values |
|---|---|---|
| Jacobi | x₁ = 4/4 = 1, x₂ = 7/5 = 1.4, x₃ = 3/3 = 1 | **(1, 1.4, 1)** |
| Gauss-Seidel | x₁ = 1; x₂ = (7 − 3·1)/5 = 0.8; x₃ = (3 − 1 − 0.8)/3 = 0.4 | **(1, 0.8, 0.4)** |

The exact solution is (0.5, 1, 0.5). In the generated example (tolerance 10⁻⁴), Jacobi has ρ = 0.736 and needs
32 iterations; Gauss-Seidel has ρ = 0.2 and needs 8.

| Suitable | Not suitable |
|---|---|
| Large, sparse, diagonally dominant systems (each iteration is cheap; no matrix is factorised) | ρ(T) ≥ 1, where they diverge (e.g. A = [[1, 2], [3, 1]], ρ = 2.449) |
| Teaching convergence and the role of ρ(T) | A zero on the diagonal (FAILED; reorder the equations) |
| | Singular or ill-conditioned A (FAILED, or a warning when the condition number > 10⁸) |
| | Small dense systems, where direct elimination is simpler and exact up to rounding |

Gauss-Seidel usually needs fewer iterations, but this is not guaranteed, and its result depends on the order of
the equations.

### 11.2 Eigenvalues

**Jacobi rotation (symmetric A only).**

1. Choose the largest off-diagonal entry a_pq.
2. Rotate by θ with tan 2θ = 2a_pq / (a_pp − a_qq), using θ = π/4 when a_pp = a_qq.
3. Update A ← PᵀAP and V ← VP.

Stop when the largest off-diagonal |entry| < tol.

- *Sample (`test_jacobi_eigen_2x2_one_rotation_by_hand`):* A = [[2, 1], [1, 2]] → θ = π/4, one rotation,
  eigenvalues **3 and 1**, eigenvector (1/√2, 1/√2).
- *Suitable:* all eigenvalues and eigenvectors of a small symmetric matrix. It always converges.
- *Not suitable:* non-symmetric matrices, which may have complex eigenvalues and are rejected. Large matrices,
  because the cost grows quickly.

**Power method.**

    y(k) = A x(k−1);   m_k = entry of y(k) with the largest |value|;   x(k) = y(k) / m_k;   λ ≈ m_k

Stop when |m_k − m_(k−1)| < tol **and** max |x(k) − x(k−1)| < tol.

- *Sample (`test_power_first_iterations_by_hand`):* A = [[2, 1], [1, 2]], x₀ = (1, 0):
  - y₁ = (2, 1), m₁ = 2, x₁ = (1, 0.5);
  - y₂ = (2.5, 2), m₂ = 2.5, x₂ = (1, 0.8);
  - … → **λ = 3**, v = (1, 1).
- *Suitable:* the dominant eigenvalue, when one is strictly largest in magnitude. It uses only matrix-vector
  products.
- *Not suitable:*
  - ties in magnitude, such as 3 and −3 or a complex pair (status NOT_CONVERGED);
  - |λ₂/λ₁| ≈ 1, where it is very slow;
  - an x₀ with no component along the dominant eigenvector. It then converges to another eigenvalue; the page
    cross-checks with NumPy and warns.

**Inverse power method with shift σ.**

    solve (A − σI) y(k) = x(k−1);   scale as above;   λ = σ + 1/m_k

This finds the eigenvalue **closest to σ** (σ = 0 gives the smallest in magnitude), because (A − σI)⁻¹ has
eigenvalues 1/(λ − σ). No inverse is formed; a linear system is solved at each step.

- *Not suitable when:*
  - σ equals an eigenvalue, because A − σI is singular (FAILED: "move σ slightly");
  - σ lies midway between two eigenvalues (no convergence, reported).

### 11.3 Interpolation (direct methods)

All three methods produce **the same unique polynomial** of degree ≤ n − 1 through n points. They differ only in
how the terms are organised.

    Newton forward  (equal spacing h, p = (x − x₀)/h):
        P(x) = y₀ + pΔy₀ + p(p−1)/2!·Δ²y₀ + p(p−1)(p−2)/3!·Δ³y₀ + …
    Newton backward (equal spacing h, p = (x − xₙ)/h):
        P(x) = yₙ + p∇yₙ + p(p+1)/2!·∇²yₙ + p(p+1)(p+2)/3!·∇³yₙ + …
    Divided differences (any distinct x):
        f[x_i..x_j] = (f[x_(i+1)..x_j] − f[x_i..x_(j−1)]) / (x_j − x_i)
        P(x) = f[x₀] + (x − x₀) f[x₀,x₁] + (x − x₀)(x − x₁) f[x₀,x₁,x₂] + …

**Samples from the tests:**

| Method | Data | Working | Result |
|---|---|---|---|
| Newton forward (`test_forward_difference_table_and_value_by_hand`) | x = 1, 2, 3, 4; y = 1, 8, 27, 64 (y = x³) | Δy = 7, 19, 37; Δ²y = 12, 18; Δ³y = 6. At x = 2.5, p = 1.5: P = 1 + 1.5·7 + (1.5·0.5/2)·12 + (1.5·0.5·(−0.5)/6)·6 = 1 + 10.5 + 4.5 − 0.375 | **15.625** = 2.5³ |
| Newton backward (`test_backward_by_hand`) | same data, x = 3.5 | p = −0.5: P = 64 − 0.5·37 + (−0.5·0.5/2)·18 + (−0.5·0.5·1.5/6)·6 | **42.875** = 3.5³ |
| Divided differences (`test_divided_differences_uneven_by_hand`) | x = 0, 1, 3; y = 1, 3, 2 | f[0,1] = 2; f[1,3] = −0.5; f[0,1,3] = −5/6. P(2) = 1 + 2·2 + (2)(1)(−5/6) | **10/3** (shown 3.33333) |

**Validation and warnings:**

- 2–10 points; no repeated x.
- Forward and backward need equal spacing. Otherwise the result is FAILED and divided differences are suggested.
- *Extrapolation* (x outside the data range) and *Runge's phenomenon* (degree > 6) give warnings.

| Suitable | Not suitable |
|---|---|
| Estimating a value **between** known points of a smooth function, such as a table of values | Extrapolation, and in particular **forecasting future demand**: a polynomial through 12 noisy months swings wildly beyond the last point |
| Forward: near the start of an equally spaced table. Backward: near its end. Divided differences: any spacing | Noisy data, which a polynomial fits exactly, noise included |
| | High degree (oscillation) |

## 12. Which method for which task

| Task in the app | Method used | Why this one | Why not the alternatives |
|---|---|---|---|
| Forecast the next 3 months | NAIVE / MEAN / MA3 / SES / TREND, chosen per item by holdout MAE | Few parameters, estimable from ≤ 12 points; accuracy measured, not assumed | Seasonal and ML models over-fit; interpolation extrapolates |
| Judge forecast accuracy | Rolling-origin MAE (+ RMSE, bias, WAPE, skill) | Honest out-of-sample errors in units the owner understands | MAPE divides by zero months; in-sample fit flatters |
| Detect unusual months | Modified z-score > 3.5 | Robust to the outlier itself | The ordinary z-score is distorted by the outlier |
| Decide what to buy | Priority allocation + independent validator | Explainable line by line; never breaks a constraint; measured 78.8 % agreement with exhaustive search on small plans | An exact integer program needs a solver library and cannot be explained line by line |
| Money and GST | Integer paise, half-up per line | Exact; matches invoice practice | Floats drift |
| Teach linear systems, eigenvalues and interpolation | SCL Lab methods (§11) | Syllabus methods with visible steps and convergence checks | Never used for shop decisions (D-011) |
