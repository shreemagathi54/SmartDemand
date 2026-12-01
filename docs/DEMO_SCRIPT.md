# Demonstration Script

A reproducible demonstration of the Smart Demand Prediction & Optimization System for a viva or review. It takes
about 25–30 minutes. Everything runs in **DEMO** mode on synthetic sample data; the REAL database is never touched.

> **Status.** The named demo scenarios and the two-build checksum test planned in ACCEPTANCE_CRITERIA P13 are
> **not built yet**. This script uses the existing sample shop (`smartshop/demo/sample_shop.py`) and changes made
> through the pages. The scenarios below are steps done by hand on the page, not saved scenario files.

## 0. Why some numbers depend on the date

The sample shop is deterministic: it uses a fixed random seed (2026). Its 12 months of history always end with the
last complete month before **today**, and the June school-reopening spike falls at a different position
depending on the current month. So:

- **Behaviours** marked ★ below are the same on any date (they come from how the sample items are defined).
- **Figures** marked ◇ were observed on **2026-10-14**, Python 3.12.13, by running the same services the pages use.
  On another month they will differ. The same date always gives the same figures.

## 1. Setup (before the audience arrives)

1. Install as in [README.md](../README.md) (or offline: [OFFLINE_SETUP.md](OFFLINE_SETUP.md)).
2. Run the checks:
   ```bat
   .venv\Scripts\python scripts\preflight.py
   .venv\Scripts\python -m pytest -q
   ```
   Expected: `Overall: PASS`, and all tests passed. See [TESTING.md](TESTING.md) for the recorded count.
