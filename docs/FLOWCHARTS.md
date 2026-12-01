# Flowcharts

Flowcharts of the main processes in the Smart Demand Prediction & Optimization System. Each one follows the code
it names. The diagrams are written in Mermaid, which GitHub, VS Code (with a Mermaid extension) and many Markdown
viewers draw as pictures. Each chart is also explained in numbered steps, so it can be read where Mermaid is not
rendered. Formulas are in [ALGORITHMS_AND_FORMULAS.md](ALGORITHMS_AND_FORMULAS.md).

**Symbols:**

| Shape | Meaning |
|---|---|
| Rounded box | start or end |
| Rectangle | a step |
| Diamond | a decision |
| Cylinder | the database |
| Dashed arrow | an optional path |

## Figure 1 — Sales import (CSV / Excel)

Code: `services/import_service.py` (`preview_import`, `commit_import`), `io/tabular.py`, `io/parsing.py`.

```mermaid
flowchart TD
    S(["Owner uploads a .csv or .xlsx file"]) --> R{"File readable?<br/>type, size ≤ 5 MB, encoding"}
    R -- no --> E1["Show file error<br/>e.g. 'old .xls not supported'"] --> X(["Nothing saved"])
    R -- yes --> M["Read raw rows with spreadsheet row numbers<br/>suggest column mapping from header names"]
    M --> C{"All required columns mapped?"}
    C -- no --> E2["Error: 'required column not found'<br/>+ accepted names; for xlsx also names other sheets"] --> X
    C -- yes --> D{"Same file content imported before?<br/>SHA-256 per import kind"}
    D -- yes --> E3["Error: already imported on date …"] --> X
    D -- no --> V["Validate every row:<br/>SKU exists · date/month valid, not future ·<br/>quantity whole number · price ≥ 0 ·<br/>one source per item-month · no repeated month in file"]
    V --> P["Preview: row, column, problem, value<br/>errors block; warnings need consent"]
    P --> Q{"Any errors?"}
    Q -- yes --> X
    Q -- no --> W{"Warnings?"}
    W -- yes --> A{"Owner ticks<br/>'import anyway'?"}
    A -- no --> X
    A -- yes --> T
    W -- no --> T["Save pressed"]
    T --> RV["Inside one transaction: re-validate against the latest data"]
    RV --> Q2{"Still valid?"}
    Q2 -- no --> X
    Q2 -- yes --> DB[("Insert rows + import_batch + audit row<br/>COMMIT — all or nothing")]
    DB --> OK(["Import #n saved: new / replaced counts"])
```

Steps in words:

1. **Read.** The file is read exactly as it is. Every row keeps its row number from the original file.
2. **Map columns.** Common header names are recognised automatically, such as "qty" or "bill date". The owner
   can map other names by hand.
3. **Refuse a duplicate.** A file whose SHA-256 fingerprint was already imported is refused, even if it was
   renamed (D-038). The column check and the duplicate check run together, and both problems are reported at
   once. The chart shows them one after the other only for readability.
4. **Check every row and preview.** Nothing is saved at this stage.
5. **Save.** Saving re-checks everything inside one transaction, then writes all rows or none (D-037).

## Figure 2 — Forecasting one item

Code: `services/forecast_service.py`, `forecasting/series.py`, `quality.py`, `evaluation.py`, `engine.py`.

