# Reports, audit history, backup and recovery (Phase 9)

## 1. Reports (Reports page → Reports tab)

Every report is built from the records saved in the active database (DEMO or REAL) when you open it.
Nothing is estimated or filled in for the report. A blank cell means the value was never computed.
For example, a method that could not be tested has no error figures, and the report shows those cells
blank rather than inventing them.

| Report | What it contains | Built from |
|---|---|---|
| Shop overview and inventory status | settings, item counts, every item's stock, on-order, safety stock, next-month forecast and status | catalogue + stock ledger + latest forecast (`dashboard_service`) |
| Historical sales summary | monthly totals split by source, per-item totals, item-month detail (choose the months) | `v_monthly_sales` (one source per item-month) |
| Three-month demand forecast | forecasts with ranges; **the method errors saved with the run** (MAE, RMSE, WAPE, bias, skill); warnings; explanations; run settings and input fingerprint | the saved forecast run |
| Purchase recommendations, budget and storage | budget, spend, GST, budget left; storage before, added and free; every line with recommendation and override | the saved plan (`v_recommendation_line`) |
| Unmet targets and constraint explanations | items that cannot reach their target, the shortfall, what blocked them; budget and storage checks; independent-validator result; accepted override violations | the saved plan + validator |
| Inventory adjustments and owner overrides | opening stock, adjustments, stock-count corrections, stock counts; the full override history including removed overrides | stock ledger, stock counts, audit history |
| Purchase-cost history | actual invoice cost per line, per item (average, lowest, highest, latest) and per supplier | purchase lines (cancelled orders listed but left out of totals) |
| SCL calculation report (on the SCL Methods Lab page) | inputs, formulas, substituted values, every step, iteration table rounded **and** full precision, answer, stopping criterion and reason | the result shown on the page |

**Downloads.** The whole report downloads as one Excel workbook: an *About* sheet with the shop, data
mode, time, app version, run and plan details and column definitions, then one sheet per table. Any single
table downloads as CSV. CSV files are UTF-8 with a byte-order mark so Excel shows ₹ and Tamil text correctly.

**Number rules:**

- **Money** is converted once from the stored paise to rupees with exactly two decimals. CSV and Excel
  therefore show the same value as the database.
- **Quantities** are whole units.
- **Forecasts and error figures** have 2 decimals.
- **Excel's precision limit.** Excel keeps about 15 significant digits. The SCL "full precision" CSV keeps
  every stored digit.

**What a number is.** Forecast, plan and stock tables say what each row is, for example FORECAST (estimate),
RECOMMENDATION (optimiser), OWNER OVERRIDE or ACTUAL STOCK. Estimated costs from the price list are labelled
as estimates.

**Safety of the files:**

- Text that starts with `=`, `+`, `-` or `@` is written with a leading `'`, so a spreadsheet cannot run it as
  a formula.
- Supplier phone numbers are not included in reports.
- The audit history shows them as "(hidden)".

The re-importable sales files (dated sales, monthly totals, monthly series) are on the **Sales data exports**
tab.

## 2. Audit history (Reports page → Audit history tab)

Every important change is recorded in the same transaction as the change itself. The history can only be
added to; the database refuses edits and deletions (triggers since schema version 1).

- **Search** finds a word in the item, action, reason or the changed values. *Type of change* filters by
  group:
  - edits;
  - sales and imports;
  - stock adjustments and counts;
  - purchases;
  - forecasts and plans;
  - owner overrides;
  - backups and restores.
  Dates limit the period. The newest entries are shown first, at most 500.
- **The "Change" column** shows `field: old → new` for edits and `field=value` for new or removed records.
  A phone change still appears as `phone: (hidden) → (hidden)`.
- **Download:** the shown entries as Excel or CSV.

## 3. Backups

Use **Reports → Backup & restore → Create a backup now**.

- **Destination.** The backup goes to the active mode's own folder, `data/demo/backups/` or
  `data/real/backups/`. The page shows the full path.
