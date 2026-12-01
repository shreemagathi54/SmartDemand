# Test Cases

Test cases for the Smart Demand Prediction & Optimization System, in two parts:

- **Part A — automated test cases (TC-xx).** These are representative cases chosen from the automated suite,
  one or more per area of the [test matrix](TEST_MATRIX.md). The suite has many more tests; see
  [TESTING.md](TESTING.md) for the full counts.
  - The **Actual** and **Status** columns are not typed by hand. They are written by
    `python scripts/test_report.py --write` from the JUnit report of a real run.
  - A test (`tests/unit/test_docs.py`) checks that every test named here exists.
- **Part B — manual test cases (M-x.y)** for things that need a person and a browser.
  - The **Developer check** column records what was verified on Linux in headless Chromium
    (2026-10-12 and 2026-10-13) or which automated test covers the step.
  - The **Owner result** column is **still empty**: the owner must run these on the Windows shop PC.

Status values: PASS · FAIL · SKIPPED · NOT RUN (Part A); Pending · ✔ developer · ✅ / ❌ owner (Part B).

## Part A — Automated test cases

Common precondition for every case: a fresh, fully migrated TEST database in a temporary folder, with synthetic
records. The project's `data/` folder is never touched; a session guard in `tests/conftest.py` fails the run if
it is.

