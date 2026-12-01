# Purchase Planning (Stock Optimizer)

How the system turns forecasts into a recommended purchase list that respects the budget, the
shop's storage space, pack sizes, minimum orders and supplier availability — and explains every line.

## 1. In one paragraph

For each item the planner works out **how much stock is needed until the next order arrives**
(forecast demand + safety stock), subtracts what is **available** (stock + already on order), and
rounds the shortfall up to **whole packs**. Items are ranked by **urgency**. Money and shelf space
are then handed out in three rounds — first to stop items falling below safety stock before delivery,
then to stop them selling out before the next order, then to rebuild the safety buffer. Each step buys
only what fits the remaining budget and storage. An **independent checker** then re-verifies every limit.
Anything that could not be bought is listed with the reason.

## 2. Targets (documented assumptions)

| Quantity | Formula | Meaning |
|---|---|---|
| lead (months) | lead time days ÷ 30.4375 | how long a delivery takes |
| cover (months) | lead + review period (default 1) | stock must last until the *next* order arrives |
| demand over *m* months | Σ forecastₖ × min(1, m − k) | fractional months; beyond the 3 forecast months the last month is repeated |
| target | ceil(demand over cover + safety stock) | |
| available | stock + quantity on open purchase orders | negative recorded stock is treated as 0 (with a warning) |
| need | max(0, target − available) | |
| protect | max(0, ceil(demand over lead + safety − available)) | units to stay ≥ safety stock until a new order can arrive |
| cover need | max(protect, ceil(demand over cover − available)) | units not to sell out before the next order |
| packs wanted | max(minimum order, ceil(need ÷ pack size)) | whole packs only; may exceed need because of pack size |

Items without a forecast (no sales history) get target = safety stock only.
**Assumptions:** the forecast is right on average (see FORECASTING.md for its error); delivery takes the
supplier's stated lead time; the current month's elapsed days are ignored (slightly cautious);
storage needed = quantity × estimated litres per unit, and stock already on the shelf or on order
occupies space.

## 3. Urgency and priority

| Urgency | Rule |
|---|---|
| CRITICAL | available ≤ safety stock now, or protect > 0 (falls below safety stock before delivery) |
| HIGH | need > 0 and available < demand over the cover period (could sell out before the next order) |
| NORMAL | need > 0 (only the safety buffer at the end of the cover period is short) |
| NONE | no need |

Priority order: urgency → larger share of the target missing (need ÷ target) → higher monthly
forecast → SKU (so the order is always the same for the same data).

## 4. The algorithm and why it was chosen

**Priority allocation of whole packs in three passes** (`smartshop/optimization/allocator.py`):

1. **Protect** — in priority order, buy the packs needed for `protect`.
2. **Cover** — in priority order, raise each item to `cover need`.
3. **Buffer** — in priority order, raise each item to the full target.

In every pass an item gets the largest number of whole packs that fits **both** the remaining budget
and the remaining storage, and never a quantity between 0 and the supplier's minimum order.

*Why not an exact optimiser?* Choosing whole packs under two limits (money and space) is a
two-constraint integer knapsack problem, which is NP-hard in general. An exact method would need an
optimisation library, could be slow for a full catalogue, and — most importantly for a shop owner and an
examiner — could not be explained line by line. The priority method is transparent: every purchase can be
traced to a rule and a remaining budget figure.

*How good is it?* It is **not guaranteed to be optimal, and the app never calls it optimal.** It was
compared with exhaustive search on 500 random small synthetic plans (2–5 items; `scripts/optimizer_vs_exhaustive.py`,
seed 2026). The comparison minimised, in order: unprotected units on critical items, unmet units on critical
and high items, all unmet units, then money.

| Result (algorithm 1.1.0) | Plans |
|---|---|
| Same as the exhaustive best | **394 of 500 (78.8 %)** |
| Worse at protecting CRITICAL items | 29 |
| Worse on unmet CRITICAL + HIGH need (protection equal) | 63 |
| Same needs met but spends more | 14 |
| Largest extra unmet urgent units in one plan | 34 |
| Plans breaking a budget, storage, pack or minimum-order rule | **0** (also 0 in 200 larger random plans) |

