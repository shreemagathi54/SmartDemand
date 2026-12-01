# Test matrix (Phase 10 QA pass)

_2026-10-13 · app 0.10.0 · schema 7 · 828 automated tests_

## How to read this

The matrix covers the 13 areas of the Phase 10 brief. Each area lists:

- **What must hold** — the requirement.
- **Automated evidence** — the test files that check it, with test counts.
- **Phase 10 probes** — extra exploratory checks run once by hand. Their scripts are kept outside the
  repository and their results are recorded here.
- **Result**, with **gaps** stated honestly.

### Ground rules

- Every automated test runs in its own temporary data folder, with synthetic records only.
- A session guard (`tests/conftest.py`) fails the whole run if any test touches the project's `data/` folder.
- No test or probe ever opened real-shop data.

### Status legend

- ✅ verified by automated tests.
- ✅ᴾ verified by tests plus a Phase 10 probe.
- ◐ partly verified (see the gap).
- ⏳ needs a manual or owner check.

---

## 1. Database schema, migrations and integrity ✅

| What must hold | Automated evidence |
|---|---|
| A fresh database has the full schema at version 7; migrations are checksummed and atomic; a backup is taken before a migration | `db/test_migrations.py` (12) |
| A newer schema is refused | `db/test_migrations.py` (12) |
| Constraints reject bad data: STRICT types, CHECK, UNIQUE, FK, the D-006 trigger, append-only audit | `db/test_schema_constraints.py` (58) |
| Foreign keys are on for every connection; transactions and savepoints roll back | `db/test_connection.py` (11) |
| DEMO, REAL and TEST files are separate, guarded by mode, with safe paths | `db/test_separation.py` (13) |
| The schema document matches the database | `db/test_schema_doc.py` (2) |

**Phase 10 probe.** `PRAGMA integrity_check` and `foreign_key_check` passed after every restore in the
end-to-end test.

**Gap.** No table maps all ~176 CHECK/UNIQUE/FK clauses one to one to tests. 58 tests cover the
important ones.

## 2. Products and variants ✅

**Automated evidence:**

- `services/test_catalogue_service.py` (37): create, edit, status, discontinue; delete only records without
  history; audit before/after.
- `core/test_money_validation.py` (45).

**Phase 10 probes:**

- Tamil names are stored, searched, and exported to XLSX/CSV (`integration/test_edge_cases.py`).
- Hostile text (`' OR 1=1 --`, `%`, `_`) is matched literally and stored verbatim
  (`unit/test_security_static.py`).

## 3. Supplier availability and restrictions ✅ᴾ

**Automated evidence:**

- `services/test_supplier_service.py` (22). Since Phase 10, this also checks that each validation message
  names the wrong field.
- `optimization/test_targets_allocator.py` (29).
- `services/test_recommendation_service.py` (17).

**Phase 10 probe** — supplier cases on one plan:

| Case | Reason code given |
|---|---|
| The only supplier is inactive | NO_SUPPLIER |
| The offer is unavailable | NO_SUPPLIER |
| The preferred offer is from an inactive supplier | falls back to the active offer |
| The item is paused | ITEM_PAUSED |
| The item is discontinued | ITEM_DISCONTINUED |
| The minimum order does not fit | MIN_ORDER_BLOCKED |

**Result.** All correct, with 0 validator violations.

## 4. Monthly totals and dated sales without double counting ✅ᴾ

**Automated evidence:**

- `services/test_sales_service.py` (28).
- `db/test_schema_constraints.py` (`test_d006_*`).
- `forecasting/test_series_quality.py` (16).

**Phase 10 probe** — every path that could double count:

- manual entry, import and replace-import;
- raw SQL insert, update and delete against the triggers;
- voiding the only sale of a month, then entering a monthly total.

**Result.** Every double-counting path is refused, and voided sales count for nothing.

**Note (by design, D-041).** Missing months inside the 12-month window are treated as 0 and listed.

## 5. CSV/Excel import, validation, duplicates, exports ✅ᴾ

**Automated evidence:**

- `io/test_parsing_tabular.py` (56).
- `services/test_import_service.py` (32). Phase 10 added BOM and Windows-1252 files that go through the
  whole import.
- `integration/test_end_to_end.py`: an export from DEMO re-imports into REAL with an identical series.
- `integration/test_performance.py`: a 10,000-row import.

**Phase 10 probes:**

- Bad dates, text and negative quantities, unknown SKUs and wrong headers each produce correct
  row-numbered errors.
- 10,000 rows took 0.63 s for preview plus commit (criterion < 15 s).

**Defect found — QA-01 (Low, fixed).** When an .xlsx file had its data on the second sheet, the only error
was "required column not found". The error now names the first sheet and lists the other sheets. The same
help appears when the first sheet is empty.

