# Requirements Specification — Smart Demand Prediction & Optimization System

Version 1.0 (Phase 11, 2026-10-14) · app 0.11.0 · describes the application **as built**.

> This file replaces the Phase 0 `PROJECT_SPEC.md`. The original requirement IDs (FR-xx, NFR-xx) are kept, so
> references in ACCEPTANCE_CRITERIA.md, PROJECT_STATUS.md and DECISION_LOG.md still match. Wherever the built
> system differs from the Phase 0 wording, the deciding entry in DECISION_LOG.md is named.

**Status legend:**

- ✅ Implemented and verified by automated tests.
- ◐ Implemented with a stated difference, or only partly verified.
- ⏳ Pending: needs a later phase or a manual or owner check.

## 1. Purpose (the problem, from first principles)

A stationery shop loses money in two opposite ways:

- **stockouts** — a customer wants a notebook that is not on the shelf;
- **overstock** — cash and shelf space are locked in slow-moving items.

Both come from the same root cause: buying without a good estimate of future demand, and without checking the
real limits (money, space, pack sizes, supplier availability).

The system therefore does three things, in this order:

1. **Record** what was sold, bought and counted, so the data can be trusted.
2. **Estimate** demand for the next 3 months, and *measure how wrong past estimates were*.
3. **Recommend** what to buy within the shop's constraints, explaining every decision. The owner keeps the final
   say.

A separate **SCL Methods Lab** demonstrates numerical methods for the academic syllabus. It never feeds shop
decisions.

**What the system does not claim.** It does not guarantee profit, eliminate stockouts or guarantee demand. Any
accuracy statement comes only from the built-in holdout evaluation on the shop's own data. No accuracy figure for
a real shop exists yet, because only synthetic data has been used.

## 2. Users and operating context

| User | Needs |
|---|---|
| **Shop owner or staff** (non-technical) | One user at a time on one Windows PC, offline. Plain-language messages, confirmations before irreversible actions. |
| **Faculty evaluator** | A reproducible demonstration, readable reports, the SCL Lab and the automated tests. |

**Environment:**

- Python 3.12 (3.13 also tested), Streamlit web interface on `localhost:8501`, one SQLite file per data mode.
- **No customer records** are stored: no names, phone numbers or addresses of customers (D-016).
- Supplier phone numbers are business contacts. They are hidden in the audit history and left out of reports.

## 3. Functional requirements

