# Testing

How the Smart Demand Prediction & Optimization System is tested:

- the strategy and its kinds of tests;
- the commands;
- the **actual results of the latest recorded run** (generated, not typed);
- known failures;
- manual test instructions.

**Related documents:**

| Document | What it holds |
|---|---|
| [TEST_MATRIX.md](TEST_MATRIX.md) | requirement areas → tests → gaps (Phase 10 QA) |
| [TEST_CASES.md](TEST_CASES.md) | test IDs with preconditions, inputs, expected and actual results |
| [../ACCEPTANCE_CRITERIA.md](../ACCEPTANCE_CRITERIA.md) | verification status of each criterion |

## 1. Strategy (first principles)

A test is useful only if it can fail for the right reason. The suite therefore follows five rules:

1. **Independent oracles.**
   - Reports are checked against independent SQL, not against the report code.
   - The optimiser is checked by a separate validator, and by exhaustive search on small cases.
   - Numerical methods are checked against hand calculations and NumPy.
   - Imports are checked by round-tripping exports.
2. **Hand-computed known answers.** For example: MA3 of [3, 6, 9] = 6; 10 × ₹8.50 + 18 % GST = ₹100.30; the first
   Jacobi iteration = (1, 1.4, 1). The formulas are in [ALGORITHMS_AND_FORMULAS.md](ALGORITHMS_AND_FORMULAS.md).
3. **Failure injection.** Imports, migrations, plan saves, backups and restores are interrupted on purpose. The
   tests then check that nothing partial remains.
4. **Mutation and sabotage checks during development.** A rule was deliberately broken (e.g. the GST rounding,
   the LIKE escape, the receipt quantity) to confirm that a test fails, then restored. The Phase 9 and 10 records
   in PROJECT_STATUS.md list them.
5. **Isolation.**
   - Every test uses a temporary data folder (`SMARTSHOP_DATA_DIR`) and synthetic records.
   - A session guard in `tests/conftest.py` snapshots the project's `data/` folder and fails the run if anything
     there changes.
   - No test ever opens real-shop data.

**Rules for changing tests** (from the project brief, followed since Phase 10):

- A failing test is never deleted to make the suite pass.
- A meaningful assertion is never weakened to hide a bug.

## 2. Kinds of tests

| Kind | Location | Examples |
|---|---|---|
| Unit — core, io | `tests/unit/core/`, `tests/unit/io/` | money parsing and ₹ format; date, month and quantity parsing; CSV/XLSX reading; formula-injection safety |
| Unit — database | `tests/unit/db/` | migrations (atomic, checksummed, newer schema refused), 58 constraint tests, mode separation, backup |
| Unit — algorithms | `tests/unit/forecasting/`, `optimization/`, `numerics/` | known answers, no leakage, ranges, 200 random plans, exhaustive comparison, every SCL failure condition |
| Unit — services | `tests/unit/services/` | every use case with its audit row; reports against SQL; restore against corrupted files; Phase 10 regressions |
| Static / structure | `tests/unit/test_layering.py`, `test_structure.py`, `test_security_static.py`, `test_docs.py` | layer rules, pinned requirements, `.gitignore`, reviewed dynamic SQL, git-tracked files, documentation links |
| UI (Streamlit AppTest) | `tests/integration/test_*_ui.py`, `test_app_shell.py`, `test_phase8_pages.py` | every page renders; labels on every widget; confirmations; mode switch; restore through the page |
| End-to-end | `tests/integration/test_end_to_end.py` | demo → export → REAL import → forecast → plan → override → finalise → purchase → receive → reports → backup → restore |
| Edge cases and performance | `tests/integration/test_edge_cases.py`, `test_performance.py` | empty database, one month, all-zero, huge quantities, Tamil names; 10k-row import < 15 s; 500 × 12 forecast + plan < 10 s |
| Server smoke | `tests/integration/test_app_smoke.py` | starts a real Streamlit server; checks `/_stcore/health` |
| Documentation sync | `test_worked_example.py`, `test_planning_example.py`, `test_scl_examples_doc.py`, `test_schema_doc.py` | generated worked examples and the schema reference must equal what the code produces today |

## 3. Commands

Run these from the project folder, inside the virtual environment (Windows: `.venv\Scripts\python`; Linux:
`.venv/bin/python`).