```mermaid
flowchart TD
    S(["Run forecast"]) --> SER["Build monthly series from v_monthly_sales:<br/>complete months only, latest 12,<br/>missing months = 0 and listed"]
    SER --> N0{"Any complete month?"}
    N0 -- no --> ND["Status NO_DATA<br/>explain: enter sales first"] --> SAVE
    N0 -- yes --> QC["Data-quality flags<br/>outliers, zeros, gaps… — data never changed"]
    QC --> N6{"n ≥ 6 months?"}
    N6 -- no --> RULE["Untested rule:<br/>MA3 if n ≥ 3, else MEAN<br/>status UNTESTED, no error figures, no range"]
    N6 -- yes --> BT["Backtest all 5 methods on the same origins<br/>t = 4 … n−1, horizons 1–3, no leakage"]
    BT --> MET["MAE, RMSE, bias, WAPE, skill per method"]
    MET --> SEL{"Lowest MAE;<br/>methods within 5 % → simplest,<br/>unless #124;bias#124; ≥ 75 % of MAE"}
    SEL --> MAN{"Manual method chosen<br/>by the owner?"}
    RULE --> MAN
    MAN -- yes --> MM["Use manual method;<br/>note what the rule would pick"]
    MAN -- no --> AUTO["Use the selected method"]
    MM --> FIT
    AUTO --> FIT["Fit chosen method on all n months<br/>→ 3 monthly forecasts, never < 0"]
    FIT --> RG{"Tested, ≥ 8 past errors<br/>and not all zero?"}
    RG -- yes --> RANGE["Range = forecast + P10…P90 of past errors"]
    RG -- no --> NR["No range; note why"]
    RANGE --> SAVE
    NR --> SAVE[("Save run: version, settings, SHA-256,<br/>series snapshot, scores, flags, explanation<br/>— immutable")]
    SAVE --> E(["Results table, chart, explanation"])
```

Steps in words:

1. **Prepare the series.**
2. **Flag the data** without changing it.
3. **Pick the method.** With fewer than 6 months, use the documented rule. Otherwise test every method on past
   months it did not see, and pick the least wrong by the documented rule.
4. **Forecast** with that method.
5. **Add a range** when it can be justified.
6. **Save everything,** so the forecast can be reproduced exactly later (`reproduce()`).

## Figure 3 — Purchase optimisation (one plan)

Code: `services/recommendation_service.py`, `optimization/targets.py`, `allocator.py`, `validator.py`.

```mermaid
flowchart TD
    S(["Create purchase plan<br/>budget, storage, review period, GST, cost basis"]) --> IN["Gather per item: latest forecast, stock,<br/>on order, safety stock, chosen offer<br/>preferred usable → else cheapest usable"]
    IN --> AS["Assess each item:<br/>cover = lead + review · target = ⌈D(cover)+S⌉<br/>need · protect · cover need · packs wanted"]
    AS --> ST{"Item status / supplier"}
    ST -- discontinued --> RD["ITEM_DISCONTINUED"]
    ST -- paused --> RP["ITEM_PAUSED"]
    ST -- no usable offer --> RN["NO_SUPPLIER"]
    ST -- no need --> R0["NO_NEED / NO_FORECAST"]
    ST -- buyable --> PR["Sort by priority:<br/>urgency → share missing → monthly demand → SKU"]
    PR --> P1["Pass 1 PROTECT: raise to 'protect' packs"]
    P1 --> P2["Pass 2 COVER: raise to 'cover need' packs"]
    P2 --> P3["Pass 3 BUFFER: raise to full target"]
    P3 --> FIT{{"Each raise: largest whole packs that fit<br/>remaining budget AND storage;<br/>0 or ≥ minimum order"}}
    FIT --> RC["Reason per line: FULL_TARGET · PARTIAL_BUDGET ·<br/>PARTIAL_STORAGE · NONE_* · MIN_ORDER_BLOCKED"]
    RD --> VAL
    RP --> VAL
    RN --> VAL
    R0 --> VAL
    RC --> VAL{"Independent validator:<br/>budget · storage · min order ·<br/>supplier · status"}
    VAL -- violation --> BUG(["Program error — plan NOT saved"])
    VAL -- ok --> SAVE[("Save plan + lines with input snapshots<br/>status DRAFT")]
    SAVE --> OWN{"Owner overrides a line?"}
    OWN -- yes --> OV{"Override breaks a limit?"}
    OV -- no supplier / paused --> REF["Refused"]
    OV -- budget/storage/min order --> ACC{"Owner accepts<br/>the stated violation?"}
    ACC -- no --> REF
    ACC -- yes --> STO["Store override + violation + audit"]
    OV -- no --> STO
    STO --> OWN
    OWN -- no --> FIN{"Finalise or discard<br/>after confirmation"}
    FIN --> LOCK(["Plan locked: FINALISED / DISCARDED"])
```

