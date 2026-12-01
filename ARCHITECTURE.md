# ARCHITECTURE

Version 1.0 (Phase 11, 2026-10-14) · app 0.11.0 · describes the code **as built**.

The Phase 0 design proposal is preserved in the git history (tag `phase-1`). Where the built system differs from
that proposal, the deciding DECISION_LOG entry is named. Examples: Altair instead of matplotlib for charts
(D-059), a three-pass allocator (D-046), runtime theming through Streamlit's theme engine (D-056).

## 1. The one rule: dependencies point downward

```mermaid
flowchart TD
    UI["<b>UI</b><br/>app/main.py, app/app_pages/*.py, smartshop/ui/<br/>Streamlit only: layout, widgets, session state"]
    SVC["<b>Services</b><br/>smartshop/services/<br/>use cases, validation, transactions, audit"]
    DB["<b>Database</b><br/>smartshop/db/<br/>connection, migrations, repositories (all SQL), backup"]
    ALG["<b>Pure algorithms</b><br/>smartshop/forecasting/ · optimization/ · numerics/<br/>no SQLite, no Streamlit"]
    IO["<b>Files & reports</b><br/>smartshop/io/ · smartshop/reporting/"]
    CORE["<b>Core</b><br/>smartshop/core/: money, validation, errors, statuses"]
    UI --> SVC
    UI -.->|SCL Lab only| ALG
    SVC --> DB
    SVC --> ALG
    SVC --> IO
    DB --> CORE
    ALG --> CORE
    IO --> CORE
    SVC --> CORE
```

Figure 1 — Layers. Arrows mean "may import". There are no upward imports.

The SCL Methods Lab page calls `smartshop.numerics.lab.run()` directly, because it uses no shop data and has no
use case to wrap.

**Why this rule exists.** Streamlit re-runs the whole page script on every click. Logic written inside a page can
only be tested by clicking through it. Plain functions below the UI can be tested by pytest in milliseconds, and
the same function serves the page, the reports and the tests, so no logic is duplicated.

**How it is enforced** (`tests/unit/test_layering.py`, `tests/unit/ui/test_palette.py`):

- no `streamlit` import outside `app/` and `smartshop/ui/`;
- no `sqlite3` in `core`, `forecasting`, `optimization` or `numerics`;
- no SQL text in `app/`, `smartshop/ui/` or `smartshop/services/`;
- `forecasting` never imports `numerics`, because interpolation is not a forecaster (D-011).

## 2. Folder structure (actual)

