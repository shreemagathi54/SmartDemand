# Smart Demand Prediction & Optimization System — Project Report

| | |
|---|---|
| Project title | Smart Demand Prediction & Optimization System |
| Domain | Retail inventory management for a small stationery shop; numerical methods (SCL) |
| Technology | Python 3.12, Streamlit 1.65, SQLite (≥ 3.37), NumPy, pandas, Altair, openpyxl |
| Version described | 0.11.0 (Phase 11), database schema version 7 |
| Student name / register number | *to be filled in by the student* |
| Guide / department / institution | *to be filled in by the student* |
| Date | 2026-10-14 |

> **Note on evidence.** Every figure in this report comes from the project's own code, tests or recorded runs, and
> the source is named. All data used is **synthetic**. No real shop has used the system yet, so this report makes
> **no claim** about real-world accuracy, profit or stockout reduction. Items that still need execution or manual
> evidence are marked **pending**.

## Abstract

Small stationery shops buy stock from experience. The result is two opposite losses: items that run out, and money
and shelf space tied up in items that do not sell.

This project builds an offline application that:

1. records sales, stock, supplier prices and purchases with database-enforced integrity;
2. forecasts each item's demand for the next three months, using five simple, explainable methods selected by
   rolling-origin holdout evaluation;
3. recommends purchases within budget, storage, pack-size, minimum-order and supplier-availability constraints,
   using a transparent three-pass priority allocation, re-checked by an independent validator.

A separate SCL Methods Lab demonstrates eight numerical methods step by step: Jacobi and Gauss-Seidel iteration,
the Jacobi rotation eigenvalue method, the power and inverse power methods, and Newton forward, backward and
divided-difference interpolation.

The system is implemented in about 10,000 lines of Python and 655 lines of SQL. It is verified by an automated
suite; at Phase 10, 828 tests passed on Python 3.12 and 3.13 (the latest run is in TESTING.md §4).

**Measured results on synthetic data:**

- The allocator matched exhaustive search on 394 of 500 small random plans and never violated a constraint.
- Forecasting and planning 500 items × 12 months took 1.23 s on the development machine.

## 1. Introduction

### 1.1 Problem statement

A stationery shop's demand changes through the year, for example when schools reopen and around exams. The owner
must decide every month what to buy, how many packs, and from whom, under real limits: a budget, limited shelf
space, supplier pack sizes and minimum orders, and suppliers who are sometimes out of stock.

Without recorded sales and an estimate of future demand, these decisions rely on memory. The cost of a wrong
decision appears either as lost sales or as unsold stock. The problem addressed is:

> *How can a small shop record its trading data reliably, estimate near-term demand with a measured (not assumed)
> error, and turn that estimate into a purchase list that respects all of its constraints and that the owner can
> understand and correct?*

### 1.2 Objectives

| No. | Objective | Achieved? |
|---|---|---|
| O1 | Record products, variants, suppliers, prices, sales, stock and purchases with validation, transactions and an audit trail | Yes |
| O2 | Never double-count sales when both dated sales and monthly totals are used | Yes (service + triggers, D-006) |
| O3 | Forecast 3 months per item from ≤ 12 complete months, choosing among simple methods by measured past error | Yes |
| O4 | Explain every forecast: method, error, warnings and, where justified, a past-error range | Yes |
| O5 | Recommend whole-pack purchases within budget, storage, minimum-order and supplier constraints, explaining every unmet need | Yes |
| O6 | Keep owner overrides beside, never instead of, the recommendation | Yes |
| O7 | Provide reports, exports, backup and safe restore | Yes |
| O8 | Demonstrate eight numerical methods with steps, stopping criteria and failure conditions | Yes |
| O9 | Run offline on one Windows PC | Partly: runs offline (verified on Linux); Windows and offline installation **pending** (Phase 12) |

### 1.3 Scope

**In scope:** a single shop, a single user, one PC, INR currency, GST entered per supplier price.

