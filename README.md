# Smart Demand Prediction & Optimization System

An offline application for a small stationery shop. Built with **Python, Streamlit and SQLite**. It:

1. **records** sales, stock, supplier prices and purchases with strict validation and a full audit history;
2. **forecasts** each item's demand for the next three months and measures how wrong past forecasts were;
3. **recommends purchases** within the budget, storage space, pack sizes, minimum orders and supplier
   availability, explaining every line. The owner decides.

A separate **SCL Methods Lab** demonstrates numerical methods step by step: Jacobi, Gauss-Seidel, Jacobi rotation,
power and inverse power, and Newton interpolation.

> **Status: version 0.11.0, Phase 11 of 13** (documentation complete).
>
> - All features below are implemented and covered by automated tests (see [TESTING.md](docs/TESTING.md)).
> - **Not yet done:**
>   - the offline wheelhouse and an install on Windows (Phase 12);
>   - named demo scenarios and the release ZIP (Phase 13);
>   - the owner's manual UI checklist.
> - Only synthetic data has been used, so no accuracy figure exists for a real shop.
>
> Details: [PROJECT_STATUS.md](PROJECT_STATUS.md).

## Features

**Start with one Excel file.** On the **Upload data** page, download the template (or a filled-in sample), fill in
three sheets — **Shop** (budget, storage), **Items** (stock, supplier, price, pack size) and **Sales** (past monthly
totals or dated sales) — and upload it. The app checks every row first (nothing is saved while there are errors),
then builds the whole shop: it saves the items and sales, forecasts the next 3 months and makes a purchase plan.
Every other page is filled from that file. Uploading a new file replaces the data; the previous data is kept as a backup.

| Page | What it does |
|---|---|
| **Upload data** | Start here. Template and sample workbook downloads, a row-by-row check with plain-language problems, then one click builds everything below. Shows what was generated, with a link to each page. |
| **Dashboard** | Stock status of every item, items needing attention (with reasons), sales trend and per-item history + forecast charts, items that sell together, data-quality notes. |
| **Sales Data** | Dated sales or monthly totals (never both for one month), corrections by voiding, CSV/Excel import with a row-level preview and an all-or-nothing save, re-importable exports. |
| **Predictions** | 3-month forecasts per item. Five simple methods are tested on past months; the least wrong is chosen by a documented rule. Errors (MAE, RMSE, bias, WAPE) and a past-error range are shown; warnings come in plain language. |
| **Stock Optimizer** | Purchase plans with whole packs within budget and storage. Three priority passes, an independent constraint validator, reasons for every unmet need, owner overrides kept beside the original, finalise/discard. |
| **Shop Settings** | Products and variants, suppliers and price lists (GST basis per price), stock adjustments and physical counts, purchases (actual invoice costs) and shop settings. |
| **Reports** | 7 shop reports (Excel/CSV), sales exports, searchable audit history, verified backups and a safe restore. |

**Across the app:**

- Every page starts with a one-line plain-language summary and a "How to read this page" guide.
- Dark/light theme and four text sizes; contrast checked by a test.
- Money in integer paise; double-click protection on every form; works without internet.

## Prerequisites

| Item | Requirement |
|---|---|
| Python | **3.12** recommended. 3.11 minimum. 3.12.13 and 3.13.16 are tested. |
| SQLite | ≥ 3.37 (included with Python from python.org; checked by preflight) |
| OS | Developed and tested on Linux. Windows 10/11 is the target shop PC (**not yet tested**). |
| Packages | `requirements.txt`: streamlit 1.65.0, pandas 3.0.5, numpy 2.5.3, matplotlib 3.11.2, openpyxl 3.1.5, altair 6.3.0. |

## Installation

**Windows:**

```bat
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m common.preflight
```

