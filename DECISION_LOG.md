# DECISION_LOG

Each entry: decision, reason from first principles, status.
Status: **Accepted** (in force) · **Proposed** (confirm in its phase) · **Superseded**.
Never delete an entry; supersede it with a new one.

| ID | Decision | Status |
|---|---|---|
| D-001 | Business logic separate from Streamlit | Accepted |
| D-002 | Money as integer paise | Accepted |
| D-003 | GST entered per supplier offer, no built-in rates | Accepted |
| D-004 | DEMO / REAL / TEST are separate database files with a mode guard | Accepted |
| D-005 | Numbered, transactional migrations via `PRAGMA user_version` | Accepted |
| D-006 | One sales source per variant per month (no double counting) | Accepted |
| D-007 | 3-month horizon, ≤ 12 complete months, no seasonal model | Accepted |
| D-008 | Small explainable forecast method set in NumPy | Accepted (refined by D-040) |
| D-009 | Two-pass greedy recommender + independent validator | Superseded by D-046 |
| D-010 | Minimal dependencies | Accepted |
| D-011 | SCL Lab never feeds shop decisions | Accepted |
| D-012 | Accessibility within Streamlit's limits | Accepted |
| D-013 | Target Python 3.12 in a dedicated environment | Superseded by D-022 |
| D-014 | Forecast and purchase at variant level | Accepted |
| D-015 | Stock is a movement ledger; historical imports don't change stock | Accepted |
| D-016 | No customer data stored | Accepted |
| D-017 | Storage measured in estimated litres | Accepted |
| D-018 | SQLite default journal mode; backups via online-backup API | Accepted |
| D-019 | Planning documents consolidated into five root files | Accepted |
| D-020 | Direct dependencies pinned now; transitive lock in Phase 12 | Accepted |
| D-021 | Placeholder pages show no sample figures | Accepted |
| D-022 | Python 3.12 confirmed as primary target; 3.13 also tested | Accepted (supersedes D-013 proposal) |
| D-023 | STRICT tables; SQLite >= 3.37 required | Accepted |
| D-024 | Stock movements reference their sale / purchase line by real foreign keys | Accepted |
| D-025 | ON DELETE RESTRICT by default; only forecast details cascade | Accepted |
| D-026 | Derived values computed by views, not stored | Accepted |
| D-027 | Two migrations; applied files checksummed | Accepted |
| D-028 | Databases created atomically; data paths held in an immutable AppPaths value | Accepted |
| D-029 | Backup/restore verify before writing; manual backups never pruned | Accepted |
| D-030 | Stored PAUSED is shown as "Temporarily Unavailable" | Accepted |
| D-031 | Delete only records without history; otherwise discontinue/deactivate | Accepted |
| D-032 | Shop availability, supplier activity and offer availability are separate | Accepted |
| D-033 | Stock counts reconcile against the ledger as of the count date; ledger append-only; one-time submission keys | Accepted |
| D-034 | Basic purchase recording added in Phase 3; pages folder renamed app_pages | Accepted |
| D-035 | Sales are voided, never edited or deleted; voided sales count for nothing | Accepted |
| D-036 | Import date policy: ISO or day-first; month-first rejected | Accepted |
| D-037 | Import is all-or-nothing, re-validated at commit; warnings need consent | Accepted |
| D-038 | Duplicate policy: file fingerprint per kind; in-file and saved-data duplicates checked | Accepted |
| D-039 | Imports never change stock; manual sales may | Accepted |
| D-040 | Five baseline-first methods; no seasonal/Holt/ML/interpolation | Accepted |
| D-041 | Series: complete months only, last 12, missing months assumed zero (listed) | Accepted |
| D-042 | Selection: rolling-origin MAE, 5 % near-tie → simplest, one-sided-bias guard, < 6 months untested rule | Accepted |
| D-043 | Uncertainty: past-error range only when tested with ≥ 8 errors; never called a confidence level | Accepted |
| D-044 | Forecast runs immutable with version, settings, fingerprint and input snapshot | Accepted |
| D-045 | Target = demand over (lead + review) + safety; protect / cover / need; urgency tiers | Accepted |
| D-046 | Three-pass priority allocation + independent validator; measured, never called optimal | Accepted |
| D-047 | GST price basis per offer; per-line rounding; budget on cash or excl. amount | Accepted |
| D-048 | Plan-only values and cost basis (estimated / last actual) stored with the plan | Accepted |
| D-049 | Overrides beside immutable lines; violations need explicit acceptance; locked after finalising | Accepted |
| D-050 | SCL Lab: pure numerics module, one `run()` entry point, MethodResult with steps | Accepted |
| D-051 | Explicit stopping criteria, mandatory iteration limit, precision from tolerance, error estimate | Accepted |
| D-052 | Convergence checked via spectral radius; diagonal dominance only a warning | Accepted |
| D-053 | Jacobi rotation separate from Jacobi linear; power methods cross-checked with NumPy | Accepted |
| D-054 | Interpolation validation; backward table bottom-aligned; extrapolation warned | Accepted |
| D-055 | SCL worked examples generated from code and kept in sync by a test | Accepted |
| D-056 | Runtime theme and text size through Streamlit's theme options (one private API, isolated) | Accepted |
| D-057 | Mode switching only through a separate, confirmed control that clears mode-scoped selections | Accepted |
| D-058 | Dashboard stock-status rules (early warnings only; read-only service) | Accepted |
| D-059 | Charts with Altair; validated colour-blind-safe palette; data kinds coded by colour + symbol + line + words | Accepted |
| D-060 | Basic deterministic sample shop, DEMO-only, empty database only | Accepted |
| D-061 | Confirmation policy, offline-only assets, Reports scope for Phase 8 | Accepted |
| D-062 | Backup written as .partial and renamed after verification; restore checks first, safety copy, atomic swap | Accepted |
| D-063 | Submission keys on forecast runs and plans (migration 0007), re-checked inside the transaction | Accepted |
| D-064 | Audit history: searchable, append-only, contact details hidden in history and reports | Accepted |
| D-065 | Reports assembled from services and saved records; exact paise→₹ Decimal; Excel + CSV renderers | Accepted |
| D-066 | Operations log outside the database for backup/restore attempts (no shop records) | Accepted |
| D-067 | Tabs keep their selection across reruns; restore confirmation widgets renewed after each restore | Accepted |
| D-068 | Phase 10 QA: reviewed list of dynamic SQL sites; residual warning for iterative solvers; one cost-source labeller | Accepted |
| D-069 | Phase 11 documentation layout; generated results and schema reference; documentation consistency tests | Accepted |

