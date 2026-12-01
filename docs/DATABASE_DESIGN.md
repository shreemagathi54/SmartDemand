# Database Design (schema version 7)

The SQLite database behind the Smart Demand Prediction & Optimization System: tables, relationships,
keys, constraints, views and migrations.

- **Source of truth:** `smartshop/db/migrations/0001_core.sql` … `0007_submission_keys.sql`.
- **Two tests keep this document honest** (`tests/unit/db/test_schema_doc.py`):
  - §4 must list every table and view, and nothing else;
  - §9 must equal the column listing generated from a real database by `python scripts/schema_doc.py --write`.

> This file was called `docs/DATABASE_SCHEMA.md` until Phase 11. Comment lines inside the released migration
> files still use the old name. Those files are never edited, because their checksums are verified on every
> start (§8).

## 1. Design goals (first principles)

| Goal | Consequence in the design |
|---|---|
| A record must never silently change its meaning | Every important change is written to an append-only `audit_log`. Ledgers, sales, forecasts and plan lines cannot be edited, only corrected by new records. |
| Numbers must add up exactly | Money is integer **paise**. GST is integer **basis points** (18 % = 1800). There is no floating-point currency anywhere. |
| Derived figures must never disagree with their inputs | Current stock, the monthly sales series, quantities on order and plan costs are **views**, computed when read. They are never stored. |
| Bad data should be impossible, not just unlikely | `STRICT` tables (type-checked), `CHECK`, `UNIQUE`, foreign keys and triggers enforce the rules in the database itself, even if a program bug or a manual SQL session bypasses the services. |
| Practice data must never mix with shop data | DEMO and REAL are separate files. The file records its own mode in `app_meta`, and the app refuses to open a file of the other mode (D-004). |

## 2. Conventions

| Convention | Reason |
|---|---|
| `STRICT` tables | Plain SQLite would store `'abc'` in an INTEGER column without complaint; STRICT rejects it (D-023). Needs SQLite ≥ 3.37 (checked by preflight). |
| Surrogate keys: `id INTEGER PRIMARY KEY` | Short and stable. Natural keys such as the SKU can be corrected without breaking references. Natural uniqueness is still enforced with `UNIQUE` (for example `variant.sku`). `AUTOINCREMENT` is not used, so after a deletion SQLite may re-use the highest id. Deletion is allowed only for records without history. |
| Money = INTEGER paise | Exact sums; no floating-point drift in budget checks (D-002). |
| GST = INTEGER basis points | GST-inclusive amount = `(amount × (10000 + bp) + 5000) / 10000`, which is integer half-up rounding. |
| Dates `YYYY-MM-DD`, months `YYYY-MM` | They sort correctly as text. They are validated with `date(x) IS x`, which rejects impossible dates such as `2026-02-30`. |
| Timestamps UTC `…Z` | Unambiguous. Converted to local time only for display. |
| `ON DELETE RESTRICT` by default | Nothing disappears implicitly. Only regenerable forecast details cascade with their run (D-025). |
| Variants are explicit | Everything that is sold, stocked, bought, priced, forecast or stored refers to `variant.id` (D-014). |

## 3. Entity–relationship diagram

```mermaid
erDiagram
    category ||--o{ product : groups
    product ||--o{ variant : "has variants"
    supplier ||--o{ supplier_offer : quotes
    variant ||--o{ supplier_offer : "priced by"
    variant ||--o{ sales_transaction : "sold as (dated)"
    variant ||--o{ monthly_sales_total : "sold as (monthly)"
    import_batch |o--o{ sales_transaction : "imported in"
    import_batch |o--o{ monthly_sales_total : "imported in"
    variant ||--o{ stock_movement : "stock ledger"
    variant ||--o{ stock_count : "counted"
    supplier ||--o{ purchase : "ordered from"
    purchase ||--|{ purchase_line : contains
    variant ||--o{ purchase_line : "bought"
    sales_transaction |o--o| stock_movement : "may move stock"
    purchase_line |o--o| stock_movement : "receipt"
    stock_count |o--o| stock_movement : "reconciliation"
    forecast_run ||--o{ forecast_variant : "per item"
    forecast_run ||--o{ forecast_input : "series snapshot"
    forecast_run ||--o{ forecast_evaluation : "method scores"
    forecast_run ||--o{ forecast_result : "forecast months"
    forecast_run ||--o{ recommendation_run : "used by"
    recommendation_run ||--o{ recommendation_line : "plan lines"
    recommendation_line ||--o| recommendation_override : "owner decision"
    recommendation_line |o--o{ purchase_line : "traceability link"
```

Figure 1 — Entity–relationship diagram (crow's-foot notation: `||` exactly one, `o|` zero or one, `o{` zero or
more, `|{` one or more).

`app_meta`, `schema_migration`, `shop_settings` (one row) and `audit_log` stand alone. `audit_log` refers to any
entity by name and id. It deliberately has no foreign key, so the history survives even when a record is
removed.

