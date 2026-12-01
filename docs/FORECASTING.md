# Demand Forecasting

How the Smart Demand Prediction & Optimization System estimates the next three months of sales
for each item, how it checks its own accuracy, and what it cannot do.

## 1. The idea in one paragraph

A forecast is a reasoned guess, not a promise. So the system (1) prepares an honest monthly
history, (2) checks the data for problems, (3) tries several *simple* methods, (4) **tests each
method on past months it did not see** and measures how wrong it was, (5) picks the method that
was least wrong by a documented rule, and (6) reports the forecast together with its past error,
an error-based range when one can be justified, and every warning. Everything is saved so the
result can be re-checked later.

## 2. Input: the monthly history

* One figure per item per month from the Sales Data rules (dated sales summed, or one monthly
  total — never both, see `SALES_DATA_GUIDE.md`). Voided sales are excluded.
* Only **complete** months count. Forecasts made in October use history up to September and
  forecast **October, November and December**.
* At most the latest **12** complete months.
* **Missing months** (no record at all) after an item's first recorded month are treated as **zero
  sales** and listed in a warning — in a shop that records every sale, a month without sales
  records normally means nothing was sold. If sales were simply not entered, enter them and run
  again. Alternative setting: use only the latest unbroken run of recorded months.
* Discontinued items are not forecast. Temporarily unavailable items are forecast with a warning.

## 3. Data-quality checks (flags never change the data)