---

**D-001 Business logic separate from Streamlit.** Streamlit re-runs the page script on every
click, so logic inside pages can only be tested by clicking. Plain functions are testable by
pytest and reusable by reports. *Consequence:* pages stay thin; an import-guard test enforces it.

**D-002 Money as integer paise.** Binary floats cannot represent 0.1 exactly
(`0.1 + 0.2 = 0.30000000000000004`). Budget checks compare sums, so tiny errors can flip a
"within budget" decision. Integers add exactly; rupees appear only on screen.
GST-inclusive cost = `round(cost_paise × (10000 + gst_bp) / 10000)` with round-half-up, computed per line.

**D-003 GST per supplier offer.** Stationery GST rates differ by item and have been revised over
time; hard-coding any rate risks being wrong. The owner enters the rate shown on the supplier's
invoice. Budget uses the GST-inclusive amount (actual cash outflow). Input tax credit is out of
scope and stated in reports. Default 0 % carries a visible "tax not configured" flag.

**D-004 Data separation by structure.** Discipline fails; structure doesn't. Separate files,
a mode recorded inside each DB, refusal on mismatch, permanent colour banner, tests on temp files.

**D-005 Migrations.** A schema change must be all-or-nothing and repeatable on every copy of
the DB. Numbered steps + `user_version` + transaction + pre-migration backup achieve that.

**D-006 One sales source per variant-month.** Adding daily transactions *and* a monthly total
for the same month double-counts. Each variant-month is either TRANSACTIONS or MONTHLY_TOTAL;
mixing is refused (service check + SQLite trigger) unless the owner chooses an audited "replace".

**D-007 Horizon & seasonality.** With ≤ 12 months each calendar month is seen once, so a
seasonal effect can't be separated from noise. No seasonal model is offered; the limitation is
stated. Exam-season effects show up only as recent level/trend changes.

**D-008 Forecast methods (proposed).** Naive, Moving Average (3), Simple Exponential Smoothing
(α from a grid, chosen on training folds), Linear Trend (least squares); Holt's linear trend only
if tests show value. Selection by rolling-origin MAE, ties → simpler. MAPE avoided (division by
zero on zero-sales months); WAPE reported as "undefined" when total actual = 0. < 4 months →
mean with `INSUFFICIENT_HISTORY`. Range = empirical holdout errors, labelled approximate.

**D-009 Recommender (proposed).** Exact integer optimisation needs a solver dependency and is
hard to explain. A two-pass greedy (protect safety + lead-time demand first for urgent items,
then top up) is explainable line by line. Because greedy can be suboptimal and can have bugs,
an independent validator re-checks every constraint, and tests compare greedy with exhaustive
search on small cases; the gap is reported honestly.

**D-010 Minimal dependencies.** Every package adds install size, version-conflict risk and
offline-packaging work. Only streamlit, pandas, numpy, matplotlib, openpyxl (+ pytest for dev).

**D-011 SCL Lab separation.** Jacobi/Gauss-Seidel solve Ax = b; Jacobi-eigen, Power, Inverse
Power find eigenvalues; Newton/divided differences interpolate. None forecasts demand or
optimises stock. The Lab may load a shop series as *illustrative* data, but its outputs never
feed recommendations, and extrapolation is labelled unreliable.

**D-012 Accessibility.** Dark base theme, light alternative and 4 text sizes via CSS variables;
contrast ≥ 4.5:1 verified by calculation. Custom keyboard shortcuts are not promised (Streamlit
does not support them reliably); native widgets are keyboard-focusable.

**D-013 Python 3.12 (proposed).** pandas 3.x needs Python ≥ 3.11; 3.12 has mature Windows wheels
for all chosen packages and is widely available. A dedicated venv/conda env avoids clashing with
Anaconda `base`. To confirm once the owner's PC Python version is known.

**D-014 Variant level.** The owner orders "blue gel pen 0.5 mm, pack of 10", not "pens".
Product-level figures are sums of variants.

