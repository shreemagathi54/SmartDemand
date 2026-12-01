# ACCEPTANCE_CRITERIA

Version 0.3 (Phase 11, 2026-10-14) · Plan approved by the owner in Phase 1.

**Marks (Phases 10–11):** `[x]` verified (test or recorded command, cited) · `[~]` partly verified or the
criterion's wording differs from an accepted decision (explained) · `[ ]` not yet verified. P12–P13 are
future phases. Full mapping: docs/TEST_MATRIX.md; test results: docs/TESTING.md §4.

A phase is accepted only when every criterion below is **verified by an executed command**
(output recorded in PROJECT_STATUS.md), or a failure is explicitly documented there.
"Tests pass" always means `python -m pytest` exit code 0 with the counts reported.

## Phase dependency map

```
P0 ─► P1 ─► P2 ─► P3 ─► P4 ─► P5 ─► P6 ─┐
       │                                 ├─► P8 (UI, built page by page) ─► P9 ─► P10 ─► P11 ─► P12 ─► P13
       └──────────► P7 (SCL Lab, needs only P1) ┘
P12 groundwork (pins, wheelhouse dry-run) starts in P1 so incompatibilities surface early.
```
P7 depends only on P1, so it can be moved earlier if a faculty review of the numerical methods
comes first. P8 pages are added incrementally as their service exists.

---

## P0 — Inspection & plan
- [~] Inspection commands executed and outputs recorded (OS, Python, packages, tools, files).
  _Phase 10:_ Summary table recorded at tag `phase-1` (PROJECT_STATUS); raw outputs not kept.
- [x] PROJECT_SPEC, ARCHITECTURE, ACCEPTANCE_CRITERIA, PROJECT_STATUS, DECISION_LOG exist.
  _Phase 10:_ `test_structure.py::test_required_project_files_exist`.
- [x] Blockers listed. **Owner approval received.**
  _Phase 10:_ Plan approval recorded in PROJECT_STATUS at tag `phase-1`; blockers in PROJECT_STATUS.

## P1 — Skeleton & development setup
- [x] Folder structure from ARCHITECTURE §2 exists; every package imports (`python -c "import smartshop"`).
  _Phase 10:_ `test_structure.py`.
- [x] `requirements.txt` with exact `==` pins; `pip install -r` succeeds in a fresh venv.
  _Phase 10:_ `test_runtime_requirements_are_exactly_pinned`; fresh-venv install recorded (Phase 1).
- [x] `pip download --only-binary=:all: --platform win_amd64 --python-version <target>` succeeds for all pins (proves Windows wheels exist).
  _Phase 10:_ Re-run in Phase 10 for all 6 pins incl. altair: `--platform win_amd64 --python-version 3.12` → exit 0, 44 wheels (resolution only; not installed on Windows).
- [x] `pytest` runs ≥ 3 smoke tests, 0 failures.
  _Phase 10:_ 827 tests, 0 failures (Phase 10).
- [x] `streamlit run app/main.py --server.headless true` starts and serves HTTP 200 on `/`.
  _Phase 10:_ `test_app_smoke.py` (health endpoint); HTTP 200 on `/` recorded in Phase 1; re-checked Phase 10.
- [x] `.gitignore` excludes `data/`, `*.db`, `*.sqlite*`, backups, logs, `.venv/`, `wheelhouse/`; a test asserts these patterns.
  _Phase 10:_ `test_gitignore_protects_shop_data_and_secrets` (widened in Phase 10).

## P2 — Database & migrations
- [x] Fresh DB creation sets `user_version` = latest; all tables of ARCHITECTURE §4.2 exist.
  _Phase 10:_ `test_migrations.py::test_fresh_database_has_full_schema`.
- [x] `PRAGMA foreign_keys` = 1 on every connection (test).
  _Phase 10:_ `test_connection.py`.
- [~] Each CHECK/UNIQUE/FK constraint has ≥ 1 test proving invalid data is rejected.
  _Phase 10:_ 58 constraint tests cover the important rules; no one-to-one map of all ~176 clauses.
- [x] A migration that fails midway leaves schema version and row counts unchanged (test).
  _Phase 10:_ `test_failed_migration_rolls_back_completely`.
- [x] Migrating a non-empty DB creates a backup file first (test).
  _Phase 10:_ `test_upgrade_from_v1_preserves_data_and_backs_up_first`.
- [x] Opening a DB with a newer `user_version` than the app supports is refused with a clear message.
  _Phase 10:_ `test_newer_schema_is_refused`.
- [x] Mode guard: opening a DEMO file as REAL (and vice versa) raises `ModeMismatchError` (test).
  _Phase 10:_ `test_separation.py`.