| Flag | When | Why it matters |
|---|---|---|
| NO_DATA | no complete month recorded | no forecast possible |
| INSUFFICIENT_HISTORY | fewer than 6 months | accuracy cannot be tested; forecast is rule-based and labelled *untested* |
| ASSUMED_ZERO_MONTHS | months with no record treated as 0 | wrong if sales were simply not entered |
| ALL_ZERO | every month is 0 | forecast is 0; no accuracy or range can be stated |
| INTERMITTENT | ≥ 50 % of months are 0 | monthly forecasts are rough averages of occasional sales |
| NO_RECENT_SALES | last 3 months are 0 | demand may have stopped |
| OUTLIERS | modified z-score > 3.5 | a very unusual month (e.g. school reopening); **kept, not removed** |
| HIGH_VARIABILITY | std / mean > 1 | expect large errors |
| NEGATIVE_CLIPPED | a negative quantity | treated as 0 (cannot occur with this database's rules) |
| CURRENT_MONTH_EXCLUDED, OLDER_HISTORY_IGNORED | information only | |

The **modified z-score** is 0.6745 × (value − median) / MAD, where MAD is the median of the
absolute differences from the median. It uses medians, so one huge month cannot hide itself by
inflating the average spread (which happens with the ordinary z-score on 12 points).

## 4. Methods — simplest first

| Code | Method | Formula | Needs | Good for |
|---|---|---|---|---|
| NAIVE | Last month repeated | F = yₙ | 1 month | baseline every other method must beat |
| MEAN | Average of all months | F = (y₁+…+yₙ)/n | 1 | steady demand |
| MA3 | 3-month moving average | F = (yₙ₋₂+yₙ₋₁+yₙ)/3 | 3 | steady demand with slow changes |
| SES | Simple exponential smoothing | Lₜ = α·yₜ + (1−α)·Lₜ₋₁, F = Lₙ | 3 | level that drifts; α ∈ {0.1…0.9} chosen on training data by smallest one-step squared error |
| TREND | Straight-line trend | least squares y ≈ a + b·t | 4 | steady growth or decline (never below 0) |

**Deliberately not used**

* *Seasonal methods* — 12 months show each calendar month once, so a seasonal pattern cannot be
  told apart from a one-off (D-007). Exam/school seasons therefore appear only as level changes and
  outlier warnings.
* *Holt's trend smoothing, ARIMA, machine learning* — they tune several parameters; with ≤ 12
  points they would fit noise. They would also need extra libraries (D-010).
* *Interpolation (Newton forward/backward, divided differences)* — these draw a curve **exactly
  through** past points. That is useful for estimating a value *between* known points, and is
  demonstrated in the SCL Methods Lab, but extending such a curve into the future is not a demand
  forecast: a polynomial through 12 noisy months swings wildly beyond the last point. A test
  forbids the forecasting package from importing the numerical-methods package (D-011, D-040).

## 5. Testing on past months (no leakage)

For each origin *t* = 4, 5, …, n−1: fit the method on months 1…t **only**, forecast the next 1–3
months, and compare with what was actually sold. The months being predicted are never in the
fitting data (a test feeds sentinel values like 1000 after month 4 and checks the method never sees
them). All methods are tested on exactly the same origins, so their scores are comparable.

### Error measures (error = forecast − actual)

| Measure | Formula | Meaning | When not shown |
|---|---|---|---|
| **MAE** | mean \|error\| | average miss in units — the **main score** | untested |
| RMSE | √mean(error²) | like MAE but big misses count more | untested |
| Bias | mean error | > 0 over-forecasts, < 0 under-forecasts on average | untested |
| WAPE | Σ\|error\| / Σ actual | miss as a share of units sold | if nothing was sold (division by zero) |
| Skill | 1 − MAE / MAE(NAIVE) | > 0 means better than "last month repeated" | if NAIVE made no error |

**MAPE is not used:** it divides by each month's sales, which are often 0 for a small shop's items.

## 6. Choosing the method (documented rule)

1. Fewer than 6 months → no fair test is possible: **3-month moving average** (3–5 months) or
   **average** (1–2 months), labelled *untested*, no range.
2. Otherwise all five methods are tested. The **lowest MAE** wins.
3. Methods within **5 %** of the lowest MAE are treated as equally good (differences that small
   over ~20 past errors are noise) and the **simplest** of them is chosen…
4. …except a method whose errors were almost all in one direction (|bias| ≥ 75 % of MAE). That
   means it lags systematically (e.g. an average on a rising series), so it is not preferred on
   simplicity grounds.
5. **Manual choice:** a user may pick any method with enough history. The test scores are still
   shown, and the explanation notes which method the automatic rule would have chosen.

## 7. Uncertainty: the past-error range

Shown only when the forecast was **tested** with at least **8** past errors and the history is not
all zeros. Range = forecast + [10th, 90th percentile of past errors (actual − forecast)], never below
0. In words: *"forecasts like this one, made the same way on this item's own history, missed by
between X and Y units in the middle 80 % of cases."*

It is **not** a statistical confidence interval: with ≤ 21 past errors from one item, and months
that are not independent, no probability claim would be honest. It is a description of past
mistakes, shown so the owner can see when a forecast is shaky.

## 8. What is saved (reproducibility)

Each run stores: algorithm version, all settings, a SHA-256 fingerprint of the inputs, **a copy of
the exact monthly series used** (with each month's origin: recorded / assumed zero, and source:
dated sales / monthly total), every method's scores, the chosen method and why, flags, the
explanation, forecasts and ranges, and a timestamp. Runs are never overwritten or edited (database
triggers). `reproduce()` recalculates a saved forecast from its own snapshot and checks it matches
exactly — even after the sales have been corrected. Forecasting only *reads* sales.

## 9. Worked example (synthetic data, generated by the engine)

The numbers below are produced by `python scripts/forecast_example.py --write`; a test fails if this
section and the code ever disagree.

<!-- worked-example:start -->
Item: **NB-172-RL (Long notebook, 172 pages, ruled) — synthetic data**. Forecast made in 2026-10 (algorithm 1.0.0).

**Step 1 – input series** (12 complete months; October 2026 is still running, so it is not used)

| t | 2025-10 | 2025-11 | 2025-12 | 2026-01 | 2026-02 | 2026-03 | 2026-04 | 2026-05 | 2026-06 | 2026-07 | 2026-08 | 2026-09 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| y | 52 | 48 | 55 | 60 | 58 | 63 | 61 | 95 | 70 | 66 | 64 | 69 |

**Step 2 – data-quality checks**

* `OUTLIERS` (WARNING): Unusual month(s): 2026-05 (95). They are kept (not removed) because they may be real, e.g. school reopening; check whether they will repeat.

Outlier test (modified z-score): median = 62, MAD = median|y − median| = 5.5; for May 2026: z = 0.6745 × (95 − 62) / 5.5 = 4.05 > 3.5 → flagged, but kept.

**Step 3 – each method fitted on all 12 months**

| Method | Formula | Working | Forecast |
|---|---|---|---|
| Last month repeated | `F = y[n]` | last value = 69 | 69.00, 69.00, 69.00 |
| Average of all months | `F = (y1 + … + yn) / n` | 761 / 12 | 63.42, 63.42, 63.42 |
| 3-month moving average | `F = (y[n-2] + y[n-1] + y[n]) / 3` | (66 + 64 + 69) / 3 | 66.33, 66.33, 66.33 |
| Simple exponential smoothing | `L_t = α·y_t + (1−α)·L_(t−1);  F = L_n` | α = 0.4 (lowest one-step SSE 1480.2); final level 68.09 | 68.09, 68.09, 68.09 |
| Straight-line trend | `y ≈ a + b·t (least squares);  F(n+k) = a + b·(n+k−1)` | a = 52.513, b = 1.983 | 76.30, 78.29, 80.27 |

**Step 4 – holdout test of the chosen method (MA3)** — at each origin the method is fitted only on the months before it, then compared with the next 1–3 actual months.

| fitted on months | ahead | forecast | actual | error (F − A) |
|---|---|---|---|---|
| 1–4 (2025-10…2026-01) | 1 | 54.33 | 58 | -3.67 |
| 1–4 (2025-10…2026-01) | 2 | 54.33 | 63 | -8.67 |
| 1–4 (2025-10…2026-01) | 3 | 54.33 | 61 | -6.67 |
| 1–5 (2025-10…2026-02) | 1 | 57.67 | 63 | -5.33 |
| 1–5 (2025-10…2026-02) | 2 | 57.67 | 61 | -3.33 |
| 1–5 (2025-10…2026-02) | 3 | 57.67 | 95 | -37.33 |
| 1–6 (2025-10…2026-03) | 1 | 60.33 | 61 | -0.67 |
| 1–6 (2025-10…2026-03) | 2 | 60.33 | 95 | -34.67 |
| 1–6 (2025-10…2026-03) | 3 | 60.33 | 70 | -9.67 |
| 1–7 (2025-10…2026-04) | 1 | 60.67 | 95 | -34.33 |
| 1–7 (2025-10…2026-04) | 2 | 60.67 | 70 | -9.33 |
| 1–7 (2025-10…2026-04) | 3 | 60.67 | 66 | -5.33 |
| 1–8 (2025-10…2026-05) | 1 | 73.00 | 70 | +3.00 |
| 1–8 (2025-10…2026-05) | 2 | 73.00 | 66 | +7.00 |
| 1–8 (2025-10…2026-05) | 3 | 73.00 | 64 | +9.00 |
| 1–9 (2025-10…2026-06) | 1 | 75.33 | 66 | +9.33 |
| 1–9 (2025-10…2026-06) | 2 | 75.33 | 64 | +11.33 |
| 1–9 (2025-10…2026-06) | 3 | 75.33 | 69 | +6.33 |
| 1–10 (2025-10…2026-07) | 1 | 77.00 | 64 | +13.00 |
| 1–10 (2025-10…2026-07) | 2 | 77.00 | 69 | +8.00 |
| 1–11 (2025-10…2026-08) | 1 | 66.67 | 69 | -2.33 |

MAE = Σ|error| / n = 228.33 / 21 = **10.87** units.

**Step 5 – all methods tested on the same origins**

| Method | MAE | RMSE | Bias | WAPE | Skill vs last-month |
|---|---|---|---|---|---|
| MA3 | 10.87 | 15.10 | -4.49 | 15.6% | +7.2% |
| MEAN | 11.21 | 16.34 | -11.21 | 16.1% | +4.3% |
| SES | 11.21 | 16.03 | -1.98 | 16.1% | +4.3% |
| NAIVE | 11.71 | 17.28 | -2.00 | 16.9% | +0.0% |
| TREND | 12.62 | 16.09 | +4.12 | 18.2% | -7.8% |

**Step 6 – selection.** Lowest average past error (MAE): MA3 10.87, MEAN 11.21, SES 11.21, NAIVE 11.71, TREND 12.62. Not preferred despite similar MAE because past errors were almost all in one direction (systematic lag): MEAN.

**Step 7 – past-error range.** Past errors as actual − forecast, sorted: -13.0, -11.3, -9.3, -9.0, -8.0, -7.0, -6.3, -3.0, +0.7, +2.3, +3.3, +3.7, +5.3, +5.3, +6.7, +8.7, +9.3, +9.7, +34.3, +34.7, +37.3.

10th percentile = -9.33, 90th percentile = +34.33. Range = forecast + these: 66.33 -9.33 … 66.33 +34.33 → **57.00 to 100.67**. The upper side is wide because of the May spike — the range honestly reflects that past forecasts missed big months. It is not a guarantee.

**Step 8 – result**

| Month | Forecast | Past-error range |
|---|---|---|
| 2026-10 | 66.33 | 57.00 – 100.67 |
| 2026-11 | 66.33 | 57.00 – 100.67 |
| 2026-12 | 66.33 | 57.00 – 100.67 |
<!-- worked-example:end -->

## 10. Limitations (read before trusting a forecast)

* **12 months is little data.** Error measures from ~20 past tests are themselves uncertain; two
  methods 5 % apart are not reliably different.
* **No seasonality.** Yearly peaks (school reopening in June, exams in March) cannot be learned from
  one year; they show up as outliers and as a wide range. The owner's knowledge of the school
  calendar matters more than the model here.
* **Only past sales are used** — not prices, promotions, school orders, new competitors or
  stockouts. If an item was out of stock, its recorded sales understate demand, and the forecast
  will too.
* **Missing months are assumed to be zero** by default; this is wrong if sales were not entered.
* **Flat forecasts.** Except TREND, the methods forecast the same value for all three months.
* **New items** (< 6 months) get untested rule-based forecasts with no range.
* **The range is not a guarantee** and not a probability; real demand can fall outside it.
* Forecasts are fractional (e.g. 66.33 notebooks); turning them into whole packs to buy is the
  optimiser's job (Phase 6).