**D-015 Stock ledger.** Storing only a "current stock" number loses the reason for every change.
A movement ledger (opening, sale, receipt, adjustment, reconciliation) makes stock explainable
and auditable. Historical sales imports predate the last physical count, so they don't change
stock; recent manual sales can. Reconciliation records `counted − system` as a reasoned movement.

**D-016 No customer data.** Forecasting needs quantities per item per month, not who bought.
Not storing personal data removes a whole class of privacy risk.

**D-017 Storage in litres.** Owners can estimate volume (L × W × H cm ÷ 1000). Shelf capacity
is entered once. It is an estimate; the optimiser treats it as a soft physical limit and says so.

**D-018 Journal mode.** Single user, single PC: default rollback journal is simplest and keeps
the DB a single file. Backups use `sqlite3.Connection.backup`, which is consistent while open.

**D-019 Document consolidation.** The earlier draft files `docs/PROJECT_PLAN.md` and
`docs/DECISIONS.md` (created at 12:17 on 2026-10-12) were merged into the five root documents
requested and removed to avoid two diverging sources of truth. Their original text remains in the
delivered checkpoint `smart-demand-stage0.zip`.

**D-020 Dependency pinning (Phase 1).** `requirements.txt` pins the five direct packages exactly.
Transitive packages (e.g. those Streamlit pulls in) are not pinned yet: a lock generated on Linux
can miss Windows-only packages. Phase 12 generates a constraints file from the actual wheelhouse
built for `win_amd64` + Python 3.12, which is the set that will really be installed offline.

**D-021 Honest placeholders.** Until a feature exists, its page says "Not implemented yet —
planned for Phase N" and shows no numbers or charts, so no screenshot can be mistaken for a
working result (working rule 18).

**D-022 Python target confirmed.** The full Phase 1 suite and preflight were run on Python
3.12.13 (primary) and 3.13.16; both pass. Python < 3.11 fails preflight (pandas 3 needs ≥ 3.11);
3.14+ gives a warning because it is untested.

**D-023 STRICT tables (Phase 2).** Without STRICT, SQLite accepts the text 'twelve' in a
quantity column, and the error only shows up later as a wrong forecast. STRICT rejects it at
insert time. Requires SQLite 3.37 (2021); preflight checks the version. The dev environment has
3.45.1; the owner PC's version is still to be confirmed (any Python ≥ 3.11 from python.org or
a recent Anaconda bundles a newer SQLite).

**D-024 Typed stock references (changes the Phase 0 design).** ARCHITECTURE §4.2 proposed a
generic `ref_table/ref_id` pair. That cannot be a foreign key, so a typo or a deleted sale would
leave a dangling reference. Instead `stock_movement` has nullable `sales_transaction_id` and
`purchase_line_id` foreign keys, CHECKs that each kind carries exactly the reference it needs
with the correct sign, and partial unique indexes so one sale or receipt moves stock only once.

**D-025 Delete behaviour.** Shop records (sales, purchases, catalogue) use RESTRICT: deleting a
product that still has variants fails instead of silently deleting history. Forecast
evaluations/results CASCADE with their run, because they are regenerable calculations — but a
forecast run used by a recommendation cannot be deleted.

**D-026 No duplicated facts (changes the Phase 0 design).** Not stored: current stock
(`v_variant_stock`), on-order quantity (`v_on_order`), monthly series (`v_monthly_sales`),
recommendation quantity and estimated cost (`v_recommendation_line`, from price snapshots), and
the forecast method name in `forecast_result` (it lives once, in `forecast_evaluation.is_chosen`).
Price *snapshots* on `recommendation_line` are kept on purpose: they record the price at the time
of the recommendation, which a later price-list edit must not rewrite.

**D-027 Migrations.** `0001_core` and `0002_planning` are separate so the upgrade path (v1 → v2
with existing data) is tested for real. The SHA-256 of each applied file is stored in
`schema_migration`; opening a database whose applied migrations no longer match the files fails
with a clear message. Migration files must not contain their own BEGIN/COMMIT.

**D-028 Atomic creation and no global state.** A new database is built as `<name>.creating`,
fully migrated and stamped with its mode, then renamed into place — a crash never leaves a
half-built file that looks valid. Paths come from an immutable `AppPaths(data_dir)` value
(`AppPaths.from_env()` honours `SMARTSHOP_DATA_DIR`) that callers pass explicitly; the UI will
keep one in Streamlit session state. Tests set the variable to a temporary folder, and a
session guard fails the run if the project's `data/` folder changes.

**D-029 Backup and restore rules.** Backups use SQLite's online-backup API (consistent while
open) and are verified (integrity + foreign keys) before being kept. Automatic backups
(pre-migration, pre-restore, …) are pruned to the latest 10 per mode; `manual` backups are never
deleted. Restore checks integrity, mode and schema version *before* touching anything, takes a
`pre-restore` safety copy, copies into a temporary file, re-verifies, then renames. An older-
schema backup is upgraded on the next open (with its own pre-migration backup). On Windows the
app must close its connections before a restore (file replacement fails on open files).

**D-030 Status label (Phase 3).** The requirement names the states Active, Temporarily
Unavailable and Discontinued. The database (migration 0001, already released) stores ACTIVE,
PAUSED, DISCONTINUED. Renaming PAUSED would mean rebuilding `variant`, which other tables
reference, for no functional gain. Instead `smartshop/core/statuses.py` is the single mapping of
codes to labels, used by every screen and report.