The first version (two passes: protect, then full target) matched in only 75.6 % with misses up to 59
units: it could fund one item's safety buffer before another item's sell-out prevention. The middle
"cover" pass was added because of this measurement (D-046). The remaining gap is built into any
fixed priority rule: the highest-priority item is served first even when it is expensive and two
cheaper urgent items could have been covered with the same money. The owner can correct such cases
with an override.

**Independent validator** (`validator.py`) re-computes totals from the raw inputs — not from the
allocator — and checks budget, storage, minimum orders, supplier availability and item status. A plan
the validator rejects is never saved (that would be a program error). Owner overrides are checked the
same way.

## 5. Costs, GST and the cost basis

* Money is integer paise. Each supplier price has a **basis**: *excludes GST* (GST added on top) or
  *includes GST*. GST is computed **per line** and rounded half-up to the paisa:
  * excludes GST: excl = qty × price; GST = round(excl × rate); cash = excl + GST
  * includes GST: cash = qty × price; GST = round(cash × rate ÷ (1 + rate)); excl = cash − GST
* The budget is compared with the **cash** amount (money leaving the shop) by default; a plan can
  instead compare amounts **excluding GST**. The GST rate is always the one the owner entered.
* **Cost basis** per plan: *Estimated* (the supplier price list — default) or *Last actual* (the most recent
  price actually paid to that supplier for that item; if there is none, the estimate is used and the line
  says so). Every line shows its **cost source**: `ESTIMATE_PRICE_LIST`, `ACTUAL_LAST_PURCHASE #id (date)`,
  or `PLAN_OVERRIDE`.
* The database view and the Python code use the same formulas; a test compares them on 120 random cases.

## 6. Owner control

* **Plan-only values:** budget, storage capacity, review period, GST in budget yes/no, cost basis, and per
  item: price (with basis and GST rate), safety stock, lead time. They are stored in the plan's settings;
  the shop's saved settings and price lists are not changed (tested).
* **Overrides:** the owner sets a number of packs with a reason. The original recommendation line can
  never be edited. Every override, change and removal is in the audit trail. An override that would break
  the budget, storage or minimum order is **refused unless the owner explicitly accepts the stated
  violation**; the accepted violation is stored with the override and shown on the plan. Buying an item
  with no available supplier, or a paused/discontinued item, is always refused.
* **Status:** DRAFT → FINALISED or DISCARDED, once. Finalised and discarded plans are locked (database
  triggers).

## 7. What is saved

Per plan: algorithm version, settings (including plan-only values), forecast run used, SHA-256 fingerprint
of all inputs, storage capacity and space already used, notes, timestamp. Per line: a snapshot of every
input (stock, on order, safety stock, forecast, price, basis, GST, pack, minimum order, lead time, litres,
supplier availability), the calculation steps, the recommendation, reason code and explanation. Later
changes to stock or prices do not change a saved plan.

## 8. Worked example (synthetic, generated by the optimiser)

<!-- planning-example:start -->
Synthetic shop (invented numbers), algorithm 1.1.0. Budget ₹2,500.00 incl. GST; storage capacity 60 L of which 30 L is already used → **30 L free**; review period 1 month.

| SKU | Status | Forecast/month | Stock | Safety | Price (basis, GST) | Pack × min | Lead | L/unit | Supplier available |
|---|---|---|---|---|---|---|---|---|---|
| GP-BLU-05 | ACTIVE | 66 | 20 | 15 | ₹8.50 (EXCL, 18 %) | 10 × 2 | 3 d | 0.01 | yes |
| NB-172-RL | ACTIVE | 66.3 | 40 | 15 | ₹35.84 (INCL, 12 %) | 12 × 1 | 5 d | 0.4 | yes |
| ER-SOFT | ACTIVE | 25 | 4 | 10 | ₹3.00 (EXCL, 18 %) | 20 × 1 | 3 d | 0.02 | yes |
| GEO-BOX | ACTIVE | 8 | 30 | 5 | ₹90.00 (EXCL, 18 %) | 1 × 1 | 7 d | 0.3 | yes |
| CRAY-24 | ACTIVE | 12 | 3 | 6 | ₹65.00 (EXCL, 12 %) | 6 × 1 | 10 d | 0.25 | no |
| GP-BLK-05 | PAUSED | 20 | 5 | 10 | ₹8.50 (EXCL, 18 %) | 10 × 2 | 3 d | 0.01 | yes |

