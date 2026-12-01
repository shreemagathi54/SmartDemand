# Changelog

Significant changes per version. Each version corresponds to one accepted project phase and one git tag
(`phase-N`). The test counts are those recorded in PROJECT_STATUS.md at that tag. Decision numbers (D-xxx) refer to
DECISION_LOG.md.

The format follows the idea of "Keep a Changelog": Added / Changed / Fixed / Known issues.

## [0.11.0] — 2026-10-14 — Phase 11: technical and academic documentation

### Added

- **Documents describing the app as built:**
  - `docs/USER_GUIDE.md`
  - `docs/ALGORITHMS_AND_FORMULAS.md`
  - `docs/TESTING.md`
  - `docs/OFFLINE_SETUP.md`
  - `docs/FLOWCHARTS.md` (8 Mermaid diagrams, each checked by rendering it with mermaid-cli)
  - `docs/PROJECT_REPORT.md`
  - `docs/VIVA_QUESTIONS.md`
  - `docs/DEMO_SCRIPT.md`
  - `CHANGELOG.md`
- **`scripts/test_report.py`.** Runs the suite and writes the actual results into `docs/TESTING.md` §4 and the
  Actual/Status columns of `docs/TEST_CASES.md`, from JUnit XML.
- **Generated column reference.** `smartshop/db/schema_doc.py` and `scripts/schema_doc.py` generate the column,
  key, index and trigger reference in `docs/DATABASE_DESIGN.md` §9 from a real database. A test keeps it in sync.
- **`tests/unit/test_docs.py`.** Every listed document exists. Relative links and anchors resolve. Named repository
  files and named tests exist. The recorded test count equals the collected count.

### Changed

- **Renames:**
  - `PROJECT_SPEC.md` → `REQUIREMENTS_SPECIFICATION.md`, rewritten as-built, with a status per requirement;
  - `docs/DATABASE_SCHEMA.md` → `docs/DATABASE_DESIGN.md`, expanded with an ER diagram, keys, constraints by
    category and the migration procedure (D-069).
- **Rewritten as-built:** `ARCHITECTURE.md`, `README.md` and `docs/TEST_CASES.md`. TEST_CASES now has test IDs,
  preconditions, inputs, expected results, actual results and status.
- **`ACCEPTANCE_CRITERIA.md`:** P11 criteria marked with evidence.
- **Version 0.11.0.** No change to application behaviour or schema (still version 7).

### Known issues

- **DOC-01 (Low).** `matplotlib` is pinned in `requirements.txt` and installed, but no module imports it since
  charts moved to Altair (Phase 8). It costs about 34 MB in the wheelhouse. Removal is proposed for Phase 12, with
  the owner's agreement.
- **UI-01 (Low).** The Dashboard labels the first forecast month "next month": the "May run short next month"
  status and the "Next month forecast" column. That month is the first month of the latest run, which is the
  current, unfinished calendar month when the forecast is up to date. The rule itself is documented correctly. A
  wording fix is proposed for Phase 12.
- **Ambiguous dates.** An ambiguous import date such as `03/05/2026` is always read day-first. Only dates valid
  solely month-first, such as `08/31/2026`, are rejected. This is by design (D-036). Earlier documentation overstated
  it as "month-first dates are refused"; the user guide, sales guide and requirements now state it exactly.

### Documentation corrections found by an independent fact-check (Phase 11)

17 statements were corrected against the code before release:

- urgency order (NONE is checked first);
- which forms carry double-click keys;
- the data-kind legend symbols;
- surrogate ids can be re-used after a deletion;
- the outermost transaction is BEGIN IMMEDIATE, not a savepoint;
- safety copies are pruned like other automatic backups;
- iteration tables appear only in Guided mode;
- and others of lower importance.

## [0.10.0] — 2026-10-13 — Phase 10: integration, security and edge-case QA

### Added

- `docs/TEST_MATRIX.md`, covering 13 areas.
- End-to-end test: demo → REAL import → forecast → plan → override → finalise → purchase → receive → reports →
  backup → restore.
- AST scan of dynamic SQL, with a reviewed list; hostile-input tests; a `git ls-files` check.
- Edge-case and timed performance tests: a 10k-row import in 0.63 s; 500 × 12 forecast + plan in 1.23 s.

### Fixed

| ID | Fix |
|---|---|
| QA-01 | An xlsx file with its data on a later sheet now gets a message naming the sheets. |
| QA-02 | Residual warning added to Jacobi and Gauss-Seidel. |
| QA-03 | Readable refusal when clearing an override on a finalised plan. |
| QA-04 | Average unit cost rounds half up. |
| QA-05 | The plan report uses readable cost-source labels (one shared labeller, D-068). |