- **How it is made safely.** The copy is made with SQLite's online-backup API, so it is consistent even while
  the app is running. It is first written as `….db.partial` and checked (integrity and foreign keys). Only
  then is it renamed to `MODE_date-time_manual.db`. A failed or interrupted backup leaves no file that looks
  like a backup.
- **Messages.** On success the page names the file, its size, its folder and how many items and sales it
  contains. On failure it says *"Backup failed — nothing was saved"* and gives the reason.
- **Retention.** Manual backups are never deleted automatically. Automatic backups (pre-migration and
  pre-restore) keep the newest 10.

**Recommended routine for the shop:**

1. Make a backup every week, and before any large import.
2. Copy the `data/real/backups/` folder to a pen drive now and then. A backup on the same disk does not
   protect against a broken disk.

## 4. Restore — and how to undo it

Use **Reports → Backup & restore**. Choose a backup from the list, or upload a `.db` file (for example from
a pen drive).

1. **Check.** The file must be readable, pass SQLite's integrity and foreign-key checks, belong to the same
   mode (a DEMO backup can never replace REAL data, or the reverse), and not come from a newer app version.
   The page shows what the backup contains next to what the current database contains.
2. **Confirm.** Type `RESTORE` and tick *"I understand that newer entries will be replaced"*. The warning
   names the exact file.
3. **Safety copy.** The current database is backed up first as `…_pre-restore.db`. If it is too damaged to
   back up normally, it is kept as an exact file copy named `…_pre-restore-unverified.db`.
4. **Swap.** The backup is copied to a temporary file, checked again, and swapped in with one atomic file
   rename. If anything fails before the swap, the current database is untouched.
5. **After the restore:**
   - an older backup is upgraded through the normal migrations;
   - integrity is checked again;
   - a RESTORE entry is added to the history;
   - selections on the pages are cleared, because they may refer to records that no longer exist.

**To undo a restore,** restore the `…_pre-restore.db` file named in the recovery guidance shown after the
restore.

**Every backup and restore attempt** is also written to `data/<mode>/logs/operations.log`: time, action,
file name and result. The log never contains shop records. It survives restores, unlike the history inside
the database.

## 5. If the app says the database cannot be read

The page shows *"Database problem … Recovery: open Reports → Backup & restore"*.

1. Open **Reports → Backup & restore**. The restore part works even when the database itself is damaged.
2. Restore the most recent backup. The damaged file is kept byte for byte as `…_pre-restore-unverified.db`
   in case it is needed later.
3. Re-enter anything recorded after that backup.

If restore reports *"The current database has an unfinished transaction"*, another browser tab was writing
when the app stopped. Close every tab of the app, restart it with `start_app.bat`, and try again.

## 6. Protection against duplicate and partial changes

- **One transaction per change.** Every change runs in a single database transaction, together with its
  history entry. Either everything is saved or nothing is. Tests interrupt a purchase-plan save half-way and
  an import at its last step, and check that no partial records remain.
- **Double-clicks.** Forms send a one-time key with each submission: sales, stock, purchases, forecast runs
  and purchase plans. A double-click or browser retry returns the first result instead of saving a copy.
  The key is checked again inside the transaction, so two almost simultaneous requests still save once.
- **Duplicate imports.** Re-importing the same file content is refused, because each import's file
  fingerprint is stored.

## 7. Limitations (stated honestly)

- **No automatic schedule.** Backups are not made on a timer. The owner makes them; automatic backups happen
  only before migrations and restores.
- **No encryption.** Backups are plain SQLite files. Keep pen-drive copies somewhere safe.
- **Restore needs the database to be free.** It must not be open elsewhere: another app tab writing at that
  moment, or DB Browser for SQLite. On Windows a file that is open in another program cannot be replaced; the
  restore then fails and leaves the current database untouched.
- **Uploaded backups are kept.** Uploaded files stay in `backups/uploaded/` until the owner deletes them.
- **Reports are tables, not formatted documents.** They are Excel and CSV files. A printable PDF layout is
  not included.
