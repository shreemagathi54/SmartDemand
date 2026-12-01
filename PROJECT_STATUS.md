# PROJECT_STATUS

_Last updated: 2026-10-14 08:00 IST_

## Current phase
**Phase 11 — Technical and academic documentation: COMPLETE.**

- All 15 requested documents exist and describe the code as built.
- An independent fact-check found 17 documentation statements that did not match the code; all were corrected.
- No application behaviour or schema changed (schema version 7).

**This is not a release-ready state.** These items remain open:

- the owner's manual UI checklist (TEST_CASES Part B);
- Windows installation and the offline wheelhouse (Phase 12);
- named demo scenarios and the release ZIP (Phase 13);
- two low-severity open issues: DOC-01 (unused matplotlib) and UI-01 (Dashboard "next month" label).

Next: Phase 12 — offline installation and preflight (awaiting go-ahead).

## Completed work
- **Phase 0–2** — plan; skeleton; SQLite layer (transactions, migrations, mode guard, backup/restore).
- **Phase 3** — catalogue, variants, suppliers & price lists, stock counts, purchases, settings.
- **Phase 4** — sales data: one source per item-month, corrections, CSV/Excel import & export.
- **Phase 5** — forecasting engine (5 methods, holdout evaluation, reproducible runs).
- **Phase 6** — purchase recommendations (app 0.6.0, optimiser algorithm 1.1.0):
  - `smartshop/optimization/` (pure): `costing.py` (paise, GST per line, EXCL/INCL basis), `model.py`,
    `targets.py` (cover period, target, protect, cover need, urgency, priority), `allocator.py`
    (three-pass priority allocation of whole packs under budget + storage), `validator.py`
    (independent constraint check), `exhaustive.py` (small-case comparison tool).
  - `repositories/recommendations.py`, `services/recommendation_service.py` (inputs from latest forecast,
    plan-only values, cost basis, save with snapshots, overrides with violation acceptance, finalise/discard).
  - Migration `0006_recommendations.sql` (schema v6); supplier price basis ("price includes GST").
  - Basic **Stock Optimizer** page; price-basis option on the Shop Settings price form.
  - `docs/PURCHASE_PLANNING.md` (engine-generated worked example), `scripts/planning_example.py`,
    `scripts/optimizer_vs_exhaustive.py`; decisions D-045 … D-049.
- **Phase 7** — SCL Methods Lab (app 0.7.0):
  - `smartshop/numerics/` (pure, no Streamlit/SQLite): `lab.py` (METHODS + `run()` entry point + examples),
    `result.py` (MethodResult, Step, statuses, rounding, shared table formatter), `inputs.py` (parsing and
    validation → InputError), `linear_iterative.py` (Jacobi, Gauss-Seidel, ρ(T), error estimate),
    `eigen_jacobi.py` (Jacobi rotation), `power_methods.py` (power, inverse power with shift),
    `interpolation.py` (Newton forward/backward, divided differences).
  - **SCL Methods Lab** page (`app/app_pages/scl_lab.py` + `smartshop/ui/views/scl_lab_view.py`): topic and method
    selector, Quick/Guided modes, worked example prefilled, form with Calculate, status/warnings/steps/table.
  - `docs/SCL_METHODS_LAB.md` (formulas, assumptions, convergence, limitations; §8 generated from code by
    `scripts/scl_examples.py`); decisions D-050 … D-055.

