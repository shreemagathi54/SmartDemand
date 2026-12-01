# Viva Questions and Answers

Likely examiner questions about the Smart Demand Prediction & Optimization System, with short, accurate answers.
Each answer refers to the code or document where the evidence is, so it can be shown on screen.

## Contents

- **A.** [The project](#a-the-project)
- **B.** [Python](#b-python)
- **C.** [Streamlit](#c-streamlit)
- **D.** [SQLite and database design](#d-sqlite-and-database-design)
- **E.** [Forecasting](#e-forecasting)
- **F.** [Forecast evaluation](#f-forecast-evaluation)
- **G.** [Purchase optimisation](#g-purchase-optimisation)
- **H.** [Numerical methods (SCL Lab)](#h-numerical-methods-scl-lab)
- **I.** [Testing and quality](#i-testing-and-quality)
- **J.** [Security, privacy and deployment](#j-security-privacy-and-deployment)
- **K.** [Limitations and honesty](#k-limitations-and-honesty)

## A. The project

**A1. What problem does the project solve?**

A small stationery shop loses money in two ways: stockouts (an item is not there when a customer asks) and
overstock (cash and shelf space locked in slow items). Both come from buying without an estimate of demand, and
without checking the limits of money, space, pack sizes and supplier availability. The app records sales and stock
reliably, estimates demand for the next three months with measured accuracy, and recommends purchases within those
limits, with a reason for every line.

**A2. Who is the user?**

A non-technical shop owner using one Windows PC offline. Faculty evaluators use the demo, the reports and the SCL
Lab.

**A3. What are the main modules?**

- **Pages:** Dashboard, Sales Data, Predictions, Stock Optimizer, Shop Settings, Reports, SCL Methods Lab.
- **Packages underneath:** `core`, `db`, `services`, `forecasting`, `optimization`, `numerics`, `io`, `reporting`,
  `demo` and `ui` (ARCHITECTURE.md §2–3).

**A4. What makes your system different from a spreadsheet?**

| Feature | Where it is enforced |
|---|---|
| Rules enforced by the database, so bad data cannot be saved | constraints and triggers |
| No double counting | trigger D-006 |
| An append-only audit history | `audit_log` |
| Forecasts tested on past months | holdout evaluation |
| Purchase plans that never break the budget or storage | independent validator |
| Reproducible saved runs | input snapshots |
| All of this is tested automatically | the test suite (see TESTING.md for the count) |

**A5. Does the system increase profit or reduce stockouts?**

That has **not** been measured. Only synthetic data has been used, and no real-shop trial was done. The app shows
its own measured forecast errors (MAE) on whatever data it is given, but it makes no claim about profit.

## B. Python

**B1. Why Python?**

It has a standard library for SQLite, CSV, JSON, decimals and hashing; NumPy for numerical work; and Streamlit for a
web interface without HTML or JavaScript. The code stays readable for an academic review.

**B2. Why integers (paise) instead of floats for money?**

Binary floating point cannot represent 0.10 exactly, so 0.10 + 0.20 ≠ 0.30. In paise, 10 + 20 = 30 exactly.
`test_money_round_trip_through_the_database` checks this in SQLite. Rupees appear only when displaying (`format_inr`)
and in reports, as an exact `Decimal`.

**B3. How is GST rounded?**

Per line, half up to the nearest paisa, with integer arithmetic: `(2n + d) // (2d)` (`costing.round_half_up_div`).
Example: 3 × ₹0.05 at 5 %. Per unit, 0.25 p would round to 0 each time; per line, 0.75 p rounds to 1 p
(`test_gst_rounded_per_line_not_per_unit`).

**B4. What are dataclasses used for?**

Plain, typed records with no behaviour, e.g. `PlanItem`, `Offer`, `MethodResult`, `Report` and `Section`. Frozen
dataclasses cannot be changed after creation, which prevents accidental edits.

**B5. What is a context manager and where do you use one?**

An object used with `with`. Its exit code always runs, even after an error.

- `open_connection()` always closes the database connection.
- `transaction()` commits on success, and rolls back on any exception (`db/connection.py`).

**B6. How do you handle errors?**

Services raise typed errors such as `ValidationError(field, message)`, `DuplicateError` and `ModeMismatchError`, all
subclasses of `SmartShopError`. The UI shows their message instead of a traceback (`ui.state.run_action`).

**B7. Why keep dependencies minimal?**

Every package adds install size, version conflicts and offline-packaging work (D-010). We use streamlit, pandas,
numpy, altair and openpyxl. `matplotlib` is still pinned but no longer imported; removing it is planned (DOC-01).
There is no scikit-learn, statsmodels, scipy or SQLAlchemy.

## C. Streamlit

**C1. How does Streamlit work?**

The page is a Python script. Every widget interaction re-runs the script from the top. The values of widgets and of
`st.session_state` survive between reruns.

**C2. What problem does the rerun model create, and how did you solve it?**

1. **Logic inside pages is hard to test.** All rules therefore live in services and pure modules, which tests call
   directly. Page files are 9–34 lines.
2. **A double click can submit twice.** The six forms that add records (sale, stock adjustment, stock count,
   purchase, forecast run, plan) send a one-time `submission_key`. The service checks it inside the transaction,
   so the second click returns the first result. Other forms are protected by UNIQUE constraints.
3. **Tabs jumped back to the first tab after a rerun.** Fixed with keyed tabs (D-067).

**C3. What is `st.session_state` used for?**

Per-browser state: the data mode, paths, selections, form keys and flash messages. On a mode switch or a restore,
everything except the app-level keys is cleared, because selections refer to records of one database (D-057).

**C4. How did you test the UI?**

With Streamlit's `AppTest`, which runs a page script without a browser and lets the test click and type. Examples:
every page renders; every widget has a label; finalising needs a tick. Developer checks were done in headless
Chromium. An owner checklist remains (TEST_CASES Part B).

**C5. How do the theme and text-size switches work?**

Streamlit has no public API for changing the theme at run time. The app sets the documented `theme.*` options with
`st._config.set_option`, the one private API used. It is isolated in `ui/theme.py`, verified after setting, and
falls back to the start-up theme if it fails (D-056).

**C6. Is the app accessible?**

Partly verified:

- **Automated:** colour contrast is computed by a test (text ≥ 4.5:1, chart marks ≥ 3:1); every control has a label;
  meaning is never shown by colour alone (symbols ● ■ ◆ ▲ ✎ plus words).
- **Pending:** screen-reader and greyscale checks.

## D. SQLite and database design

**D1. Why SQLite?**

It is a single-file database with no server, so it suits one offline PC. It is included in Python, supports
transactions, foreign keys, triggers and views, and can be backed up online.

**D2. What is a STRICT table?**

Normally SQLite accepts the text 'abc' in an INTEGER column. A STRICT table rejects values of the wrong type. It needs
SQLite ≥ 3.37, which preflight checks (D-023).

**D3. How many tables, and what are the main ones?**

24 tables, 4 views, 42 indexes and 28 triggers (DATABASE_DESIGN.md §6). The main tables are:

| Area | Tables |
|---|---|
| Catalogue | category → product → variant |
| Suppliers | supplier, supplier_offer |
| Sales | sales_transaction, monthly_sales_total, import_batch |
| Stock and purchases | stock_movement, stock_count, purchase, purchase_line |
| Forecasts | forecast_run and four detail tables |
| Plans | recommendation_run, recommendation_line, recommendation_override |
| History | audit_log |

**D4. Why is current stock not a column?**

Stock is the sum of `stock_movement` rows (the view `v_variant_stock`). A stored total could disagree with its
history; a ledger cannot. Each change has a type and a reason, and the ledger is append-only (D-026).

**D5. How do you prevent double counting of sales?**

For each item and month, either dated sales or one monthly total is allowed, never both. The service refuses the
second source with an explanation, and the triggers `no_total_where_transactions_insert` and
`no_transaction_where_total_insert` abort it at the database level too (D-006).

**D6. What is normalisation, and is your schema normalised?**

Normalisation stores each fact once, to avoid update anomalies. The schema is essentially in third normal form:
products, variants, suppliers and offers are separate tables linked by foreign keys.

There is deliberate redundancy where history requires it. Plans store **snapshots** of prices and stock at creation,
so a saved plan does not change when prices change later.

**D7. Primary keys: surrogate or natural?**

Surrogate keys (`id INTEGER PRIMARY KEY`) for business tables. Natural uniqueness is still enforced, e.g. `UNIQUE`
SKU (case-insensitive) and `UNIQUE(variant_id, month)`. The SKU can therefore be corrected without breaking
references.

**D8. What does ON DELETE RESTRICT do?**

It refuses to delete a parent row that still has children. For example, a supplier with offers cannot be deleted;
it must be deactivated. Only regenerable forecast details cascade with their run (D-025).

**D9. What is a partial unique index? Give an example.**

A unique index with a `WHERE` clause. `uq_offer_one_preferred` on `supplier_offer(variant_id) WHERE is_preferred = 1`
allows at most one preferred supplier per item, while non-preferred offers are unlimited.

**D10. How are migrations handled?**

Numbered SQL files, `0001` … `0007`, applied in order.

- Each file runs in one transaction with its version bump.
- A backup is taken first if the database has data.
- The checksum of every applied file is stored, and an edited file is refused.
- A database newer than the app is refused (`SchemaTooNewError`).

**D11. What is a transaction? Give an example from your code.**

A group of changes that is saved completely or not at all. Importing a file saves all rows, the import batch and
the audit row in one transaction. `test_failure_midway_rolls_back_everything` injects a failure at the last step
and finds nothing saved.

**D12. How is the backup consistent while the app is running?**

The SQLite online-backup API copies a consistent snapshot. The copy is written to a `.partial` file, checked with
`PRAGMA integrity_check` and `foreign_key_check`, and only then renamed (D-062).

**D13. How do you keep DEMO and REAL data apart?**

- They are separate files in separate folders.
- Each file stores its mode in `app_meta`, protected by triggers, and opening a file in the wrong mode raises
  `ModeMismatchError`.
- The UI switch needs confirmation.
- Tests use a temporary folder and a guard that fails if `data/` changes.

## E. Forecasting

**E1. Which forecasting methods do you use, and why such simple ones?**

NAIVE (last month), MEAN, MA3 (3-month moving average), SES (simple exponential smoothing) and TREND (least-squares
line). With at most 12 monthly points, complex models over-fit. Simple methods can be explained, and their accuracy
is measured rather than assumed (D-040).

**E2. Why not a seasonal model or machine learning?**

12 months show each calendar month only once, so a seasonal pattern cannot be told apart from a one-off. Machine
learning needs much more data, and would add libraries and opacity (D-007).

**E3. Why only complete months?**

A forecast made on 14 October would see only 14 days of October, which looks like a demand drop. So history ends
with September, and the forecast covers October to December.

**E4. What happens to a month with no sales record?**

Inside the history window it is treated as 0 sales and listed in an ASSUMED_ZERO_MONTHS warning. If sales were
simply not entered, the owner enters them and runs again (D-041).

**E5. Explain simple exponential smoothing.**

The level Lₜ = α·yₜ + (1−α)·Lₜ₋₁. Recent months weigh more, and older months fade geometrically. The forecast is
the last level, for every future month.

α is chosen from 0.1 … 0.9 on the training data only, by the smallest sum of squared one-step errors. Example with
α = 0.5 on 10, 20, 10: levels 10, 15, 12.5.

**E6. How is the trend line computed?**

By least squares:

    b = Σ(t − t̄)(y − ȳ) / Σ(t − t̄)²,   a = ȳ − b·t̄

Forecasts are a + b·t, never below 0. Example: 10, 12, 15, 17 gives b = 2.4 and a = 9.9, so the forecasts are 19.5,
21.9 and 24.3.

**E7. What is the modified z-score and why use it?**

z = 0.6745 (y − median) / MAD. It uses medians, so a single huge month does not inflate the spread and hide
itself. |z| > 3.5 is flagged. The month is **kept**, not removed, because it may be real (e.g. school reopening).

**E8. Why not use interpolation (Newton's formulas) to forecast?**

An interpolating polynomial passes exactly through every past point, noise included. The future lies outside the
data, so using it there is extrapolation, where high-degree polynomials swing wildly. Interpolation is shown only in
the SCL Lab, and a test forbids the forecasting package from importing the numerics package (D-011).

**E9. What happens with a new item with only 2 months?**

Fewer than 6 months cannot be tested fairly. The app uses MEAN (n < 3) or MA3 (3–5 months), labels the forecast
**Untested**, and shows no error figure and no range (D-042).

## F. Forecast evaluation

**F1. What is rolling-origin (holdout) evaluation?**

1. For each origin t = 4 … n−1, fit the method on months 1 … t only.
2. Forecast the next 1–3 months.
3. Compare with what was actually sold.

With 12 months, this gives 21 past errors per method. All methods use the same origins.

**F2. What is "data leakage" and how do you prevent it?**

Leakage means using the months being predicted when fitting, which makes the scores look better than they are.
Each fit receives only `values[:t]`. `test_no_leakage_methods_never_see_test_months` places the value 1000 after
month 4 and checks that no fit ever sees it.

**F3. Define MAE, RMSE, bias and WAPE.**

With error e = forecast − actual:

| Metric | Formula | Meaning |
|---|---|---|
| MAE | mean \|e\| | the average miss, in units |
| RMSE | √mean(e²) | penalises large misses |
| Bias | mean e | over- (+) or under- (−) forecasting |
| WAPE | Σ\|e\| / Σ actual | the miss as a share of sales |

Example (errors −1, +2, 0; actuals 11, 10, 14): MAE 1, RMSE 1.29, bias 0.33, WAPE 8.6 %.

**F4. Why is MAE the main score and not MAPE?**

MAE is in units, which the owner understands. MAPE divides by each month's actual sales, which are often 0 for a
small shop's items, so it is undefined or explodes.

**F5. How is the method chosen?**

The lowest MAE wins. Methods within 5 % of the best are treated as equal, and the simplest is chosen, unless its
errors are almost all in one direction (|bias| ≥ 75 % of MAE), which signals a systematic lag (D-042).

**F6. What is the "range" shown with a forecast? Is it a confidence interval?**

It is the forecast plus the 10th and 90th percentiles of the method's past errors (actual − forecast), shown only
with ≥ 8 past errors. It is **not** a confidence interval: about 21 errors from one item, which are not independent,
do not justify a probability statement. It describes past mistakes (D-043).

**F7. What is "skill vs naive"?**

1 − MAE / MAE(NAIVE). A value above 0 means the method beats "repeat last month". It is undefined if NAIVE made no
error.

## G. Purchase optimisation

**G1. How is the purchase target computed?**

    cover = lead time (days ÷ 30.4375) + review period
    target = ⌈forecast demand over cover + safety stock⌉
    need = max(0, target − stock − on order)
    packs = max(minimum order, ⌈need / pack size⌉)

Example: forecast 60/month, stock 25, safety 10, lead 15 days, pack 12 → target 100, need 75, 7 packs
(`test_target_need_and_protect_by_hand`).

**G2. What do the urgency levels mean?**

| Urgency | Meaning |
|---|---|
| CRITICAL | stock is at or below safety stock now, or would fall below it before a new order can arrive |
| HIGH | could sell out before the next order |
| NORMAL | only the end-of-period buffer is short |
| NONE | no need |

**G3. Describe the allocation algorithm.**

Items are sorted by priority: urgency, then the share of the target missing, then demand, then SKU. Three passes
follow:

1. **Protect** — prevent falling below safety stock before delivery.
2. **Cover** — prevent selling out before the next order.
3. **Buffer** — reach the full target.

Each step buys the largest number of whole packs that fits both the remaining budget and the remaining storage,
and never fewer than the minimum order (D-046).

**G4. Is it optimal? Why not use linear or integer programming?**

It is **not guaranteed to be optimal**. Choosing whole packs under two limits is a two-constraint integer knapsack
problem, which is NP-hard in general. An exact solver would need an extra library and could not be explained line by
line.

Measured on 500 small random plans against exhaustive search, the result was the same in **394 of 500 (78.8 %)**,
and it never broke a constraint. The owner can override where needed.

**G5. How do you guarantee that a plan never exceeds the budget?**

An independent validator (`optimization/validator.py`) recomputes the totals from the raw inputs, not from the
allocator, and checks budget, storage, minimum orders, supplier availability and item status. A plan that fails is
not saved. 200 random plans pass with 0 violations.

**G6. What is the "cost basis"?**

- **ESTIMATED** uses the supplier price list.
- **LAST_ACTUAL** uses the most recent price actually paid to that supplier, ignoring cancelled orders, and falls
  back to the list when there is none.

Estimated and actual costs are kept in different tables (`supplier_offer` and `purchase_line`).

**G7. What happens when the owner overrides a recommendation?**

The override is stored in a separate table, with a reason; the original line is immutable.

- **Budget, storage or minimum order broken:** the override is refused unless the owner explicitly accepts the
  stated violation, which is then stored and shown.
- **No supplier, or a paused item:** always refused.
- **After finalising:** nothing can change (D-049).

## H. Numerical methods (SCL Lab)

**H1. Jacobi vs Gauss-Seidel: what is the difference?**

Both solve Ax = b iteratively, solving each equation for its own variable. Jacobi uses only the previous
iteration's values. Gauss-Seidel uses each new value immediately, so it usually converges faster. Example:
8 iterations against 32 for the same system at tolerance 10⁻⁴.

**H2. When do they converge?**

For every starting vector **if and only if** the spectral radius of the iteration matrix is below 1: ρ(T) < 1, with
T_J = −D⁻¹(L+U) and T_GS = −(D+L)⁻¹U. Strict diagonal dominance is sufficient but not necessary. The app computes
ρ(T) first and warns when ρ ≥ 1.

**H3. Show the first Jacobi iteration for A = [[4,1,2],[3,5,1],[1,1,3]], b = (4,7,3), x₀ = 0.**

x₁ = 4/4 = 1, x₂ = 7/5 = 1.4, x₃ = 3/3 = 1. Gauss-Seidel gives (1, 0.8, 0.4). The exact solution is (0.5, 1, 0.5).

**H4. What is your stopping criterion, and is a small change enough?**

Stop when max |x(k) − x(k−1)| < tolerance, or at the iteration limit. A small change does not prove a small error.
The app also shows:

- an error estimate, ρ/(1−ρ) × the last change;
- the residual max |Ax − b|, with a warning when it is large compared with the tolerance (added in Phase 10, QA-02).

**H5. What is the Jacobi rotation method and how is it different from Jacobi iteration?**

Same mathematician, different problem. It finds all eigenvalues of a **symmetric** matrix by plane rotations that zero
the largest off-diagonal entry, with tan 2θ = 2a_pq / (a_pp − a_qq). For [[2,1],[1,2]] one rotation (θ = π/4) gives
eigenvalues 3 and 1.

**H6. Explain the power method and when it fails.**

Repeatedly multiply by A and scale. The scaling factor converges to the eigenvalue of largest magnitude. It fails
(NOT_CONVERGED) when two eigenvalues tie in magnitude, e.g. 3 and −3, or form a complex pair. It is slow when
|λ₂/λ₁| ≈ 1. If x₀ has no component along the dominant eigenvector, it converges to another eigenvalue; the app
cross-checks with NumPy and warns.

**H7. How does the inverse power method with shift work?**

Each step solves (A − σI)y = x and scales. It converges to the eigenvalue **closest to σ**, because (A − σI)⁻¹ has
eigenvalues 1/(λ − σ). If σ equals an eigenvalue, the matrix is singular and the app reports FAILED, asking to move
σ slightly.

**H8. Newton forward vs backward vs divided differences?**

All three give the same unique polynomial through the points.

| Method | Spacing | Best near |
|---|---|---|
| Forward | equal | the start of the table |
| Backward | equal | the end of the table |
| Divided differences | any distinct x | anywhere |

Example: y = x³ at 1, 2, 3, 4 gives P(2.5) = 15.625 exactly.

**H9. Why does the app refuse unequally spaced points for Newton forward?**

The formula assumes a constant step h. The app names the uneven gap and suggests divided differences.

**H10. What is Runge's phenomenon?**

High-degree interpolating polynomials can oscillate strongly between points, especially near the ends. The app warns
for degree > 6.

**H11. Why do the SCL results never feed the shop's decisions?**

The methods solve different mathematical problems: linear systems, eigenvalues and interpolation, not demand
forecasting or stock optimisation. Using interpolation to predict sales would be extrapolation (D-011).

## I. Testing and quality

**I1. How many tests are there and do they pass?**

See the generated block in [TESTING.md §4](TESTING.md#4-latest-recorded-run-generated). It is written by
`scripts/test_report.py` from a real run. At Phase 10, 828 tests passed on Python 3.12 and 3.13.

**I2. How do you know the tests are meaningful?**

- **Independent oracles:** SQL for reports, a validator and exhaustive search for plans, hand calculations and NumPy
  for numerics.
- **Deliberate sabotage checks:** a rule was broken on purpose to confirm a test fails. For example, removing the
  `_` escape in audit search made `test_hostile_search_text_is_matched_literally` fail.

**I3. What is the end-to-end test?**

`test_full_workflow_demo_to_real_and_back`:

1. Build the demo shop and export its sales.
2. Import them into a separate REAL database. The forecasts are identical to the DEMO ones.
3. Plan, override, finalise, purchase and receive. Stock rises by exactly the plan.
4. Build all reports.
5. Back up, change something, and restore.
6. Confirm that DEMO was untouched.

**I4. What bugs did testing find?**

Examples from Phase 10:

- an Excel import with its data on sheet 2 got a misleading message;
- Jacobi gave no warning for a large residual;
- clearing an override on a finalised plan raised a raw database error;
- a 1-paisa rounding difference;
- raw codes appeared in a report.

All were fixed with regression tests. Earlier phases' fixes are in PROJECT_STATUS.md.

**I5. What is not tested?**

Windows installation and file locking, offline installation from a wheelhouse, screen readers, and real shop data.
They are listed as pending manual checks.

## J. Security, privacy and deployment

**J1. How do you prevent SQL injection?**

All values use `?` placeholders. The 20 places where SQL text is built at run time use only whitelisted names or
placeholder lists. Each is on a reviewed list, and an AST test fails on any new one. Hostile input such as
`' OR 1=1 --` is tested.

**J2. What is spreadsheet formula injection and how do you handle it?**

Text such as `=HYPERLINK(...)` would run as a formula in Excel. Exported text starting with `=`, `+`, `-` or `@` is
prefixed with `'`.

**J3. What personal data is stored?**

No customer data. Supplier business phone numbers are hidden as "(hidden)" in the audit history and left out of
reports. The operations log contains only file names and results.

**J4. How does the app run offline?**

Streamlit serves the app on `localhost:8501` only. Usage statistics are disabled, and the favicon is a local file. A
Chromium check saw requests only to localhost. Installing offline from a wheelhouse is documented, but not yet
executed (Phase 12).

## K. Limitations and honesty

**K1. What are the main limitations?**

- **Only synthetic data;** no real accuracy figure.
- **No seasonality.**
- **Forecasts use only past sales,** so stockouts hide demand.
- **The planner is not optimal.**
- **Narrow plan model:** one supplier per item per plan; no price breaks, delivery charges, shelf life or cash flow.
- **Single user.**
- **Windows** not yet tested.
- **Named demo scenarios** not yet built.

**K2. If a forecast is wrong, what protects the shop?**

The owner sees the past error (MAE) and a range, safety stock is part of every target, overrides are always
possible, and nothing is ordered automatically.

**K3. What would you improve next?**

1. Remove the unused matplotlib dependency.
2. Build and verify the offline Windows installation.
3. Add named demo scenarios.
4. Collect real sales for a year, to evaluate the forecasts on real data.
5. Later, consider seasonality once two or more years of data exist.