<!-- automated-cases:start -->
| ID | Area | Automated test | Precondition | Input | Expected result | Actual | Status |
|---|---|---|---|---|---|---|---|
| TC-01 | Database | `tests/unit/db/test_migrations.py::test_fresh_database_has_full_schema` | none | create a database | `user_version` = 7; all tables and views exist | 1/1 case(s) passed (2026-10-14) | PASS |
| TC-02 | Database | `tests/unit/db/test_migrations.py::test_failed_migration_rolls_back_completely` | database at version 1 | a migration that fails half-way | version and data unchanged; no half-made table | 1/1 case(s) passed (2026-10-14) | PASS |
| TC-03 | Database | `tests/unit/db/test_migrations.py::test_newer_schema_is_refused` | database with a version newer than the app | open it | refused with "newer app version" | 1/1 case(s) passed (2026-10-14) | PASS |
| TC-04 | Database | `tests/unit/db/test_connection.py::test_strict_tables_reject_wrong_types` | none | text into an INTEGER column | rejected by SQLite | 1/1 case(s) passed (2026-10-14) | PASS |
| TC-05 | Data modes | `tests/unit/db/test_separation.py::test_opening_demo_as_real_is_refused` | a DEMO database | open it in REAL mode | `ModeMismatchError` | 1/1 case(s) passed (2026-10-14) | PASS |
| TC-06 | Audit | `tests/unit/db/test_schema_constraints.py::test_audit_log_is_append_only` | an audit row | UPDATE / DELETE it with raw SQL | both aborted by triggers | 1/1 case(s) passed (2026-10-14) | PASS |
| TC-07 | Catalogue | `tests/unit/services/test_catalogue_service.py::test_search_partial_case_insensitive_and_wildcard_safe` | items Gel pen Blue/Black | search "GEL", "blk", "%" | partial, case-insensitive; `%` matched literally | 7/7 case(s) passed (2026-10-14) | PASS |
| TC-08 | Catalogue | `tests/unit/services/test_catalogue_service.py::test_variant_with_sales_or_purchases_cannot_be_deleted_only_discontinued` | item with a sale | delete it | refused; Discontinue offered; history kept | 1/1 case(s) passed (2026-10-14) | PASS |
| TC-09 | Money | `tests/unit/core/test_money_validation.py::test_format_inr_indian_grouping` | none | 12345678 paise | "₹1,23,456.78" | 8/8 case(s) passed (2026-10-14) | PASS |
| TC-10 | Money | `tests/unit/services/test_supplier_service.py::test_money_round_trip_through_the_database` | two offers | ₹0.10 and ₹0.20 stored | SQL `SUM` = 30 (integer) | 1/1 case(s) passed (2026-10-14) | PASS |
| TC-11 | Suppliers | `tests/unit/services/test_supplier_service.py::test_invalid_offer_values` | an item and a supplier | pack 0, cost −1, GST 10001 bp, … (10 cases) | each refused; the error names the wrong field | 10/10 case(s) passed (2026-10-14) | PASS |
| TC-12 | Suppliers | `tests/unit/services/test_supplier_service.py::test_best_offer_respects_availability_and_supplier_status` | offers from active and inactive suppliers | read the best offer | only available offers of active suppliers are usable | 1/1 case(s) passed (2026-10-14) | PASS |
| TC-13 | Sales | `tests/unit/services/test_sales_service.py::test_monthly_total_refused_when_month_has_transactions` | dated sales in Aug | a monthly total for Aug | refused with an explanation (D-006) | 1/1 case(s) passed (2026-10-14) | PASS |
| TC-14 | Sales | `tests/unit/db/test_schema_constraints.py::test_d006_transaction_rejected_when_month_has_total` | monthly total for a month | raw SQL insert of a dated sale | aborted by the trigger | 1/1 case(s) passed (2026-10-14) | PASS |
| TC-15 | Sales | `tests/unit/services/test_sales_service.py::test_correction_is_void_plus_new_entry` | one sale | correct its quantity | old sale voided with reason, new sale saved, in one transaction | 1/1 case(s) passed (2026-10-14) | PASS |
| TC-16 | Import | `tests/unit/services/test_import_service.py::test_malformed_rows_reported_individually_and_nothing_saved` | `transactions_malformed.csv` fixture | preview, then save | 11 row-numbered errors; save refused; 0 rows saved | 1/1 case(s) passed (2026-10-14) | PASS |
| TC-17 | Import | `tests/unit/services/test_import_service.py::test_same_file_cannot_be_imported_twice_even_renamed` | file already imported | the same bytes under another name | refused (SHA-256 fingerprint) | 1/1 case(s) passed (2026-10-14) | PASS |
| TC-18 | Import | `tests/unit/services/test_import_service.py::test_failure_midway_rolls_back_everything` | valid file | a failure injected at the last step | nothing saved | 1/1 case(s) passed (2026-10-14) | PASS |
| TC-19 | Import | `tests/unit/services/test_import_service.py::test_excel_saved_csv_encodings_through_the_import_service` | items exist | UTF-8-BOM and Windows-1252 CSV | both imported correctly | 2/2 case(s) passed (2026-10-14) | PASS |
| TC-20 | Import | `tests/unit/services/test_phase10_regressions.py::test_qa01_data_on_a_later_sheet_is_explained` | xlsx with data on sheet 2 | preview | error names the first sheet and lists 'Sales' | 1/1 case(s) passed (2026-10-14) | PASS |
| TC-21 | Export | `tests/unit/services/test_import_service.py::test_transactions_export_round_trip` | saved dated sales | export, re-import into a new database | identical series | 2/2 case(s) passed (2026-10-14) | PASS |
| TC-22 | Forecast | `tests/unit/forecasting/test_methods_evaluation.py::test_naive_mean_ma3_known_values` | none | [3, 6, 9] and [1…6] | NAIVE 9; MEAN 6; MA3 6 and 5 | 1/1 case(s) passed (2026-10-14) | PASS |
| TC-23 | Forecast | `tests/unit/forecasting/test_methods_evaluation.py::test_metrics_hand_computed` | errors −1, +2, 0 | compute metrics | MAE 1; RMSE √(5/3); bias 1/3; WAPE 3/35 | 1/1 case(s) passed (2026-10-14) | PASS |
| TC-24 | Forecast | `tests/unit/forecasting/test_methods_evaluation.py::test_no_leakage_methods_never_see_test_months` | sentinel 1000 after month 4 | backtest | no fitted method ever sees a test month | 1/1 case(s) passed (2026-10-14) | PASS |
| TC-25 | Forecast | `tests/unit/forecasting/test_methods_evaluation.py::test_wape_undefined_when_nothing_sold` | all actuals 0 | compute WAPE | `None` (undefined), not a division by zero | 1/1 case(s) passed (2026-10-14) | PASS |
| TC-26 | Forecast | `tests/unit/forecasting/test_engine.py::test_short_history_uses_documented_rule_untested` | < 6 months of history | forecast | MA3 or MEAN rule, status UNTESTED, no error figures | 4/4 case(s) passed (2026-10-14) | PASS |
| TC-27 | Forecast | `tests/unit/forecasting/test_engine.py::test_range_only_with_enough_past_errors_and_contains_forecast` | ≥ 8 past errors | forecast | range present, low ≤ forecast ≤ high, low ≥ 0 | 1/1 case(s) passed (2026-10-14) | PASS |
| TC-28 | Forecast | `tests/unit/forecasting/test_series_quality.py::test_outlier_flagged_but_kept` | one spike month | quality check | OUTLIERS flag; value kept | 1/1 case(s) passed (2026-10-14) | PASS |
| TC-29 | Forecast | `tests/unit/services/test_forecast_service.py::test_saved_run_reproduces_exactly_from_its_snapshot` | saved run; sales changed later | reproduce | identical result from the saved snapshot | 1/1 case(s) passed (2026-10-14) | PASS |
| TC-30 | Optimiser | `tests/unit/optimization/test_targets_allocator.py::test_target_need_and_protect_by_hand` | forecast 60/month, stock 25, safety 10, lead 15 d, pack 12 | assess | target 100, need 75, 7 packs, protect 15, CRITICAL | 1/1 case(s) passed (2026-10-14) | PASS |
| TC-31 | Optimiser | `tests/unit/optimization/test_costing.py::test_exclusive_price_adds_gst` | none | 10 × ₹8.50 at 18 % (excl.) | excl ₹85.00, GST ₹15.30, cash ₹100.30 | 1/1 case(s) passed (2026-10-14) | PASS |
| TC-32 | Optimiser | `tests/unit/optimization/test_costing.py::test_gst_rounded_per_line_not_per_unit` | none | 3 × ₹0.05 at 5 % | GST 1 paisa (per line, half up) | 1/1 case(s) passed (2026-10-14) | PASS |
| TC-33 | Optimiser | `tests/unit/optimization/test_targets_allocator.py::test_200_random_plans_never_violate_constraints` | seed 2026 | 200 random plans | 0 validator violations | 1/1 case(s) passed (2026-10-14) | PASS |
| TC-34 | Optimiser | `tests/unit/optimization/test_targets_allocator.py::test_validator_detects_each_violation` | deliberately bad plans | validate | BUDGET, STORAGE, MIN_ORDER, NO_SUPPLIER, NOT_ACTIVE, UNKNOWN_ITEM, NEGATIVE detected | 1/1 case(s) passed (2026-10-14) | PASS |
| TC-35 | Optimiser | `tests/unit/optimization/test_exhaustive_comparison.py::test_reported_statistics_are_reproducible` | seed 2026 | 500 small plans vs exhaustive search | 394/500 equal; numbers equal those quoted in PURCHASE_PLANNING.md | 1/1 case(s) passed (2026-10-14) | PASS |
| TC-36 | Optimiser | `tests/unit/optimization/test_targets_allocator.py::test_zero_budget` | budget ₹0, two items short of stock | allocate | 0 packs, reason NONE_BUDGET on both; both listed as unmet | 1/1 case(s) passed (2026-10-14) | PASS |
| TC-37 | Overrides | `tests/unit/services/test_recommendation_service.py::test_override_beyond_budget_needs_explicit_acceptance` | draft plan | override above budget | refused unless "accept" ticked; then stored with the violation | 1/1 case(s) passed (2026-10-14) | PASS |
| TC-38 | Overrides | `tests/unit/services/test_recommendation_service.py::test_finalised_and_discarded_plans_are_locked` | finalised plan | override / raw SQL insert | refused (service and trigger) | 1/1 case(s) passed (2026-10-14) | PASS |
| TC-39 | Overrides | `tests/unit/services/test_phase10_regressions.py::test_qa03_clearing_an_override_on_a_finalised_plan_is_a_readable_refusal` | finalised plan with an override | clear the override | readable "finalised" refusal; override unchanged | 1/1 case(s) passed (2026-10-14) | PASS |
| TC-40 | Audit | `tests/unit/services/test_audit_and_safety.py::test_phone_numbers_hidden_in_history` | supplier phone changed | search history | "phone: (hidden) → (hidden)" | 1/1 case(s) passed (2026-10-14) | PASS |
| TC-41 | SCL | `tests/unit/numerics/test_linear_iterative.py::test_jacobi_first_iteration_by_hand` | A = [[4,1,2],[3,5,1],[1,1,3]], b = (4,7,3), x0 = 0 | Jacobi | x(1) = (1, 1.4, 1) | 1/1 case(s) passed (2026-10-14) | PASS |
| TC-42 | SCL | `tests/unit/numerics/test_linear_iterative.py::test_converges_to_numpy_solution` | same system, tol 1e-8 | Jacobi and Gauss-Seidel | (0.5, 1, 0.5) within 1e-7 of NumPy | 2/2 case(s) passed (2026-10-14) | PASS |
| TC-43 | SCL | `tests/unit/numerics/test_linear_iterative.py::test_divergence_detected_and_explained` | A = [[1,2],[3,1]], b = (3,4) | Jacobi | DIVERGED, ρ(T) = 2.4495 warning, no answer shown | 1/1 case(s) passed (2026-10-14) | PASS |
| TC-44 | SCL | `tests/unit/services/test_phase10_regressions.py::test_qa02_large_residual_after_convergence_is_warned` | badly scaled A (entries 1e300) | Jacobi / Gauss-Seidel | CONVERGED **with** a large-residual warning | 2/2 case(s) passed (2026-10-14) | PASS |
| TC-45 | SCL | `tests/unit/numerics/test_eigen.py::test_jacobi_eigen_2x2_one_rotation_by_hand` | A = [[2,1],[1,2]] | Jacobi rotation | θ = π/4, one rotation, eigenvalues 3 and 1 | 1/1 case(s) passed (2026-10-14) | PASS |
| TC-46 | SCL | `tests/unit/numerics/test_eigen.py::test_power_first_iterations_by_hand` | same A, x0 = (1,0) | power method | m₁ = 2, m₂ = 2.5 → λ = 3, v = (1,1) | 1/1 case(s) passed (2026-10-14) | PASS |
| TC-47 | SCL | `tests/unit/numerics/test_eigen.py::test_power_equal_magnitude_does_not_converge` | eigenvalues 3 and −3 | power method | NOT_CONVERGED, explained | 1/1 case(s) passed (2026-10-14) | PASS |
| TC-48 | SCL | `tests/unit/numerics/test_eigen.py::test_inverse_power_shift_equal_to_eigenvalue_is_singular` | σ = an eigenvalue | inverse power | FAILED, "move σ slightly" | 1/1 case(s) passed (2026-10-14) | PASS |
| TC-49 | SCL | `tests/unit/numerics/test_interpolation.py::test_forward_difference_table_and_value_by_hand` | x = 1…4, y = x³ | Newton forward at 2.5 | 15.625 (= 2.5³) | 1/1 case(s) passed (2026-10-14) | PASS |
| TC-50 | SCL | `tests/unit/numerics/test_interpolation.py::test_divided_differences_uneven_by_hand` | x = 0, 1, 3; y = 1, 3, 2 | divided differences at 2 | 10/3, shown 3.33333 | 1/1 case(s) passed (2026-10-14) | PASS |
| TC-51 | SCL | `tests/unit/numerics/test_interpolation.py::test_newton_rejects_uneven_spacing_and_points_to_divided` | uneven x | Newton forward | FAILED; suggests divided differences | 1/1 case(s) passed (2026-10-14) | PASS |
| TC-52 | UI | `tests/integration/test_app_shell.py::test_every_page_renders_with_mode_banner` | DEMO, sample shop | open each of 7 pages | no exception; mode badge (SCL Lab: Learning badge) | 7/7 case(s) passed (2026-10-14) | PASS |
| TC-53 | UI | `tests/integration/test_app_shell.py::test_sidebar_shows_mode_and_switch_needs_confirmation` | DEMO with a selection | switch to REAL | needs a tick; selections cleared | 1/1 case(s) passed (2026-10-14) | PASS |
| TC-54 | UI | `tests/integration/test_app_shell.py::test_every_widget_has_a_label` | every page | scan widgets | no unlabeled control | 7/7 case(s) passed (2026-10-14) | PASS |
| TC-55 | UI | `tests/unit/ui/test_palette.py::test_text_contrast_at_least_4_5` | both themes | compute WCAG contrast | every text pair ≥ 4.5:1 | 18/18 case(s) passed (2026-10-14) | PASS |
| TC-56 | Backup | `tests/unit/services/test_backup_restore.py::test_backup_change_restore_returns_identical_data` | sample shop, backup | change, then restore | every table identical (row count + hash); safety copy holds the change | 1/1 case(s) passed (2026-10-14) | PASS |
| TC-57 | Backup | `tests/unit/services/test_backup_restore.py::test_corrupted_backups_are_refused_and_nothing_changes` | 5 kinds of damaged file | restore | refused before anything is overwritten | 5/5 case(s) passed (2026-10-14) | PASS |
| TC-58 | Backup | `tests/unit/db/test_backup.py::test_retention_default_keeps_the_newest_10_automatic_backups` | 1 manual + 12 automatic backups | prune | newest 10 automatic + the manual one kept | 1/1 case(s) passed (2026-10-14) | PASS |
| TC-59 | Startup | `tests/unit/test_preflight.py::test_package_missing_fails_and_mismatch_warns` | fake package list | run checks | missing → FAIL with fix; other version → WARN | 1/1 case(s) passed (2026-10-14) | PASS |
| TC-60 | Security | `tests/unit/test_security_static.py::test_every_dynamic_sql_site_has_been_reviewed` | source tree | AST scan | every non-constant SQL site is on the reviewed list | 1/1 case(s) passed (2026-10-14) | PASS |
| TC-61 | Security | `tests/unit/test_security_static.py::test_hostile_search_text_is_matched_literally` | catalogue + history | search `' OR 1=1 --`, `%`, `_` | literal matching; tables intact | 6/6 case(s) passed (2026-10-14) | PASS |
| TC-62 | Reports | `tests/unit/services/test_reports.py::test_excel_and_csv_read_back_equal_the_report` | sample shop | each of 7 reports → XLSX, CSV | files read back equal the report cells | 7/7 case(s) passed (2026-10-14) | PASS |
| TC-63 | Reports | `tests/unit/services/test_reports.py::test_forecast_report_uses_saved_values_only` | untested method | forecast report | error cells blank, never 0 | 1/1 case(s) passed (2026-10-14) | PASS |
| TC-64 | Workflow | `tests/integration/test_end_to_end.py::test_full_workflow_demo_to_real_and_back` | sample DEMO shop | export → REAL import → forecast → plan → override → finalise → purchase → receive → reports → backup → restore | every step checked against an independent source; DEMO untouched | 1/1 case(s) passed (2026-10-14) | PASS |
| TC-65 | Edge cases | `tests/integration/test_edge_cases.py::test_one_product_one_month_tamil_names` | Tamil category, product and label | one month of sales | UNTESTED, 30/30/30, NO_SUPPLIER; Tamil text survives search, XLSX and CSV | 1/1 case(s) passed (2026-10-14) | PASS |
| TC-66 | Performance | `tests/integration/test_performance.py::test_500_variants_forecast_and_plan_under_10_seconds` | 500 items × 12 months | forecast + plan | < 10 s; 0 violations | 1/1 case(s) passed (2026-10-14) | PASS |
| TC-67 | Performance | `tests/integration/test_performance.py::test_10k_row_import_under_15_seconds` | 50 items | 10,000-row CSV | < 15 s; 10,000 rows saved | 1/1 case(s) passed (2026-10-14) | PASS |<!-- automated-cases:end -->