- **Phase 8** — Streamlit interface (app 0.8.0). All seven pages are connected to the verified services, and
  no business logic was re-implemented in pages.
  - **Shell:**
    - Grouped sidebar navigation (Shop / Setup / Learning) and a mode badge at the top of every page.
    - Mode switching is a separate, confirmed control that clears the old mode's selections (D-057).
    - Dark/light theme and four text sizes, applied through Streamlit's theme engine (D-056).
    - Palette contrast is checked by a test (D-012).
    - A local browser-tab icon, so the app makes no internet requests.
  - **Shared components:**
    - Searchable, filterable tables with row counts and CSV download.
    - Confirmation gates and "not available → why → next step" messages.
    - Legend explaining each kind of number.
    - Altair charts with a colour-blind-validated palette; units stated on the y-axis (D-059).
  - **Dashboard (new):**
    - Read-only `dashboard_service` (D-058).
    - Tiles; items needing attention, with reasons.
    - Sales-trend chart split by source; per-item history + forecast chart.
    - Stock status table; data-quality notes with "what to do".
    - Outdated-forecast and stale-plan warnings.
    - Sample shop offered only on an empty DEMO database (D-060).
  - **Sales Data:**
    - Searchable overview with a months slider and a per-item chart.
    - Confirmations for voiding a sale and clearing a monthly total.
    - Measured progress messages for import check and save.
  - **Predictions:**
    - Filterable results table with ◆ forecast columns.
    - Plain-language warnings with advice.
    - Item chart drawn from the run's saved history.
    - Timed run message.
  - **Stock Optimizer:**
    - ▲ recommendation vs ✎ owner-override columns, filters, plan chart and readable cost sources.
    - Finalise and discard require confirmation.
  - **Shop Settings:**
    - Searchable suppliers and purchases tables.
    - Confirmations for receiving and cancelling orders, removing a price entry and discontinuing an item.
  - **Reports (new, Phase 8 scope):**
    - CSV/XLSX exports of sales, stock, forecasts and plans, each with a "kind" column.
    - Verified manual backups into the active mode's own folder.
  - **SCL Methods Lab:** shared header with a "Learning tool" badge.
  - **New files:**
    - `ui/palette.py`, `ui/theme.py`, `ui/charts.py`, `ui/explanations.py`
    - `ui/views/{dashboard,reports}_view.py`
    - `services/{dashboard_service,report_exports,backup_service}.py`
    - `demo/sample_shop.py`
    - `app/assets/favicon.png`
    - `docs/TEST_CASES.md`
  - Decisions D-056 … D-061.

- **Phase 9** — reports, audit history, backup and recovery (app 0.9.0, schema 7):
  - **7 shop reports** (`services/report_service.py`): shop overview and inventory; sales summary; forecast
    with saved method evaluations; plan budget and storage; unmet targets and constraint checks; adjustments
    and override history; purchase-cost history.
  - **SCL calculation report** (`reporting/scl_report.py`): inputs, formulas, steps, the table rounded and at
    full precision, the answer and the stopping/convergence information. Downloaded on the SCL page.
  - **File formats:**
    - Excel workbook (About sheet plus one sheet per table, ₹ format) and CSV per table (`reporting/render.py`).
    - Money is an exact Decimal converted from paise, and every file is formula-safe.
  - **Audit history:** search by text, change group and dates, with readable change summaries; phone numbers
    hidden (`services/audit_service.py`).
  - **Backup:** written as `.partial` and verified before it gets its final name. The page reports the folder,
    file, size and contents.
  - **Restore:**
    - checks first: integrity, mode, schema;
    - typed RESTORE plus a tick box;
    - safety copy, or an exact copy if the current file is damaged;
    - refusal while a transaction journal exists;
    - atomic swap, migration of older backups, integrity re-check, audit row, recovery guidance;
    - works even when the current database cannot be opened.
  - **Operations log** of backup/restore attempts, with no shop records.
  - **Migration 0007:** submission keys for forecast runs and purchase plans, so a double-click saves once.
    The key is re-checked inside the transaction.
  - **Tabs keep their selection** across reruns (Reports, Sales Data, Shop Settings).
  - **Retired:** the Phase 8 `report_exports` module (duplicated report tables).
  - `docs/REPORTS_AND_RECOVERY.md` (owner guide); decisions D-062 … D-067.