```
smart-demand/
├── app/
│   ├── main.py                 entry point: page config, navigation, sidebar (mode + appearance)
│   ├── assets/favicon.png      local icon (no internet request)
│   └── app_pages/              one thin file per page (≤ 35 lines each)
│       dashboard.py sales_data.py predictions.py stock_optimizer.py scl_lab.py shop_settings.py reports.py
├── smartshop/
│   ├── __init__.py             version, app name, layering rule
│   ├── config.py               AppPaths (data folder per mode), DataMode, limits; no secrets
│   ├── preflight.py            start-up checks (Python, SQLite, packages, folders, data folder writable)
│   ├── core/                   money.py (paise, ₹ format, GST %), validation.py, errors.py, statuses.py
│   ├── db/
│   │   ├── connection.py       connect() (FK ON, busy timeout), transaction() (BEGIN IMMEDIATE / SAVEPOINT)
│   │   ├── database.py         create (atomic), open (mode guard + migration + backup first)
│   │   ├── migrate.py          ordered, checksummed migrations; refuses newer schemas
│   │   ├── migrations/         0001_core.sql … 0007_submission_keys.sql (never edited once released)
│   │   ├── backup.py           online backup → .partial → verify → rename; restore; retention
│   │   ├── schema_doc.py       column reference for docs/DATABASE_DESIGN.md §9
│   │   └── repositories/       ALL SQL: catalogue, suppliers, sales, inventory, purchases, forecasts,
│   │                           recommendations, audit, settings, _util (whitelisted UPDATE helper)
│   ├── services/               catalogue, supplier, sales, import, sales_export, inventory, purchase,
│   │                           forecast, recommendation, dashboard (read-only), report, audit, backup,
│   │                           settings, _common (require, confirmations, friendly constraint errors)
│   ├── io/                     tabular.py (raw CSV/XLSX read/write, formula-safe), parsing.py (dates, months, qty)
│   ├── forecasting/            series.py, quality.py, methods.py, evaluation.py, engine.py
│   ├── optimization/           model.py, costing.py, targets.py, allocator.py, validator.py, exhaustive.py
│   ├── numerics/               lab.py (entry point), inputs.py, result.py, linear_iterative.py,
│   │                           eigen_jacobi.py, power_methods.py, interpolation.py
│   ├── reporting/              model.py (Report/Section, exact ₹ Decimal), render.py (Excel, CSV),
│   │                           scl_report.py, *_example.py (worked examples kept in sync with the docs)
│   ├── demo/sample_shop.py     deterministic sample shop (DEMO database only)
│   └── ui/                     state.py, theme.py, palette.py, components.py, charts.py, explanations.py,
│                               views/ (one module per page area)
├── scripts/                    preflight.py, start_app.bat, forecast_example.py, planning_example.py,
│                               scl_examples.py, schema_doc.py, optimizer_vs_exhaustive.py, test_report.py
├── tests/                      unit/ (mirrors smartshop/), integration/ (AppTest, end-to-end), fixtures/
├── docs/                       user, technical and academic documents (see docs/README.md)
├── data/                       runtime databases, backups, logs (git-ignored; only README.md is tracked)
├── .streamlit/config.toml      localhost only, usage statistics off, start-up theme
└── requirements.txt, requirements-dev.txt, pytest.ini, README.md, CHANGELOG.md and the planning documents
```

## 3. Module responsibilities

| Module | Responsible for | Must not |
|---|---|---|
| `core.money` | paise ↔ rupees (`parse_rupees`, `format_inr` with Indian grouping ₹1,23,456.78), GST % ↔ basis points | use floats for stored money |
| `core.validation`, `core.errors` | typed, readable errors (`ValidationError(field, message)`, `DuplicateError`, `ModeMismatchError`, …) | raise bare `Exception` |
| `db.connection` | one connection factory; `PRAGMA foreign_keys=ON`; `transaction()` for commit/rollback; `integrity_ok()` | contain business rules |
| `db.database` | atomic creation; the mode guard (DEMO/REAL/TEST) on open; path safety (a DEMO file cannot sit in the REAL folder) | open a file of the wrong mode |
| `db.migrate` | apply numbered migrations atomically; back up first; refuse edited files and newer schemas | edit released migrations |
| `db.repositories.*` | parameterised SQL; rows → dicts | build SQL from user text (reviewed list, §8) |
| `db.backup` | consistent online backup, verification, restore with safety copy, retention of automatic backups | delete manual backups |
| `services.*` | validate input → repositories inside one `transaction()` → audit row in the same transaction | import Streamlit or contain SQL |
| `services.import_service` | read → map columns → validate every row → preview → re-validate and save atomically | partially save a file |
| `services.forecast_service` | build each item's series, call the engine, save the run with snapshots, reproduce a saved forecast | change sales |
| `services.recommendation_service` | gather plan inputs (stock, on order, forecast, offers), call the allocator and validator, save snapshots; overrides, finalise, discard | edit an original line |
| `services.report_service` | assemble 7 reports from existing services and saved records | invent or recompute business figures |
| `services.backup_service` | manual backups, restore checks and confirmation word, operations log (no shop records) | hold a connection during the file swap |
| `forecasting.*` | series preparation, quality flags, 5 methods, rolling-origin evaluation, selection, ranges | read the database; use test months for fitting |
| `optimization.*` | targets and urgency, the three-pass allocator, independent validator, exhaustive comparator | be trusted alone (the validator re-checks) |
| `numerics.*` | each method returns a `MethodResult` (status, answer, steps, table, warnings, stop reason) | feed shop decisions (D-011) |
| `reporting.*` | report model, Excel/CSV rendering (formula-safe, exact ₹), SCL calculation report | compute business logic |
| `demo.sample_shop` | deterministic sample data through the normal services | write to a REAL database |
| `ui.*`, `app/*` | layout, widgets, theme, session state, calling services, friendly errors | contain formulas or SQL |