3. **Start from an empty DEMO database.** Move the file `data\demo\shop_demo.db` to another folder, or rename it
   (keep it if you want it later). The app recreates an empty DEMO database on start. Never touch `data\real\`.
4. Start the app: double-click `scripts\start_app.bat` (or `python -m streamlit run app/main.py`). Open
   http://localhost:8501.
5. Optional: sidebar → Appearance → Light theme and Large text, for a projector.

**Have ready:**

- `tests/fixtures/sales/transactions_malformed.csv`, a file with deliberate errors;
- a pen drive or a folder for the backup step.

## 2. Script

| # | Page / action | What to say (why) | Expected outcome |
|---|---|---|---|
| 1 | Point at the sidebar and page badge | "Practice and real data are separate files; the file itself records its mode." | ★ Orange **DEMO — practice data** badge; sidebar "DEMO (practice data)" |
| 2 | Dashboard → **Load sample shop into DEMO** | "Built through the same services as typed data, so the same validation applies." | ★ "Sample shop loaded … 11 items"; ◇ 59 dated sales, 116 monthly totals, forecast #1, plan #1 |
| 3 | Read the tiles | | ★ Active items **10** (GL-40 is Temporarily Unavailable); ◇ Need attention **6**; Latest forecast #1; plan #1 · Draft |
| 4 | Items needing attention | "Early warnings; the optimiser decides what to buy." | ★ **BP-BLU-07 Out of stock** first (opening stock 0); ◇ GP-BLU-05 below safety stock; CR-24, FL-A4-CL, NB-172-RL, PC-HB-10 may run short |
| 5 | Sales Data → Monthly overview | "D = summed dated sales, M = owner's monthly total — never both for one month." | ★ GP-BLU-05, GP-BLK-05 and BP-BLU-07 show **D** for the last 2 months, **M** before |
| 6 | Enter sales → Monthly total for **GP-BLU-05**, last month | "Double counting is refused, here and by the database itself." | ★ Warning: the month is counted from dated sales (◇ 13 sales = 102); no total can be added |
| 7 | Import → Dated sales → upload `transactions_malformed.csv` | "Every row checked; nothing saved until every error is fixed." | ★ **11 errors** with row numbers: unknown SKU, 2026-02-30, 'two', 2.5, negative, 0, blank SKU, missing date, a future date, a month-first date 08/31/2026, price 'abc'; 2 valid rows; Save disabled; "Nothing has been saved." |
| 8 | Predictions → **Run forecast now** | "Each method is tested on past months it did not see; the least wrong one is chosen." | ★ "Forecast run #2 saved …" |
| 9 | Details for **NB-172-RL** | Explain MAE, the method table, the outlier warning. | ◇ Method MEAN, past MAE ≈ 11.0, OUTLIERS warning for the June spike, forecast ≈ 59.8/month with a past-error range |
| 10 | Details for **FL-A4-CL** | "Only 2 months: no fair test is possible, so no accuracy is claimed." | ★ **Untested (short history)**, no range, INSUFFICIENT_HISTORY |
| 11 | Details for **WC-12** | "Sells only now and then." | ★ INTERMITTENT warning |
| 12 | "Re-check this forecast from its saved data" | "Saved runs are reproducible even if sales change later." | ★ "identical result" |
| 13 | Stock Optimizer → Create plan with defaults (₹8,000, 60 L) | "Three passes: protect, cover, buffer; whole packs; every limit re-checked independently." | ◇ Spend ₹3,647.64 of ₹8,000; storage 18.4 of 20.1 L free used; 3 items with unmet need |
| 14 | "Why … cannot reach their target" | | ★ **CR-24**: no available offer (it has no supplier); ★ **GL-40**: Temporarily Unavailable; ◇ **NB-172-RL**: partly bought — storage ran out (PARTIAL_STORAGE, 36 units) |
| 15 | **Scenario "Tight budget"**: new plan with budget **1500** | "Money goes to the most urgent items first." | ◇ Spend ₹1,469.10; BP-BLU-07 and GP-BLU-05 PARTIAL_BUDGET; NB-172-RL and PC-HB-10 NONE_BUDGET; FL-A4-CL still full |
| 16 | **Scenario "Storage nearly full"**: new plan with capacity **45** L | "Space is a separate limit from money." | ◇ Only ≈ 5.1 L free; NB-172-RL NONE_STORAGE (0.4 L per notebook); small items still bought |
| 17 | **Scenario "Supplier unavailable"**: Shop Settings → Suppliers & prices → GP-BLU-05 → untick "Supplier currently has stock" → Save; then a new plan with defaults | "The plan never buys from an unavailable offer." | ★ GP-BLU-05 → NO_SUPPLIER. **Undo:** tick the box again and save. |
| 18 | On a draft plan: override **PC-HB-10** to 0 packs, reason "Enough at home" | "The original line is never changed; the owner's decision sits beside it with a reason." | ★ ✎ column shows 0; ▲ keeps the recommendation; the override is in Reports → Audit history |
| 19 | Try an override far above budget without ticking "accept" | | ★ Refused, naming the broken limit |
| 20 | Tick "I have checked plan #…" → **Finalise** | | ★ "Plan #… finalised." The override form disappears ("can no longer be changed") |
| 21 | Reports → Plan report → **Download whole report (Excel)** | "Every value is read from the saved records; nothing is estimated for the report." | ★ Workbook with About, Budget and storage, Plan lines; spend equals the Stock Optimizer page |
| 22 | Reports → Backup & restore → **Create a backup now** | "Verified before it gets its final name." | ★ "Backup saved and verified: DEMO_…_manual.db …" |
| 23 | Make any change (e.g. a stock adjustment −1 "Demo"), then restore the backup (type RESTORE, tick) | "A safety copy is made first, so a restore can be undone." | ★ "Restored from …"; guidance names the `…_pre-restore.db` safety copy; the adjustment is gone |
| 24 | SCL Methods Lab → Linear systems → Jacobi → Guided → Calculate | "A learning tool: never feeds shop decisions." | ★ CONVERGED (0.5000, 1.0000, 0.5000); ρ(T) shown; iteration table |
| 25 | Change A to `1 2` / `3 1`, b `3 4`, x0 `0 0` | "When ρ(T) ≥ 1, no answer is shown." | ★ DIVERGED, ρ(T) = 2.4495 warning, no answer |
| 26 | Gauss-Seidel on the example | | ★ Same answer in fewer iterations (8 vs 32 at tolerance 10⁻⁴) |
| 27 | Eigenvalues → Power method, then A = `3 0` / `0 -3` | | ★ Example converges to λ = 3; the ±3 matrix gives NOT_CONVERGED with an explanation |
| 28 | Interpolation → Newton forward with x `1 2 4 5` | "Equal spacing is required; the app says which method to use instead." | ★ FAILED naming the uneven gap, suggesting divided differences |
| 29 | Download calculation report (Excel) | | ★ 7 sheets including the full-precision table |

The ◇ figures in steps 13–17 were produced by `smartshop.services.recommendation_service` with the sample shop
loaded on 2026-10-14. The page calls exactly these functions.

## 3. Final checklist

| Check | Done |
|---|---|
| Preflight PASS and the full test suite passed on the demo PC before the session | ☐ |
| Started from an empty DEMO database; REAL folder untouched | ☐ |
| Mode badge pointed out | ☐ |
| Double counting refused (step 6) and import errors shown (step 7) | ☐ |
| Forecast explanation, MAE and an untested item shown (steps 9–10) | ☐ |
| Plan with unmet-need reasons, at least one scenario, an override and finalise (steps 13–20) | ☐ |
| A report opened in Excel (step 21) | ☐ |
| Backup and restore with safety copy (steps 22–23) | ☐ |
| SCL: convergence, divergence and a refused input shown (steps 24–28) | ☐ |
| Stated limitations: synthetic data only; no accuracy claim for a real shop; planner is not optimal; no seasonality | ☐ |
| After the demo: the supplier offer from step 17 re-ticked (or the DEMO database deleted) | ☐ |

## 4. What not to claim during the demo

- **Not** "the forecasts are X % accurate" for a real shop. Only synthetic data has been used.
- **Not** "the plan is optimal". It is a priority rule, measured at 394 of 500 small plans equal to exhaustive
  search.
- **Not** "it saves money" or "it prevents stockouts". No real-world trial has been done.