**D-031 Safe removal.** A variant may be permanently deleted only if no sales, monthly totals,
stock movements, stock counts, purchase lines, forecasts or recommendations refer to it; its
price-list entries are deleted with it (they are current settings, not history) and each deletion
is audited. A product can be deleted only if none of its variants has history; otherwise
"Discontinue product" marks every variant DISCONTINUED. Suppliers with price-list entries or
purchases can only be deactivated. Price-list entries referenced by past recommendations can only be
marked unavailable. Every permanent deletion requires typing the exact SKU/name. The database's
RESTRICT foreign keys are a second safety net (a sabotage test removed the service check and the
deletion was still blocked — by an IntegrityError instead of the friendly message).

**D-032 Three separate availability facts.** variant.status (the shop's own decision: Active,
Temporarily Unavailable, Discontinued), supplier.is_active (do we deal with this supplier at all),
supplier_offer.is_available (can this supplier supply this item now). An offer is *usable* only if
the offer is available and the supplier active; the catalogue's "best supplier" is the preferred
usable offer, otherwise the cheapest usable one including GST. Pack size and minimum order are
stored per offer; purchases that break them are recorded as they actually happened, with warnings.

**D-033 Stock counts and reconciliation.** A count records counted quantity and the ledger stock
*as of the count date* (movements dated later are excluded, so entering a count a few days late is
still correct). A difference needs a reason and creates exactly one RECONCILIATION movement linked to
the count. Counts must be entered in date order per variant. The ledger and counts are append-only
(triggers); corrections are new movements. Manual adjustments need a reason of ≥ 3 characters and
may not make stock negative. Forms send a one-time `submission_key`; the service returns the original
result if the same key arrives again. **Limitation:** the key rotates after a successful save, so
protection against a very fast double click in the browser depends on Streamlit delivering both
clicks before the rerun completes; the service-level guarantee is what the tests verify.

**D-034 Scope additions and a structural fix.** (1) Minimal purchase recording (order → receive /
cancel) was added because "actual recorded purchase costs" and receipts into stock cannot be shown
or tested without it; recommendations are not linked to purchases yet (Phase 6). (2) The page folder
was renamed from `app/pages/` to `app/app_pages/`: a visual check showed that Streamlit treats a
folder called `pages/` beside the entry script as legacy pages, so deep links ran pages *without*
`main.py` (no navigation, no DEMO/REAL banner). A test now forbids `app/pages/`.

**D-035 Sales corrections (Phase 4).** A dated sale may be referenced by the stock ledger and is
evidence for forecasts, so it is never edited or deleted (database triggers block UPDATE of its data
columns and DELETE). A wrong sale is voided with a mandatory reason; "edit" = void + new entry in one
transaction, linked in the audit log. Voided sales are excluded from `v_monthly_sales` and no longer
occupy their month under the D-006 rule (migration 0004 re-creates those triggers and the view).
If the voided sale had reduced stock, a compensating ADJUSTMENT movement restores it. Monthly totals
remain editable (their history is the audit trail) because nothing else references them.

**D-036 Date interpretation.** Accepted: ISO `YYYY-MM-DD`; day-first `DD-MM-YYYY`, `DD/MM/YYYY`,
`DD.MM.YYYY`, `DD-Mon-YYYY`; real Excel date cells; Excel serial numbers 20000–80000. Month-first
(US) dates are not supported: a value like 05/03 is ambiguous and a wrong guess would silently move a
sale to another month, so the policy is fixed and documented (Indian convention) rather than guessed
per file. Months accept `YYYY-MM`, `MM-YYYY`, `Mon-YYYY`, `Month YYYY` or any date.

**D-037 Import pipeline.** Stage 1 reads the file without interpretation (row numbers kept).
Stage 2 validates every row and produces ERRORs (block) and WARNINGs (need explicit consent).
Stage 3 re-runs the whole validation inside the saving transaction — a preview can be stale if
data changed in between — and writes the batch, the rows (with `import_batch_id` and `source_row`)
and one IMPORT audit event; replaced monthly totals get their own audit event with the old value.
Policy is all-or-nothing: a file with any error saves nothing, so the owner never has to work out
which half of a file went in. A forced failure mid-save is tested to leave no rows, no batch and
no audit entry.

**D-038 Duplicate policy.** (1) Same file content (SHA-256) and same import kind → refused, even
if renamed; a corrected file is new content. (2) Monthly-totals file listing a variant-month twice
→ error. (3) Dated-sales file with two identical lines (SKU, date, quantity) → warning, because
two customers can buy the same thing on the same day. (4) A line identical to an already saved
sale → warning. (5) A monthly total that already exists → error unless "replace existing monthly
totals" is chosen. (6) Manual forms use one-time submission keys (D-033).

**D-039 Sales and stock.** Imported sales are historical and never create stock movements (they
predate the last count, D-015). A sale typed in on the Enter sales tab may reduce stock (default
ticked for "now" sales); a negative resulting stock is allowed but warned about, because blocking a
real sale due to a recording error elsewhere would be worse.