## 4. How a page works at run time

```mermaid
sequenceDiagram
    participant B as Browser
    participant S as Streamlit server (app/main.py)
    participant P as Page file + view
    participant St as ui.state
    participant Sv as Service
    participant D as SQLite file
    B->>S: click / type (any widget)
    S->>S: re-run main.py from the top
    S->>P: navigation.run() → page script
    P->>St: shop_connection()
    St->>D: open_database(path, mode) — mode guard, migrate if needed
    P->>Sv: e.g. set_override(conn, line, packs, reason)
    Sv->>D: BEGIN IMMEDIATE · validate · write · audit row · COMMIT
    Sv-->>P: result or ValidationError
    P-->>B: message (flash) + st.rerun() → fresh page
    St->>D: connection closed at the end of the run
```

Figure 2 — One user action from click to saved change.

**Session state.** `st.session_state` holds per-browser state: paths, data mode, selections, form keys and flash
messages. `reset_selections()` keeps only `app_paths`, `data_mode`, `flash_messages`, `ui_theme` and
`ui_text_size`. Everything else is cleared on a mode switch or a restore, because selections refer to records
of one database (D-057).

**One connection per script run.** The connection opens at the start of the run and is always closed at its end.
Nothing is kept in module globals (D-028).

**Double clicks.** Six forms send a one-time `submission_key`: dated sale, stock adjustment, stock count, new
purchase, run forecast and create plan. The service re-checks the key inside the transaction, so a double click or a
browser retry returns the first result instead of saving twice (D-033, D-063).

The other forms are protected differently:

- **Catalogue, supplier, price and monthly-total forms** rely on UNIQUE constraints, so a second identical save is
  refused as a duplicate or changes nothing.
- **Overrides** are an upsert: saving the same value again only rewrites it.

## 5. Main data flow

```mermaid
flowchart LR
    A[Sales entry / CSV-XLSX import] --> B[(sales_transaction<br/>monthly_sales_total)]
    B --> C[v_monthly_sales<br/>one source per item-month]
    C --> D[Forecast engine<br/>5 methods, holdout test]
    D --> E[(forecast_run + snapshot)]
    E --> F[Allocator<br/>3 passes, whole packs]
    G[(stock ledger, on order,<br/>offers, settings)] --> F
    F --> H[Validator<br/>independent re-check]
    H --> I[(recommendation_run + lines)]
    I --> J[Owner overrides → finalise]
    J --> K[Owner records purchase → receive]
    K --> G
    E --> R[Reports, Dashboard]
    I --> R
```

Figure 3 — From recorded sales to a purchase plan and back to stock.

Two links in Figure 3 are done by the owner on purpose:

- the purchase is recorded from the plan **by the owner** (Shop Settings → Purchases), because the app never
  places orders;
- the optional `purchase_line.recommendation_line_id` link exists in the schema, but the current purchase form
  does not fill it.

## 6. Data modes

| Mode | File | Created by | In git |
|---|---|---|---|
| DEMO | `data/demo/shop_demo.db` | automatically on first open; sample shop on request (Dashboard button, empty DEMO database only) | never |
| REAL | `data/real/shop.db` | only after the confirmed "Create real-shop database" step | **never** |
| TEST | a temporary file per test | pytest fixtures (`tests/conftest.py`) | never |

- **The file knows its mode.** Each database records its mode in `app_meta` (written once, protected by triggers).
  `open_database()` refuses a file whose recorded mode differs from the selected one (`ModeMismatchError`).
- **Each mode has its own folders.** Backups and logs go to `data/<mode>/backups/` and `data/<mode>/logs/`.
- **The mode is always visible.** Every shop page shows an orange DEMO or green REAL badge. The sidebar shows the
  mode and a separate, confirmed switch control.