Steps in words:

1. **Work out each item's target and need.**
2. **Rule out** items that cannot or need not be bought, with a reason.
3. **Hand out money and space in three rounds,** in priority order.
4. **Re-check every limit independently.**
5. **Save** the plan as a draft.
6. **The owner can override** lines, with reasons. A violation must be explicitly accepted.
7. **Finalise or discard** once. The plan is then locked.

## Figure 4 — Jacobi and Gauss-Seidel iteration (Ax = b)

Code: `numerics/linear_iterative.py`.

```mermaid
flowchart TD
    S(["A, b, x0, tolerance, max iterations"]) --> V{"Valid input?<br/>square A ≤ 10×10, sizes match,<br/>finite numbers"}
    V -- no --> F1(["FAILED: message says what to fix"])
    V -- yes --> Z{"Zero on the diagonal?"}
    Z -- yes --> F2(["FAILED: reorder the equations"])
    Z -- no --> SG{"A singular?<br/>condition number > 1e12"}
    SG -- yes --> F3(["FAILED: no unique solution"])
    SG -- no --> CK["Compute ρ(T), diagonal dominance, condition number<br/>warnings: not dominant · ρ ≥ 1 · ill-conditioned"]
    CK --> IT["k = k + 1: new x from the formula<br/>Jacobi: old values only · GS: new values at once"]
    IT --> DV{"Change > 1e12 or not finite?"}
    DV -- yes --> DIV(["DIVERGED — no answer (table in Guided mode)"])
    DV -- no --> TOL{"max #124;x(k) − x(k−1)#124; < tolerance?"}
    TOL -- no --> LIM{"k = max iterations?"}
    LIM -- yes --> NC(["NOT_CONVERGED — no answer (table in Guided mode)"])
    LIM -- no --> IT
    TOL -- yes --> RES["Residual r = max #124;A·x − b#124;<br/>error estimate ρ/(1−ρ) × last change"]
    RES --> W1{"r > 1e3·tol·max(1,#124;b#124;)?"}
    W1 -- yes --> WR["Warning: large residual — badly scaled A"]
    W1 -- no --> OK
    WR --> OK(["CONVERGED — answer rounded to the tolerance's decimals"])
```

## Figure 5 — Power and inverse power method

Code: `numerics/power_methods.py`.

```mermaid
flowchart TD
    S(["A, x0, tolerance, max iterations, shift σ for inverse"]) --> V{"Valid square matrix?<br/>x0 non-zero?"}
    V -- no --> F(["FAILED"])
    V -- yes --> INV{"Inverse method?"}
    INV -- yes --> SING{"A − σI singular?"}
    SING -- yes --> F2(["FAILED: σ is an eigenvalue — move σ slightly"])
    SING -- no --> STEPI["y = solve (A − σI) y = x"]
    INV -- no --> STEPP["y = A·x"]
    STEPI --> SC
    STEPP --> SC["m = entry of y with largest #124;value#124;<br/>x = y / m"]
    SC --> T{"#124;m − m_prev#124; < tol AND<br/>max #124;x − x_prev#124; < tol?"}
    T -- no --> L{"max iterations reached?"}
    L -- yes --> NC(["NOT_CONVERGED — e.g. eigenvalues λ and −λ"])
    L -- no --> INV
    T -- yes --> LAM["λ = m, or λ = σ + 1/m for inverse"]
    LAM --> CC{"Cross-check with numpy.linalg.eigvals:<br/>is it the wanted eigenvalue?"}
    CC -- no --> W["Warning: converged to another eigenvalue — try a different x0"]
    CC -- yes --> OK
    W --> OK(["CONVERGED — eigenvalue + eigenvector, residual shown"])
```