**D-040 Forecast methods (Phase 5).** NAIVE, MEAN, MA3, SES (α from 0.1–0.9 chosen on training data
only) and least-squares TREND (clipped at 0), all in NumPy. Baselines come first because a method is
only worth its complexity if it beats them — reported as "skill vs last month". Not included: seasonal
models (one observation per calendar month, D-007), Holt/ARIMA/ML (several tuned parameters on ≤ 12
points, extra dependencies), Croston's method for intermittent demand (possible later; flagged instead).
Interpolation is never a forecasting candidate: a polynomial forced through noisy points diverges when
extended; a test forbids `smartshop.forecasting` from importing `smartshop.numerics` (with D-011).

**D-041 Preparing the series.** The current month is incomplete and excluded; forecasts cover the
current month and the next two. Window = latest 12 complete months. Months with no record after the
first recorded month are treated as zero by default (a shop that records every sale has no record in a
month without sales) and listed in a warning; setting `missing_policy="EXCLUDE"` uses the latest unbroken
run instead. Outliers are flagged (modified z-score > 3.5) but kept. Pattern flags (intermittent,
outliers, high variability) need ≥ 4 months — found in the browser check, where "50 % intermittent" was
shown for a 2-month history.

**D-042 Evaluation and selection.** Rolling-origin holdout from origin 4, horizons 1–3, identical
origins for all methods; at least 6 months needed (≥ 2 origins). Primary score MAE (in units, robust to
zeros); RMSE, bias, WAPE (omitted when actual total is 0) and skill vs NAIVE are reported; MAPE omitted.
Lowest MAE wins; methods within 5 % are a near-tie and the simplest is chosen, *unless* its errors were
one-sided (|bias| ≥ 75 % of MAE) — added after the first run picked MEAN on a rising series where it had
under-forecast in all 21 tests. Below 6 months: MA3 (3–5 months) or MEAN (1–2), labelled untested.
Manual selection is allowed when the method has enough history; scores and the automatic choice remain
visible.

**D-043 Uncertainty.** A range is shown only for tested forecasts with ≥ 8 backtest errors and a
non-zero history: forecast + 10th/90th percentile of past errors (actual − forecast), floored at 0 and
always containing the forecast. It is described as "how wrong similar forecasts were before", never as a
confidence level or probability: with ~20 dependent errors from one short series, no coverage claim is
defensible. Untested forecasts and all-zero histories get no range, and the database allows the range to
be NULL rather than storing a fake zero-width range (forecast_result rebuilt in migration 0005).

**D-044 Saved runs.** Each run stores algorithm version, settings JSON, SHA-256 of the inputs, the input
snapshot (month, quantity, origin, source), all method scores, chosen method + reason + mode, flags,
explanation and results; all forecast tables are immutable (triggers). `reproduce()` recomputes from the
snapshot and must match exactly (tested after the underlying sales were changed). Forecasting only reads
sales (tested by comparing all sales rows before and after a run).

**D-045 Purchase targets (Phase 6).** Cover period = supplier lead time + review period, because stock bought
now must last until the order after this one arrives. Target = forecast demand over the cover period + safety
stock; need = target − (stock + on order). Two sub-targets give the allocator meaningful steps: *protect*
(stay ≥ safety stock until delivery) and *cover* (do not sell out before the next order). Items without a
forecast target their safety stock only. Urgency: CRITICAL (at/below safety now or before delivery), HIGH
(could sell out within the cover period), NORMAL (buffer only), NONE. Priority within urgency: share of the
target missing, then monthly demand, then SKU.

**D-046 Allocation algorithm.** Whole packs under budget and storage limits is a 2-constraint integer knapsack
(NP-hard in general); an exact solver would add a dependency and lose line-by-line explainability. Chosen:
priority allocation in three passes (protect → cover → buffer), each giving an item the largest number of
whole packs that fits both remaining limits and respects the minimum order. Measured against exhaustive
search on 500 random small plans: the original two-pass design (D-009) matched 75.6 % (worst miss 59 urgent
units) because it could fund one item's safety buffer before another item's sell-out prevention; adding the
cover pass raised this to 78.8 % (worst 34). Zero constraint violations in all measured plans. The algorithm
is described as a priority-based recommendation, never as optimal. An independent validator re-checks every
plan and override; a plan it rejects is not saved.

**D-047 GST and price basis.** Supplier prices are entered either excluding or including GST
(`supplier_offer.price_includes_gst`, default 0 = the Phase 3 meaning). GST is computed per line, rounded half
up to the paisa, with the owner's rate. The budget compares the cash amount by default (money leaving the
shop); a plan may compare amounts excluding GST instead. Python (`costing.py`) and SQL
(`v_recommendation_line`) implement the same formulas; a randomised test checks they agree.

**D-048 Plan-only values and cost basis.** Budget, storage capacity, review period, include-GST, cost basis and
per-item price / safety stock / lead time can be set for one plan; they are saved in the plan's settings and
never written to `shop_settings`, `supplier_offer` or `variant`. Cost basis ESTIMATED uses the price list;
LAST_ACTUAL uses the latest non-cancelled purchase price from the same supplier and falls back to the estimate,
saying so. Each line records its cost source.

**D-049 Overrides.** Stored in `recommendation_override` beside the immutable line; every change audited with
before/after. An override that breaks budget, storage or minimum order is refused unless the owner explicitly
accepts the listed violation, which is then stored with the override and shown on the plan; overrides on items
without a usable supplier or not ACTIVE are always refused. Finalising is refused if violations exist that
nobody accepted. Status changes once (DRAFT → FINALISED/DISCARDED); triggers lock inputs and block overrides
after that.