- [x] Audit log rows cannot be UPDATEd or DELETEd (trigger test).
  _Phase 10:_ `test_audit_log_is_append_only`.

## P3 — Catalogue & suppliers
- [x] Create / edit / deactivate products, variants, suppliers, offers via services (tests per operation).
  _Phase 10:_ `test_catalogue_service.py`, `test_supplier_service.py`.
- [x] Search by name, SKU, category: case-insensitive, partial match (tests).
  _Phase 10:_ `test_search_partial_case_insensitive_and_wildcard_safe`.
- [x] Validation: blank names, duplicate SKU, pack size 0, negative cost, GST > 100 % each rejected with a field-specific message (tests).
  _Phase 10:_ Field named in the error: `test_invalid_offer_values` (strengthened Phase 10), `test_blank_category_and_product_names`.
- [x] Every edit writes an audit row with before/after values (test).
  _Phase 10:_ `test_edit_variant_records_only_changed_fields`.
- [x] Money round-trip: ₹0.10 + ₹0.20 stored and summed = 30 paise exactly; INR formatting `₹1,23,456.78` (tests).
  _Phase 10:_ `test_money_round_trip_through_the_database` (Phase 10), `test_format_inr_indian_grouping`.

## P4 — Sales entry, import, validation
- [x] Manual transaction and monthly-total entry (tests).
  _Phase 10:_ `test_sales_service.py`.
- [x] CSV (UTF-8, UTF-8-BOM, Excel-saved) and XLSX import of the documented template (tests with fixture files).
  _Phase 10:_ Fixture files (UTF-8) + BOM and Windows-1252 through the whole import (`test_excel_saved_csv_encodings_through_the_import_service`, Phase 10); XLSX built in tests.
- [~] Malformed fixtures — missing column, unknown SKU, text quantity, negative quantity, decimal quantity, future date, bad date, blank rows, duplicate rows — each produce the correct row-numbered error (≥ 9 tests).
  _Phase 10:_ All 9 cases are checked with row numbers, but in 3 test functions, not ≥ 9. Blank rows are skipped and counted, and duplicate rows are warnings needing consent, by design (D-037/D-038).
- [x] Preview mode writes nothing (row counts unchanged — test).
  _Phase 10:_ `test_valid_transactions_csv_preview_then_commit`.
- [x] Any blocking error → zero rows committed (test).
  _Phase 10:_ `test_failure_midway_rolls_back_everything`.
- [~] Re-importing the same file is detected via SHA-256 and refused unless confirmed (test).
  _Phase 10:_ Detected by SHA-256 and **always refused** (D-038): there is no 'import anyway' confirmation.
- [x] Double-counting rule D-006: mixed month rejected; "replace" mode works and is audited (tests, including the SQLite trigger).
  _Phase 10:_ Trigger + service + import tests; Phase 10 probe of every path.
- [~] Monthly series derivation: transactions summed per month; months with no record = 0 only between first and last recorded month; flagged as "no data" before first sale (tests).
  _Phase 10:_ Missing months inside the window are treated as 0 and listed (D-041), including months after the last record; months before the first sale are left out, not flagged 'no data'.
- [x] 10 000-row import completes in < 15 s on dev machine (timed, machine noted).
  _Phase 10:_ `test_performance.py`: 0.63 s on x86_64 (Intel Xeon 2.8 GHz, 2 cores), Python 3.12.13.

## P5 — Forecasting & evaluation
- [x] Each method returns exactly 3 non-negative forecasts (tests).
  _Phase 10:_ `test_methods_evaluation.py`.
- [x] Known-answer tests: constant series → all methods forecast the constant; perfect linear series → Linear Trend error < 1e-9; MA(3) of [3,6,9] = 6.
  _Phase 10:_ MA3 of [3,6,9] = 6 and perfect line < 1e-9 added in Phase 10.
- [x] Holdout never uses a test month in fitting (test with a series where leakage would change the result).
  _Phase 10:_ `test_no_leakage_methods_never_see_test_months`.
- [~] MAE, RMSE, WAPE, bias match hand-computed values on a 5-point example (test).
  _Phase 10:_ Hand-computed example uses 3 errors, not 5 points.
- [x] WAPE on an all-zero actual series returns "undefined" rather than dividing by zero (test).
  _Phase 10:_ `test_wape_undefined_when_nothing_sold`.
- [~] < 4 months history → fallback mean + `INSUFFICIENT_HISTORY` flag + no accuracy claim (test).
  _Phase 10:_ Rule is < 6 months (D-042): untested, fallback MA3 (≥ 3 months) or MEAN, `INSUFFICIENT_HISTORY`, no accuracy figures.
