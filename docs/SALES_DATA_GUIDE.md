# Sales Data Guide

How sales are recorded, imported and exported in the Smart Demand Prediction & Optimization System.

## 1. The one rule: one source per item per month

For each item (variant) and calendar month, the app uses **exactly one** source:

| Source | Meaning | Month figure |
|---|---|---|
| **D** — Dated sales | individual sales with a date (e.g. from bills) | sum of all *active* dated sales in the month |
| **M** — Monthly total | one number typed in or imported for the whole month | that number |
| – | nothing recorded | no data (not the same as zero) |

Why: if March has daily bills adding up to 42 **and** someone also types "March = 40", adding
them would give 82 — double the truth. Choosing one of them silently would hide the conflict.
So the app **refuses** the second source and explains what is already there, for example:

> August 2026 for GP-BLU-05 already has 2 dated sale(s) totalling 7. That month is counted from
> dated sales, so a monthly total would double-count.

This rule is enforced twice: by the sales service (clear message) and by database triggers
(safety net if any other code path tried to write).

### Switching a month's source
* Dated sales → monthly total: **Corrections → Replace the whole month with one total**.
  The dated sales are *voided* (kept in history with the reason), then the total is saved.
* Monthly total → dated sales: **Corrections → Clear monthly total** (reason required), then
  enter dated sales. The old total stays in the audit trail.

## 2. Correcting mistakes (history is never erased)
* A dated sale is never edited or deleted. **Void** it (with a reason) or **Correct** it:
  correcting = void the old entry + save a new one, in a single all-or-nothing step.
* If the sale had reduced stock, voiding it adds the stock back with a stock entry.
* Monthly totals can be edited; the previous value is kept in the audit log.

## 3. Importing CSV or Excel files

**Accepted files:** `.csv` (UTF-8 or Windows/Excel encoding; comma, semicolon or tab separated)
and `.xlsx` (first sheet). Old `.xls` is not supported — use *Save As → .xlsx* or *CSV UTF-8*.
Limits: 5 MB, 50,000 rows. Download a template from the Import tab to start.

### Columns
| Import type | Required columns (any of these names, case-insensitive) | Optional |
|---|---|---|
| Dated sales | **sku** (item code, code, product code) · **date** (sale date, bill date, invoice date) · **quantity** (qty, units, quantity sold) | unit_price (price, rate) in ₹ |
| Monthly totals | **sku** · **month** (sales month, period) · **quantity** (qty, total) | — |

If your columns have other names, choose them under **Column mapping**. Extra columns are ignored.

### Accepted values
| Field | Accepted | Rejected |
|---|---|---|
| SKU | must exist in the catalogue (case-insensitive) | unknown or blank codes |
| Date | `2026-03-05`, `05-03-2026`, `05/03/2026`, `05.03.2026`, `05-Mar-2026`, real Excel dates | US month-first dates such as `08/31/2026`, impossible dates (`2026-02-30`), future dates, blanks |
| Month | `2026-03`, `03-2026`, `Mar-2026`, `March 2026`, a date (its month is used) | future months, `2026-13`, blanks |
| Quantity | whole numbers; `1,200`; `12.0` from Excel | decimals (`2.5`), text, negatives, blanks; `0` for a dated sale |
| Unit price | `10.50`, `₹1,250` | negatives, more than 2 decimals, text |

**Day-first dates:** `05/03/2026` is read as **5 March 2026** (Indian convention). Because
month-first files would be silently misread, a date that only makes sense month-first is rejected.
An ambiguous date such as `03/05/2026` is always read day-first (3 May), so convert month-first files to
`YYYY-MM-DD` before importing.

### What happens when you upload
1. **Read** — the file is read exactly as it is; every row keeps its spreadsheet row number.
2. **Preview** — every row is checked. Problems are listed with *row, column, reason and the value
   found*, and can be downloaded as a CSV report. Nothing is saved at this stage.
   * **Errors** block the import (e.g. unknown SKU, bad date, a month that already uses the other
     source, a month listed twice in a totals file).
   * **Warnings** need your confirmation (e.g. two identical sale lines, an identical sale already
     saved, a discontinued item, the current unfinished month, replacing a saved monthly total).
3. **Save** — only when there are no errors. The file is checked again against the latest data,
   then all rows are saved in one step. If anything fails part-way, **nothing** is saved.

### Duplicate files
The app stores a fingerprint (SHA-256) of every imported file. Importing the **same content
again is refused — even if the file was renamed**. A corrected file has different content and can
be imported. Monthly totals that already exist are only overwritten if you tick
**Replace existing monthly totals**; the old values are kept in the audit trail.

### Imported sales and stock
Imported sales never change current stock: they are past sales, already reflected in the last
stock count. Sales typed in on the **Enter sales** tab can reduce stock (tick the box).

### Where each row came from
Every saved row records its import number and the row number in the original file, shown in the
Corrections tab ("import row 14") and in exports ("import: aug.csv row 14").

## 4. Exports
**Export & history** offers CSV and Excel downloads of:
* **Monthly series** — one figure per item-month with its source mode (this is what forecasting
  will use);
* **Dated sales** and **Monthly totals** — the first columns match the import templates, so an
  exported file can be imported into another database unchanged (tested both ways).

Exported text that starts with `=`, `+`, `-` or `@` is prefixed with `'` so spreadsheet programs
do not run it as a formula.