## Phase 7 — SCL Methods Lab

**D-050 Module boundary and result structure.** The numerical methods live in `smartshop/numerics/`, which imports
neither Streamlit nor SQLite and is not imported by forecasting or optimisation (layering tests). The page
calls one function, `numerics.lab.run(method, params)`, which always returns a `MethodResult`: a status
(CONVERGED / COMPUTED / NOT_CONVERGED / DIVERGED / FAILED), summary, rounded answer, warnings, `Step`s
(title → formula → substituted values → result), an iteration/difference table and the stopping criterion with
the reason it stopped. Invalid input raises `InputError` inside numerics and becomes a FAILED result with an
actionable message; a last-resort handler turns unexpected numerical errors into FAILED too, so the page never
crashes. Quick and Guided modes show the same result object at two levels of detail. The Lab touches no shop
data, and its results never feed forecasts or recommendations (D-011).

**D-051 Stopping criteria, iteration limits and precision.** Every iterative method has an explicit criterion
(max |Δx| for Ax = b; |Δm| and max |Δx| for the power methods; largest off-diagonal entry for Jacobi rotation)
and a mandatory limit (1 – 10 000, default 100–200). Reaching the limit is NOT_CONVERGED, and values beyond
10¹² are DIVERGED; neither shows an answer. Answers are shown to ⌈−log₁₀ tol⌉ decimals, and tables show 2 more.
A small last change is not proof of a small error, so for Ax = b the a-posteriori estimate ρ/(1−ρ)·Δ is shown.
When that estimate exceeds half a unit in the last shown digit, a warning says so. This was found while
generating the docs: the Jacobi example stopped at Δ = 8.9e-5 with an estimated error of 2.5e-4. Interpolation
uses 6 significant figures.

**D-052 Convergence is checked, never assumed.** For Jacobi and Gauss-Seidel the spectral radius ρ(T) of the
iteration matrix is computed and shown before iterating. It is the necessary-and-sufficient test for
convergence from every x0. Diagonal dominance is only a sufficient test, so failing it is a warning, not an
error; an SPD non-dominant system converges under Gauss-Seidel in the tests. Zero diagonal entries and
singular A (condition number > 10¹²) stop the method. A condition number > 10⁸ gives a warning.

**D-053 Eigenvalue methods.** The Jacobi *rotation* method (symmetric only; non-symmetric input is rejected)
is labelled and documented separately from the Jacobi *iterative* method for Ax = b. The power and inverse
power methods scale by the largest-magnitude entry. Inverse power solves (A − σI)y = x and never forms the
inverse; a singular A − σI (σ is an eigenvalue) is FAILED with advice to move σ. A converged power iteration is
an eigenpair but not necessarily the wanted one: x0 = (1, −1) on [[2,1],[1,2]] converges to λ = 1. So each
converged result is cross-checked against `numpy.linalg.eigvals`, shown as a verification step only, and a
mismatch produces a warning.

**D-054 Interpolation validation.** Newton forward and backward need increasing, equally spaced x (relative
tolerance 1e-9). Otherwise the result is FAILED, naming the uneven gap and suggesting divided differences,
which accept any distinct x in any order. Inputs need 2–10 points, matching lengths and no repeated x.
Extrapolation and degree > 6 (Runge) give warnings, not errors. The backward table is bottom-aligned, because
∇yᵢ = yᵢ − yᵢ₋₁: the first draft showed it top-aligned, which mislabels the entries, and a test now pins the
layout.

**D-055 Worked examples generated from code.** `docs/SCL_METHODS_LAB.md` §8 is produced by
`scripts/scl_examples.py --write` from `smartshop/reporting/scl_examples.py` (12 cases including DIVERGED,
NOT_CONVERGED and FAILED). A test fails if the document and the code disagree. Table cells use one shared
formatter (`numerics.result.format_cell`) in both the page and the document.

## Phase 8 — Streamlit interface

**D-056 Theme and text size at run time.** Phase 8 requires a dark/light toggle and four text sizes (D-012).
Three options were tried or considered:
- **CSS overrides:** recolour the page but not the canvas-drawn tables, so light mode would show dark tables.
- **Streamlit's own Settings menu:** cannot change text size, and owners do not find it.
- **Chosen — setting the documented `theme.*` options and rerunning:** Streamlit then re-themes every widget,
  table and chart, verified in Chromium.
The catch is that this needs the private `st._config` API. It is used only in `smartshop/ui/theme.py`, with
Streamlit pinned. The code checks that each value took effect and otherwise falls back to the start-up theme,
saying so; it never loops. A sabotage check found the loop risk and the check was added.
The setting applies to the whole server process, which suits the single-user, single-PC design (D-001).
Palettes live in `ui/palette.py`, and a test computes WCAG contrast for every text/background pair (≥ 4.5:1,
alerts included) and for chart marks and focus colours (≥ 3:1). The text sizes are 14, 16, 18 and 20 px.

**D-057 Mode switching.** The old sidebar radio switched databases on a single click. Now the sidebar shows the
active mode, and a separate "Switch to …" button opens a confirmation: a tick box, with Switch disabled until
it is ticked. The switch deletes every session value except app-level ones (paths, mode, appearance, messages).
This matters because the forecast-run, plan and item selections and the manual method choices hold record IDs
of one database. Without the clearing, a DEMO record ID could be used against REAL. A test proves it, and a
sabotage check confirms the test catches it.
Every page also shows a mode badge on the page itself, so the mode stays visible when the sidebar is collapsed
(phone width). The REAL database is still created only on explicit request (D-004).