## Part B — Manual test cases (browser)

**How to run them:**

1. Start the app with `scripts\start_app.bat`, or `python -m streamlit run app/main.py`.
2. Begin in **DEMO** mode with an empty DEMO database.
3. Write ✅ or ❌ in **Owner result**. For ❌, describe what you saw.

**What the Developer check column means:**

- ✔ — checked in a browser (Linux, headless Chromium, 1440 px and 420 px wide).
- AT — covered by an automated AppTest or unit test (named).
- — — not checked by the developer; **the owner must check it**.

### M0 — Start-up and shell

| ID | Precondition | Steps / input | Expected result | Developer check | Owner result |
|---|---|---|---|---|---|
| M0.1 | App installed | `python scripts/preflight.py` | `Overall: PASS`; altair 6.3.0 listed | ✔ (Linux) | Pending |
| M0.2 | — | Start the app; open http://localhost:8501 | Dashboard opens; sidebar groups **Shop / Setup / Learning** | ✔ | Pending |
| M0.3 | DEMO | Look at the sidebar and the page top | Sidebar "DEMO (practice data)"; orange "DEMO — practice data" badge on the page | ✔ AT `test_every_page_renders_with_mode_banner` | Pending |
| M0.4 | — | Sidebar → Appearance → Theme **Light** | Whole page, tables and charts turn light; text readable | ✔ AT `test_theme_and_text_size_controls_change_the_live_theme` | Pending |
| M0.5 | — | Appearance → try all four text sizes | Text, tables and inputs resize; nothing overlaps at Extra large | ✔ (Large, via keyboard) | Pending |
| M0.6 | — | Keyboard only: Tab to the Text size slider, press → | Size changes | ✔ | Pending |
| M0.7 | — | Narrow the window to ~420 px | Sidebar collapses; columns stack; badge still visible | ✔ | Pending |
| M0.8 | DEMO | Click **Switch to REAL shop data…** | Confirmation appears; **Switch** disabled until the tick | ✔ AT `test_sidebar_shows_mode_and_switch_needs_confirmation` | Pending |
| M0.9 | M0.8 | Tick → **Switch** | "Switched to REAL shop data…"; green REAL badge; "No real-shop database exists yet" (nothing created) | ✔ | Pending |
| M0.10 | REAL | Switch back; choose **Cancel** once | Mode does not change on Cancel | AT `test_mode_switch_can_be_cancelled` | Pending |
| M0.11 | App running | Disconnect the internet and reload | App works; tab icon still shows | ✔ (no external requests) | Pending |