| Purpose | Command |
|---|---|
| Whole suite | `python -m pytest` |
| Quiet, with a summary of anything not passing | `python -m pytest -q -rfEs` |
| Count only | `python -m pytest --collect-only -q` |
| One file / one test | `python -m pytest tests/unit/services/test_reports.py` · `python -m pytest -k test_qa02` |
| Show the measured timings | `python -m pytest tests/integration/test_performance.py -s` |
| JUnit report | `python -m pytest --junitxml=junit.xml` |
| Run the suite and write the results into TESTING.md and TEST_CASES.md | `python scripts/test_report.py --write` |
| Regenerate the documentation examples | `python scripts/forecast_example.py --write` · `python scripts/planning_example.py --write` · `python scripts/scl_examples.py --write` · `python scripts/schema_doc.py --write` |
| Start-up checks | `python scripts/preflight.py` |

`pytest.ini` sets `testpaths = tests`, `pythonpath = .` and `--strict-markers`. The marker `slow` exists for
tests that start external processes.

## 4. Latest recorded run (generated)

The block below is written by `python scripts/test_report.py --write` from the JUnit XML of a real run. Do not edit
it by hand.

<!-- test-run:start -->
Recorded 2026-10-14 02:19 UTC by `python scripts/test_report.py --write` (exit code 0).

- Platform: Linux 6.18.44-fc-v114 (x86_64); Python 3.12.13; SQLite 3.53.1.
- **926 tests executed: 926 passed, 0 failed, 0 errors, 0 skipped** in 87.4 s.

| Test file | Tests | Passed | Failed / error | Skipped |
|---|---|---|---|---|
| tests/integration/test_app_shell.py | 18 | 18 | 0 | 0 |
| tests/integration/test_app_smoke.py | 2 | 2 | 0 | 0 |
| tests/integration/test_dashboard_ui.py | 3 | 3 | 0 | 0 |
| tests/integration/test_edge_cases.py | 4 | 4 | 0 | 0 |
| tests/integration/test_end_to_end.py | 1 | 1 | 0 | 0 |
| tests/integration/test_optimizer_ui.py | 3 | 3 | 0 | 0 |
| tests/integration/test_performance.py | 2 | 2 | 0 | 0 |
| tests/integration/test_phase8_pages.py | 11 | 11 | 0 | 0 |
| tests/integration/test_predictions_ui.py | 2 | 2 | 0 | 0 |
| tests/integration/test_reports_ui.py | 10 | 10 | 0 | 0 |
| tests/integration/test_sales_ui.py | 3 | 3 | 0 | 0 |
| tests/integration/test_scl_lab_ui.py | 14 | 14 | 0 | 0 |
| tests/integration/test_shop_settings_ui.py | 6 | 6 | 0 | 0 |
| tests/unit/core/test_money_validation.py | 45 | 45 | 0 | 0 |
| tests/unit/db/test_backup.py | 13 | 13 | 0 | 0 |
| tests/unit/db/test_connection.py | 11 | 11 | 0 | 0 |
| tests/unit/db/test_migrations.py | 12 | 12 | 0 | 0 |
| tests/unit/db/test_schema_constraints.py | 58 | 58 | 0 | 0 |
| tests/unit/db/test_schema_doc.py | 3 | 3 | 0 | 0 |
| tests/unit/db/test_separation.py | 13 | 13 | 0 | 0 |
| tests/unit/demo/test_sample_shop.py | 3 | 3 | 0 | 0 |
| tests/unit/forecasting/test_engine.py | 24 | 24 | 0 | 0 |
| tests/unit/forecasting/test_methods_evaluation.py | 24 | 24 | 0 | 0 |
| tests/unit/forecasting/test_series_quality.py | 16 | 16 | 0 | 0 |
| tests/unit/forecasting/test_worked_example.py | 2 | 2 | 0 | 0 |
| tests/unit/io/test_parsing_tabular.py | 56 | 56 | 0 | 0 |
| tests/unit/numerics/test_acceptance_p7.py | 12 | 12 | 0 | 0 |
| tests/unit/numerics/test_eigen.py | 18 | 18 | 0 | 0 |
| tests/unit/numerics/test_interpolation.py | 20 | 20 | 0 | 0 |
| tests/unit/numerics/test_lab.py | 21 | 21 | 0 | 0 |
| tests/unit/numerics/test_linear_iterative.py | 24 | 24 | 0 | 0 |
| tests/unit/numerics/test_scl_examples_doc.py | 2 | 2 | 0 | 0 |
| tests/unit/optimization/test_costing.py | 9 | 9 | 0 | 0 |
| tests/unit/optimization/test_exhaustive_comparison.py | 5 | 5 | 0 | 0 |
| tests/unit/optimization/test_planning_example.py | 2 | 2 | 0 | 0 |
| tests/unit/optimization/test_targets_allocator.py | 29 | 29 | 0 | 0 |
| tests/unit/services/test_audit_and_safety.py | 8 | 8 | 0 | 0 |
| tests/unit/services/test_backup_restore.py | 15 | 15 | 0 | 0 |
| tests/unit/services/test_catalogue_service.py | 37 | 37 | 0 | 0 |
| tests/unit/services/test_dashboard_service.py | 10 | 10 | 0 | 0 |
| tests/unit/services/test_forecast_service.py | 13 | 13 | 0 | 0 |
| tests/unit/services/test_import_service.py | 32 | 32 | 0 | 0 |
| tests/unit/services/test_inventory_service.py | 18 | 18 | 0 | 0 |
| tests/unit/services/test_phase10_regressions.py | 10 | 10 | 0 | 0 |
| tests/unit/services/test_purchase_service.py | 13 | 13 | 0 | 0 |
| tests/unit/services/test_recommendation_service.py | 17 | 17 | 0 | 0 |
| tests/unit/services/test_reports.py | 18 | 18 | 0 | 0 |
| tests/unit/services/test_sales_service.py | 28 | 28 | 0 | 0 |
| tests/unit/services/test_supplier_service.py | 23 | 23 | 0 | 0 |
| tests/unit/test_docs.py | 97 | 97 | 0 | 0 |
| tests/unit/test_layering.py | 18 | 18 | 0 | 0 |
| tests/unit/test_preflight.py | 10 | 10 | 0 | 0 |
| tests/unit/test_security_static.py | 11 | 11 | 0 | 0 |
| tests/unit/test_structure.py | 21 | 21 | 0 | 0 |
| tests/unit/ui/test_palette.py | 26 | 26 | 0 | 0 |