**D-058 Dashboard stock status.** `dashboard_service` only reads, through existing services: no SQL and no
writes, and a test compares table counts before and after. Each active item gets exactly one status, checked in
this order:
1. **out of stock** — stock ≤ 0;
2. **below safety stock** — stock + on order < safety stock;
3. **may run short next month** — stock + on order < next month's forecast + safety stock;
4. **no forecast**;
5. **OK**.
These are early warnings; the Stock Optimizer decides what to buy. The dashboard also shows two notices:
- the forecast is outdated (it starts before the current month);
- the plan is stale (it was built from an older forecast run).

**D-059 Charts and data kinds.** Charts use Altair. It is already installed with Streamlit; it is now pinned
because the code imports it directly.
- **Colours:** the three history/forecast colours are slots 1–3 of a reference palette. They were checked
  with a colour validator against both theme backgrounds, and the first choice failed: blue and purple were
  ΔE 1.8 apart for colour-blind readers.
- **Data kinds:** actual dated sales, the owner's monthly total, forecast, recommendation and owner estimate
  each have their own colour, symbol, line style (forecasts are dashed) and label. Colour is never the only cue.
- **Explanations:** an explainer on each page says what each kind means.
- **Axes:** every chart has one y-axis with its unit in the title.

**D-060 Sample shop.** `smartshop/demo/sample_shop.py` builds 11 items, 12 months of sales (dated and monthly
totals), 3 suppliers, one open order, a forecast and a plan, all through the services. It deliberately includes
cases that should trigger warnings: out of stock, no supplier, a paused item, short history, intermittent demand
and a June school-reopening spike.
It refuses the REAL database and any non-empty database. The same date gives identical data, which a test
checks. It is offered only on an empty DEMO dashboard. Named scenarios and checksum tests remain Phase 13.

**D-061 Confirmations, offline assets, Reports scope.**
- **Typed confirmation:** deletions keep the Phase 3 rule — type the SKU or name.
- **Tick-box confirmation:** finalise or discard a plan, receive or cancel an order, void a sale, clear a
  monthly total, remove a price-list entry, discontinue an item, switch data mode. Outside forms the button is
  disabled until ticked; inside forms the tick is checked when the form is submitted.
- **Offline:** the browser found that the `:material/…:` page icon was downloaded from Google. It is replaced by
  a local image, and a check lists no external requests.
- **Reports in Phase 8:**
  - CSV/XLSX exports of sales, stock, forecasts and plans, with a "kind" column;
  - manual verified backups into the active mode's own folder.
  Formatted shop and academic reports, restore and the audit viewer are Phase 9.

## Phase 9 — Reports, audit, backup and recovery

**D-062 Backup and restore safety.**

*Backups.* `create_backup` writes `<name>.partial`, verifies it (integrity and foreign keys) and renames it.
An interrupted backup, tested with a copy that fails half-way, leaves no file that looks like a backup.

*Restore runs in this order, and each step must pass before the next:*
1. Checks first: readable, integrity, mode, schema not newer.
2. Safety copy of the current database. If the current file is damaged and cannot be backed up, an exact
   byte copy is kept instead (`…pre-restore-unverified.db`); without that, a damaged database could never be
   recovered.
3. Refusal if a `-journal`/`-wal` file exists. An old journal next to a swapped-in file could be replayed
   into it and corrupt it.
4. Copy to `.restoring`, re-check it, then `os.replace`, an atomic rename. The temporary file is removed on
   every failure path.
5. Open through `open_database`, so an older backup is migrated, then integrity is re-checked and an audit
   RESTORE row is written.

*Confirmation.* A typed word (RESTORE) plus a tick box. The service refuses anything else, so a broken page
cannot bypass the word.

*Damaged files.* A file that is not a database now raises `DamagedDatabaseError` from `open_database`, and
the page explains how to recover. The restore part of the Reports page runs before any connection is
opened, so it works even then.

*Test that found a gap.* Sabotaging the first integrity check did not fail the corrupted-file tests: the
mode check, and then the second verification, still refused the file. Those tests now also require that a
bad file is refused before a safety copy is made, and a file damaged only at index level (mode still
readable) was added.

**D-063 Duplicate submissions.** Forecast runs and purchase plans had no protection against a double-clicked
button. Migration 0007 adds an optional `submission_key` with a partial unique index, the same pattern as
0003/0004.
- A repeated key returns the first result, marked `duplicate`.
- The key is checked before the work and again inside the write transaction. A test simulates the race
  where the first check misses; without the second check that request would insert a copy.
- The UI rotates the key after each real submission.

**D-064 Audit history and private data.**
- **Search.** `audit_service.search` covers text (with LIKE wildcards escaped), seven change groups and
  dates, newest first, with a limit.
- **Change summary.** It is built on the real values and then redacted, so a changed phone shows as
  `phone: (hidden) → (hidden)`. The first version redacted before comparing and showed "no field changed",
  which a test caught.
- **Reports and exports** never include supplier phone numbers.
- **Search limitation.** The search runs over the raw stored values, so searching for a phone number can
  find the matching entry, though the number itself is never shown. This is acceptable for a single-owner
  offline app.