**Linux / macOS:**

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m common.preflight
```

The preflight check must end with `Overall: PASS`.

For a PC **without internet**, see [docs/OFFLINE_SETUP.md](docs/OFFLINE_SETUP.md).

## Launch

| OS | How to start |
|---|---|
| Windows | Double-click `start_app.bat`. It runs preflight, then the app. Or: `.venv\Scripts\python app.py` |
| Linux | `.venv/bin/python app.py` |

The app opens at <http://localhost:8501> and is reachable only from this PC. On first start it opens on
**Upload data**: download the sample file and upload it unchanged to see every page filled in, or fill in the blank
template with your own shop's data.

## Troubleshooting

| Problem | Fix |
|---|---|
| Preflight: "Python … is too old" | Install Python 3.12; recreate `.venv` |
| Preflight: "package … not installed" | `python -m pip install -r requirements.txt` (offline: see OFFLINE_SETUP §3) |
| Preflight: "cannot write to …data" | Put the project in a folder you own (not `C:\Program Files`) |
| "Port 8501 is not available" | Another copy is running. Close it, or add `--server.port 8502` |
| The page shows "Database problem … Recovery" | Reports → Backup & restore → restore the latest backup ([REPORTS_AND_RECOVERY.md](docs/REPORTS_AND_RECOVERY.md)) |
| "The current database has an unfinished transaction" | Close all tabs of the app, restart it, then try again |
| Upload data lists errors | Each line names the sheet, the Excel row number and what is wrong. Fix them in Excel and upload again — nothing is saved until the file is error-free. |
| Import says "required column not found" | Rename the column or use Column mapping. For Excel, put the data on the first sheet. |
| A forecast says "Untested (short history)" | Fewer than 6 months of sales: no accuracy can be measured yet |

## Project layout

| Path | Purpose |
|---|---|
| `app.py`, `start_app.bat` | Entry point (page frame and navigation) and the Windows launcher |
| `data_upload/` | **Upload data** page: reads and checks the Excel workbook, builds the shop, runs forecast and plan |
| `dashboard/`, `sales_data/`, `predictions/`, `stock_optimizer/`, `shop_settings/`, `reports/` | One folder per page: `page.py` (layout) and its logic modules |
| `common/` | Shared code: config, database and migrations, repositories (all SQL), validation, file reading, UI components and charts, numerical methods (`common/scl/`) |
| `data/` | Runtime database, backups, logs — **never committed** |

## Documentation

| Document | Contents |
|---|---|
| [docs/USER_GUIDE.md](docs/USER_GUIDE.md) | How to use every page and workflow |
| [REQUIREMENTS_SPECIFICATION.md](REQUIREMENTS_SPECIFICATION.md) | Functional and non-functional requirements, with status |
| [ARCHITECTURE.md](ARCHITECTURE.md) | Layers, modules, run-time flow, data modes |
| [docs/DATABASE_DESIGN.md](docs/DATABASE_DESIGN.md) | Tables, keys, constraints, views, migrations |
| [docs/ALGORITHMS_AND_FORMULAS.md](docs/ALGORITHMS_AND_FORMULAS.md) | Every formula, with sample calculations |
| [docs/FLOWCHARTS.md](docs/FLOWCHARTS.md) | Import, forecasting, optimisation, numerical methods, backup |
| [docs/TESTING.md](docs/TESTING.md) · [docs/TEST_CASES.md](docs/TEST_CASES.md) · [docs/TEST_MATRIX.md](docs/TEST_MATRIX.md) | Test strategy, results, cases, coverage |
| [ACCEPTANCE_CRITERIA.md](ACCEPTANCE_CRITERIA.md) | Measurable criteria and verification status |
| [docs/OFFLINE_SETUP.md](docs/OFFLINE_SETUP.md) | Offline installation and recovery |
| [docs/PROJECT_REPORT.md](docs/PROJECT_REPORT.md) | Formal academic project report |
| [docs/VIVA_QUESTIONS.md](docs/VIVA_QUESTIONS.md) | Likely viva questions with answers |
| [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md) | Reproducible demonstration |
| [CHANGELOG.md](CHANGELOG.md) · [DECISION_LOG.md](DECISION_LOG.md) · [PROJECT_STATUS.md](PROJECT_STATUS.md) | History, decisions, current status |
| Detailed guides | [Sales data](docs/SALES_DATA_GUIDE.md) · [Forecasting](docs/FORECASTING.md) · [Purchase planning](docs/PURCHASE_PLANNING.md) · [SCL Lab](docs/SCL_METHODS_LAB.md) · [Reports and recovery](docs/REPORTS_AND_RECOVERY.md) |

## Data safety and privacy

- **DEMO, REAL and TEST data live in separate databases** (D-004). Each file records its own mode, and the app
  refuses a file of the wrong mode.
- **Nothing under `data/` is committed.** No customer data is stored. Supplier phone numbers are hidden in
  history and reports.
- **Fully offline.** The app sends no usage statistics and makes no internet requests.