**Out of scope:** billing or point of sale, customer records, GST returns, multiple users, online sync, machine
learning, seasonal models, automatic ordering. See
[REQUIREMENTS_SPECIFICATION.md §7](../REQUIREMENTS_SPECIFICATION.md#7-out-of-scope-explicitly).

## 2. Existing system and its limitations

No survey of shops was carried out for this project. This section therefore describes common manual practice as the
**assumed** baseline, not as measured findings.

| Typical current practice | Limitation | How the proposed system addresses it |
|---|---|---|
| A sales notebook or bills, totalled occasionally | Monthly figures are hard to compile, and are easily double-counted when bills and estimates are mixed | Dated sales or a monthly total per item-month, never both; database triggers |
| A general spreadsheet | Any cell can be overwritten; no history; type errors (text in number cells); formulas break silently | STRICT tables, CHECK constraints, an append-only audit log, a ledger instead of an overwritable stock figure |
| Ordering "the same as last time" or by memory | Ignores trends, school seasons, current stock and stock already on order | Forecasts from recorded history; targets subtract stock and on-order quantities |
| Budget and shelf space checked mentally | Over-buying or forgotten limits | Budget and storage enforced; the plan is checked by an independent validator |
| Supplier price lists on paper | Pack sizes and minimum orders forgotten; GST treatment unclear | Offers record price basis, GST, pack size, minimum order, lead time and availability |
| No backup | One disk failure loses all records | Verified backups, safe restore with a safety copy |

## 3. Proposed system

The system is a local web application. It has seven pages, built on a layered Python package and a SQLite database.

```
Record (Sales Data, Shop Settings) ──► Estimate (Predictions) ──► Recommend (Stock Optimizer) ──► Owner decides
        ▲                                                                                     │
        └──────────────── purchases received, stock counted, backups (Reports) ◄────────────────┘
```

Figure 3.1 — The record–estimate–recommend cycle.

**Key design principles (from first principles):**

1. **Data first.** Forecasts and plans are only as good as the records. Rules are therefore enforced by the
   database itself, not only by the interface.
2. **Measure, don't assume.** Every forecasting method is tested on past months it did not see. Its error is shown
   with the forecast.
3. **Explain everything.** Every forecast and every plan line carries a reason in words. The allocator is a
   transparent priority rule.
4. **The owner decides.** Recommendations are never executed automatically. Overrides are stored with reasons.
5. **Practice is separate from reality.** DEMO and REAL data are separate files, and the mode is always visible.

## 4. Requirements

The full specification, with the status of each requirement, is in
[REQUIREMENTS_SPECIFICATION.md](../REQUIREMENTS_SPECIFICATION.md). In summary:

**Functional requirements:** 26 requirements, covering:

- seven pages;
- catalogue with variants;
- suppliers and offers with GST basis;
- sales entry and import without double counting;
- forecasting with holdout evaluation;
- constrained recommendations with overrides;
- stock ledger and counts;
- backup and restore;
- the SCL Lab;
- reports;
- the demo, theme and accessibility features;
- offline setup.

Of these, 20 are fully implemented and verified. Six are implemented with a stated difference or are partly
pending: FR-06, FR-10, FR-13, FR-20, FR-21 and FR-22.

**Non-functional requirements:** correctness, data safety, separation, explainability, offline operation,
performance (< 10 s for 500 items × 12 months), privacy, maintainability, input security and accessibility.

## 5. System design

### 5.1 Architecture

Dependencies point downward only:

```
UI → services → (database | pure algorithms) → core
```

- Streamlit is confined to `app/` and `smartshop/ui/`.
- SQL is confined to `smartshop/db/`.
- The algorithm packages (`forecasting`, `optimization`, `numerics`) import neither Streamlit nor SQLite.

These rules are enforced by tests. The full description, with the layer diagram and the run-time sequence diagram,
is in [ARCHITECTURE.md](../ARCHITECTURE.md).

**Why this matters.** Streamlit re-runs the page script on every interaction. Keeping logic out of pages makes it
testable in milliseconds and reusable by reports and tests.

### 5.2 Database design

The database has 24 STRICT tables, 4 views, 42 indexes and 28 triggers ([DATABASE_DESIGN.md](DATABASE_DESIGN.md)).

| Design choice | What it achieves |
|---|---|
| Money stored as integer paise; GST as integer basis points | Exact sums. |
| **Derived values are views:** current stock (sum of the ledger), the monthly sales series (one source per item-month), quantities on order, plan costs | They can never disagree with their inputs. |
| **Records that cannot be rewritten:** audit log, stock ledger and sales (no UPDATE or DELETE; sales are corrected by voiding); forecast runs and plan lines (no UPDATE) | History cannot be rewritten. |
| **Business rules in triggers:** no double counting; overrides only on draft plans; data mode immutable | Rules hold even outside the app. |
| **Migrations:** seven numbered, checksummed files, each applied atomically after a backup | Safe upgrades; edited or newer schemas refused. |

The ER diagram is Figure 1 in DATABASE_DESIGN.md §3.

### 5.3 Process design

Flowcharts for sales import, forecasting, purchase optimisation, the iterative linear solvers, the power methods,
interpolation, backup/restore and the data-mode guard are in [FLOWCHARTS.md](FLOWCHARTS.md), Figures 1–8.

## 6. Algorithms

All formulas, with sample calculations, are in [ALGORITHMS_AND_FORMULAS.md](ALGORITHMS_AND_FORMULAS.md). This
chapter summarises them.

### 6.1 Forecasting

**Methods.** NAIVE (yₙ), MEAN, MA3, SES (Lₜ = αyₜ + (1−α)Lₜ₋₁, with α chosen on training data), and TREND (least
squares, clipped at 0). The history is the latest ≤ 12 complete months. Missing months inside the window are
treated as 0, with a warning.

**Evaluation.** Rolling origin, t = 4 … n−1, horizons 1–3, with no leakage. Scores are MAE (main), RMSE, bias, WAPE
and skill against NAIVE. MAPE is deliberately excluded because of zero-sales months.

**Selection.** The lowest MAE wins. Methods within 5 % of the best go to the simplest, unless its errors are
one-sided (|bias| ≥ 75 % of MAE). With fewer than 6 months, a rule-based forecast is labelled untested.

**Uncertainty.** The forecast plus the 10th–90th percentile of past errors, shown only with ≥ 8 errors. It is
explicitly not a confidence interval.

**Worked example** (synthetic, generated by the engine: [FORECASTING.md §9](FORECASTING.md)). For a notebook with a
spike month:

- MA3 was chosen with MAE 10.87, against MEAN 11.21, SES 11.21, NAIVE 11.71 and TREND 12.62;
- the forecast is 66.33 per month, with range 57.00–100.67;
- the spike was flagged by the modified z-score (4.05 > 3.5) and kept.

**Why these methods are suitable.** With ≤ 12 points per item, methods with zero or one parameter can be estimated
and explained. Their weakness is that they cannot learn seasonality. That limitation is accepted and stated rather
than hidden.

### 6.2 Purchase optimisation

**Targets.** cover = lead time/30.4375 + review period; target = ⌈demand over cover + safety stock⌉; need = target −
(stock + on order). Protect and cover quantities define three urgency levels.

**Constraints.**

- Σ cost ≤ budget (GST per line, half up);
- Σ litres ≤ free storage;
- whole packs, with 0 or ≥ minimum order;
- no purchase for paused or discontinued items, or items without a usable supplier.

**Algorithm.** Priority order, then three passes: protect, cover, buffer. Each step buys the largest whole number of
packs that fits both limits. An independent validator re-checks every constraint.

**Why not an exact optimiser.** This is a two-constraint integer knapsack (NP-hard in general). An exact method
would need a solver library and would not be explainable line by line.

**Measured quality.** Against exhaustive search on 500 random small plans, the allocator found the same plan in
394 (78.8 %), with the largest shortfall being 34 urgent units in one plan. There were zero constraint violations in
those plans, and in 200 larger random plans.

**Worked example** ([PURCHASE_PLANNING.md §8](PURCHASE_PLANNING.md)): ₹2,463.72 spent of a ₹2,500 budget,
20.60 L of 30 L free storage used, with reasons for every unmet need (no supplier, item paused, budget).

### 6.3 Numerical methods (SCL Lab)

| Method | Problem | Converges / suitable when | Fails / unsuitable when |
|---|---|---|---|
| Jacobi, Gauss-Seidel | Ax = b | ρ(T) < 1 (diagonal dominance is sufficient) | ρ(T) ≥ 1, zero diagonal, singular or ill-conditioned A |
| Jacobi rotation | all eigenvalues of a symmetric A | always, for symmetric A | non-symmetric A; large matrices |
| Power | dominant eigenvalue | a unique largest \|λ\| and x₀ with a component along it | \|λ₁\| = \|λ₂\|, complex pair, \|λ₂/λ₁\| ≈ 1 |
| Inverse power (shift σ) | eigenvalue nearest σ | a unique nearest eigenvalue | σ equals an eigenvalue (singular), σ midway between two |
| Newton forward / backward | interpolation, equal spacing | inside the table, smooth data | unequal spacing; extrapolation; high degree (Runge) |
| Divided differences | interpolation, any spacing | inside the data range | extrapolation; noisy data |

Every result reports a status, steps, an iteration table, a stopping criterion and warnings. An answer is shown only
when the method converged or completed. Hand-checked examples include:

- the first Jacobi iterate (1, 1.4, 1);
- power method λ = 3 for [[2,1],[1,2]];
- Newton forward P(2.5) = 15.625 for y = x³.

**Why interpolation is not used for forecasting.** A forecast lies outside the data, which is extrapolation, and an
interpolating polynomial reproduces noise exactly. A test enforces this separation.

## 7. Implementation

| Aspect | Details |
|---|---|
| Language and libraries | Python 3.12; Streamlit 1.65.0 (UI); SQLite through `sqlite3`; NumPy 2.5.3 (numerics); pandas 3.0.5 (UI tables); Altair 6.3.0 (charts); openpyxl 3.1.5 (Excel) |
| Size (Phase 11) | about 100 Python modules (about 10,000 lines) in `smartshop/` and `app/`; 655 lines of SQL in 7 migrations; about 70 test files (about 6,500 lines) |
| Pages | `app/app_pages/*.py`, 9–34 lines each, delegating to `smartshop/ui/views/` |
| Transactions | `db/connection.transaction()`: `BEGIN IMMEDIATE`/`COMMIT`, nested savepoints, rollback on any exception |
| Double-click safety | one-time submission keys, unique indexes, re-checked inside the transaction |
| Reports | `services/report_service.py` (7 reports), `reporting/render.py` (Excel with an About sheet, CSV with BOM, formula-safe) |
| Backup | SQLite online-backup API, `.partial` + verification + rename; restore with a safety copy and an atomic swap |
| Accessibility | theme engine with computed contrast; symbols and words for data kinds; labels on all widgets |
| Development process | 13 planned phases, each ending with tests, a status report, a git commit and tag, and a verified ZIP checkpoint; decisions recorded in DECISION_LOG.md (D-001 … D-069) |

## 8. Testing

**Strategy.** Testing uses independent oracles (SQL, a validator, exhaustive search, NumPy, hand calculations),
failure injection, deliberate sabotage checks during development, and strict isolation from real data. See
[TESTING.md](TESTING.md).

**Kinds of tests:**

- unit tests for each package;
- database constraint tests (58);
- Streamlit AppTest UI tests;
- an end-to-end workflow test;
- edge cases (empty database, one month, all-zero, huge quantities, Tamil names);
- timed performance tests;
- static security and structure tests;
- documentation consistency tests.

**Results:**

| Run | Result |
|---|---|
| Phase 10 | 828 collected, **828 passed, 0 failed, 0 skipped**, on Python 3.12.13 (87.5 s) and on Python 3.13.16 (98.9 s) |
| Phase 10, from the extracted ZIP | 827 passed and 1 skipped (by design) |
| Latest run | recorded automatically in TESTING.md §4 |

**Test cases.** [TEST_CASES.md](TEST_CASES.md) lists 67 representative automated cases with inputs and expected
results (actual results filled from the run), and the manual browser cases.

**Defects found by the QA pass (Phase 10):** five, all of low severity and all fixed with regression tests. Examples:
a misleading Excel-sheet message, and a missing residual warning in the iterative solvers.

**Pending manual evidence:**

- the owner's manual UI checklist (all owner cells empty);
- Windows installation and behaviour;
- screen-reader and greyscale checks.

## 9. Results

All results are on synthetic data, produced by the code and recorded in the named documents.

| Result | Value | Source |
|---|---|---|
| Forecast example: method chosen and past error | MA3, MAE 10.87 units over 21 past errors | FORECASTING.md §9 (generated, test-checked) |
| Plan example: spend / budget, storage used / free | ₹2,463.72 / ₹2,500.00; 20.60 / 30 L; 0 validator violations | PURCHASE_PLANNING.md §8 (generated, test-checked) |
| Allocator vs exhaustive search | 394 / 500 identical; 0 constraint violations | `test_reported_statistics_are_reproducible` |
| Random plans | 200 / 200 without violations | `test_200_random_plans_never_violate_constraints` |
| Performance | 10,000-row import 0.63 s; 500 × 12 forecast + plan 1.23 s (Intel Xeon 2.8 GHz, 2 cores) | Phase 10, `test_performance.py` |
| Gauss-Seidel vs Jacobi (example system, tol 10⁻⁴) | 8 vs 32 iterations | SCL_METHODS_LAB.md §8 |
| Sample shop (DEMO, observed 2026-10-14) | 10 active items, 6 needing attention; plan ₹3,647.64 of ₹8,000 | DEMO_SCRIPT.md |

**Not available:**

- forecast accuracy on a real shop's data;
- any measured effect on profit or stockouts;
- screenshots (none are included in this report; the pages can be shown live using DEMO_SCRIPT.md).

## 10. Limitations

1. **Synthetic data only.** Real accuracy is unknown until the shop has used the system for some time.
2. **No seasonality.** 12 months cannot separate seasonal patterns from one-offs. Peaks appear as warnings and as
   wide ranges.
3. **Forecasts use past sales only.** Promotions, school orders and competitors are not considered. Stockouts make
   recorded sales understate demand.
4. **The allocator is a priority rule, not an optimiser.** It can be beaten in edge cases (measured: 106 of 500
   small plans).
5. **Narrow plan model.** One supplier per item per plan. No price breaks, delivery charges, shelf life, cash-flow
   timing or input-tax credit.
6. **Single user, single PC.** The theme applies to the whole app process.
7. **Not yet done:** installation on Windows, the offline wheelhouse install, named demo scenarios and the release
   ZIP (Phases 12–13).
8. **An unused dependency** (matplotlib) is still pinned (DOC-01).
9. **One misleading Dashboard label** (UI-01). The Dashboard calls the first forecast month "next month"; it is
   the current month when the forecast is up to date.

## 11. Conclusion

The project delivers a working, offline stationery-shop application that records data under database-enforced
rules, forecasts demand with errors measured on held-out months, and recommends purchases that provably respect the
shop's constraints, while explaining every number and leaving the decision to the owner. The SCL Methods Lab
presents eight numerical methods with their convergence conditions and failure cases.

The main technical contributions are:

- the one-source-per-month rule, enforced in the database;
- reproducible, immutable forecast runs;
- an explainable allocator, checked by an independent validator and measured against exhaustive search;
- the consistent use of automated tests as evidence.

Whether the system improves a real shop's results can only be established by using it on real data, which is the
natural next step.

## 12. Future enhancements

1. Remove the unused matplotlib dependency; build and verify the Windows offline wheelhouse (Phase 12).
2. Named, reproducible demo scenarios and the release ZIP (Phase 13).
3. Collect at least one year of real sales, then evaluate the forecasts and the allocator on real data.
4. With two or more years of data, evaluate seasonal methods (e.g. seasonal naive) through the same holdout test.
5. Split one item's order across suppliers; price breaks; delivery charges.
6. An exact solver as an optional comparison for small plans, kept beside the explainable allocator.
7. Create a purchase order directly from a finalised plan, linking `purchase_line.recommendation_line_id`. The
   column exists but is not yet used by the purchase form.

## References

**Tool documentation** (the versions used are pinned in `requirements.txt`):

1. Python Software Foundation. *Python 3.12 documentation* (sqlite3, decimal, csv modules). https://docs.python.org/3.12/
2. SQLite. *STRICT Tables*; *The SQLite Online Backup API*; *CREATE TRIGGER*. https://www.sqlite.org/docs.html
3. Streamlit. *Streamlit documentation* (st.navigation, session state, AppTest). https://docs.streamlit.io/
4. NumPy. *NumPy documentation* (numpy.linalg, numpy.percentile). https://numpy.org/doc/
5. W3C. *Web Content Accessibility Guidelines (WCAG) 2.1*, contrast ratio definitions. https://www.w3.org/TR/WCAG21/

**Standard references for the methods:**

6. Iglewicz, B., & Hoaglin, D. C. (1993). *How to Detect and Handle Outliers*. ASQC Quality Press. (Modified
   z-score and the 3.5 threshold.)
7. Hyndman, R. J., & Athanasopoulos, G. *Forecasting: Principles and Practice* (3rd ed.). OTexts. (Simple
   forecasting methods, time-series cross-validation, accuracy measures.)
8. Hyndman, R. J., & Koehler, A. B. (2006). Another look at measures of forecast accuracy. *International Journal
   of Forecasting*, 22(4), 679–688. (Why percentage errors fail with zero values.)

**Pending.** The student should add the syllabus textbook used for the numerical methods (Jacobi, Gauss-Seidel,
power method, Newton interpolation). The references above should also be checked against the library's copies
before submission.

## Appendices

| Appendix | Document |
|---|---|
| A. User guide | [USER_GUIDE.md](USER_GUIDE.md) |
| B. Database column reference | [DATABASE_DESIGN.md §9](DATABASE_DESIGN.md#9-column-reference-generated) |
| C. Test cases | [TEST_CASES.md](TEST_CASES.md) |
| D. Acceptance criteria and status | [ACCEPTANCE_CRITERIA.md](../ACCEPTANCE_CRITERIA.md) |
| E. Decision log | [DECISION_LOG.md](../DECISION_LOG.md) |
| F. Demonstration script | [DEMO_SCRIPT.md](DEMO_SCRIPT.md) |
| G. Viva questions | [VIVA_QUESTIONS.md](VIVA_QUESTIONS.md) |