**Note (by design, D-038).** Re-importing the same file content is always refused. There is no "import
anyway" path.

## 6. Forecasts, holdout evaluation, insufficient data ✅

**Automated evidence:**

- `forecasting/test_methods_evaluation.py` (24). Phase 10 added MA3 of [3, 6, 9] = 6 and a perfect line
  reproduced with error < 1e-9.
- `forecasting/test_engine.py` (24).
- `forecasting/test_series_quality.py` (16).
- `services/test_forecast_service.py` (13).

**Phase 10 probes:**

| Case | Result |
|---|---|
| Empty database | empty run |
| One month of history | UNTESTED; no error figures invented; forecast 30/30/30 |
| All-zero history | ALL_ZERO flag; forecast 0 |
| 1,000,000 units a month | exact |
| 500 items × 12 months | forecast + plan in 1.23 s (criterion < 10 s) |

**Notes (by design):**

- History is "insufficient" below 6 months (D-042), not 4.
- Outliers are flagged when the modified z-score is above 3.5 (D-041).
- Discontinued items are left out of runs, not flagged.

## 7. Budget, storage, stock, safety stock, pack size and supplier constraints ✅ᴾ

**Automated evidence:**

- `optimization/test_targets_allocator.py` (29), including 200 seeded random plans with 0 violations.
- `optimization/test_costing.py` (9).
- `optimization/test_exhaustive_comparison.py` (5).
- `services/test_recommendation_service.py` (17).

**Phase 10 probe** — 15 random plans (25 items, random packs, minimum orders and GST), each with 10 random
overrides:

- the effective packs on every line equal the override or the recommendation;
- every new plan has 0 violations;
- the plan totals equal the sum of the lines.

**Huge-quantity check.** Integer paise stay exact. GST equals the documented half-up rule.

## 8. Overrides and audit history ✅ᴾ

**Automated evidence:**

- `services/test_recommendation_service.py`.
- `services/test_audit_and_safety.py` (8).
- `services/test_reports.py` (the override history).
- `integration/test_reports_ui.py` (10).

**Phase 10 probe.** After finalising, `set_override` is refused with a readable message, and the database
trigger blocks raw writes.

**Defect found — QA-03 (Low, fixed).** `clear_override` on a finalised plan was stopped only by the
trigger. That surfaced as a raw `sqlite3.IntegrityError`. It is now refused first, with "plan is finalised".
The Stock Optimizer page never offered that button on finalised plans, so a user could not reach it there.

## 9. SCL methods and their failure conditions ✅ᴾ

**Automated evidence:**

- `numerics/test_linear_iterative.py` (24).
- `numerics/test_eigen.py` (18).
- `numerics/test_interpolation.py` (20).
- `numerics/test_lab.py` (21).
- `numerics/test_acceptance_p7.py` (12).
- `numerics/test_scl_examples_doc.py` (2).
- `integration/test_scl_lab_ui.py` (14).

**Phase 10 probe** — a fuzz run of 5,000 random inputs across all 7 methods: no exceptions and no NaN
shown.

**Defect found — QA-02 (Low, fixed).** Jacobi and Gauss-Seidel could report CONVERGED on a badly scaled
matrix (entries around 1e300) with residual 3.1 and no warning. The stopping test only looks at the change
between iterations. A residual warning now appears when r > 1e3 · tol · max(1, max|b|). This is the same
rule the power method uses. A 600-system fuzz test checks it never fires on well-scaled systems.

## 10. UI forms, navigation, errors, mode separation ✅ᴾ / ⏳

**Automated evidence (AppTest):**

| File | Tests |
|---|---|
| `test_app_shell.py` | 18 |
| `test_app_smoke.py` | 2 |
| `test_dashboard_ui.py` | 3 |
| `test_predictions_ui.py` | 2 |
| `test_optimizer_ui.py` | 3 |
| `test_sales_ui.py` | 3 |
| `test_shop_settings_ui.py` | 6 |
| `test_reports_ui.py` | 10 |
| `test_phase8_pages.py` | 11 |

These cover: every widget labelled; destructive actions gated; mode switch confirmed; DEMO selections
cleared.

**Phase 10 probes:**

- **AppTest sweep.** 7 pages × 4 states (DEMO with no database, REAL with no database, empty REAL database,
  DEMO sample shop) gave 0 exceptions and 0 error messages.
- **Empty-state messages.** They state a next step: "No real-shop database exists yet" plus a confirmed
  create button.
- **No silent REAL database.** A REAL database is never created without that confirmed button.
- **Mode separation.** After all the DEMO activity, REAL still had 0 items and 0 sales.
- **Chromium at 390 px (phone width), all 7 pages:**
  - 0 exceptions;
  - no horizontal overflow;
  - no request to any host other than localhost.
- **Deep links.** Opening `/reports` directly makes Streamlit probe `/reports/_stcore/health` and get a 404.
  This is framework behaviour, harmless; the dashboard at `/` has none.