| ID | Requirement | Status | Where implemented | Verification |
|---|---|---|---|---|
| FR-01 | Seven pages: Dashboard, Sales Data, Predictions, Stock Optimizer, SCL Methods Lab, Shop Settings, Reports | ✅ | `app/app_pages/*.py`, `smartshop/ui/views/` | `test_every_page_renders_with_mode_banner`; Phase 10 sweep of 7 pages × 4 data states |
| FR-02 | Products with variants (e.g. Gel pen → Blue / Black); searchable; editable | ✅ | `catalogue_service` | `test_catalogue_service.py` (37) |
| FR-03 | Suppliers and offers per variant: unit price with **price basis** (excludes / includes GST), GST %, pack size, minimum packs, lead time, availability, preferred flag | ✅ | `supplier_service` | `test_supplier_service.py` (23). The price basis was added in Phase 6 (D-047). |
| FR-04 | Per-variant storage estimate (litres per unit), safety stock, availability (Active / Temporarily Unavailable / Discontinued) | ✅ | `catalogue_service`, `core/statuses.py` | catalogue and constraint tests |
| FR-05 | Manual sales entry: a dated sale or a monthly total | ✅ | `sales_service` | `test_sales_service.py` (28) |
| FR-06 | CSV and Excel (.xlsx) import with preview, row-level error report, all-or-nothing save, duplicate-file detection | ◐ | `import_service`, `io/tabular.py` | `test_import_service.py` (34). Difference: a duplicate file is **always refused**; there is no "import anyway" (D-038). |
| FR-07 | Monthly totals and dated sales without double counting | ✅ | `sales_service` + SQLite triggers (D-006) | service, trigger and import tests; Phase 10 probe of every path |
| FR-08 | 3-month demand forecast per variant from up to the latest 12 complete months | ✅ | `forecasting/`, `forecast_service` | `test_engine.py`, `test_forecast_service.py` |
| FR-09 | Compare methods by rolling-origin holdout (MAE, RMSE, WAPE, bias); choose per variant with a stated reason | ✅ | `forecasting/evaluation.py`, `engine.py` | `test_methods_evaluation.py`, worked example kept in sync with the code |
| FR-10 | Data-quality flags and an uncertainty range for forecasts, with plain-language limitations | ◐ | `forecasting/quality.py`, `ui/explanations.py` | A range is shown **only** when the method was tested with ≥ 8 past errors (D-043); otherwise a note explains why. |
| FR-11 | Purchase recommendations respecting budget, storage, current stock, on-order stock, safety stock, pack size, minimum order and supplier availability | ✅ | `optimization/`, `recommendation_service` | 200 random plans with 0 validator violations; exhaustive comparison |
| FR-12 | Urgency-based priority; an explanation for every line, including unmet targets | ✅ | `optimization/targets.py`, `allocator.py` | reason-code tests |
| FR-13 | Owner overrides stored beside, never replacing, the original recommendation | ◐ | `recommendation_service.set_override` | Stricter than the Phase 0 wording (D-049): an override that breaks a limit is refused unless the owner explicitly accepts the stated violation. |
| FR-14 | Estimated purchase costs kept separate from actual recorded costs | ✅ | `supplier_offer` (estimates) vs `purchase_line` (actual) | `test_actual_cost_kept_separately_from_price_list`, `test_qa05_*` |
| FR-15 | Stock ledger, physical-count reconciliation, reasoned adjustments, audit trail | ✅ | `inventory_service`, `audit_log` | `test_inventory_service.py`, append-only trigger tests |
| FR-16 | Backup, restore (integrity check, pre-restore safety copy), versioned migrations | ✅ | `db/backup.py`, `backup_service`, `db/migrate.py` | `test_backup.py`, `test_backup_restore.py`, `test_migrations.py` |
| FR-17 | SCL Lab: Jacobi and Gauss-Seidel (linear systems), Jacobi rotation (symmetric eigenvalues), Power, Inverse Power with shift, Newton Forward, Newton Backward, Newton Divided Differences | ✅ | `smartshop/numerics/` | `tests/unit/numerics/` (97) |
| FR-18 | SCL Lab Quick Mode (result) and Guided Mode (formula, substitution, iteration table, stopping criterion, warnings) | ✅ | `ui/views/scl_lab_view.py` | `test_scl_lab_ui.py` (14) |
| FR-19 | Exports: CSV/XLSX data tables, shop reports, academic calculation report | ✅ | `report_service` (7 reports), `reporting/scl_report.py`, `sales_export` | `test_reports.py` (18): every value re-checked against SQL; files read back |
| FR-20 | Deterministic stationery-shop demo with **named scenarios** | ◐ / ⏳ | `demo/sample_shop.py` | The sample shop (11 items, 12 months, 3 suppliers) is built. Named scenarios and the two-build checksum test are **Phase 13 (pending)**. |
| FR-21 | Light/dark theme, adjustable text size, readable contrast, keyboard-usable native widgets | ◐ | `ui/theme.py`, `ui/palette.py` | Contrast ≥ 4.5:1 is computed by a test. Keyboard use was checked for some controls. Screen-reader use is **pending** (TEST_CASES M8.4). |
| FR-22 | Offline setup guide, wheelhouse instructions, preflight checks, final ZIP | ◐ / ⏳ | `docs/OFFLINE_SETUP.md`, `scripts/preflight.py` | The guide and preflight exist. Building the wheelhouse, an offline install in a fresh venv, preflight database and port checks, and the release ZIP are **Phases 12–13 (pending)**. |
| FR-23 | Searchable, append-only audit history with readable change summaries | ✅ | `audit_service`, Reports → Audit history | `test_audit_and_safety.py` |
| FR-24 | DEMO and REAL data never switched or mixed silently | ✅ | `ui/state.py` (confirmed mode switch), `db/database.py` (mode guard) | `test_separation.py`, `test_sidebar_shows_mode_and_switch_needs_confirmation` |
| FR-25 | A double-clicked or retried form saves once (sales, stock, purchases, forecast runs, plans) | ✅ | one-time `submission_key` + partial unique indexes (D-033, D-063) | race test `test_duplicate_found_inside_the_write_lock` |
| FR-26 | Plans are finalised or discarded once, then locked | ✅ | triggers + `recommendation_service` | `test_finalised_and_discarded_plans_are_locked`, `test_qa03_*` |

## 4. Non-functional requirements