Plain-text version, for viewers that do not render Mermaid:

```
category 1─* product 1─* variant ─┬─* supplier_offer *─1 supplier
                                  ├─* sales_transaction *─0..1 import_batch
                                  ├─* monthly_sales_total *─0..1 import_batch
                                  ├─* stock_movement ──0..1 sales_transaction | purchase_line | stock_count
                                  ├─* stock_count  (physical counts; difference -> RECONCILIATION movement)
                                  ├─* purchase_line *─1 purchase *─1 supplier
                                  ├─* forecast_variant / forecast_input / forecast_evaluation / forecast_result *─1 forecast_run
                                  └─* recommendation_line *─1 recommendation_run *─1 forecast_run
                                        └─0..1 recommendation_override
purchase_line ─0..1 recommendation_line      (traceability: "bought because recommended")
app_meta · schema_migration · shop_settings (1 row) · audit_log (append-only)
```

## 4. Tables

### Metadata and settings
| Table | Purpose | Key rules |
|---|---|---|
| `app_meta` | key/value facts about this file: `mode`, `created_by_version`, `created_at` | `mode` ∈ DEMO/REAL/TEST, written once; UPDATE/DELETE of `mode` blocked by trigger |
| `schema_migration` | history of applied migrations with SHA-256 of each file | detects edited migration files |
| `shop_settings` | shop name, storage capacity (litres), review period (months), default budget | exactly one row (`id = 1`), cannot be deleted |

### Catalogue and suppliers
| Table | Purpose | Key rules |
|---|---|---|
| `category` | product groups (Pens, Notebooks…) | name unique, case-insensitive |
| `product` | a product family ("Gel pen") | unique name within category |
| `variant` | the sellable item ("Blue 0.5 mm"): SKU, unit, storage litres/unit, safety stock, status | SKU unique (case-insensitive); label unique within product; storage > 0; safety ≥ 0; status ∈ ACTIVE/PAUSED/DISCONTINUED (PAUSED is shown as "Temporarily Unavailable", D-030) |
| `supplier` | business contact | name unique |
| `supplier_offer` | current price list (estimates): unit price, **whether the price includes GST**, GST bp, pack size, min packs, lead time, available, preferred | one offer per (variant, supplier); at most one preferred per variant; pack ≥ 1; 0 ≤ GST ≤ 100 % |

### Sales
| Table | Purpose | Key rules |
|---|---|---|
| `import_batch` | one imported file | `(file_sha256, kind)` unique → re-importing the same file is detected |
| `sales_transaction` | a dated sale of a variant; source = manual or import batch + file row (`source_row`) | quantity > 0; valid date; **never edited or deleted** — corrected by voiding (`voided_at`, `void_reason` required) and re-entering; a void is final; optional one-time `submission_key` |
| `monthly_sales_total` | one figure for a variant-month; source = manual or import batch + file row | unique (variant, month); quantity ≥ 0; editable (old value kept in `audit_log`) |

**D-006 triggers (no double counting).** Inserting or updating a monthly total for a month that already has
*active (non-voided)* dated sales for that variant is aborted, and vice versa. A variant-month therefore has
exactly one source: TRANSACTIONS (the sum of active dated sales), MONTHLY_TOTAL, or none. Voided sales count
for nothing.

### Stock and purchases
| Table | Purpose | Key rules |
|---|---|---|
| `purchase` | an order to a supplier | status ∈ ORDERED/RECEIVED/CANCELLED; RECEIVED ⇔ received_date set; received ≥ ordered; optional one-time `submission_key` |
| `purchase_line` | **actual** quantity and unit cost paid (cost history) | one line per variant per purchase; optional link to the recommendation line it came from |
| `stock_movement` | stock ledger: OPENING, SALE, PURCHASE_RECEIPT, ADJUSTMENT, RECONCILIATION | qty ≠ 0; SALE ⇔ references a sale and is negative; RECEIPT ⇔ references a purchase line and is positive; RECONCILIATION ⇔ references a stock count; adjustments need a reason; a sale, receipt or count can move stock only once (partial unique indexes); **append-only** (UPDATE/DELETE blocked — corrections are new movements); optional one-time `submission_key` |
| `stock_count` | physical count of a variant on a date: counted vs ledger stock as of that date | counted ≥ 0; a difference requires a reason; append-only; optional one-time `submission_key` |