**Step 1 – targets and urgency** (formulas in §2–3)

| Priority | SKU | Urgency | Cover (months) | Demand over cover | Target | Available | Need | Protect | Cover need | Packs wanted |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | ER-SOFT | CRITICAL | 1.099 | 27.46 | 38 | 4 | 34 | 9 | 24 | 2 |
| 2 | CRAY-24 | CRITICAL | 1.329 | 15.94 | 22 | 3 | 19 | 7 | 13 | 0 |
| 3 | GP-BLK-05 | CRITICAL | 1.099 | 21.97 | 32 | 5 | 27 | 7 | 17 | 0 |
| 4 | GP-BLU-05 | CRITICAL | 1.099 | 72.51 | 88 | 20 | 68 | 2 | 53 | 7 |
| 5 | NB-172-RL | HIGH | 1.164 | 77.19 | 93 | 40 | 53 | 0 | 38 | 5 |
| 6 | GEO-BOX | NONE | 1.230 | 9.84 | 15 | 30 | 0 | 0 | 0 | 0 |

**Step 2 – allocation passes** (each line: packs after protect → cover → buffer)

* **ER-SOFT**: Protect pass: 0 → 1 pack(s). Cover pass: 1 → 2 pack(s).
* **CRAY-24**: no purchase step (NO_SUPPLIER).
* **GP-BLK-05**: no purchase step (ITEM_PAUSED).
* **GP-BLU-05**: Protect pass: 0 → 2 pack(s). Cover pass: 2 → 6 pack(s). Buffer pass stopped by budget: budget left ₹36.28, storage left 9.40 L.
* **NB-172-RL**: Cover pass: 0 → 4 pack(s). Buffer pass stopped by budget: budget left ₹36.28, storage left 9.40 L.
* **GEO-BOX**: no purchase step (NO_NEED).

**Step 3 – result**

| SKU | Packs | Qty | Excl. GST | GST | Cash (incl.) | Litres | Unmet | Reason |
|---|---|---|---|---|---|---|---|---|
| ER-SOFT | 2 | 40 | ₹120.00 | ₹21.60 | ₹141.60 | 0.80 | 0 | FULL_TARGET |
| CRAY-24 | 0 | 0 | ₹0.00 | ₹0.00 | ₹0.00 | 0.00 | 19 | NO_SUPPLIER |
| GP-BLK-05 | 0 | 0 | ₹0.00 | ₹0.00 | ₹0.00 | 0.00 | 27 | ITEM_PAUSED |
| GP-BLU-05 | 6 | 60 | ₹510.00 | ₹91.80 | ₹601.80 | 0.60 | 8 | PARTIAL_BUDGET |
| NB-172-RL | 4 | 48 | ₹1,536.00 | ₹184.32 | ₹1,720.32 | 19.20 | 5 | PARTIAL_BUDGET |
| GEO-BOX | 0 | 0 | ₹0.00 | ₹0.00 | ₹0.00 | 0.00 | 0 | NO_NEED |

Totals: **₹2,463.72** of ₹2,500.00 budget; **20.60 L** of 30 L free storage. Independent validator: no violations.

**Hand check (NB-172-RL, price includes 12 % GST):** 48 units × ₹35.84 = ₹1,720.32 cash; GST inside = round(172032 × 1200 / 11200) = 18432 paise = ₹184.32; excluding GST = ₹1,536.00.

<!-- planning-example:end -->

## 9. Limitations

* **Not optimal** in general (see §4); it follows a stated priority rule.
* Plans are only as good as the forecasts (no seasonality, ±MAE errors) and the owner's estimates of
  safety stock, lead times and litres per unit.
* One supplier per item per plan (the preferred available one, otherwise the cheapest); splitting an order
  across suppliers is not modelled.
* Price breaks for larger quantities, delivery charges, shelf-life and cash-flow timing are not modelled.
* Input-tax-credit effects of GST are not modelled; the "exclude GST from budget" option is a simple stand-in.
* Storage is one shop-wide litre figure; separate shelves or rooms are not modelled.
