# Offline Setup

How to install and run the Smart Demand Prediction & Optimization System on a shop PC with **no internet
connection**, how to check the environment, and how to recover from problems.

> **Verification status — read first.**
>
> | Step | Status |
> |---|---|
> | Windows wheels exist for every pinned package on Python 3.12 (download resolved: exit 0, 44 wheel files) | ✅ checked on 2026-10-13 on Linux, `pip download --platform win_amd64` |
> | Online install, tests and preflight on Linux, Python 3.12.13 and 3.13.16 | ✅ |
> | Building the wheelhouse ZIP | ⏳ Phase 12 |
> | Offline install from the wheelhouse in a fresh environment with the network disabled | ⏳ Phase 12 |
> | Any installation on Windows | ⏳ **never run yet**: the owner must check (TEST_CASES M9) |
> | Locking the transitive dependency versions (constraints file) | ⏳ Phase 12 |
> | Preflight checks for "database opens and migrates" and "port 8501 free" | ⏳ Phase 12 (not implemented yet) |
>
> The commands below are the planned procedure. Where a step has not been executed, it is marked.

## 1. What is needed

| Item | Requirement | Why |
|---|---|---|
| Operating system | Windows 10 or 11, 64-bit (planned target; **not yet tested**). Linux works (tested). | The shop PC. |
| Python | **3.12** recommended. 3.11 minimum (pandas 3 needs it). 3.12 and 3.13 tested. | Preflight fails below 3.11 and warns for untested versions. |
| SQLite | ≥ 3.37, included in the official Python installer | STRICT tables (D-023). Preflight checks it. |
| Disk | About 500 MB for Python, the packages and the app. Data grows slowly; each backup is a copy of the database. | |
| Browser | Any current browser (Edge, Chrome, Firefox) | The interface is a local web page. |
| Network | **None** after installation. The app listens only on `localhost:8501`. | |

**Packages** (exact pins, `requirements.txt`):

| Package | Version |
|---|---|
| streamlit | 1.65.0 |
| pandas | 3.0.5 |
| numpy | 2.5.3 |
| matplotlib | 3.11.2 |
| openpyxl | 3.1.5 |
| altair | 6.3.0 |
| pytest (`requirements-dev.txt`) | 9.1.1 |

`matplotlib` is pinned but currently not imported by the app. Its removal is proposed for Phase 12 (see
CHANGELOG "Known issues"). Until then it must be in the wheelhouse, because `requirements.txt` lists it.

## 2. Prepare on a PC with internet (once)

Do this on any PC with internet (Windows, Linux or macOS). It produces files that are copied to the shop PC.

1. **Python installer.** Download the official 64-bit Windows installer for Python 3.12 from python.org, e.g.
   `python-3.12.x-amd64.exe`. Copy it to the pen drive.
2. **Application.** The release ZIP of this project (Phase 13), or the latest phase checkpoint ZIP.
3. **Wheelhouse.** Binary packages for Windows and Python 3.12. From the project folder, run:

   ```bash
   python -m pip download --only-binary=:all: --platform win_amd64 --python-version 3.12 --implementation cp \
       -r requirements-dev.txt -d wheelhouse
   ```

   - `--only-binary=:all:` guarantees that no compiler is needed on the shop PC.
   - `requirements-dev.txt` includes `requirements.txt` plus pytest, so the tests can also be run offline.
   - The same command with `-r requirements.txt` resolved successfully on 2026-10-13 (44 files). The resulting
     folder has not yet been installed from offline. ⏳ Phase 12.

4. Zip the `wheelhouse` folder separately from the app. Code updates then do not need the wheels sent again.

## 3. Install on the shop PC (offline)

1. Install Python 3.12 from the installer. Tick **"Add python.exe to PATH"**. Use a normal Python installation, not
   Anaconda's `base` environment, to avoid version clashes (D-013, D-022).
2. Extract the app ZIP, e.g. to `C:\SmartDemand`. Extract `wheelhouse` inside it.
3. Open **Command Prompt** in that folder and run:

   ```bat
   py -3.12 -m venv .venv
   .venv\Scripts\python -m pip install --no-index --find-links wheelhouse -r requirements-dev.txt
   .venv\Scripts\python scripts\preflight.py
   .venv\Scripts\python -m pytest -q
   ```

   - `--no-index` means pip never tries the internet.
   - Expected results: `Overall: PASS`; all tests pass.
   - ⏳ This sequence has not yet been executed on Windows, or offline.