- [~] Flags raised for: zeros-heavy series, outlier month (> 3 × median absolute deviation), discontinued variant, partial current month excluded (tests).
  _Phase 10:_ Outliers use modified z-score > 3.5 (D-041), not 3 × MAD; discontinued items are excluded from runs (paused items are flagged).
- [~] Every forecast row has method, reason and range (no empty explanations — test).
  _Phase 10:_ Method and reason always; a range only when tested with ≥ 8 errors (D-043), otherwise a range note.
- [x] 500 variants × 12 months forecast + evaluation in < 10 s (timed).
  _Phase 10:_ `test_performance.py`: forecast + plan 1.23 s (Phase 10).

## P6 — Purchase optimization
- [x] Target formula and pack rounding match hand examples (tests).
  _Phase 10:_ `test_targets_allocator.py`.
- [~] Validator independently detects each violation type when fed a deliberately bad plan (≥ 6 tests).
  _Phase 10:_ 7 violation types are detected, but in 1 test function, not ≥ 6 tests.
- [x] 200 seeded random scenarios: allocator output has **0 validator violations** (property test).
  _Phase 10:_ `test_200_random_plans_never_violate_constraints`.
- [x] Small cases (≤ 5 variants): compare greedy vs exhaustive search; record % of cases where greedy matches the best urgency-weighted fill and the worst gap (reported, not hidden).
  _Phase 10:_ 394/500 matches, worst gap recorded (`test_exhaustive_comparison.py`, docs/PURCHASE_PLANNING.md).
- [x] Zero budget, zero storage, no available supplier, discontinued item, pack cost > remaining budget → correct reason code (tests).
  _Phase 10:_ `test_targets_allocator.py`.
- [~] Override stored separately; original line unchanged; plan with overrides re-validated and violations shown as warnings (tests).
  _Phase 10:_ Stricter than worded (D-049): a violating override is refused unless the owner ticks 'accept'; then it is stored with the violation.
- [x] Estimated cost (recommendation) and actual cost (purchase_line) live in different tables and are labelled differently in exports (test).
  _Phase 10:_ `test_qa05_exports_label_estimated_and_actual_costs_differently` (Phase 10).

## P7 — SCL Methods Lab
- [x] Jacobi & Gauss-Seidel: solution within 1e-6 of `numpy.linalg.solve` on diagonally dominant systems; non-dominant input → warning; divergence → stops at max iterations with `DIVERGED/NOT_CONVERGED` (tests).
  _Phase 10:_ `test_linear_iterative.py`; residual warning added in Phase 10 (QA-02).
- [x] Gauss-Seidel uses fewer or equal iterations than Jacobi on the standard textbook example (test).
  _Phase 10:_ `test_gauss_seidel_needs_fewer_iterations_here`.
- [x] Jacobi eigenvalue: eigenvalues within 1e-6 of `numpy.linalg.eigh`; non-symmetric input rejected (tests).
  _Phase 10:_ `test_eigen.py`.
- [x] Power method: dominant eigenvalue within 1e-6 on a matrix with a clear dominant eigenvalue; `|λ1| ≈ |λ2|` case reports slow/no convergence (tests).
  _Phase 10:_ `test_acceptance_p7.py`.
- [x] Inverse Power: smallest/nearest-to-shift eigenvalue within 1e-6; shift equal to an eigenvalue → singular-matrix message (tests).
  _Phase 10:_ `test_eigen.py`.
- [x] Newton Forward/Backward: reproduce given points to 1e-9; unequal spacing rejected; x outside range → `EXTRAPOLATION` warning (tests).
  _Phase 10:_ `test_interpolation.py`, `test_acceptance_p7.py`.
- [x] Divided differences: works on unequal spacing; duplicate x rejected; agrees with Newton forward on equal spacing (tests).
  _Phase 10:_ `test_interpolation.py`.
- [x] Every method returns a non-empty step list with formula, substitution and stopping reason (test).
  _Phase 10:_ `test_every_method_gives_formula_substitution_and_stopping_reason`.

## P8 — Streamlit interface
- [x] All 7 pages load without exceptions in DEMO mode (Streamlit `AppTest` smoke tests).
  _Phase 10:_ `test_every_page_renders_with_mode_banner`; Phase 10 sweep of 7 pages × 4 data states.
- [~] Mode banner visible on every page (AppTest).
  _Phase 10:_ 6 shop pages show the DEMO/REAL badge; the SCL Lab shows a 'Learning tool' badge because it never uses shop data (D-011).
- [x] Theme toggle and 4 text sizes work; palette contrast ratio ≥ 4.5:1 for text (computed test).
  _Phase 10:_ `test_palette.py`, `test_theme_and_text_size_controls_change_the_live_theme`.
- [x] Import-guard test: no `streamlit` import outside `app/` and `smartshop/ui/`.
  _Phase 10:_ `test_streamlit_only_imported_by_app_and_ui`.