**Gap — manual checklist.** The `docs/TEST_CASES.md` owner column is still empty. 14 rows were also not
browser-checked by the developer: 1.5, 1.9, 2.6–2.8, 3.7, 5.4, 6.2, 6.4–6.6, 7.5, 8.3 and 8.4.

## 11. Backup, restore, rollback, data preservation ✅ᴾ

**Automated evidence:**

- `db/test_backup.py` (13). Phase 10 added an assertion that the default retention keeps the newest 10
  automatic backups.
- `services/test_backup_restore.py` (15). Phase 10 widened the round-trip comparison from 12 tables to every
  table, and checks the audit rows separately.
- `integration/test_reports_ui.py`: restore through the page, including from a damaged database.
- `integration/test_end_to_end.py`: a REAL-mode backup, a change, then a restore.

**Interrupted operations.** Backup, restore swap and restore copy failures each leave no partial data
(Phase 9 tests).

**Gap.** Windows file locking during a restore is not tested.

## 12. Startup checks and dependency compatibility ✅ / ◐

**Automated evidence:**

- `unit/test_preflight.py` (10).
- `unit/test_structure.py` (21). Phase 10 widened the `.gitignore` check to cover journal, WAL and SHM
  files, `logs/` and `.env`.
- `unit/test_layering.py` (18).

**Phase 10 commands:**

- `pip check`: "No broken requirements found" on 3.12 and 3.13.
- `scripts/preflight.py`: Overall PASS on 3.12.13 and 3.13.16.
- A headless server answered `/_stcore/health` with `ok`.

**Gap (Phase 12).** Not yet done: the Windows `win_amd64` wheelhouse; an offline install in a fresh venv;
the transitive lock file. `altair` (added in Phase 8) has not been re-checked for Windows wheels.

## 13. Reports and reproducible demo workflow ✅ᴾ

**Automated evidence:**

- `services/test_reports.py` (18): every value checked against independent SQL; Excel and CSV read back.
- `demo/test_sample_shop.py` (3).
- `integration/test_end_to_end.py` — the P10 workflow: demo build → export → import into REAL → forecast,
  identical to the DEMO forecast → plan → override → finalise → purchase per supplier, double-click safe →
  receive (stock rises by exactly the plan) → all 7 reports in XLSX and CSV → backup → change → restore. It
  also checks that DEMO was untouched.

**Defect found — QA-04 (Low, fixed).** The purchase-cost report's average unit cost used Python `round`
(half to even). Every other amount rounds half up. The worst effect was 1 paisa on an exact tie. It now uses
integer half-up.

**Defect found — QA-05 (Low, fixed).** The plan report showed raw codes such as `ESTIMATE_PRICE_LIST`. The
page showed friendly words. Both now use one labelling function: "Estimate (price list)" or "Actual: last
purchase #N (date)".

**Gap.** The P13 named demo scenarios and the two-build checksum test are not done yet.

---

## Defect log (Phase 10)

| ID | Severity | Area | Defect | Status | Regression test |
|---|---|---|---|---|---|
| QA-01 | Low | Import | Data on a later .xlsx sheet gave only "required column not found" | Fixed | `test_qa01_*` (3) |
| QA-02 | Low | SCL | Linear iterative methods gave no residual warning for a badly scaled A | Fixed | `test_qa02_*` (4) |
| QA-03 | Low | Plans | `clear_override` on a finalised plan raised a raw IntegrityError | Fixed | `test_qa03_*` |
| QA-04 | Low | Reports | Average unit cost rounded half-even (≤ 1 paisa) | Fixed | `test_qa04_*` |
| QA-05 | Low | Reports | The plan report showed raw cost-source codes | Fixed | `test_qa05_*` |

**No critical, high or medium defects were found.** All five regression tests were confirmed to fail before
their fix: the fix was reverted temporarily, the test failed, and the fix was restored.

## Security checks (Phase 10)

- **Dynamic SQL.** An AST scan lists every SQL call whose text is not a constant. There are 19 call sites.
  Each was reviewed: the dynamic parts are whitelisted names, constant fragments or `?` placeholder lists.
  A new site fails `test_every_dynamic_sql_site_has_been_reviewed` until someone reviews it.
- **No string-formatted SQL.** No `%` formatting or `.format()` is used to build SQL.
- **Hostile input.** Quotes, comments and LIKE wildcards in search text are matched literally. A mutation
  check (removing the `_` escape) makes the test fail.
- **Nothing private in git.** `git ls-files` shows no databases, logs, journals, `.env`, keys or
  `secrets.toml`; only `data/README.md` is tracked under `data/`.
- **Private data and formulas.** Reports and logs contain no phone numbers, and every export is
  formula-safe (Phase 9 tests).