**D-065 Reports.** `services/report_service.py` assembles seven shop reports from existing services and
saved records; `reporting/scl_report.py` builds the SCL report from the page's MethodResult.
- **No new formulas.** Plan costs come from `v_recommendation_line`, purchase costs from `costing.line_cost`
  (identical rounding to the SQL), and forecast errors exactly as saved, left blank when they were never
  computed.
- **Money** is a Decimal with 2 decimals, converted from integer paise once. CSV writes the Decimal as a
  number, so a negative amount is not turned into a protected `'-5.00` string.
- **Renderers.** `reporting/render.py` writes an Excel workbook (About sheet plus one sheet per table, ₹
  number format, frozen headers) and CSV per table, both formula-safe.
- **Excel precision** (found by a test): Excel keeps about 15 significant digits, so the SCL "full precision"
  table is exact only in CSV. This is stated on the sheet.
- **Retired module.** The Phase 8 `report_exports` module duplicated the forecast, plan and stock tables and
  was removed; those files now come from the reports.

**D-066 Operations log.** Backup and restore attempts (OK, FAILED, REFUSED) are appended to
`data/<mode>/logs/operations.log` with the time, action, file names and result only. A restore replaces the
database, including its audit history, so this record has to live outside it. A failure to write the log
never blocks the backup or restore itself.

**D-067 Tab state and confirmation reset** (both found in the browser):
- **Tabs reset to the first tab.** On every rerun (a tick, a typed confirmation, a saved form) Streamlit
  tabs jumped back to the first tab, hiding the restore controls mid-way and, since Phase 3/4, the
  Sales Data and Shop Settings forms after saving. Tabs now use `key` with `on_change="rerun"` so the chosen
  tab survives.
- **Confirmation stayed filled.** After a restore, the typed RESTORE and the tick stayed filled in the
  browser, because the browser keeps a widget's value even when its session key is deleted. One more click
  would have restored again. The confirmation widgets now get new keys after each restore. This was
  verified in Chromium: the box is empty, unticked, and the button is disabled.

**D-068 Phase 10 QA decisions.**
- **Dynamic SQL is reviewed by name.** A grep cannot tell a safe f-string (a whitelisted column list) from an
  unsafe one. So `tests/unit/test_security_static.py` walks the syntax tree and lists every SQL call whose
  text is not a constant. Each of the 19 sites is on a reviewed list with the reason it is safe, and a new
  site fails the test until someone reviews it. Behaviour tests back this up: hostile search text is matched
  literally, and a mutation removing the `_` escape is caught.
- **Iterative solvers check the residual.** "The answer stopped changing" is not proof that A·x ≈ b. With a
  badly scaled A (entries around 1e300), Jacobi and Gauss-Seidel met the stopping test while r = 3.1. A
  warning now appears when r > 1e3 · tol · max(1, max|b|); the power methods already used this rule. The
  status and answer are unchanged, because the stopping criterion is what the method defines. A fuzz test
  of 600 well-scaled systems checks the warning never fires falsely.
- **One labeller for cost sources.** `recommendation_service.cost_source_label` is used by both the Stock
  Optimizer page and the plan report, so the two can no longer disagree. The report used to show raw codes.
- **Rounding of report averages.** Averages of money use integer half-up rounding, like every other amount,
  not Python's half-to-even `round`.
- **Excel sheets.** The import still reads only the first sheet, which keeps the behaviour predictable. When
  the columns are not found and other sheets exist, the error names those sheets.

**D-069 Documentation layout and evidence (Phase 11).**
- **Where documents live.** Planning and status documents stay in the root: README, CHANGELOG,
  REQUIREMENTS_SPECIFICATION, ARCHITECTURE, ACCEPTANCE_CRITERIA, PROJECT_STATUS, DECISION_LOG. User, technical and
  academic documents go in `docs/`. `docs/README.md` is the index.
- **Two renames:**
  - `PROJECT_SPEC.md` → `REQUIREMENTS_SPECIFICATION.md`. The requirement IDs are kept, so older references still
    match.
  - `docs/DATABASE_SCHEMA.md` → `docs/DATABASE_DESIGN.md`.

  The released migration files still mention the old schema file name in comments. They are not edited, because
  their checksums are verified on every open (D-027).
- **Numbers are generated, not typed.**
  - The test results in TESTING.md §4 and the Actual/Status columns of TEST_CASES.md are written by
    `scripts/test_report.py` from JUnit XML.
  - The column reference in DATABASE_DESIGN.md §9 is generated from a real database.
  - Tests fail if the column reference, the recorded test count, any named file or test, or any relative link or
    anchor drifts from the repository.
- **Diagrams.** Diagrams are Mermaid source, readable as text and drawn by common viewers. Each one was checked by
  rendering it with mermaid-cli during Phase 11. Rendered images are not committed, so nothing can go stale.
- **Honesty markers.** Anything not executed is marked pending, for example Windows installation, the offline
  wheelhouse and the owner checklist. No accuracy or real-world impact is claimed, because only synthetic data
  exists.
- **Clarification of D-036 (no behaviour change).** A day-first date is accepted. A date that is valid **only**
  month-first, such as `08/31/2026`, is rejected. An ambiguous date such as `03/05/2026` cannot be told apart and is
  read day-first. The user documentation now says exactly this.