### Forecasts and recommendations
| Table | Purpose | Key rules |
|---|---|---|
| `forecast_run` | one forecasting run: as-of month, horizon, history length, **algorithm version, settings (JSON), SHA-256 of inputs**, item count, note, timestamp, optional form `submission_key` | immutable (UPDATE blocked); horizon 1–12, history 1–12 |
| `forecast_variant` | per item in a run: status (NO_DATA / UNTESTED / TESTED), months used, how the method was chosen (AUTO / RULE / MANUAL), quality flags (JSON), method details, range note, explanation | immutable; NO_DATA ⇔ no selection mode; explanation required |
| `forecast_input` | **snapshot of the exact monthly series used**: month, quantity, origin (RECORDED / ASSUMED_ZERO / CLIPPED), source (MONTHLY_TOTAL / TRANSACTIONS / NONE) | immutable; quantity ≥ 0; lets a run be re-computed after sales change |
| `forecast_evaluation` | holdout scores of each candidate method per item: MAE, RMSE, WAPE, bias, origins, errors, skill vs last-month | immutable; metrics NULL when not computable; exactly one chosen method per item, with its reason |
| `forecast_result` | forecasts of the chosen method per month, with an optional past-error range | immutable; range both NULL (not justified) or both set with low ≤ forecast ≤ high and low ≥ 0; cascades with its run (rebuilt in migration 5) |
| `recommendation_run` | one purchase plan: forecast run used, budget, storage capacity / used / free, review period, include-GST, cost basis, **algorithm version, settings JSON (incl. plan-only values), input fingerprint**, notes, timestamp, optional form `submission_key` | inputs frozen (trigger); status changes once DRAFT → FINALISED/DISCARDED; its forecast run cannot be deleted |
| `recommendation_line` | original recommended packs + price/basis/GST/pack/min-order/litres snapshots, cost source, priority, need, protect, packs wanted, reason, explanation, **inputs snapshot JSON** | **immutable** (UPDATE blocked); buying > 0 packs requires an offer and full price snapshot; explanation required |
| `recommendation_override` | owner's decision for a line, with any accepted constraint violations | one per line; reason required; only while the plan is DRAFT (triggers); original line untouched; changes audited |

### Audit
| Table | Purpose | Key rules |
|---|---|---|
| `audit_log` | who-changed-what trail (entity, id, action, before/after JSON, reason) | append-only (UPDATE/DELETE blocked); JSON validated |

## 5. Relationships and keys

**Primary keys.** Every business table has `id INTEGER PRIMARY KEY`. The exceptions are:

- `app_meta` (key);
- `schema_migration` (version);
- the per-item forecast detail tables, which use composite keys such as
  `forecast_evaluation (run_id, variant_id, method)`;
- `recommendation_override`, keyed by its line.

**Natural keys enforced as UNIQUE:**

| Rule | Why |
|---|---|
| `variant.sku` (case-insensitive) | One code per item. |
| `category.name`, `supplier.name` | No duplicate groups or suppliers. |
| `product (category_id, name)`, `variant (product_id, label)` | No duplicates within a parent. |
| `supplier_offer (variant_id, supplier_id)` | One current price per supplier per item. |
| `monthly_sales_total (variant_id, month)` | One figure per item-month. |
| `import_batch (file_sha256, kind)` | Duplicate-file detection. |
| `purchase_line (purchase_id, variant_id)` | Combine quantities instead of repeating an item. |

**Partial unique indexes** (`uq_*`) express "at most one" rules that plain UNIQUE cannot:

- one preferred offer per variant;
- one chosen forecast method per variant per run;
- one stock movement per sale, per received purchase line and per stock count;
- one record per non-NULL form `submission_key`. Double-clicking a form saves once (D-033, D-063).

**Foreign keys** are switched on for every connection (`PRAGMA foreign_keys = ON`; tested).

- All foreign keys use `ON DELETE RESTRICT`. A category with products, or a supplier with offers or
  purchases, cannot be deleted.
- The only `CASCADE` foreign keys are those from forecast detail tables to `forecast_run`.

**Cardinalities that matter for the business rules:**

| Relationship | Meaning |
|---|---|
| product 1 — * variant | "Gel pen" has Blue / Black / Red variants. Stock, sales, prices, forecasts and purchases are per variant. |
| variant * — * supplier (through `supplier_offer`) | An item can be bought from several suppliers. A plan uses one: the preferred usable offer, otherwise the cheapest. |
| variant-month → one source | Enforced by the D-006 triggers (§4). |
| sale / purchase line / count 1 — 0..1 stock movement | A record can move stock at most once. Receiving an order twice is impossible. |
| recommendation_line 1 — 0..1 override | The original line stays untouched. The override sits beside it. |

## 6. Constraints by category

The database has 24 tables, 4 views, 42 indexes and 28 triggers.

| Kind | Examples | How many / where |
|---|---|---|
| Type | STRICT on every table | all 24 tables |
| Range and format CHECKs | quantity > 0 for a dated sale; `date(sale_date) IS sale_date`; `0 ≤ gst_rate_bp ≤ 10000`; `pack_size ≥ 1`; review period 1–6 | per-table counts in §9 |
| Conditional CHECKs | SALE ⇔ `sales_transaction_id` set and qty < 0; RECEIVED ⇔ `received_date` set; a stock-count difference requires a reason | `stock_movement`, `purchase`, `stock_count` |
| Append-only triggers | `audit_log_no_update`, `stock_movement_no_delete`, `sale_no_delete`, `forecast_*_no_update`, `recommendation_line_immutable` | 28 triggers listed per table in §9 |
| Business-rule triggers | `no_total_where_transactions_insert` (D-006), `recommendation_override_draft_only_*`, `recommendation_run_status_once`, `app_meta_mode_*` | — |