- [ ] Manual checklist (docs/TEST_CASES) completed with tick/fail per item.
  _Phase 10:_ **Owner column empty; 14 rows not yet browser-checked by the developer.**

## P9 — Reports, audit, backup, recovery
- [x] CSV & XLSX exports open and contain expected headers/row counts (tests read them back).
  _Phase 10:_ `test_excel_and_csv_read_back_equal_the_report`.
- [~] Shop report and academic report generated from real computed results (no placeholders — test searches for "TODO"/"lorem").
  _Phase 10:_ Shop reports and the SCL calculation report: done, no placeholders. _Phase 11:_ the academic report
  (`docs/PROJECT_REPORT.md`) is written from recorded results. Its title-page fields for the student's name and guide
  are intentionally left to be filled in.
- [x] Backup → modify → restore returns identical row counts and checksums (test).
  _Phase 10:_ Every table compared since Phase 10 (`test_backup_change_restore_returns_identical_data`).
- [x] Corrupt or wrong-mode backup is rejected before anything is overwritten; a safety copy is taken before every restore (tests).
  _Phase 10:_ `test_backup_restore.py`.
- [x] Backup retention keeps last N (default 10) (test).
  _Phase 10:_ `test_retention_default_keeps_the_newest_10_automatic_backups` (Phase 10).

## P10 — Integration, security, edge cases
- [x] End-to-end: demo build → import → forecast → recommend → override → purchase → receive → report (integration test).
  _Phase 10:_ `test_end_to_end.py::test_full_workflow_demo_to_real_and_back` (Phase 10).
- [x] Grep check: no SQL built with f-strings/`%`/`+` on user input in repositories.
  _Phase 10:_ AST scan `test_security_static.py` (stricter than grep); 19 reviewed dynamic sites.
- [x] Edge cases (empty DB, one product, one month, all-zero sales, huge quantities, Unicode names like "ரூல்டு நோட்டு") pass.
  _Phase 10:_ `test_edge_cases.py` (4 tests).
- [x] No real data, secrets, or `.db` files tracked by git (`git ls-files` check).
  _Phase 10:_ `test_git_tracks_no_databases_data_or_secrets`.

## P11 — Documentation & academic material
- [x] README, USER_GUIDE, ACADEMIC_REPORT, FLOWCHARTS, TEST_CASES, VIVA_QUESTIONS exist.
  _Phase 11:_ the academic report is `docs/PROJECT_REPORT.md`. Also written: ALGORITHMS_AND_FORMULAS, DATABASE_DESIGN,
  TESTING, OFFLINE_SETUP, REQUIREMENTS_SPECIFICATION, DEMO_SCRIPT, CHANGELOG. Existence, links, anchors, named files
  and named tests are checked by `tests/unit/test_docs.py`.
- [x] Test-case table generated from the actual latest pytest run (counts match).
  _Phase 11:_ `python scripts/test_report.py --write` writes TESTING.md §4 and the Actual/Status columns of
  TEST_CASES.md from JUnit XML. `test_recorded_test_count_matches_the_suite` fails if the recorded count differs
  from the collected count.
- [~] Every formula in the academic report matches the code (cross-referenced by function name).
  _Phase 11:_ PROJECT_REPORT.md summarises the formulas and refers to ALGORITHMS_AND_FORMULAS.md. There, each formula
  names its module or function, and each sample value comes from a named test or was recomputed with the named
  function. The worked examples in FORECASTING, PURCHASE_PLANNING and SCL_METHODS_LAB and the schema reference are
  test-checked. The prose formulas themselves are **not** machine-checked, because they were reviewed by hand
  against the code.

## P12 — Offline installation & preflight
- [ ] Wheelhouse built for `win_amd64` + target Python; `pip install --no-index --find-links wheelhouse -r requirements.txt` succeeds in a fresh venv with network disabled (verified here on Linux for a Linux wheelhouse; Windows step labelled for owner verification unless a Windows run is possible).
- [ ] `scripts/preflight.py` checks Python version, packages + versions, data folder writable, DB opens & migrates, port free; each failure has a fix message (tests).
- [ ] `start_app.bat` launches preflight then the app.

## P13 — Demo, acceptance, release ZIP
- [ ] Demo DB build is deterministic (two builds → identical table checksums).
- [ ] Named scenarios reproducible: e.g. "Exam season spike", "Tight budget", "Supplier unavailable", "New product, short history", "Storage full".
- [ ] Full acceptance checklist re-run; results recorded.
- [ ] ZIP built by script; contents listed; no `data/real`, `.venv`, `.git`, caches; ZIP test-extracted and `pytest` passes from the extracted copy.