- **Tests never touch `data/`.** Every test runs with `SMARTSHOP_DATA_DIR` pointing to a temporary folder. A
  session guard fails the whole run if anything in the project's `data/` folder changes.

## 7. Error handling and transactions

- **Every write path** follows `with transaction(conn):` → validate → write → audit → commit. Any exception rolls
  the whole unit back.
- **Constraint failures become readable messages.** Errors that slip past validation (UNIQUE, FOREIGN KEY,
  triggers) are turned into readable errors by `services/_common.friendly_integrity_errors` and by explicit
  checks. Phase 10 fixed one place where a trigger error could escape raw (QA-03).
- **The UI shows readable errors.** `ui.state.run_action()` shows `SmartShopError` messages instead of
  tracebacks. A database that cannot be read shows "Database problem … Recovery: open Reports → Backup &
  restore". The restore part of that page never opens the damaged database.
- **Imports are all-or-nothing.** Every row is validated first. Saving re-validates against the latest data
  inside the transaction.
- **Logs contain no shop records.** `data/<mode>/logs/operations.log` records backup and restore attempts only:
  time, action, file names and result.

## 8. Security and privacy

- **Local only.** The server listens on `localhost` only (`.streamlit/config.toml`). Usage statistics are off,
  and the favicon is a local file, so no internet request is made at run time (verified in Chromium in
  Phase 10).
- **SQL safety.** Only `?` placeholders carry values. The 20 places where SQL text is built at run time use only
  whitelisted names or placeholder lists. Each place is on a reviewed list, and a new one fails
  `test_every_dynamic_sql_site_has_been_reviewed`.
- **Spreadsheet formula injection.** Exported text starting with `=`, `+`, `-` or `@` is prefixed with `'`.
- **Private data.** No customer data is stored. Supplier phones are hidden in the audit history and left out of
  reports. Nothing under `data/` is committed (a `git ls-files` test checks this).

## 9. Dependencies (as pinned in `requirements.txt`)

| Package | Version | Used for |
|---|---|---|
| streamlit | 1.65.0 | the web interface |
| pandas | 3.0.5 | tables shown in the UI (`st.dataframe`); also required by Streamlit |
| numpy | 2.5.3 | forecasting arithmetic, numerical methods, reference eigenvalues/solutions for checks |
| altair | 6.3.0 | charts (D-059); required by Streamlit, pinned because the code imports it |
| openpyxl | 3.1.5 | reading and writing `.xlsx` |
| matplotlib | 3.11.2 | **currently not imported anywhere** (charts moved to Altair in Phase 8). Not required by any other package (`pip show matplotlib` → "Required-by:" empty). Removal is proposed for Phase 12 (CHANGELOG "Known issues", DOC-01). |
| pytest (dev only) | 9.1.1 | automated tests |

The standard library covers sqlite3, csv, hashlib, json, decimal, dataclasses, datetime, zipfile, pathlib and
uuid. Deliberately not used: statsmodels, scikit-learn, scipy, PuLP, SQLAlchemy (D-010). Each would add size and
opacity without a demonstrated need.

## 10. Code and data backup strategy

| What | How it is protected |
|---|---|
| **Code** | Git, with one commit and one tag per accepted phase (`phase-1` … `phase-11`). A ZIP checkpoint per phase is built from the tag, test-extracted, and its tests run. |
| **Shop data** | SQLite online backups in `data/<mode>/backups/`. Automatic backups before a migration and before a restore keep the newest 10. Manual backups are never pruned. Owner routine and restore steps: [docs/REPORTS_AND_RECOVERY.md](docs/REPORTS_AND_RECOVERY.md). |

## 11. Offline deployment

See [docs/OFFLINE_SETUP.md](docs/OFFLINE_SETUP.md). The app runs as a local Streamlit server on the shop PC. No
internet is needed after installation. Building the Windows wheelhouse and a verified offline installation are
Phase 12 work (pending).