- **Phase 11** — documentation (app 0.11.0, schema 7 unchanged):
  - **Root:** `README.md` and `ARCHITECTURE.md` rewritten as built; `REQUIREMENTS_SPECIFICATION.md` (renamed from
    PROJECT_SPEC, with a status per requirement); `CHANGELOG.md`; `ACCEPTANCE_CRITERIA.md` P11 marked.
  - **docs/:**
    - `USER_GUIDE.md`
    - `DATABASE_DESIGN.md` (renamed from DATABASE_SCHEMA; ER diagram; generated column reference)
    - `ALGORITHMS_AND_FORMULAS.md`
    - `TESTING.md`
    - `OFFLINE_SETUP.md`
    - `FLOWCHARTS.md` (8 Mermaid diagrams, all rendered successfully with mermaid-cli 11.4.2)
    - `TEST_CASES.md` (67 automated cases with generated Actual/Status, plus manual cases)
    - `PROJECT_REPORT.md`
    - `VIVA_QUESTIONS.md`
    - `DEMO_SCRIPT.md`
    - the `README.md` index
  - **New code (documentation tooling only):**
    - `scripts/test_report.py` — test results into the docs, from JUnit XML;
    - `smartshop/db/schema_doc.py` and `scripts/schema_doc.py` — the column reference;
    - `tests/unit/test_docs.py` — 97 tests: documents exist; links and anchors resolve; named files and tests exist;
      the recorded test count matches;
    - a schema-reference sync test;
    - the new dynamic-SQL site added to the reviewed list.
  - **D-069:** documentation layout and the evidence rules; also a clarification of D-036.

## Phase 11 results (2026-10-14)

**Commands and actual results:**

| Command | Result |
|---|---|
| `.venv/bin/python scripts/test_report.py --write` (Python 3.12.13, SQLite 3.53.1) | **926 tests executed: 926 passed, 0 failed, 0 errors, 0 skipped**; written into docs/TESTING.md §4 and TEST_CASES.md (67/67 automated cases PASS) |
| `…/venv313/bin/python -m pytest -q -p no:cacheprovider --junitxml=…` (Python 3.13.16, SQLite 3.45.1) | **926 passed** in 102.4 s |
| `.venv/bin/python scripts/preflight.py` · `.venv/bin/pip check` | Overall PASS · No broken requirements found |
| `mmdc` (mermaid-cli 11.4.2, Chromium) on all 12 Mermaid blocks in the documentation | all 12 rendered after fixes (labels with brackets or pipes needed quoting) |

**What the first `test_report.py` run showed.** The first run recorded 1 failure,
`test_recorded_test_count_matches_the_suite`, because the docs had no recorded run yet. This was expected; the
second run passed completely and replaced it.

**Independent fact-check.** A separate review compared the documents with the code and found 17 mismatches: 1 High,
5 Medium and 11 Low. All were corrected in the documents.

- **High:** the claim that month-first dates are refused. Ambiguous dates are read day-first; the guides now say so.
- **Medium:**
  - the Dashboard "next month" uses the first forecast month (logged as UI-01);
  - the legend symbols;
  - which forms carry double-click keys;
  - id re-use after deletion;
  - urgency order.
- **Low:** 11 details. It also re-ran every sample calculation and confirmed it.

**Found while documenting (not fixed — owner decision / later phase):**

| ID | Severity | Issue |
|---|---|---|
| DOC-01 | Low | `matplotlib` is pinned and installed but imported nowhere (about 34 MB). Proposed: remove in Phase 12. |
| UI-01 | Low | The Dashboard says "next month" for the first forecast month (the current month). Proposed: wording fix in Phase 12. |

**Not verified / pending:**

- The owner column of TEST_CASES Part B, and the M9 Windows cases.
- Offline installation from a wheelhouse.
- Preflight database and port checks (not implemented).
- Named demo scenarios.
- The student's name, guide and syllabus textbook references in PROJECT_REPORT.md (left for the student).
- The prose formulas in the report were reviewed by hand against the code; they are not machine-checked.