A test exists for each important rule: `tests/unit/db/test_schema_constraints.py` (58 tests). No table maps
every CHECK clause one to one to a test (see ACCEPTANCE_CRITERIA P2).

## 7. Views

| View | Computes |
|---|---|
| `v_monthly_sales` | one monthly quantity per variant-month, from totals or summed **non-voided** transactions, with its `source` and `entry_count` |
| `v_variant_stock` | current stock = Σ `stock_movement.qty_change` (0 for variants without movements) |
| `v_on_order` | quantity on open (ORDERED) purchases per variant |
| `v_recommendation_line` | original vs override vs effective packs/quantity; excl. GST, GST, cash and budget amounts (price basis and plan's include-GST aware, integer paise); litres |

Example: the monthly series is a `UNION ALL` of monthly totals and grouped non-voided dated sales
(`0004_sales.sql`). This is safe only because the D-006 triggers guarantee that the two halves never contain
the same variant-month.

```sql
SELECT variant_id, month, quantity, 'MONTHLY_TOTAL' AS source, 1 AS entry_count FROM monthly_sales_total
UNION ALL
SELECT variant_id, substr(sale_date, 1, 7), SUM(quantity), 'TRANSACTIONS', COUNT(*)
FROM sales_transaction WHERE voided_at IS NULL GROUP BY variant_id, substr(sale_date, 1, 7);
```

`v_recommendation_line` uses the same GST rounding formulas as `smartshop/optimization/costing.py`. A test
compares the two on 120 random cases.

## 8. Migrations

| Version | File | Contents |
|---|---|---|
| 1 | `0001_core.sql` | metadata, settings, catalogue, suppliers, sales, purchases, stock ledger, audit, views |
| 2 | `0002_planning.sql` | forecasts, recommendations, overrides, purchase→recommendation link, recommendation view |
| 3 | `0003_inventory.sql` | `stock_count`, reconciliation link, submission keys, append-only ledger triggers |
| 4 | `0004_sales.sql` | void columns, `source_row`, sale submission key, no edit/delete of sales, D-006 triggers and `v_monthly_sales` re-created to ignore voided sales |
| 5 | `0005_forecasting.sql` | run metadata (version, settings, fingerprint), `forecast_variant`, `forecast_input`, evaluation `n_errors`/`skill_vs_naive`, `forecast_result` rebuilt with nullable range, immutability triggers |
| 6 | `0006_recommendations.sql` | offer price basis, plan metadata and snapshots, override violations, plan/override locking triggers, basis-aware `v_recommendation_line` |
| 7 | `0007_submission_keys.sql` | optional `submission_key` (+ partial unique index) on `forecast_run` and `recommendation_run`: a double-clicked Run/Create returns the first result (D-063) |

How migrations are applied (`smartshop/db/migrate.py`):

1. **Find the version.** The current version is `PRAGMA user_version`.
2. **Back up first.** Before migrating a database that already has data, a verified backup
   `…_pre-migration.db` is written.
3. **One transaction per file.** Each pending file runs together with its version bump and its
   `schema_migration` row (name and SHA-256). If any statement fails, the whole file rolls back. The tests
   check that the version and the rows stay unchanged.
4. **Edited files are refused.** On every open, the SHA-256 of each applied file is compared with
   `schema_migration`. A changed released file is refused with an error.
5. **Newer databases are refused.** A database whose version is higher than the app supports is not opened
   (`SchemaTooNewError`). Restoring a backup from a newer app version is refused for the same reason.
6. **Numbered without gaps.** A change is always a new numbered file, never an edit.

## 9. Column reference (generated)

<!-- schema-columns:start -->
Generated from a freshly created database at schema version 7. PK = primary key; FK = foreign key (target, ON DELETE action). STRICT tables reject values of the wrong type.

#### app_meta

CHECK clauses: 0 · STRICT

| Column | Type | Required | Default | Key |
|---|---|---|---|---|
| key | TEXT | yes |  | PK |
| value | TEXT | yes |  |  |

Indexes: automatic unique index (key).
Triggers: app_meta_mode_immutable_delete, app_meta_mode_immutable_update, app_meta_mode_valid.

#### audit_log

CHECK clauses: 4 · STRICT

| Column | Type | Required | Default | Key |
|---|---|---|---|---|
| id | INTEGER | yes |  | PK |
| ts | TEXT | yes | strftime('%Y-%m-%dT%H:%M:%SZ', 'now') |  |
| entity | TEXT | yes |  |  |
| entity_id | INTEGER | no |  |  |
| action | TEXT | yes |  |  |
| before_json | TEXT | no |  |  |
| after_json | TEXT | no |  |  |
| reason | TEXT | yes | '' |  |

Indexes: idx_audit_entity (entity, entity_id).
Triggers: audit_log_no_delete, audit_log_no_update.

#### category

CHECK clauses: 1 · STRICT

| Column | Type | Required | Default | Key |
|---|---|---|---|---|
| id | INTEGER | yes |  | PK |
| name | TEXT | yes |  |  |

Indexes: automatic unique index (name).
Triggers: none.

#### forecast_evaluation

CHECK clauses: 8 · STRICT

| Column | Type | Required | Default | Key |
|---|---|---|---|---|
| run_id | INTEGER | yes |  | PK, FK → forecast_run.id (CASCADE) |
| variant_id | INTEGER | yes |  | PK, FK → variant.id (RESTRICT) |
| method | TEXT | yes |  | PK |
| mae | REAL | no |  |  |
| rmse | REAL | no |  |  |
| wape | REAL | no |  |  |
| bias | REAL | no |  |  |
| n_folds | INTEGER | yes | 0 |  |
| is_chosen | INTEGER | yes | 0 |  |
| reason | TEXT | yes | '' |  |
| n_errors | INTEGER | yes | 0 |  |
| skill_vs_naive | REAL | no |  |  |

Indexes: idx_eval_variant (variant_id); uq_eval_one_chosen (unique partial run_id, variant_id); automatic unique index (run_id, variant_id, method).
Triggers: forecast_evaluation_no_update.

#### forecast_input

CHECK clauses: 4 · STRICT

| Column | Type | Required | Default | Key |
|---|---|---|---|---|
| run_id | INTEGER | yes |  | PK, FK → forecast_run.id (CASCADE) |
| variant_id | INTEGER | yes |  | PK, FK → variant.id (RESTRICT) |
| month | TEXT | yes |  | PK |
| quantity | REAL | yes |  |  |
| origin | TEXT | yes |  |  |
| source | TEXT | yes |  |  |

Indexes: automatic unique index (run_id, variant_id, month).
Triggers: forecast_input_no_update.

#### forecast_result

CHECK clauses: 4 · STRICT

| Column | Type | Required | Default | Key |
|---|---|---|---|---|
| run_id | INTEGER | yes |  | PK, FK → forecast_run.id (CASCADE) |
| variant_id | INTEGER | yes |  | PK, FK → variant.id (RESTRICT) |
| target_month | TEXT | yes |  | PK |
| forecast_qty | REAL | yes |  |  |
| range_low | REAL | no |  |  |
| range_high | REAL | no |  |  |

Indexes: idx_result_variant (variant_id); automatic unique index (run_id, variant_id, target_month).
Triggers: forecast_result_no_update.

#### forecast_run

CHECK clauses: 5 · STRICT

| Column | Type | Required | Default | Key |
|---|---|---|---|---|
| id | INTEGER | yes |  | PK |
| created_at | TEXT | yes | strftime('%Y-%m-%dT%H:%M:%SZ', 'now') |  |
| as_of_month | TEXT | yes |  |  |
| horizon_months | INTEGER | yes | 3 |  |
| history_months | INTEGER | yes |  |  |
| algorithm_version | TEXT | yes | '' |  |
| settings_json | TEXT | yes | '{}' |  |
| input_sha256 | TEXT | no |  |  |
| variant_count | INTEGER | yes | 0 |  |
| note | TEXT | yes | '' |  |
| submission_key | TEXT | no |  |  |

Indexes: uq_forecast_run_submission (unique partial submission_key).
Triggers: forecast_run_no_update.

#### forecast_variant

CHECK clauses: 7 · STRICT

| Column | Type | Required | Default | Key |
|---|---|---|---|---|
| run_id | INTEGER | yes |  | PK, FK → forecast_run.id (CASCADE) |
| variant_id | INTEGER | yes |  | PK, FK → variant.id (RESTRICT) |
| status | TEXT | yes |  |  |
| months_used | INTEGER | yes |  |  |
| selection_mode | TEXT | no |  |  |
| flags_json | TEXT | yes | '[]' |  |
| method_details_json | TEXT | yes | '{}' |  |
| range_note | TEXT | yes | '' |  |
| explanation | TEXT | yes |  |  |

Indexes: idx_forecast_variant_variant (variant_id); automatic unique index (run_id, variant_id).
Triggers: forecast_variant_no_update.

#### import_batch

CHECK clauses: 4 · STRICT

| Column | Type | Required | Default | Key |
|---|---|---|---|---|
| id | INTEGER | yes |  | PK |
| kind | TEXT | yes |  |  |
| file_name | TEXT | yes |  |  |
| file_sha256 | TEXT | yes |  |  |
| rows_accepted | INTEGER | yes |  |  |
| rows_rejected | INTEGER | yes |  |  |
| created_at | TEXT | yes | strftime('%Y-%m-%dT%H:%M:%SZ', 'now') |  |

Indexes: automatic unique index (file_sha256, kind).
Triggers: none.

#### monthly_sales_total

CHECK clauses: 3 · STRICT

| Column | Type | Required | Default | Key |
|---|---|---|---|---|
| id | INTEGER | yes |  | PK |
| variant_id | INTEGER | yes |  | FK → variant.id (RESTRICT) |
| month | TEXT | yes |  |  |
| quantity | INTEGER | yes |  |  |
| import_batch_id | INTEGER | no |  | FK → import_batch.id (RESTRICT) |
| created_at | TEXT | yes | strftime('%Y-%m-%dT%H:%M:%SZ', 'now') |  |
| source_row | INTEGER | no |  |  |
| updated_at | TEXT | no |  |  |

Indexes: idx_monthly_batch (import_batch_id); automatic unique index (variant_id, month).
Triggers: no_total_where_transactions_insert, no_total_where_transactions_update.

#### product

CHECK clauses: 1 · STRICT

| Column | Type | Required | Default | Key |
|---|---|---|---|---|
| id | INTEGER | yes |  | PK |
| category_id | INTEGER | yes |  | FK → category.id (RESTRICT) |
| name | TEXT | yes |  |  |
| description | TEXT | yes | '' |  |
| created_at | TEXT | yes | strftime('%Y-%m-%dT%H:%M:%SZ', 'now') |  |

Indexes: automatic unique index (category_id, name).
Triggers: none.

#### purchase

CHECK clauses: 5 · STRICT

| Column | Type | Required | Default | Key |
|---|---|---|---|---|
| id | INTEGER | yes |  | PK |
| supplier_id | INTEGER | yes |  | FK → supplier.id (RESTRICT) |
| order_date | TEXT | yes |  |  |
| received_date | TEXT | no |  |  |
| status | TEXT | yes | 'ORDERED' |  |
| notes | TEXT | yes | '' |  |
| submission_key | TEXT | no |  |  |

Indexes: uq_purchase_submission (unique partial submission_key); idx_purchase_status (status); idx_purchase_supplier (supplier_id).
Triggers: none.

#### purchase_line

CHECK clauses: 3 · STRICT

| Column | Type | Required | Default | Key |
|---|---|---|---|---|
| id | INTEGER | yes |  | PK |
| purchase_id | INTEGER | yes |  | FK → purchase.id (RESTRICT) |
| variant_id | INTEGER | yes |  | FK → variant.id (RESTRICT) |
| quantity | INTEGER | yes |  |  |
| actual_unit_cost_paise | INTEGER | yes |  |  |
| gst_rate_bp | INTEGER | yes | 0 |  |
| recommendation_line_id | INTEGER | no |  | FK → recommendation_line.id (RESTRICT) |

Indexes: idx_purchase_line_variant (variant_id); automatic unique index (purchase_id, variant_id).
Triggers: none.

#### recommendation_line

CHECK clauses: 17 · STRICT

| Column | Type | Required | Default | Key |
|---|---|---|---|---|
| id | INTEGER | yes |  | PK |
| run_id | INTEGER | yes |  | FK → recommendation_run.id (RESTRICT) |
| variant_id | INTEGER | yes |  | FK → variant.id (RESTRICT) |
| supplier_offer_id | INTEGER | no |  | FK → supplier_offer.id (RESTRICT) |
| urgency | TEXT | yes |  |  |
| target_qty | INTEGER | yes |  |  |
| recommended_packs | INTEGER | yes |  |  |
| pack_size_snapshot | INTEGER | no |  |  |
| unit_cost_paise_snapshot | INTEGER | no |  |  |
| gst_rate_bp_snapshot | INTEGER | no |  |  |
| reason_code | TEXT | yes |  |  |
| explanation | TEXT | yes |  |  |
| price_basis_snapshot | TEXT | no |  |  |
| cost_source | TEXT | yes | '' |  |
| min_order_packs_snapshot | INTEGER | no |  |  |
| storage_litres_per_unit_snapshot | REAL | yes | 0 |  |
| priority | INTEGER | yes | 0 |  |
| need_qty | INTEGER | yes | 0 |  |
| protect_qty | INTEGER | yes | 0 |  |
| packs_wanted | INTEGER | yes | 0 |  |
| inputs_json | TEXT | yes | '{}' |  |

Indexes: idx_rec_line_variant (variant_id); automatic unique index (run_id, variant_id).
Triggers: recommendation_line_immutable.

#### recommendation_override

CHECK clauses: 3 · STRICT

| Column | Type | Required | Default | Key |
|---|---|---|---|---|
| line_id | INTEGER | yes |  | PK, FK → recommendation_line.id (RESTRICT) |
| override_packs | INTEGER | yes |  |  |
| reason | TEXT | yes |  |  |
| created_at | TEXT | yes | strftime('%Y-%m-%dT%H:%M:%SZ', 'now') |  |
| violations_json | TEXT | yes | '[]' |  |
| updated_at | TEXT | no |  |  |

Indexes: none.
Triggers: recommendation_override_draft_only_delete, recommendation_override_draft_only_insert, recommendation_override_draft_only_update.

#### recommendation_run

CHECK clauses: 10 · STRICT

| Column | Type | Required | Default | Key |
|---|---|---|---|---|
| id | INTEGER | yes |  | PK |
| forecast_run_id | INTEGER | yes |  | FK → forecast_run.id (RESTRICT) |
| created_at | TEXT | yes | strftime('%Y-%m-%dT%H:%M:%SZ', 'now') |  |
| budget_paise | INTEGER | yes |  |  |
| storage_free_litres | REAL | yes |  |  |
| review_period_months | INTEGER | yes |  |  |
| status | TEXT | yes | 'DRAFT' |  |
| algorithm_version | TEXT | yes | '' |  |
| settings_json | TEXT | yes | '{}' |  |
| input_sha256 | TEXT | no |  |  |
| include_gst | INTEGER | yes | 1 |  |
| cost_basis | TEXT | yes | 'ESTIMATED' |  |
| storage_capacity_litres | REAL | yes | 0 |  |
| storage_used_before | REAL | yes | 0 |  |
| notes_json | TEXT | yes | '[]' |  |
| note | TEXT | yes | '' |  |
| submission_key | TEXT | no |  |  |

Indexes: uq_recommendation_run_submission (unique partial submission_key).
Triggers: recommendation_run_frozen, recommendation_run_status_once.

#### sales_transaction

CHECK clauses: 5 · STRICT

| Column | Type | Required | Default | Key |
|---|---|---|---|---|
| id | INTEGER | yes |  | PK |
| variant_id | INTEGER | yes |  | FK → variant.id (RESTRICT) |
| sale_date | TEXT | yes |  |  |
| quantity | INTEGER | yes |  |  |
| unit_price_paise | INTEGER | no |  |  |
| import_batch_id | INTEGER | no |  | FK → import_batch.id (RESTRICT) |
| created_at | TEXT | yes | strftime('%Y-%m-%dT%H:%M:%SZ', 'now') |  |
| voided_at | TEXT | no |  |  |
| void_reason | TEXT | yes | '' |  |
| source_row | INTEGER | no |  |  |
| submission_key | TEXT | no |  |  |

Indexes: idx_sale_active_variant_date (partial variant_id, sale_date); uq_sale_submission (unique partial submission_key); idx_sale_batch (import_batch_id); idx_sale_variant_date (variant_id, sale_date).
Triggers: no_transaction_where_total_insert, sale_no_delete, sale_only_void_updates, sale_void_is_final.

#### schema_migration

CHECK clauses: 1 · STRICT

| Column | Type | Required | Default | Key |
|---|---|---|---|---|
| version | INTEGER | yes |  | PK |
| name | TEXT | yes |  |  |
| sha256 | TEXT | yes |  |  |
| applied_at | TEXT | yes | strftime('%Y-%m-%dT%H:%M:%SZ', 'now') |  |

Indexes: none.
Triggers: none.

#### shop_settings

CHECK clauses: 5 · STRICT

| Column | Type | Required | Default | Key |
|---|---|---|---|---|
| id | INTEGER | yes |  | PK |
| shop_name | TEXT | yes | 'My Stationery Shop' |  |
| storage_capacity_litres | REAL | yes | 0 |  |
| review_period_months | INTEGER | yes | 1 |  |
| default_budget_paise | INTEGER | yes | 0 |  |
| updated_at | TEXT | yes | strftime('%Y-%m-%dT%H:%M:%SZ', 'now') |  |

Indexes: none.
Triggers: shop_settings_no_delete.

#### stock_count

CHECK clauses: 3 · STRICT

| Column | Type | Required | Default | Key |
|---|---|---|---|---|
| id | INTEGER | yes |  | PK |
| variant_id | INTEGER | yes |  | FK → variant.id (RESTRICT) |
| count_date | TEXT | yes |  |  |
| counted_qty | INTEGER | yes |  |  |
| system_qty | INTEGER | yes |  |  |
| reason | TEXT | yes | '' |  |
| submission_key | TEXT | no |  |  |
| created_at | TEXT | yes | strftime('%Y-%m-%dT%H:%M:%SZ', 'now') |  |

Indexes: uq_stock_count_submission (unique partial submission_key); idx_stock_count_variant (variant_id, count_date).
Triggers: stock_count_no_delete, stock_count_no_update.

#### stock_movement

CHECK clauses: 9 · STRICT

| Column | Type | Required | Default | Key |
|---|---|---|---|---|
| id | INTEGER | yes |  | PK |
| variant_id | INTEGER | yes |  | FK → variant.id (RESTRICT) |
| movement_date | TEXT | yes |  |  |
| qty_change | INTEGER | yes |  |  |
| kind | TEXT | yes |  |  |
| sales_transaction_id | INTEGER | no |  | FK → sales_transaction.id (RESTRICT) |
| purchase_line_id | INTEGER | no |  | FK → purchase_line.id (RESTRICT) |
| reason | TEXT | yes | '' |  |
| created_at | TEXT | yes | strftime('%Y-%m-%dT%H:%M:%SZ', 'now') |  |
| stock_count_id | INTEGER | no |  | FK → stock_count.id (RESTRICT) |
| submission_key | TEXT | no |  |  |

Indexes: uq_stock_movement_submission (unique partial submission_key); uq_stock_count_movement (unique partial stock_count_id); uq_stock_receipt (unique partial purchase_line_id); uq_stock_sale (unique partial sales_transaction_id); idx_stock_variant_date (variant_id, movement_date).
Triggers: reconciliation_requires_count, stock_movement_no_delete, stock_movement_no_update.

#### supplier

CHECK clauses: 2 · STRICT

| Column | Type | Required | Default | Key |
|---|---|---|---|---|
| id | INTEGER | yes |  | PK |
| name | TEXT | yes |  |  |
| phone | TEXT | yes | '' |  |
| notes | TEXT | yes | '' |  |
| is_active | INTEGER | yes | 1 |  |

Indexes: automatic unique index (name).
Triggers: none.

#### supplier_offer

CHECK clauses: 8 · STRICT

| Column | Type | Required | Default | Key |
|---|---|---|---|---|
| id | INTEGER | yes |  | PK |
| variant_id | INTEGER | yes |  | FK → variant.id (RESTRICT) |
| supplier_id | INTEGER | yes |  | FK → supplier.id (RESTRICT) |
| unit_cost_paise | INTEGER | yes |  |  |
| gst_rate_bp | INTEGER | yes | 0 |  |
| pack_size | INTEGER | yes | 1 |  |
| min_order_packs | INTEGER | yes | 1 |  |
| lead_time_days | INTEGER | yes | 0 |  |
| is_available | INTEGER | yes | 1 |  |
| is_preferred | INTEGER | yes | 0 |  |
| updated_at | TEXT | yes | strftime('%Y-%m-%dT%H:%M:%SZ', 'now') |  |
| price_includes_gst | INTEGER | yes | 0 |  |

Indexes: uq_offer_one_preferred (unique partial variant_id); idx_offer_supplier (supplier_id); automatic unique index (variant_id, supplier_id).
Triggers: none.

#### variant

CHECK clauses: 6 · STRICT

| Column | Type | Required | Default | Key |
|---|---|---|---|---|
| id | INTEGER | yes |  | PK |
| product_id | INTEGER | yes |  | FK → product.id (RESTRICT) |
| sku | TEXT | yes |  |  |
| label | TEXT | yes |  |  |
| unit | TEXT | yes | 'piece' |  |
| storage_litres_per_unit | REAL | yes |  |  |
| safety_stock | INTEGER | yes | 0 |  |
| status | TEXT | yes | 'ACTIVE' |  |
| created_at | TEXT | yes | strftime('%Y-%m-%dT%H:%M:%SZ', 'now') |  |

Indexes: idx_variant_product (product_id); automatic unique index (product_id, label); automatic unique index (sku).
Triggers: none.

Views: v_monthly_sales, v_on_order, v_recommendation_line, v_variant_stock.
<!-- schema-columns:end -->

## 10. Transactions, integrity and backup

- **One transaction per change.** Every service write runs inside `transaction(conn)`. The outermost call is
  `BEGIN IMMEDIATE … COMMIT`; a nested call becomes a SAVEPOINT. Any exception rolls the unit back. The `audit_log` row is written in the same transaction, so a change and its history
  are saved together or not at all.
- **SQL lives in one layer.** Only `smartshop/db/repositories/*.py` (and the database utilities in `smartshop/db/`)
  contain SQL. A test fails if SQL appears in services or UI code.
- **Dynamic SQL is reviewed.** Every SQL string built at run time (whitelisted column names, `?` placeholder
  lists) is on a reviewed list in `tests/unit/test_security_static.py`.
- **Backups** use SQLite's online-backup API. They are written to a `.partial` file and checked with
  `PRAGMA integrity_check` and `foreign_key_check` before they get their final name. Restore re-checks the
  backup, keeps a safety copy of the current file, and swaps files with one atomic rename. See
  [REPORTS_AND_RECOVERY.md](REPORTS_AND_RECOVERY.md).
- **Journal mode.** SQLite's default rollback journal is used, with no WAL (D-018). A restore refuses to run while
  a `-journal` or `-wal` file exists, because that would mean another writer was interrupted.
