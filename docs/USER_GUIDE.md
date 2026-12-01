# User Guide

How to use the Smart Demand Prediction & Optimization System in a stationery shop: every page, and the main
workflows from setting up the shop to buying stock.

**Who this is for:** the shop owner or staff. No technical knowledge is needed. For installation, see
[README.md](../README.md) or [OFFLINE_SETUP.md](OFFLINE_SETUP.md).

**What the app does, in one sentence:** it keeps your sales, stock and supplier prices, estimates how much of each
item you will sell in the next three months, and suggests what to buy within your budget and shelf space. You
always make the final decision.

## Contents

1. [Starting the app](#1-starting-the-app)
2. [The screen: sidebar, data mode, appearance](#2-the-screen)
3. [First-time setup (workflow)](#3-first-time-setup-workflow)
4. [Dashboard](#4-dashboard)
5. [Sales Data](#5-sales-data)
6. [Predictions](#6-predictions)
7. [Stock Optimizer](#7-stock-optimizer)
8. [Shop Settings](#8-shop-settings)
9. [Reports](#9-reports)
10. [SCL Methods Lab](#10-scl-methods-lab)
11. [Monthly routine (workflow)](#11-monthly-routine-workflow)
12. [Messages you may see and what to do](#12-messages-you-may-see)
13. [Good habits and limits](#13-good-habits-and-limits)

## 1. Starting the app

1. Double-click `scripts\start_app.bat` in the project folder. It first runs the start-up checks (preflight).
2. If a check says **FAIL**, read the message: it says what to install or fix. Then try again.
3. The app opens in your web browser at **http://localhost:8501**. If it does not open, type that address
   yourself.
4. The app works **without internet** and is reachable only from this PC.
5. To close the app, close the black command window.

## 2. The screen

**Sidebar (left):**

- **Pages, in three groups:**
  - **Shop** — Dashboard, Sales Data, Predictions, Stock Optimizer, Reports;
  - **Setup** — Shop Settings;
  - **Learning** — SCL Methods Lab.
- **Data mode:**
  - **DEMO (practice data)** is the yellow box: a practice database where you can try anything.
  - **REAL shop data** is the green box: your shop's own records.
- **Appearance:** Dark or Light theme, and four text sizes (Small, Normal, Large, Extra large).

**On every shop page,** a badge under the title repeats the mode: orange **DEMO — practice data** or green **REAL
shop data**. The two databases are separate files and are never mixed.

**Switching mode:**

1. Click **Switch to REAL shop data…** (or back to DEMO).
2. Tick **Yes, use …** and press **Switch**. **Cancel** leaves everything as it was.
3. After a switch, choices you made on the pages (selected plan, item and so on) are cleared, because they belong
   to the other database.

**The first time you switch to REAL,** the page says "No real-shop database exists yet". Tick "I want to create an
empty database for my real shop records" and press **Create real-shop database**. Nothing is created without this
step.

**"What the numbers on this page are"** (an expander on several pages) explains the kinds of numbers. They are
told apart by a symbol and words, never by colour alone:

| Symbol | Kind of number |
|---|---|
| ● | actual dated sales |
| ■ | your monthly total |
| ◆ | forecast, an estimate |
| ▲ | recommendation |
| ◇ | owner estimate: price-list cost, safety stock, storage size |

On the Stock Optimizer, **✎** marks your override.

## 3. First-time setup (workflow)

**Try it first.** Use DEMO mode and press **Load sample shop into DEMO** on the Dashboard. This fills the practice
database with 11 items, 12 months of sales and 3 suppliers, runs a forecast and makes a purchase plan.

For your real shop, switch to **REAL**, create the database, then:

1. **Shop Settings → Shop settings:**
   - shop name;
   - total storage capacity in litres (an estimate is fine);
   - review period (how many months between purchase decisions, usually 1);
   - default purchase budget in ₹.
2. **Shop Settings → Products & variants:**
   - add a **category** (e.g. Notebooks);
   - add a **product** (e.g. Long notebook);
   - add each **variant** you sell and buy (e.g. 172 pages, ruled), with:
     - **SKU**: a unique code, e.g. NB-172-RL;
     - **storage per unit** in litres = length × width × height in cm ÷ 1000;
     - **safety stock**: the minimum you always want on the shelf;
     - **opening stock**: what is on the shelf today.
3. **Shop Settings → Suppliers & prices:**
   - add suppliers;
   - for each item, record the supplier's **unit price**, **GST %** as on the invoice, whether the price
     **already includes GST**, **pack size**, **minimum order** (in packs), **lead time** (days until delivery)
     and whether the supplier currently has stock;
   - mark one supplier as **preferred** if you like.
4. **Sales Data:** enter or import past sales. Up to the last 12 complete months are used.
5. **Predictions → Run forecast now.**
6. **Stock Optimizer → Create purchase plan.**
7. **Reports → Backup & restore → Create a backup now.**

## 4. Dashboard

A quick overview. Nothing on this page changes data.

**Tiles:**

- **Active items** (paused and discontinued items are not counted);
- **Need attention**;
- **Latest forecast** (with how many items were tested, untested or without data);
- **Latest purchase plan** (with spend against budget).

**Items needing attention** lists items that are:

- **out of stock** — stock is 0 or less;
- **below safety stock** — stock + on order is less than the safety stock;
- likely to **run short** — stock + on order is less than the forecast for the first forecast month + safety stock.

  The page calls it "next month". It is the first month of the latest forecast run, which is the current
  (unfinished) calendar month when the forecast is up to date (see CHANGELOG "Known issues", UI-01).

Each row has a **Why**. These are early warnings; the Stock Optimizer decides what to buy.

**Warnings at the top:**

- **The forecast is out of date** because a new month has begun → run the forecast again.
- **The latest plan was made from an older forecast** → create a new plan before buying.

**Charts:**

- **Units sold per month:** all items together, bars split into dated sales and monthly totals.
- **Sales history and forecast for one item:** choose an item. Bars show past months. A dashed line with ◆ shows
  the next 3 months; the shaded band shows how wrong this method was on past months.

**Stock status of all active items:** a searchable table with Status and Category filters and **Download these
rows (CSV)**.

**Data-quality notes from the forecast:** each note has an Issue, *What to do* and Details. Warnings mean a
forecast is less reliable; they do not stop anything.

## 5. Sales Data

**The one rule:** for each item and month the app uses **either** your dated sales (D) **or** one monthly total
(M), never both. Adding both would count the same sales twice, so the app refuses the second one and explains
why. More detail: [SALES_DATA_GUIDE.md](SALES_DATA_GUIDE.md).

### Monthly overview tab

- **Cells:** each cell shows a month's quantity and its source, e.g. "65 M" or "79 D". A dash (–) means nothing was
  recorded.
- **Filters:** search for an item, and choose how many months to show.
- **Chart:** a per-item chart below the table.

### Enter sales tab

| Form | Fields | Notes |
|---|---|---|
| **Dated sale** (left) | item, date (today or earlier), quantity, optional selling price | **Also reduce current stock** is ticked by default: keep it for sales happening now; untick it for old sales typed in later. |
| **Monthly total** (right) | item, month, total | If that month already has dated sales, the page says so and does not offer the form. |

### Corrections tab

Choose the item and month:

- **The month has dated sales:**
  - **Save correction** (a reason is required): the old sale is voided and a corrected one saved, in one step.
  - **Void this sale:** type a reason and tick the confirmation first. A voided sale stays in history but no
    longer counts. If it had reduced stock, the stock is added back.
  - **Replace the whole month with one total:** voids all that month's dated sales (tick to confirm, give a reason)
    and saves the total.
- **The month has a monthly total:** **Clear monthly total** (reason + tick). Dated sales can then be entered for
  that month.

History is never erased; every correction is in the audit history.

### Import tab

1. **Choose the file type:** *Dated sales* (one row per sale) or *Monthly totals* (one row per item per month).
2. **Optional: start from a template.** Download the CSV or Excel template.
3. **Upload** a `.csv` or `.xlsx` file, at most 5 MB. **Only the first sheet** of an Excel file is read. If the
   columns are not found and the workbook has other sheets, the message names them.
4. **Check the column mapping** if your headings are different. Common names such as "qty" or "bill date" are
   recognised automatically.
5. **Read the preview.** Nothing is saved yet.
   - **Errors** (red) block the import: unknown SKU, impossible or future date, decimal or negative quantity, a
     month that already uses the other source. Fix the file and upload it again. **Download problem report
     (CSV)** lists row, column, problem and value.
   - **Warnings** need your tick before saving: e.g. two identical sale lines, a discontinued item, or (for
     monthly totals) the current unfinished month.
6. **Save.** Press **Save N rows**. Everything is saved, or nothing.

**Dates:** `05/03/2026` means **5 March 2026** (day first, the Indian convention).

- A date that only makes sense month-first, such as `08/31/2026`, is refused.
- An ambiguous date such as `03/05/2026` is **always** read day-first, as 3 May.

If your file comes from software that writes month-first dates, change the column to the `2026-03-05` format
before importing.

**Duplicates:**

- The same file content cannot be imported twice, even if renamed.
- Existing monthly totals are replaced only if you tick **Replace existing monthly totals for the same months**.
  The old values stay in the history.

**Stock:** imported sales do not change current stock. They are past sales, already reflected in your last stock
count.

### Export & history tab

- **Downloads:** CSV or Excel of the monthly series (what forecasting uses), dated sales and monthly totals. The
  first columns match the import templates, so a file can be imported again.
- **Import history:** a list of past imports.

## 6. Predictions

**Run forecast now.** Forecasts every active or paused item for the current month and the next two, using up to
the last 12 complete months. You can add a note.

- The current month is never used as history, because it is not finished.

**Optional: choose a method manually.** Use the expander to choose a method for one item, with a reason. The run
says "Chosen by MANUAL" and notes what the automatic rule would have picked.

**Results table:**

- one row per item: status, method, past error (MAE in units), number of warnings;
- the three ◆ months, with a range in brackets when one can be justified.

**Statuses:**

| Status | Meaning |
|---|---|
| **Tested on past months** | Each method was tried on past months it had not seen. The one that missed least was chosen. |
| **Untested (short history)** | Fewer than 6 months. A simple rule is used (3-month average, or the average). No accuracy is claimed and no range is shown. |
| **No data** | No complete month of sales is recorded. |

**Details for item:**

- the explanation in words;
- warnings with *What to do*;
- a chart drawn from the exact history saved with the run;
- the saved history table (with months assumed zero marked);
- the methods table: MAE, RMSE, bias, WAPE, skill compared with "last month repeated".

**Re-check this forecast from its saved data.** Recalculates the forecast and should say "identical result".

**How to read a forecast.** "66 per month, range 57–101" means:

- the method expects about 66;
- forecasts made this way on this item's own past missed by between −9 and +34 in 80 % of past cases;
- it is **not** a guarantee.

Read more: [FORECASTING.md](FORECASTING.md).

## 7. Stock Optimizer

### Creating a plan

Fill in the plan settings (for this plan only; your saved settings do not change):

- budget (₹);
- storage capacity (litres);
- review period (months);
- **Include GST in the budget** (usually yes);
- **Cost basis:** *Estimated (price list)*, or *Last actual purchase price*, which uses what you actually paid
  last time. When there was no purchase, the price list is used and the line says so.

Press **Create purchase plan**. The plan uses the latest forecast.

### Reading a plan

**Tiles:**

- spend (after overrides) against budget;
- storage used / free in litres;
- items with unmet need.

**Table (one row per item):**

| Column | Meaning |
|---|---|
| Urgency | CRITICAL — could fall below safety stock before delivery · HIGH — could sell out before the next order · NORMAL · NONE |
| Target | forecast demand until the next order arrives + safety stock |
| Available | stock + on order |
| Need | what is missing |
| **▲ Recommended packs** | what the app suggests (never changed afterwards) |
| **✎ Owner override** | your decision, if you made one |
| Qty to buy, Cost | after any override |
| Cost source | where the price came from |
| Result | in words |

**Chart:** the bar is the units bought, and the tick is the units needed. A bar shorter than its tick means the
need is not fully met.

**"Why N item(s) cannot reach their target"** explains each shortfall:

- budget ran out;
- storage ran out;
- the minimum order does not fit;
- no available supplier;
- the item is paused.

**How the app decides.** Money and space are handed out in three rounds, most urgent items first:

1. prevent falling below safety stock before delivery;
2. prevent selling out before the next order;
3. rebuild the safety buffer.

Only whole packs are bought, and never fewer than the supplier's minimum order. This is a sensible priority rule,
**not a guaranteed best plan**. Read more: [PURCHASE_PLANNING.md](PURCHASE_PLANNING.md).

### Overriding a line

1. Choose the item.
2. Enter your number of **packs** and a **reason** (required).
3. Press **Save override**.

**When an override breaks a limit:**

| Limit broken | What happens |
|---|---|
| Budget, storage or minimum order | Refused unless you tick "I accept that this may break…". The accepted problem is then shown in red on the plan. |
| No available supplier, or a paused or discontinued item | Always refused. |

**Remove override** brings back the recommendation.

### Finishing a plan

- **Finalise plan:** tick "I have checked plan #…" first.
- **Discard plan:** tick its confirmation first.

Both are permanent: the plan can no longer be changed.

**The app never orders anything.** Record what you actually buy under Shop Settings → Purchases.

## 8. Shop Settings

### Products & variants

- **Search and filter:** search by product, variant, SKU or category; filter by availability.
- **Table:** shows stock, safety stock, on order, the best usable supplier, pack size and estimated cost.
- **Add:** a category, a product or a variant.
- **Edit a variant:** SKU, label, unit, storage per unit, safety stock.
- **Availability:**
  - **Active**;
  - **Temporarily Unavailable** — not bought, still forecast;
  - **Discontinued** — not forecast or bought; needs a confirmation tick.

  A reason is required except when making an item Active.
- **Remove this variant:** possible only if the item has no sales, stock or purchase records (type the SKU to
  confirm). Otherwise discontinue it; the history is kept.

### Suppliers & prices

- **Suppliers:** search, add, **Deactivate** (with a reason) or reactivate. A supplier with price entries or
  purchases cannot be deleted, only deactivated.
- **Price list (estimates):** choose an item to see each supplier's price, price basis, GST, unit cost including
  GST, pack size, minimum order, lead time, whether the supplier has stock, whether the price is usable, and the
  preferred mark.
- **Add or update a price:** the same supplier replaces its earlier price.
- **Remove a price-list entry:** tick to confirm first.

### Stock

- **Item tiles:** current stock, safety stock, on order.
- **Manual adjustment:** + or − with a **reason** (e.g. "3 damaged by water"). Stock cannot be made negative.
- **Physical stock count:** enter what is on the shelf. If it differs from the records, give a reason. The
  difference is recorded as a correction, as of the count date.
- **Stock history (ledger):** every change with a running balance. Entries are never edited; mistakes are fixed
  with a new adjustment.
- **Cost:** the estimate from the price list compared with the **actual** prices paid.

### Purchases

**Record a purchase (actual invoice costs):**

1. Choose the supplier and the order date.
2. Add lines: SKU, quantity, unit cost excluding GST, GST %.
3. Add notes such as the invoice number.

Pack-size or minimum-order differences are warned about, but your actual quantity is recorded.

**Purchases table:** search and filter by status or supplier.

**For an open order:**

- **Mark received (adds stock):** tick to confirm. This cannot be undone; fix mistakes with a stock adjustment.
- **Cancel order:** reason + tick.

### Shop settings

Shop name, storage capacity, review period, default budget.

## 9. Reports

### Reports tab

Choose one of the seven reports:

- shop overview and inventory status;
- historical sales summary (choose the months);
- three-month demand forecast (choose the run);
- purchase recommendations, budget and storage (choose the plan);
- unmet targets and constraint explanations;
- inventory adjustments and owner overrides (optional dates);
- purchase-cost history (optional dates).

**Downloads:** **Download whole report (Excel)** gives a workbook with an *About* sheet. Any single table can be
downloaded as CSV.

**What the figures are:** every figure is read from the saved records. Nothing is estimated for the report, and a
blank cell means the value was never computed.

### Sales data exports tab

Re-importable sales files.

### Audit history tab

- **Search:** by text (SKU, supplier, reason, value), by type of change, and by dates.
- **Display:** newest first, at most 500 entries. Phone numbers are shown as "(hidden)".
- **Download:** the shown entries as Excel or CSV.
- The history can never be edited or deleted.

### Backup & restore tab

- **Create a backup now.**
  - The copy goes to `data\demo\backups\` or `data\real\backups\`, depending on the mode.
  - It is checked before it gets its final name. The message names the file, its size and what it contains.
- **Restore** — choose a backup from the list or upload a `.db` file, e.g. from a pen drive:
  1. The file is checked: readable, not damaged, same mode, not from a newer app version.
  2. A table compares the backup with the current database.
  3. Type **RESTORE** and tick the box.
  4. The current database is copied first, as `…_pre-restore.db`. **To undo a restore,** restore that file.

  Safety copies count as automatic backups, and only the newest 10 automatic backups are kept. If you may need a
  safety copy later, copy it to another folder.
- **If the app says the database cannot be read,** open this tab and restore the latest backup. It works even then.

Full guide: [REPORTS_AND_RECOVERY.md](REPORTS_AND_RECOVERY.md).

## 10. SCL Methods Lab

A **learning page** for numerical methods. It never reads or changes shop data.

1. **Choose a topic:**
   - Linear systems: Jacobi, Gauss-Seidel;
   - Eigenvalues: Jacobi rotation, Power, Inverse power;
   - Interpolation: Newton forward, Newton backward, divided differences.
2. **Choose a mode:**
   - **Quick** — status, answer, warnings, stopping criterion;
   - **Guided** — adds the formula, the substituted values, every iteration and the convergence check.
3. **Edit the worked example** that is filled in, and press **Calculate**. **Load the worked example again**
   resets the inputs.

**Typing matrices:** one row per line, or rows separated by `;`, with numbers separated by spaces. Example:
`4 1 2; 3 5 1; 1 1 3`. The largest size is 10 × 10.

**When an answer is shown:** only when the method converged (or finished, for interpolation). DIVERGED and
NOT_CONVERGED give no answer. In Guided mode they still show the iteration table, so you can see why.

**Download calculation report (Excel)** gives the inputs, steps, table (rounded and full precision) and answer.

Formulas and limits: [SCL_METHODS_LAB.md](SCL_METHODS_LAB.md).

## 11. Monthly routine (workflow)

**At the start of each month:**

1. **Sales Data:** make sure last month's sales are complete, typed in or imported.
2. **Shop Settings → Stock:** do a physical count of a few items, or all of them, and correct any differences with
   a reason.
3. **Shop Settings → Purchases:** mark arrived orders as received; cancel orders that will not come.
4. **Shop Settings → Suppliers & prices:** update prices and "supplier has stock".
5. **Predictions → Run forecast now.** Read the warnings for important items.
6. **Stock Optimizer → Create purchase plan.**
   - Read "Why … cannot reach their target".
   - Override where you know better, and give a reason (e.g. a school order is coming).
   - Finalise the plan.
7. **Order from your suppliers,** then record the purchases (Shop Settings → Purchases).
8. **Reports → Backup & restore → Create a backup now.** Copy the `data\real\backups\` folder to a pen drive now
   and then.

## 12. Messages you may see

| Message | Meaning and what to do |
|---|---|
| "… already has N dated sale(s) … a monthly total would double-count" | That month is counted from dated sales. To use a total instead: Corrections → Replace the whole month. |
| "required column not found. Accepted names: …" | Rename the column in the file, or choose it under Column mapping. For Excel, put the table on the first sheet. |
| "this exact file content was already imported on …" | The file is a duplicate. A corrected file (different content) can be imported. |
| "Untested (short history)" | Fewer than 6 months of sales. The forecast is a simple average; give it less weight. |
| "Unusual month(s): …" | One month was much higher or lower than usual (e.g. school reopening). It is kept; think about whether it will repeat. |
| "Cannot buy: no available offer from an active supplier" | Add a price for the item, or mark the supplier as having stock or active again. |
| "Override would break plan limits … Tick 'accept'" | Your quantity breaks the budget, storage or minimum order. Tick only if you really mean it. |
| "plan is finalised; overrides are only allowed on a draft" | Create a new plan to change quantities. |
| "Database problem … Recovery: open Reports → Backup & restore" | Restore the latest backup. The damaged file is kept as `…_pre-restore-unverified.db`. |
| "The current database has an unfinished transaction" | Close every browser tab of the app, restart it with `start_app.bat`, and try again. |

## 13. Good habits and limits

**Good habits:**

- **Back up** every week and before large imports. Keep a copy off the PC.
- **Keep safety stock, lead times and litres per unit realistic.** The plan is only as good as these.

**Limits to keep in mind:**

- **Forecasts use only past sales.** School calendars, promotions, a new competitor or a past stockout are not
  known to the app; your knowledge matters.
- **No yearly seasons.** With 12 months, yearly seasons cannot be learned. Busy months appear as warnings and as
  wide ranges.
- **The purchase plan follows a priority rule.** It never breaks your limits, but it is not guaranteed to be the
  best possible plan. Use overrides when you know better.
- **One user at a time,** on this PC.