- **Phase 10** — QA pass (app 0.10.0, schema 7 unchanged):
  - **Test matrix:** `docs/TEST_MATRIX.md` covers the 13 areas, with evidence, probes and gaps, plus the
    defect log.
  - **New tests:**
    - `integration/test_end_to_end.py`: demo → export → REAL import → forecast → plan → override →
      finalise → purchase → receive → reports → backup → restore, with DEMO checked as untouched.
    - `unit/test_security_static.py`: AST scan of the 19 dynamic SQL sites, hostile input, git-tracked
      files.
    - `integration/test_edge_cases.py`.
    - `integration/test_performance.py`.
    - `services/test_phase10_regressions.py`.
  - **Strengthened tests** (none weakened):
    - backup round trip now compares every table plus the audit rows;
    - default retention of 10;
    - field-specific offer errors;
    - MA3 of [3,6,9] and a perfect line to 1e-9;
    - BOM and Windows-1252 CSV through the import;
    - money stored in SQLite;
    - `.gitignore` patterns.
  - **Fixes:** QA-01 … QA-05 (see below). `cost_source_label` moved from the UI to
    `recommendation_service` (D-068).
  - **ACCEPTANCE_CRITERIA.md:** every P0–P10 criterion is now marked verified, partial or open, with its
    evidence.

## Phase 10 results (2026-10-13)
**Commands and actual results:**

| Command | Result |
|---|---|
| `.venv/bin/python -m pytest --collect-only -q` | **828 collected** |
| `.venv/bin/python -m pytest -q -rfEs --junitxml=…/final312.xml` (Python 3.12.13, SQLite 3.53.1) | **828 passed, 0 failed, 0 errors, 0 skipped** in 87.5 s |
| `…/venv313/bin/python -m pytest -q -rfEs -p no:cacheprovider --junitxml=…/final313.xml` (Python 3.13.16, SQLite 3.45.1) | **828 passed, 0 failed, 0 errors, 0 skipped** in 98.9 s |
| Baseline before Phase 10 changes: `pytest -q` | 796 passed; each of the 49 files alone also passes; reverse file order passes |
| `.venv/bin/pip check` (3.12 and 3.13) | No broken requirements found |
| `scripts/preflight.py` (3.12 and 3.13) | Overall PASS |
| `pip download --only-binary=:all: --platform win_amd64 --python-version 3.12 --implementation cp -r requirements.txt` | exit 0, 44 wheels incl. altair 6.3.0 (resolution only, not installed on Windows) |
| Headless `streamlit run app/main.py` + Chromium at 390 px, all 7 pages | 0 exceptions, no horizontal overflow, requests only to localhost |

**Timings** (Intel Xeon 2.8 GHz, 2 cores):

- 10,000-row import: 0.63 s (limit 15 s).
- 500 items × 12 months forecast + plan: 1.23 s (limit 10 s).

**Exploratory probes** (synthetic data only; scripts kept outside the repository):

- edge cases;
- import errors;
- supplier restrictions;
- every double-counting path;
- SCL fuzz with 5,000 inputs;
- optimiser fuzz with random overrides (15 plans × 10 overrides);
- AppTest sweep of 7 pages × 4 data states;
- mode separation.

**Defects found** — all fixed, each regression test confirmed to fail before its fix:

| ID | Severity | Defect |
|---|---|---|
| QA-01 | Low | Import of an .xlsx file with its data on a later sheet said only "required column not found". It now names the sheets. |
| QA-02 | Low | Jacobi and Gauss-Seidel reported CONVERGED for a badly scaled A (residual 3.1) without a warning. A residual warning was added. |
| QA-03 | Low | `clear_override` on a finalised plan raised a raw `sqlite3.IntegrityError`. It is now a readable refusal. |
| QA-04 | Low | The purchase-cost average unit cost rounded half-even (≤ 1 paisa). It now rounds half up. |
| QA-05 | Low | The plan report showed raw cost-source codes. It now uses the page's labels. |

**Unresolved bugs:** none known.

**Not verified by automated tests or by me:**

- The owner column of docs/TEST_CASES.md is empty. 14 rows are also not browser-checked by the developer:
  1.5, 1.9, 2.6–2.8, 3.7, 5.4, 6.2, 6.4–6.6, 7.5, 8.3 and 8.4.
- The QA-01 message has been verified only through the service, not seen on the Sales Data page.
- Windows has not been run: install, `start_app.bat`, file locking during restore, offline wheelhouse.
- No real shop data has been used.
- Criteria marked `[~]` in ACCEPTANCE_CRITERIA.md differ from accepted decisions or are only partly
  covered (for example re-import is always refused under D-038, and short history is < 6 months under
  D-042). They are listed there.