Failed or erroring tests: none.
Skipped tests: none.
<!-- test-run:end -->

**Earlier recorded runs** (from PROJECT_STATUS.md; commands as recorded there):

| Phase | Python | Result |
|---|---|---|
| 9 | 3.12.13 | 796 passed in 87.44 s |
| 9 | 3.13.16 | 796 passed in 100.57 s |
| 10 | 3.12.13 | 828 passed, 0 failed, 0 errors, 0 skipped in 87.5 s |
| 10 | 3.13.16 | 828 passed, 0 failed, 0 errors, 0 skipped in 98.9 s |
| 10 | 3.12.13, from the extracted ZIP | 827 passed, 1 skipped — the git check skips outside a git checkout, by design |

## 5. Known failures and skips

- **Known failing tests:** none in the latest run (see §4).
- **Expected skip:** `test_git_tracks_no_databases_data_or_secrets` skips when the project is not a git checkout,
  e.g. a test run from the extracted release ZIP.
- **Environment-dependent:**
  - `test_streamlit_server_starts_and_reports_healthy` starts a server on a free local port. It can fail if local
    ports are blocked by security software (not observed).
  - `test_performance.py` asserts the spec limits (< 15 s, < 10 s). A very slow PC could fail them. The measured
    times are printed with `-s`.
- **Not testable automatically:**
  - file uploads in Streamlit AppTest (covered at service level, and listed as manual checks);
  - Windows behaviour (installation, file locking, `start_app.bat`);
  - screen readers and printing.

## 6. Defects found by testing (most recent)

| ID | Phase | Severity | Defect | Status |
|---|---|---|---|---|
| QA-01 | 10 | Low | .xlsx with data on a later sheet gave only "required column not found" | Fixed, regression tests |
| QA-02 | 10 | Low | Jacobi/Gauss-Seidel gave no residual warning for a badly scaled A | Fixed, regression tests |
| QA-03 | 10 | Low | `clear_override` on a finalised plan raised a raw `sqlite3.IntegrityError` | Fixed, regression test |
| QA-04 | 10 | Low | Average unit cost rounded half-even (≤ 1 paisa) | Fixed, regression test |
| QA-05 | 10 | Low | Plan report showed raw cost-source codes | Fixed, regression test |
| DOC-01 | 11 | Low | `matplotlib` is pinned and installed but no longer imported (about 34 MB unused) | **Open** — removal proposed for Phase 12 |
| UI-01 | 11 | Low | Dashboard calls the first forecast month (the current month) "next month" | **Open** — wording fix proposed for Phase 12 |

Earlier phases' defects are listed in PROJECT_STATUS.md under "Found and fixed during the phase".

## 7. Manual testing

Automated tests cannot judge everything a person sees, or behaviour on Windows. Follow
[TEST_CASES.md Part B](TEST_CASES.md#part-b--manual-test-cases-browser):

1. Start the app (`scripts\start_app.bat`) in **DEMO** mode with an empty DEMO database.
2. Work through M0 to M9 in order. Write ✅ or ❌ (with what you saw) in **Owner result**.
3. Report any ❌ with the case ID.

**Status:** the developer has checked the cases marked ✔ in headless Chromium on Linux. **The owner column is
empty**, and 14 cases plus the M9 Windows cases have never been checked by anyone. They are **pending**.