### Changed

- **Stricter tests:** the backup round trip compares every table; the default retention of 10 is asserted; offer
  errors name the field; BOM and Windows-1252 import; money stored in SQLite.
- **Tests:** 828 passed (3.12 and 3.13).

## [0.9.0] — 2026-10-13 — Phase 9: reports, audit history, backup and recovery

### Added

- 7 shop reports and an SCL calculation report, in Excel and CSV. Exact ₹ Decimal values; formula-safe exports.
- Searchable audit history with phone numbers hidden (D-064).
- Verified backups (`.partial` → verify → rename) and a hardened restore. Restore checks first, makes a safety copy
  (a raw copy if the database is damaged), refuses while a journal file exists, swaps atomically, then migrates
  and re-checks (D-062).
- Operations log outside the database (D-066).
- **Migration 0007:** submission keys on forecast runs and plans (D-063).

### Fixed

- Phone changes appeared as "no change" in the history.
- Tabs jumped back to the first tab on every rerun (D-067).
- The restore confirmation stayed filled in after a restore.

### Notes

- **Tests:** 796 passed.

## [0.8.0] — 2026-10-12 — Phase 8: Streamlit interface

### Added

- **All seven pages** connected to the services. Dashboard service and sample shop (D-058, D-060).
- **Interface features:**
  - dark/light theme and four text sizes through Streamlit's theme engine (D-056);
  - confirmed DEMO/REAL switch (D-057);
  - Altair charts with a colour-blind-checked palette (D-059);
  - searchable tables;
  - confirmation gates;
  - a local favicon.
- `docs/TEST_CASES.md`: the manual checklist.

### Notes

- **Tests:** 748 passed.

## [0.7.0] — 2026-10-12 — Phase 7: SCL Methods Lab

### Added

- Jacobi and Gauss-Seidel, Jacobi rotation, power and inverse power, Newton forward and backward, divided
  differences.
- Quick and Guided modes, ρ(T) convergence checks, error estimates, precision taken from the tolerance
  (D-050 … D-055).
- `docs/SCL_METHODS_LAB.md`, with examples generated from the code.

### Notes

- **Tests:** 675 passed.

## [0.6.0] — 2026-10-12 — Phase 6: purchase recommendations

### Added

- Targets, urgency and priority. Three-pass whole-pack allocation (D-046). Independent validator.
- GST price basis per offer and per-line rounding (D-047).
- Plan-only values and cost basis (D-048). Overrides with explicit acceptance of violations; finalise/discard
  locking (D-049).
- **Migration 0006.**
- Exhaustive comparison: 394 of 500 small plans equal.

### Notes

- **Tests:** 565 passed.

## [0.5.0] — 2026-10-12 — Phase 5: forecasting

### Added

- Five methods; rolling-origin holdout (MAE, RMSE, WAPE, bias, skill); selection rule; past-error range;
  data-quality flags (D-040 … D-044).
- Immutable runs with input snapshots and `reproduce()`.
- **Migration 0005.**

### Notes

- **Tests:** 501 passed.

## [0.4.0] — 2026-10-12 — Phase 4: sales data

### Added

- One source per item-month, enforced in the service and by triggers (D-006).
- Corrections by voiding (D-035).
- CSV/XLSX import with preview, all-or-nothing save and duplicate detection (D-036 … D-039).
- Re-importable exports.
- **Migration 0004.**

### Notes

- **Tests:** 420 passed.

## [0.3.0] — 2026-10-12 — Phase 3: catalogue, suppliers, inventory, purchases

### Added

- Products and variants, suppliers and offers, stock ledger with physical counts, purchases with actual costs,
  shop settings, audit trail.
- **Migration 0003.**

### Notes

- **Tests:** 303 passed.

## [0.1.0 → phase-2] — 2026-10-12 — Phase 2: database layer

### Added

- STRICT SQLite schema, money in paise, checksummed transactional migrations, mode guard, atomic database creation.
- Online backup and verified restore (D-023 … D-029).
- **Migrations 0001–0002.**

### Notes

- **Tests:** 159 passed. The version number stayed at 0.1.0 at this tag.

## [0.1.0] — 2026-10-12 — Phases 0–1: plan and skeleton

### Added

- Planning documents, package skeleton, pinned requirements, preflight checks, `.gitignore` rules, smoke tests.

### Notes

- **Tests:** 50 passed.