## Phase 9 acceptance criteria
| Requirement | Result | Evidence |
|---|---|---|
| CSV and XLSX exports open with expected headers and row counts (read back) | ✅ | `test_excel_and_csv_read_back_equal_the_report` (7 reports, every cell), SCL `test_scl_report_matches_the_result_exactly`; browser download opened with openpyxl |
| Exported values match saved records and calculations | ✅ | 7 consistency tests against independent SQL: ledger stock, `v_monthly_sales`, `forecast_result`/`forecast_evaluation`, `v_recommendation_line`, SQL GST rule for purchases |
| Reports from computed results, no placeholders; no fabricated metrics | ✅ | `test_no_placeholder_text_in_any_report`; untested methods stay blank (`test_forecast_report_uses_saved_values_only`); sabotage "missing MAE as 0" → failure |
| Searchable audit history of edits, imports, adjustments, overrides | ✅ | `test_important_actions_are_in_the_history`, `test_search_text_dates_newest_first_and_validation`, `test_audit_tab_search`; append-only `test_history_cannot_be_edited_or_deleted` |
| Backup → modify → restore gives identical row counts and checksums | ✅ | `test_backup_change_restore_returns_identical_data` (12 tables, SHA-256 of contents) |
| Corrupt or wrong-mode backup rejected before anything is overwritten; safety copy before every restore | ✅ | 5 corrupted kinds (truncated, random, text, empty SQLite, index-damaged), wrong mode, newer schema; no safety copy made for refused files |
| Backup retention keeps the last N (default 10) | ✅ | Phase 2 `test_retention_prunes_only_old_automatic_backups` |
| Interrupted operations leave no partial data | ✅ | backup copy fails half-way; restore swap fails; restore copy fails; plan save fails at line 2; import fails at its last step |
| Duplicate actions protected | ✅ | `test_double_submitted_forecast_and_plan_are_saved_once`, `test_duplicate_found_inside_the_write_lock` (race); imports refused by fingerprint (Phase 4) |
| No secrets or unnecessary private data in reports or logs | ✅ | `test_no_contact_details_and_formula_safe`, `test_phone_numbers_hidden_in_history`, `test_operations_log_has_no_shop_records` |
| Success claimed only after verification | ✅ | backup verified before rename; restore re-checked after swap; UI messages are built from the verified result |

## Phase 8 acceptance criteria
| Requirement | Result | Evidence |
|---|---|---|
| All 7 pages load without exceptions in DEMO mode | ✅ | `test_every_page_renders_with_mode_banner` (7); browser: 7 pages, 0 exceptions, 0 server tracebacks |
| Mode banner visible on every page | ✅ | same test (page badge, not only sidebar); browser at 420 px with sidebar collapsed |
| Theme toggle and 4 text sizes work; text contrast ≥ 4.5:1 (computed) | ✅ | `test_theme_and_text_size_controls_change_the_live_theme`; `tests/unit/ui/test_palette.py` (18 text pairs, graphics ≥ 3:1); browser: light background rgb(255,255,255), Large via keyboard |
| No `streamlit` import outside `app/` and `smartshop/ui/` | ✅ | `test_streamlit_only_imported_by_app_and_ui` (scans every module) + layering tests |
| Manual checklist (docs/TEST_CASES.md) completed | ⏳ owner | Developer column filled (browser ✔ / AT); **owner column empty — to be ticked on the Windows PC** |
| Searchable/filterable tables | ✅ | `test_stock_table_search_and_filter`, `test_sales_overview_search`, `test_plan_page_shows_kinds_chart_and_filters` |
| Confirmation for destructive/irreversible actions | ✅ | `test_finalise_needs_confirmation`, `test_void_sale_needs_confirmation`, mode-switch tests; sabotage → failures |
| Forecast / actual / owner estimate / recommendation visibly distinct | ✅ | `test_data_kinds_never_rely_on_colour_alone`, `test_charts_state_units_and_use_kind_colours`, export "kind" column tests |
| Data-quality warnings and unavailable results explained | ✅ | `test_every_forecast_flag_has_a_title_and_advice`; "not available → why → next step" on every empty state |
| Accessible labels | ✅ | `test_every_widget_has_a_label` (7 pages); download buttons named per file |
| Demo and real never silently switched or mixed | ✅ | `test_sidebar_shows_mode_and_switch_needs_confirmation` (old selections cleared), `test_real_mode_never_offers_sample_data`, sample loader refuses REAL |