| ID | Requirement | How it is measured | Status and evidence |
|---|---|---|---|
| NFR-01 Correctness | Business rules and algorithms covered by automated tests | `python -m pytest` exit code 0 | ✅ See TESTING.md §4 for the latest counts. |
| NFR-02 Data safety | No data loss on a failed import, migration or restore | Tests inject failures and verify that rows are unchanged | ✅ `test_failure_midway_rolls_back_everything`, `test_failed_migration_rolls_back_completely`, restore failure tests |
| NFR-03 Separation | DEMO / TEST / REAL never mixed | Mode guard tests (D-004); test-session guard on `data/` | ✅ `test_separation.py`; `tests/conftest.py` fails the run if `data/` is touched |
| NFR-04 Explainability | Every forecast and recommendation line has a human-readable reason | Explanation columns are NOT NULL with CHECK; tests | ✅ |
| NFR-05 Offline | Runs with no internet after installation | No external requests at run time; install from a wheelhouse with `--no-index` | ◐ Run time: Chromium sweep saw requests only to localhost (Phase 10). Offline **installation**: ⏳ Phase 12. |
| NFR-06 Performance | Forecast + recommendation for 500 variants × 12 months in < 10 s | Timed test, machine stated | ✅ 1.23 s on an Intel Xeon 2.8 GHz, 2 cores (Phase 10, `test_performance.py`). The Windows shop PC has not been measured. |
| NFR-07 Privacy | No real shop data or secrets in git or logs | `.gitignore` test; `git ls-files` test; log content test | ✅ `test_git_tracks_no_databases_data_or_secrets`, `test_operations_log_has_no_shop_records` |
| NFR-08 Maintainability | No module much over ~400 lines; UI contains no business rules or SQL | Line count; layering tests | ✅ The largest module is `services/report_service.py` (353 lines). `test_layering.py` keeps SQL and Streamlit in their layers. |
| NFR-09 Security of inputs | User text cannot change SQL or spreadsheet formulas | AST scan of SQL; hostile-input tests; formula-prefix tests | ✅ `test_security_static.py`, `test_no_contact_details_and_formula_safe` |
| NFR-10 Accessibility | Readable contrast; labels on every control; meaning never by colour alone | Computed contrast; AppTest label scan | ◐ ✅ automated parts; ⏳ screen-reader and greyscale checks (TEST_CASES M8.3–M8.4) |

## 5. Defaults chosen for small ambiguities

The owner can change most of these in Shop Settings, or for one plan only.

| Topic | Default | Reason |
|---|---|---|
| Currency | INR, stored as integer paise | Exact arithmetic (D-002). |
| GST | Entered per supplier offer as the invoice rate, with a price basis (excludes / includes GST) | Rates vary by item and change (D-003, D-047). The app ships with no built-in rate table. |
| Forecast level | Variant (the thing actually purchased) | You buy "blue gel pen", not "pen" (D-014). |
| History window | Latest 12 *complete* calendar months; the current month is excluded | A half-finished month looks like a demand drop (D-041). |
| Missing month inside the history | Treated as 0 and listed in a warning | In a shop that records every sale, no record means no sale (D-041). |
| Review period | 1 month | A typical monthly purchasing cycle. |
| Cover period | lead time + review period | Stock must last until the next delivery arrives (D-045). |
| Storage unit | Litres (estimated volume per unit; shop capacity in litres) | Concrete and estimable with a ruler (L × W × H in cm ÷ 1000) (D-017). |
| Supplier choice in a plan | The preferred usable offer; otherwise the cheapest usable offer | Simple and explainable. |
| Historical imports | Do **not** change current stock | Old sales already happened before the last stock count (D-039). |
| Recent manual sales | Reduce stock (a tick box per entry, on by default) | Keeps the ledger current. |
| Dates | ISO `YYYY-MM-DD`, months `YYYY-MM`; imports also accept day-first dates; a date valid only month-first is rejected, and an ambiguous date is read day-first | Unambiguous; the Indian day-first convention (D-036). |

## 6. Constraints and assumptions

- **Single user, single PC, offline, one shop.** Not designed for several users at once (D-001).
- **Owner estimates** litres per unit, safety stock and lead times. Plans are only as good as these estimates.
- **The forecast is right on average.** Its typical error is shown (MAE). Seasonality cannot be learned from
  ≤ 12 months (D-007).
- **One server process.** The theme setting applies to the whole app process (D-056).

## 7. Out of scope (explicitly)

- Point-of-sale billing, customer records, GST return filing and input-tax-credit accounting.
- Multi-user or network access, online sync.
- Machine-learning forecasting and seasonal models (not estimable from ≤ 12 months).
- Price breaks, delivery charges, shelf life, cash-flow timing.
- Splitting one item's order across suppliers.
- Automatic ordering: the app recommends, and the owner records purchases.