4. Start the app by double-clicking `scripts\start_app.bat`. It runs preflight, then
   `python -m streamlit run app\main.py`. The browser opens at http://localhost:8501.
5. Optional: create a desktop shortcut to `scripts\start_app.bat`.

**On Linux,** the same steps apply: `python3.12 -m venv .venv`, then `.venv/bin/python …`, then
`.venv/bin/python -m streamlit run app/main.py`.

## 4. Environment compatibility checks

`scripts/preflight.py` (logic in `smartshop/preflight.py`) prints one line per check and an overall result:

| Check | PASS | WARN | FAIL (with fix message) |
|---|---|---|---|
| Python version | 3.12 or 3.13 | 3.11 or newer but untested | below 3.11: "install Python 3.11 or newer (3.12 recommended)" |
| SQLite version | ≥ 3.37 | — | older: "install a newer Python" |
| Each pinned package | installed at the pinned version | another version installed | missing: "run: python -m pip install -r requirements.txt" |
| Project folders | all 17 present | — | missing: "re-extract the ZIP" |
| Data folder | writable (creates `data/demo`, `data/real`, `backups/`, `logs/`) | — | not writable: the path and the OS error |

`start_app.bat` stops and shows a message when preflight fails.

**Not yet checked by preflight (Phase 12):**

- that the REAL database opens and migrates;
- that port 8501 is free.

Until then:

- **A damaged database** shows a clear error in the app, with recovery steps.
- **A busy port.** Streamlit stops with "Port 8501 is not available" (the port is fixed in
  `.streamlit/config.toml`). Close other Streamlit windows, or run
  `.venv\Scripts\python -m streamlit run app\main.py --server.port 8502`.

## 5. Where the data lives (back this up)

```
data\
  demo\shop_demo.db        practice data (can be deleted; recreated empty)
  real\shop.db             THE SHOP'S RECORDS
  real\backups\            verified backups: REAL_<date-time>_<reason>.db
  real\logs\operations.log backup/restore attempts (no shop records)
```

- **Data is never part of the code.** Nothing in `data\` is in the code ZIP or in git. Updating the app never
  replaces it.
- **Keep an off-PC copy.** Copy `data\real\backups\` to a pen drive regularly. A backup on the same disk does not
  survive a disk failure.

## 6. Updating the app to a new version

1. In the app: **Reports → Backup & restore → Create a backup now.**
2. Close the app.
3. Extract the new app version into a **new** folder.
4. Move the old `data\` folder into the new folder. Moving keeps the files exactly as they are.
5. If the new version changes the pinned packages, install from the new wheelhouse (§3, step 3).
6. Start the app. On the first open, a newer app version upgrades the database automatically (migrations) and
   writes a `…_pre-migration.db` backup first. An older app refuses a database created by a newer app version,
   with a clear message.

## 7. Recovery

| Problem | What to do |
|---|---|
| Preflight FAIL: package missing or wrong version | Re-run the offline install command (§3, step 3) |
| Preflight FAIL: Python too old | Install Python 3.12 from the installer; recreate `.venv` |
| Preflight FAIL: data folder not writable | Move the app folder somewhere you own, e.g. `C:\SmartDemand` instead of `C:\Program Files` |
| `.venv` broken (e.g. after moving folders) | Delete `.venv` and repeat §3, step 3. Your data in `data\` is not affected. |
| App says "Database problem … cannot be read" | Reports → Backup & restore → restore the latest backup. The damaged file is kept as `…_pre-restore-unverified.db`. |
| "The current database has an unfinished transaction" | Close all browser tabs of the app, close the command window, start again, then restore |
| Restore fails on Windows because the file is open elsewhere (e.g. DB Browser for SQLite) | Close the other program and try again. The current database is left untouched (⏳ not yet tested on Windows). |
| PC replaced or disk failed | Install on the new PC (§3), create the REAL database, then restore the newest backup from the pen drive (Reports → Backup & restore → "A backup file from this computer") |
| Need to undo a restore | Restore the `…_pre-restore.db` file named in the recovery guidance. Safety copies count as automatic backups, so only the newest 10 are kept; copy one elsewhere if you may need it later. |

More detail on backup and restore: [REPORTS_AND_RECOVERY.md](REPORTS_AND_RECOVERY.md).