(Phase 7 acceptance table: see tag `phase-7`.)

## Actual test results (2026-10-13, Phase 9)
**Python 3.12.13 / SQLite 3.53.1:** `.venv/bin/python -m pytest` → **796 passed in 87.44s**.
- New in Phase 9: reports 18, backup/restore 15, audit and safety 8, Reports UI 10.
- The 3 Phase 8 `report_exports` tests were removed with that module; the new report tests replace them.

**Python 3.13.16 / SQLite 3.45.1:** 796 passed in 100.57s. **Preflight:** Overall PASS.

**Manual launch (Chromium, ports 8595–8596, the Phase 8 scratch DEMO data):**
- **Migration on real use:** the schema 6 → 7 migration ran automatically on first open, with its
  pre-migration backup.
- **Reports:** the plan report Excel was downloaded and opened. Its sheets were About, Budget and storage and
  Plan lines; spend was ₹3,647.64, the same as the Stock Optimizer.
- **SCL report:** downloaded with 7 sheets.
- **Audit history:** searched successfully.
- **Backup:** reported its folder, size and counts.
- **Restore:** succeeded, with recovery guidance and the tab kept. Afterwards the confirmation was empty,
  unticked and disabled.
- **Operations log:** one line per backup/restore.
- **Sales Data:** stays on "Enter sales" after saving.
- **Errors:** 0 exceptions, 0 server tracebacks.

**Found and fixed during the phase:**
1. **Forecast runs and plans had no double-click protection.** Added migration 0007 and an in-transaction
   re-check; a race test proves the re-check matters.
2. **`create_backup` wrote straight to the final file name.** An interrupted backup could leave a file that
   looks real. It now writes `.partial` and renames after verification.
3. **Restore could not recover a damaged database.** Taking the safety copy failed on it. An exact byte copy
   is now kept instead.
4. **An old journal file could corrupt a swapped-in backup.** Restore now refuses while a `-journal`/`-wal`
   file exists.
5. **A file that is not a database crashed the page.** It now gives a clear error with recovery steps, and
   the restore tab still works.
6. **Phone changes looked unchanged in the history.** Values were hidden before comparing, so a phone change
   read "no field changed". The comparison now uses the raw values.
7. **Excel stores about 15 significant digits** (0.39999999999999997 came back as 0.4). This is documented;
   the CSV keeps every digit.
8. **Browser: tabs jumped to the first tab on every rerun.** This hid the restore controls and, since
   Phase 3/4, the forms after saving. Tabs now keep their selection.
9. **Browser: the restore confirmation stayed filled after a restore.** One click would have restored again.
   The confirmation widgets are now renewed after each restore.
10. **Browser: the restore list kept an older selection** after a new backup appeared. The warning now names
    the exact file.
11. **`backup_service` ran SQL directly.** The layering test caught it.

**Sabotage checks** (each reverted afterwards). All 15 are caught by at least one failing test:
- backup written straight to its final name;
- no safety copy;
- mode ignored;
- integrity ignored;
- temporary file left behind;
- journal ignored;
- no raw copy of a damaged database;
- typed confirmation ignored;
- phone not hidden;
- forecast in-transaction duplicate check removed;
- plan in-transaction duplicate check removed;
- plan report showing original instead of effective cost;
- missing MAE reported as 0;
- cancelled orders counted in totals;
- selections kept after a restore.

Two of these were not caught by the first version of the tests; the tests were strengthened (D-062, D-063).

**Not verified:**
- Windows file locking during restore (another program holding the file).
- A real pen-drive restore on the owner's PC.
- Real shop data (synthetic only).

## Pending work
Phases 12–13 per ACCEPTANCE_CRITERIA.md.