## Figure 6 — Newton interpolation (forward, backward, divided differences)

Code: `numerics/interpolation.py`.

```mermaid
flowchart TD
    S(["x values, y values, point x*"]) --> V{"2–10 points, same length,<br/>no repeated x, finite?"}
    V -- no --> F(["FAILED: message"])
    V -- yes --> M{"Method"}
    M -- forward / backward --> EQ{"Equally spaced?<br/>relative tolerance 1e-9"}
    EQ -- no --> F2(["FAILED: names the uneven gap,<br/>suggests divided differences"])
    EQ -- yes --> DT["Difference table Δ or ∇<br/>p = (x* − x0)/h or (x* − xn)/h"]
    M -- divided differences --> DD["Divided-difference table<br/>f(x_i … x_j)"]
    DT --> SUM["Sum the Newton terms"]
    DD --> SUM
    SUM --> W{"x* outside the data range?<br/>degree > 6?"}
    W -- yes --> WARN["Warnings: extrapolation unreliable ·<br/>Runge oscillation possible"]
    W -- no --> OK
    WARN --> OK(["COMPUTED — P(x*) to 6 significant figures"])
```

## Figure 7 — Backup and restore

Code: `db/backup.py`, `services/backup_service.py`; owner guide [REPORTS_AND_RECOVERY.md](REPORTS_AND_RECOVERY.md).

```mermaid
flowchart TD
    subgraph Backup
      B0(["Create a backup now"]) --> B1["SQLite online-backup API → MODE_date_manual.db.partial"]
      B1 --> B2{"integrity_check and<br/>foreign_key_check OK?"}
      B2 -- no --> B3(["Backup failed — .partial deleted, nothing saved"])
      B2 -- yes --> B4["Rename to final name · audit row · operations.log"]
      B4 --> B5(["Saved: file, size, folder, contents"])
    end
    subgraph Restore
      R0(["Choose a backup or upload one"]) --> R1{"Readable · integrity OK ·<br/>same mode · schema not newer?"}
      R1 -- no --> R2(["Refused — nothing changed"])
      R1 -- yes --> R3{"Typed RESTORE<br/>and ticked?"}
      R3 -- no --> R4(["Button stays disabled"])
      R3 -- yes --> R6["Safety copy of the current database<br/>raw byte copy if it is damaged"]
      R6 --> R5{"Journal file present?<br/>another writer was interrupted"}
      R5 -- yes --> R2b([Refused — current database unchanged,<br/>safety copy kept])
      R5 -- no --> R7["Copy backup to .restoring, check again"]
      R7 --> R8["Atomic rename over the current file"]
      R8 --> R9["Open: migrate older backup · integrity check · RESTORE audit row"]
      R9 --> R10(["Restored — recovery guidance names the safety copy"])
    end
```

## Figure 8 — Data-mode guard

Code: `ui/state.py`, `db/database.py`.

```mermaid
flowchart LR
    U(["Owner clicks 'Switch to REAL shop data…'"]) --> C{"Ticks 'Yes, use REAL shop data'<br/>and presses Switch?"}
    C -- Cancel --> K(["Mode unchanged"])
    C -- yes --> CL["Clear all selections of the old mode"] --> M["data_mode = REAL"]
    M --> E{"data/real/shop.db exists?"}
    E -- no --> CR{"Owner confirms<br/>'Create real-shop database'?"}
    CR -- no --> W(["Nothing created"])
    CR -- yes --> NEW[("Create REAL database atomically;<br/>app_meta.mode = REAL")]
    E -- yes --> O{"Recorded mode = REAL?"}
    O -- no --> ERR(["ModeMismatchError — file refused"])
    O -- yes --> OK(["Pages show REAL data with green badge"])
    NEW --> OK
```