### M1 — Dashboard

| ID | Precondition | Steps / input | Expected result | Developer check | Owner result |
|---|---|---|---|---|---|
| M1.1 | Empty DEMO | Open Dashboard | "The dashboard is not available… Next step…" and **Load sample shop into DEMO** | ✔ AT | Pending |
| M1.2 | M1.1 | Press **Load sample shop into DEMO** | Spinner, then "Sample shop loaded in … s: 11 items, …" | ✔ AT | Pending |
| M1.3 | Sample shop | Read the four tiles | Active items 10 · Need attention (number depends on today's date) · Latest forecast #1 · Plan #1 · Draft | ✔ AT | Pending |
| M1.4 | Sample shop | Items needing attention | BP-BLU-07 "Out of stock" first; each row has a **Why** | ✔ AT | Pending |
| M1.5 | Sample shop | Open "Read the explanations in full" | Each item's reason as full text | — | Pending |
| M1.6 | Sample shop | Units sold per month chart | Bars split into ● dated sales and ■ monthly totals; y-axis title with units | ✔ | Pending |
| M1.7 | Sample shop | Choose an item in "Sales history and forecast" | Bars for history; dashed line with ◆ for 3 forecast months; shaded range when the method was tested | ✔ | Pending |
| M1.8 | Sample shop | Stock table: type "notebook", then filter Status | "Showing 2 of 10 row(s)"; filters combine | AT `test_stock_table_search_and_filter` | Pending |
| M1.9 | M1.8 | "Download these rows (CSV)" | CSV opens in Excel with only the filtered rows | — | Pending |
| M1.10 | Sample shop | Data-quality notes | Each note has Issue, What to do and Details; e.g. WC-12 "Sells only now and then" | ✔ | Pending |
| M1.11 | Empty REAL | Open Dashboard | No sample-data button anywhere | AT `test_real_mode_never_offers_sample_data` | Pending |

### M2 — Sales Data

| ID | Precondition | Steps / input | Expected result | Developer check | Owner result |
|---|---|---|---|---|---|
| M2.1 | Sample shop | Monthly overview | Cells like "65 M" / "79 D"; caption explains D and M | ✔ AT | Pending |
| M2.2 | Sample shop | Search "notebook"; change "Months shown" | Only matching items; column count follows the slider | AT `test_sales_overview_search` | Pending |
| M2.3 | Sample shop | Chart for item | ● dated vs ■ monthly-total bars in different colours | ✔ | Pending |
| M2.4 | Sample shop | Enter sales → dated sale this month; then a monthly total for the same month | Sale saved; the total is refused with an explanation | AT `test_enter_dated_sale_then_total_is_blocked_for_that_month` | Pending |
| M2.5 | Month with dated sales | Corrections → **Void this sale** without ticking | "Tick the confirmation box to void this sale."; nothing changes | AT `test_void_sale_needs_confirmation` | Pending |
| M2.6 | M2.5 | Tick "Yes, void sale #…" → Void | Sale voided; still listed in history | — | Pending |
| M2.7 | Items exist | Import → download CSV template, add 3 rows, upload | "Checked 3 row(s)… Nothing is saved yet."; preview; **Save 3 rows** | — (AppTest cannot upload files) | Pending |
| M2.8 | Items exist | Upload a file with an unknown SKU | Errors with row numbers; Save disabled; problem report downloadable | — | Pending |
| M2.9 | Items exist | Upload an .xlsx file whose data is on the **second** sheet | Error says only the first sheet is read and names the other sheet (QA-01) | — (verified at service level, TC-20) | Pending |

### M3 — Predictions

| ID | Precondition | Steps / input | Expected result | Developer check | Owner result |
|---|---|---|---|---|---|
| M3.1 | Sample shop | **Run forecast now** | Spinner, then "Forecast run #… saved … (took … s)" | AT `test_run_forecast_and_show_results` | Pending |
| M3.2 | M3.1 | Results table: search, Status and Method filters | Rows filter; ◆ columns show forecast (range) | ✔ | Pending |
| M3.3 | M3.1 | Details for an item with warnings | Yellow box: plain title, message, *What to do* | ✔ AT | Pending |
| M3.4 | M3.1 | The item chart | History exactly as saved with the run; dashed ◆ forecast + band | ✔ | Pending |
| M3.5 | M3.1 | Details for FL-A4-CL (2 months) | "Untested (short history)", no range | ✔ | Pending |
| M3.6 | M3.1 | "Re-check this forecast from its saved data" | "identical result" | AT | Pending |
| M3.7 | Sample shop | Choose a method manually (expander), run again | Manual choices listed with SKU; run says "Chosen by MANUAL" | — | Pending |

### M4 — Stock Optimizer

| ID | Precondition | Steps / input | Expected result | Developer check | Owner result |
|---|---|---|---|---|---|
| M4.1 | Forecast exists | Create purchase plan (₹8,000, 60 L) | Spinner; "Plan #… saved … (built in … s)" | AT | Pending |
| M4.2 | M4.1 | Plan table | ▲ Recommended packs and ✎ Owner override columns; Urgency/Result filters work | ✔ AT `test_plan_page_shows_kinds_chart_and_filters` | Pending |
| M4.3 | M4.1 | Plan chart | One labelled row per item with a need; bar = units bought, tick = units needed | ✔ | Pending |
| M4.4 | M4.1 | "Why … item(s) cannot reach their target" | CR-24 "Cannot buy: no available offer from an active supplier"; budget/storage reasons for others | ✔ | Pending |
| M4.5 | Draft plan | Override an item without a reason | Error message; nothing saved | (service tests) | Pending |
| M4.6 | Draft plan | **Finalise plan** before ticking | Button disabled | AT `test_finalise_needs_confirmation` | Pending |
| M4.7 | M4.6 | Tick "I have checked plan #…" → Finalise | "Plan #… finalised."; override form gone ("can no longer be changed") | AT | Pending |

### M5 — SCL Methods Lab

| ID | Precondition | Steps / input | Expected result | Developer check | Owner result |
|---|---|---|---|---|---|
| M5.1 | — | Open the page | Blue "Learning tool" badge (no DEMO/REAL); info box | ✔ AT | Pending |
| M5.2 | — | Guided → Calculate (Jacobi example) | CONVERGED (0.5000, 1.0000, 0.5000), steps, iteration table | ✔ AT | Pending |
| M5.3 | — | A = `1 2` / `3 1`, b = `3 4`, x0 = `0 0` | DIVERGED, ρ(T) warning, no answer | ✔ AT | Pending |
| M5.4 | — | Light theme + Extra-large text | Formula boxes and tables remain readable | — | Pending |
| M5.5 | M5.2 | **Download calculation report (Excel)** | Sheets About, Inputs, Steps, Warnings, Table (as shown), Table (full precision), Answer | ✔ AT `test_scl_report_matches_the_result_exactly` | Pending |

### M6 — Shop Settings

| ID | Precondition | Steps / input | Expected result | Developer check | Owner result |
|---|---|---|---|---|---|
| M6.1 | Sample shop | Products & variants: search + availability filter | Table filters; Pack size empty when no supplier | ✔ AT `test_tables_need_no_type_repair` | Pending |
| M6.2 | Sample shop | Change availability to **Discontinued** without ticking | Error asks for the confirmation tick | — | Pending |
| M6.3 | Item with history | Remove this variant | Deletion refused with explanation; Discontinue suggested | (service tests) | Pending |
| M6.4 | Sample shop | Suppliers: search box, Active filter | Filters the supplier table | — | Pending |
| M6.5 | Item with offers | Remove a price-list entry | Remove button disabled until confirmed | — | Pending |
| M6.6 | Open order (NB-100-UR) | Purchases → **Mark received** without ticking | Error asks for confirmation; stock unchanged | — | Pending |
| M6.7 | M6.6 | Tick and receive | Stock increases by the ordered quantity | (service tests) | Pending |

### M7 — Reports, audit history, backup and restore

| ID | Precondition | Steps / input | Expected result | Developer check | Owner result |
|---|---|---|---|---|---|
| M7.1 | Sample shop | Reports tab: open each of the 7 reports | Tables previewed; "Built from the saved records in … s" | ✔ AT `test_every_report_previews_and_offers_downloads` | Pending |
| M7.2 | Sample shop | Plan report → Download whole report (Excel); open in Excel | Sheets About, Budget and storage, Plan lines; spend equals the Stock Optimizer page | ✔ AT `test_plan_report_matches_view_and_shows_kinds` | Pending |
| M7.3 | Sample shop | Forecast report → Method evaluation sheet | MAE/RMSE/WAPE equal the Predictions page; blank where not tested | AT `test_forecast_report_uses_saved_values_only` | Pending |
| M7.4 | One received + one cancelled order | Purchase-cost report | Cancelled order listed, not in the "By item"/"By supplier" totals | AT `test_purchase_costs_match_invoices_and_exclude_cancelled_from_totals` | Pending |
| M7.5 | Any report | Download one table as CSV; open in Excel | ₹ and Tamil text readable; amounts with 2 decimals | — | Pending |
| M7.6 | Earlier change with reason "Broken nibs" | Audit history: search "Broken nibs" | Entry listed with time, item, change, reason | ✔ AT `test_audit_tab_search` | Pending |
| M7.7 | Sample shop | Audit history: search a supplier name | Phone shown as "(hidden)" | AT `test_phone_numbers_hidden_in_history` | Pending |
| M7.8 | — | Backup & restore → **Create a backup now** | "Backup saved and verified: DEMO_…_manual.db (… KB) in <folder> … contains …" | ✔ AT | Pending |
| M7.9 | A backup exists | Restore: pick it | "Check passed…"; comparison table; warning names the file | ✔ | Pending |
| M7.10 | M7.9 | Click Restore before typing RESTORE / before ticking | Button stays disabled | ✔ AT `test_restore_through_the_page` | Pending |
| M7.11 | M7.9 | Type RESTORE, tick, **Restore this backup** | "Restored from …"; recovery guidance names the safety copy; confirmation emptied | ✔ AT | Pending |
| M7.12 | M7.11 | Restore the `…_pre-restore.db` file named in the guidance | Data from before the restore is back (undo works) | AT (safety-copy content) | Pending |
| M7.13 | Backup on a pen drive | Restore → "A backup file from this computer" | Same check and confirmation as M7.9–M7.11 | — (AppTest cannot upload) AT `test_uploaded_backup_is_staged_safely_and_restorable` | Pending |
| M7.14 | DEMO mode | Upload a REAL backup | Refused: only DEMO backups in DEMO mode; nothing changes | AT | Pending |
| M7.15 | — | Upload a text file renamed `bad.db` | "cannot be restored: … damaged or is not a database"; nothing changes | AT (5 damaged kinds) | Pending |
| M7.16 | After M7.8 | Open `data/demo/logs/operations.log` | One line per backup/restore; file names only | ✔ AT `test_operations_log_has_no_shop_records` | Pending |
| M7.17 | — | Sales Data → save a sale on **Enter sales** | Page stays on **Enter sales** | ✔ | Pending |

### M8 — Accessibility (owner and examiner)

| ID | Precondition | Steps / input | Expected result | Developer check | Owner result |
|---|---|---|---|---|---|
| M8.1 | — | Contrast | All text pairs ≥ 4.5:1, chart marks ≥ 3:1 in both themes | AT `tests/unit/ui/test_palette.py` | Pending |
| M8.2 | — | Every input, button and selector has a visible label | No unlabeled control | AT `test_every_widget_has_a_label` | Pending |
| M8.3 | Sample shop | Print a chart page in greyscale | Forecast vs actual distinguishable (dashed line + ◆ vs bars; worded legend) | — | Pending |
| M8.4 | Windows Narrator | Use a screen reader on Reports | Download buttons read e.g. "Download dated sales (CSV)" | — | Pending |

### M9 — Windows installation (Phase 12)

| ID | Precondition | Steps / input | Expected result | Developer check | Owner result |
|---|---|---|---|---|---|
| M9.1 | Windows PC with Python 3.12 | README quick start (online) | Install succeeds; `pytest` passes; app starts | — (never run on Windows) | Pending |
| M9.2 | Windows PC, network off | Offline install from a wheelhouse (OFFLINE_SETUP §4) | `pip install --no-index` succeeds | — (wheelhouse not built yet) | Pending |
| M9.3 | M9.1 | Double-click `scripts\start_app.bat` | Preflight PASS, then the app opens | — | Pending |
| M9.4 | REAL database open in DB Browser for SQLite | Restore a backup | Restore fails safely; the current database is untouched | — | Pending |