Owner:

- tick docs/TEST_CASES.md on the Windows PC;
- run the README quick start on Windows.

## Known issues / limitations
1. The allocator is a priority heuristic, **not optimal** (78.8 % agreement with exhaustive search on small plans);
   owners can correct with overrides.
2. One supplier per item per plan; no quantity price breaks, delivery charges, shelf life or cash-flow timing;
   GST input credit not modelled; storage is one shop-wide litre figure.
3. Forecast limitations carry over (FORECASTING.md §10).
4. SCL Lab: classroom sizes only (≤ 10 × 10, ≤ 10 points); power methods return one eigenvalue; Jacobi rotation
   is for symmetric matrices only; ρ(T) and cross-checks use NumPy eigenvalue routines (verification only).
5. Interface limits (Streamlit):
   - The theme setting applies to the whole app process, not per browser tab. That is acceptable because the
     app has a single user (D-056).
   - The theme is applied through one private Streamlit API, isolated in one module with a fallback.
   - Long text in tables is clipped until hovered; full-text expanders are given where it matters.
   - The custom keyboard shortcuts are not provided (D-012).
   - Reports are Excel/CSV tables; there is no printable PDF layout.
6. Backups are not scheduled automatically (owner-made, plus pre-migration and pre-restore) and are not
   encrypted. Restore needs the database file free; on Windows another program holding it makes the restore
   fail safely (not tested on Windows). Transitive dependencies not pinned (Phase 12). Windows not executed. No PC folder connected.

7. DOC-01: `matplotlib` pinned but unused. UI-01: the Dashboard's "next month" means the first forecast month
   (Phase 11 findings, see CHANGELOG "Known issues").

## Needed from owner
1. Connect a project folder (e.g. `Documents\SmartDemand`) — strongly recommended before Phase 2.
2. On Windows, run the commands in README "Quick start" and report the output (verifies
   Windows install, preflight and `start_app.bat`).

## Risks
| Risk | Impact | Mitigation |
|---|---|---|
| Temporary dev workspace wiped | Lost work | Phase ZIP checkpoints; connect a PC folder |
| Python/package mismatch on Windows | App won't install offline | 3.12 env; wheels verified; Windows run pending |
| pandas 3 behaviour changes (string dtype, copy-on-write) | Subtle import bugs | Explicit dtypes; import tests on fixtures |
| CSVs saved by Excel (BOM, cp1252, Excel dates, separators) | Import errors | Fallback decoding, serial-date conversion, fixtures |
| Forecasts inaccurate on short/noisy data | Misleading advice | Holdout metrics, flags, ranges; no guarantees |
| Greedy recommender suboptimal | Wasted budget | Validator + exhaustive comparison; gap reported |
| Scope too big for academic timeline | Unfinished features | Core path first; SCL Lab movable earlier |
| Streamlit limits (shortcuts, theme switching) | Accessibility gaps | Documented honestly (D-012) |

## Assumptions
Single user, single PC, offline; one shop; INR; no customer data; owner can estimate item
volume in litres and safety stock; supplier invoice gives GST %.

## Edge cases to be tested (tests in their phase)
Zero-sales months · new variant with < 4 months · discontinued/paused variants · negative
computed stock · duplicate file import · mixed monthly/transaction month · Excel serial dates ·
future dates · partial current month · zero budget/storage · pack cost > remaining budget ·
no available supplier · several suppliers · GST missing · non-diagonally-dominant / singular
matrices · non-symmetric input to Jacobi-eigen · |λ1| = |λ2| in Power method · shift equal to
an eigenvalue · unequal spacing in Newton · duplicate x in divided differences · max-iteration
stop · Unicode (Tamil) product names.

## Next task (smallest milestone)
Phase 12, step 1: **build the Windows wheelhouse** with `pip download --only-binary=:all: --platform win_amd64
--python-version 3.12 -r requirements-dev.txt -d wheelhouse`. Then install from it in a fresh virtual environment
with `--no-index`, with the network disabled, and record the result. Decide DOC-01 (drop matplotlib) first, so the
wheelhouse does not need rebuilding.
