# SCL Methods Lab — formulas, assumptions and limitations

The SCL Methods Lab is a **learning page**. It shows eight numerical methods step by step. It never reads or
changes shop data, and its results never feed forecasts or purchase recommendations (D-011, D-050).

| Topic | Method | Problem it solves | Iterative? |
|---|---|---|---|
| Linear systems | Jacobi iterative | A x = b | yes |
| Linear systems | Gauss-Seidel | A x = b | yes |
| Eigenvalues | Jacobi rotation | all eigenvalues/vectors of a **symmetric** A | yes |
| Eigenvalues | Power | eigenvalue of largest magnitude | yes |
| Eigenvalues | Inverse power | eigenvalue closest to a shift σ | yes |
| Interpolation | Newton forward | value between **equally spaced** points | no (direct) |
| Interpolation | Newton backward | value between **equally spaced** points | no (direct) |
| Interpolation | Newton divided differences | value between points with **any** spacing | no (direct) |

## 1. How the code is organised

```
app/app_pages/scl_lab.py          page title + one call            (layout only)
smartshop/ui/views/scl_lab_view.py inputs, Quick/Guided layout      (Streamlit, no maths)
smartshop/numerics/lab.py          METHODS (descriptions) + run()   (single entry point)
smartshop/numerics/linear_iterative.py, eigen_jacobi.py, power_methods.py, interpolation.py
smartshop/numerics/inputs.py       parsing + validation  →  InputError with a readable message
smartshop/numerics/result.py       MethodResult, Step, rounding helpers
```

`numerics` imports neither Streamlit nor SQLite (checked by `tests/unit/test_layering.py`). The algorithms
can therefore be tested without a browser or a database.

Every method returns a **MethodResult**. Its parts are:

* `status`, which is one of:
  * **CONVERGED**: the stopping criterion was met.
  * **COMPUTED**: a direct method finished.
  * **NOT_CONVERGED**: the iteration limit was reached.
  * **DIVERGED**: the values grew past 10¹².
  * **FAILED**: the method could not start, because of invalid input, a singular matrix and so on.
* `summary`, `display` (the answer rounded to a precision the method supports) and `warnings`.
* `steps`: each step has a title, the formula, the substituted values and the result. Guided Mode shows them.
* `table`: the iteration table or the difference table.
* `stopping_criterion` and `stop_reason`.

**An answer is shown only when the status is CONVERGED or COMPUTED.** NOT_CONVERGED and DIVERGED keep the
table so students can see what went wrong, but no answer is given. `lab.run()` never raises an exception.
Invalid input becomes a FAILED result whose message says what to fix.

**Quick Mode** shows the status, answer, warnings and stopping criterion, plus the inputs that were used.
**Guided Mode** adds the formula, the substituted values (the first iteration in full), the convergence check,
the iteration table, the stopping reason and a check of the final answer.

## 2. Input rules (all methods)

* Matrices are typed as rows separated by new lines or `;`, with numbers separated by spaces or commas,
  for example `4 1 2; 3 5 1; 1 1 3`. The maximum size is 10 × 10.
* Every row must have the same length. A, b and x0 must have matching sizes.
* Every entry must be a finite number. Text, `nan`, `inf` and true/false are rejected.
* The tolerance must be between 10⁻¹⁴ and 1.
* The maximum number of iterations must be a whole number from 1 to 10 000. It is always enforced.

## 3. Precision policy (no false precision)

* **Iterative methods** show the answer to *d* decimals, where *d* = ⌈−log₁₀(tolerance)⌉. For example,
  tolerance 0.0001 gives 4 decimals. The iteration table shows 2 more decimals, so small changes stay visible.
  Changes are shown in scientific notation.
* **A small last change does not prove a small error.** For Ax = b, the error is estimated as
  ‖x − x*‖ ≲ ρ/(1 − ρ) × (last change). If that estimate is larger than half a unit in the last shown
  decimal, a warning says that the last digit may be off.
  In the generated Jacobi example below, ρ = 0.736 and the last change is 8.9 × 10⁻⁵, so the estimate is
  ≈ 2.5 × 10⁻⁴. Gauss-Seidel on the same system has ρ = 0.2, so its estimate is far smaller.
* **Interpolation** is shown to 6 significant figures. Its accuracy depends on the data and on whether a
  polynomial suits the function, not on a tolerance.
* A residual check (max |A·x − b| or max |A·v − λv|) is shown for every converged answer.

## 4. Linear systems A x = b

Split A = D + L + U: D is the diagonal, L the strictly lower part and U the strictly upper part.

**Jacobi iterative method** (uses only the values from the previous iteration):

    x_i(k+1) = ( b_i − Σ_{j≠i} a_ij · x_j(k) ) / a_ii          iteration matrix T_J = −D⁻¹(L + U)

**Gauss-Seidel** (uses each new value as soon as it is computed):

    x_i(k+1) = ( b_i − Σ_{j<i} a_ij · x_j(k+1) − Σ_{j>i} a_ij · x_j(k) ) / a_ii    T_GS = −(D + L)⁻¹U

**Stopping criterion:** stop when max_i |x_i(k) − x_i(k−1)| < tolerance, or when the iteration limit is reached.

**Convergence.** Both methods converge **for every starting vector if and only if the spectral radius
ρ(T) < 1**. The spectral radius is the largest |eigenvalue| of T. The page computes ρ(T) before iterating
and shows it. Two simpler tests are *sufficient but not necessary*:

* If A is strictly diagonally dominant (|a_ii| > Σ_{j≠i}|a_ij| in every row), both methods converge.
* If A is symmetric positive-definite, Gauss-Seidel converges.

A matrix that fails these tests may still converge, for example the SPD matrix in the tests. That is why
failing them is reported only as a warning, not as an error. Gauss-Seidel usually needs fewer iterations
(8 against 32 in the example below), but it is not guaranteed to be faster for every matrix.

**Checks before iterating:**

* a zero on the diagonal → FAILED (division by a_ii); reorder the equations;
* a singular A (condition number > 10¹²) → FAILED, because there is no unique solution;
* a condition number > 10⁸ → a warning that digits may be lost;
* ρ(T) ≥ 1 → a warning that convergence is not expected.
* after convergence, a residual max |A·x − b| > 10³ · tolerance · max(1, max |b|) → a warning that A·x does not
  reproduce b closely, which usually means A is badly scaled (added in Phase 10, QA-02).

The page still iterates when ρ(T) ≥ 1, so students can watch the method diverge.

## 5. Eigenvalues

### 5.1 Jacobi rotation method (symmetric A only)

This is **not** the Jacobi method of §4. It has the same name (the same mathematician) but solves a different
problem. Each step does the following:

1. Choose the largest off-diagonal entry a_pq.
2. Rotate in the (p, q) plane so that this entry becomes zero:
   `tan 2θ = 2a_pq / (a_pp − a_qq)`. If a_pp = a_qq, θ = π/4.
3. Update A ← Pᵀ A P and V ← V P.

Rotations keep the eigenvalues unchanged. The diagonal of A converges to the eigenvalues, and the columns of
V converge to the eigenvectors.

* **Stopping criterion:** stop when the largest |off-diagonal entry| < tolerance, or when the rotation limit
  is reached.
* **Requirement:** A must be symmetric (|a_ij − a_ji| ≤ 10⁻¹⁰ × the largest entry). A non-symmetric A is
  rejected, because it may have complex eigenvalues. For a symmetric A the method always converges.
* **Presentation:** eigenvalues are listed from largest to smallest. Each eigenvector is scaled to length 1,
  with its largest component made positive.

### 5.2 Power method

    y(k) = A·x(k−1);   m_k = entry of y(k) with the largest |value|;   x(k) = y(k)/m_k;   λ ≈ m_k

* **Stopping criterion:** stop when |m_k − m_(k−1)| < tol **and** max |x(k) − x(k−1)| < tol, or when the
  iteration limit is reached.
* **Converges when** exactly one eigenvalue is strictly largest in magnitude **and** x0 has a component along
  its eigenvector.
* The speed depends on |λ₂/λ₁|.
* **It fails, with the status NOT_CONVERGED, when** two eigenvalues tie in magnitude: λ and −λ, or a complex
  pair. The example with eigenvalues 3 and −3 below shows the iterates swapping forever.
* **Cross-check:** every converged result is compared with `numpy.linalg.eigvals`. A converged iteration is
  always *an* eigenpair, but not necessarily the *dominant* one. For example, A = [[2,1],[1,2]] with
  x0 = (1, −1) converges to λ = 1, because x0 has no component along the eigenvector for λ = 3. The page then
  warns: “try a different x0”.

### 5.3 Inverse power method (shift σ)

    solve (A − σI)·y(k) = x(k−1);   scale as above;   λ = σ + 1/m_k

The method finds the eigenvalue **closest to σ**; with σ = 0, that is the smallest in magnitude. It works
because (A − σI)⁻¹ has eigenvalues 1/(λ − σ), and the largest of these belongs to the λ nearest σ. The
inverse matrix is never formed; each step solves a linear system instead.

* **Singularity handling:** if σ is (numerically) an eigenvalue, A − σI is singular. The result is FAILED,
  with the advice to move σ slightly.
* If A − σI is ill-conditioned (condition number > 10⁸), a warning is shown.
* If σ lies exactly midway between two eigenvalues, the method does not converge, and the message says so.

## 6. Interpolation

All three methods give **the same polynomial** of degree ≤ n − 1 through the n points, because that polynomial
is unique. They differ in how the terms are organised.

**Newton forward** (equal spacing h; best near the start of the table):

    p = (x − x0)/h
    P(x) = y0 + pΔy0 + p(p−1)/2!·Δ²y0 + p(p−1)(p−2)/3!·Δ³y0 + …,   Δy_i = y_(i+1) − y_i

**Newton backward** (equal spacing h; best near the end of the table):

    p = (x − xn)/h
    P(x) = yn + p∇yn + p(p+1)/2!·∇²yn + p(p+1)(p+2)/3!·∇³yn + …,   ∇y_i = y_i − y_(i−1)

The forward table is top-aligned, so the first row holds the values the formula uses. The backward table is
bottom-aligned, so the last row holds yn, ∇yn, ∇²yn, …

**Newton divided differences** (any distinct x, in any order):

    f[x_i..x_j] = (f[x_(i+1)..x_j] − f[x_i..x_(j−1)]) / (x_j − x_i)
    P(x) = f[x0] + (x−x0)f[x0,x1] + (x−x0)(x−x1)f[x0,x1,x2] + …

**Validation:**

* at least 2 and at most 10 points;
* x and y of the same length;
* no repeated x;
* for forward and backward, x increasing **and equally spaced** (relative tolerance 10⁻⁹). Otherwise the
  result is FAILED, with a message that names the uneven gap and suggests divided differences.

**Warnings (not errors):**

* **Extrapolation:** x lies outside [x_min, x_max], so the result may be very inaccurate.
* **Runge's phenomenon:** for degree > 6, high-degree polynomials can oscillate between points.
* **Precision note:** results are shown to 6 significant figures.

Interpolation is **not** a demand-forecasting method in this project (D-011, D-040). Future months lie outside
the data range, so using it there would be extrapolation.

## 7. Limitations (stated honestly)

* The Lab handles small classroom problems only: at most 10 × 10 matrices and 10 points. The step tables are
  meant to be read.
* Diagonal dominance and ρ(T) describe convergence for *every* x0. A particular x0 can still behave
  differently in finite precision or within the iteration limit.
* ρ(T) and the cross-checks use NumPy's eigenvalue routines. They are shown for verification, not as the
  method's own answer.
* The power methods return one eigenvalue only. The Jacobi rotation method is limited to symmetric matrices.
* Floating-point arithmetic means results near singular or ill-conditioned matrices may have few correct
  digits. The condition-number warning flags this case.

## 8. Worked examples (generated from the code)

<!-- scl-examples:start -->
_Generated by `python scripts/scl_examples.py --write` from the real code; a test fails if this section and the code disagree._

### Jacobi iterative method — diagonally dominant system

*Method:* Jacobi iterative method (linear system Ax = b)  
*Inputs:* A = `4 1 2; 3 5 1; 1 1 3`, b = `4 7 3`, x0 = `0 0 0`, tolerance = `0.0001`, max_iterations = `100`

**Status: CONVERGED** — CONVERGED in 32 iterations: x = (0.5000, 1.0000, 0.5000)

> ⚠ Estimated error ≈ 2.5e-04 is larger than the shown precision (±5e-05): the last displayed digit may be off. Use a smaller tolerance for more correct digits.

1. **Iteration formula**

   ```
   x_i(k+1) = ( b_i − Σ_{j≠i} a_ij·x_j(k) ) / a_ii
   ```

2. **Convergence check before iterating**

   ```
   converges for every x0  ⇔  ρ(T) < 1;   T = −D⁻¹(L+U)
   ```

   ```
   diagonally dominant: yes
   ```

   → ρ(T) = 0.7361 → convergence expected

3. **Iteration 1 in full (starting from x0 = (0.0000, 0.0000, 0.0000))**

   ```
   Jacobi uses only the previous values
   ```

   ```
   x1(1) = ( 4 − (1)(0.0000) − (2)(0.0000) ) / 4 = 1.0000
   x2(1) = ( 7 − (3)(0.0000) − (1)(0.0000) ) / 5 = 1.4000
   x3(1) = ( 3 − (1)(0.0000) − (1)(0.0000) ) / 3 = 1.0000
   ```

4. **Stopping criterion**

   ```
   stop when max_i |x_i(k) − x_i(k−1)| < 0.0001  or  k = 100
   ```

   → max |x(k) − x(k−1)| = 8.94e-05 < tolerance 0.0001 at iteration 32

5. **Answer and check**

   ```
   residual r = max |A·x − b|
   ```

   ```
   x = (0.5000, 1.0000, 0.5000)
   ```

   → r = 3.29e-04; direct solution for comparison: (0.5000, 1.0000, 0.5000)

6. **How accurate is the answer?**

   ```
   estimated error ≲ ρ/(1 − ρ) × last change
   ```

   ```
   0.7361/(1 − 0.7361) × 8.94e-05
   ```

   → ≈ 2.5e-04

| k | x1 | x2 | x3 | max change |
|---|---|---|---|---|
| 1 | 1.000000 | 1.400000 | 1.000000 | 1.40e+00 |
| 2 | 0.150000 | 0.600000 | 0.200000 | 8.50e-01 |
| 3 | 0.750000 | 1.270000 | 0.750000 | 6.70e-01 |
| 4 | 0.307500 | 0.800000 | 0.326667 | 4.70e-01 |
| 5 | 0.636667 | 1.150167 | 0.630833 | 3.50e-01 |
| … | | | | |
| 32 | 0.499965 | 0.999962 | 0.499967 | 8.94e-05 |


### Gauss-Seidel — same system

*Method:* Gauss-Seidel iterative method (linear system Ax = b)  
*Inputs:* A = `4 1 2; 3 5 1; 1 1 3`, b = `4 7 3`, x0 = `0 0 0`, tolerance = `0.0001`, max_iterations = `100`

**Status: CONVERGED** — CONVERGED in 8 iterations: x = (0.5000, 1.0000, 0.5000)

1. **Iteration formula**

   ```
   x_i(k+1) = ( b_i − Σ_{j<i} a_ij·x_j(k+1) − Σ_{j>i} a_ij·x_j(k) ) / a_ii
   ```

2. **Convergence check before iterating**

   ```
   converges for every x0  ⇔  ρ(T) < 1;   T = −(D+L)⁻¹U
   ```

   ```
   diagonally dominant: yes
   ```

   → ρ(T) = 0.2000 → convergence expected

3. **Iteration 1 in full (starting from x0 = (0.0000, 0.0000, 0.0000))**

   ```
   Gauss-Seidel uses each new value immediately
   ```

   ```
   x1(1) = ( 4 − (1)(0.0000) − (2)(0.0000) ) / 4 = 1.0000
   x2(1) = ( 7 − (3)(1.0000) − (1)(0.0000) ) / 5 = 0.8000
   x3(1) = ( 3 − (1)(1.0000) − (1)(0.8000) ) / 3 = 0.4000
   ```

4. **Stopping criterion**

   ```
   stop when max_i |x_i(k) − x_i(k−1)| < 0.0001  or  k = 100
   ```

   → max |x(k) − x(k−1)| = 2.56e-05 < tolerance 0.0001 at iteration 8

5. **Answer and check**

   ```
   residual r = max |A·x − b|
   ```

   ```
   x = (0.5000, 1.0000, 0.5000)
   ```

   → r = 2.05e-05; direct solution for comparison: (0.5000, 1.0000, 0.5000)

6. **How accurate is the answer?**

   ```
   estimated error ≲ ρ/(1 − ρ) × last change
   ```

   ```
   0.2000/(1 − 0.2000) × 2.56e-05
   ```

   → ≈ 6.4e-06

| k | x1 | x2 | x3 | max change |
|---|---|---|---|---|
| 1 | 1.000000 | 0.800000 | 0.400000 | 1.00e+00 |
| 2 | 0.600000 | 0.960000 | 0.480000 | 4.00e-01 |
| 3 | 0.520000 | 0.992000 | 0.496000 | 8.00e-02 |
| 4 | 0.504000 | 0.998400 | 0.499200 | 1.60e-02 |
| 5 | 0.500800 | 0.999680 | 0.499840 | 3.20e-03 |
| … | | | | |
| 8 | 0.500006 | 0.999997 | 0.499999 | 2.56e-05 |


### Jacobi iterative method — a system where it diverges

*Method:* Jacobi iterative method (linear system Ax = b)  
*Inputs:* A = `1 2; 3 1`, b = `3 4`, x0 = `0 0`, tolerance = `0.0001`, max_iterations = `50`

**Status: DIVERGED** — DIVERGED: the changes grew beyond 1e+12 at iteration 31: the method diverges. No answer is reported.

> ⚠ A is not strictly diagonally dominant (row 1: |1| ≤ 2; row 2: |1| ≤ 3), so convergence is not guaranteed by that test.
> ⚠ Spectral radius ρ(T) = 2.4495 ≥ 1: the iteration is not expected to converge.

1. **Iteration formula**

   ```
   x_i(k+1) = ( b_i − Σ_{j≠i} a_ij·x_j(k) ) / a_ii
   ```

2. **Convergence check before iterating**

   ```
   converges for every x0  ⇔  ρ(T) < 1;   T = −D⁻¹(L+U)
   ```

   ```
   diagonally dominant: no
   ```

   → ρ(T) = 2.4495 → NOT expected to converge

3. **Iteration 1 in full (starting from x0 = (0.0000, 0.0000))**

   ```
   Jacobi uses only the previous values
   ```

   ```
   x1(1) = ( 3 − (2)(0.0000) ) / 1 = 3.0000
   x2(1) = ( 4 − (3)(0.0000) ) / 1 = 4.0000
   ```

4. **Stopping criterion**

   ```
   stop when max_i |x_i(k) − x_i(k−1)| < 0.0001  or  k = 50
   ```

   → the changes grew beyond 1e+12 at iteration 31: the method diverges

| k | x1 | x2 | max change |
|---|---|---|---|
| 1 | 3.000000 | 4.000000 | 4.00e+00 |
| 2 | -5.000000 | -5.000000 | 9.00e+00 |
| 3 | 13.000000 | 19.000000 | 2.40e+01 |
| 4 | -35.000000 | -35.000000 | 5.40e+01 |
| 5 | 73.000000 | 109.000000 | 1.44e+02 |
| … | | | |
| 31 | 940369969153.000000 | 1410554953729.000000 | 1.88e+12 |


### Jacobi rotation method — symmetric 3 × 3

*Method:* Jacobi rotation method (eigenvalues of a symmetric matrix)  
*Inputs:* A = `4 1 0; 1 3 1; 0 1 2`, tolerance = `1e-06`, max_iterations = `50`

**Status: CONVERGED** — CONVERGED: eigenvalues 4.732051, 3.000000, 1.267949

1. **Rotation rule**

   ```
   choose the largest |a_pq| (p < q);  tan 2θ = 2a_pq / (a_pp − a_qq);  A ← Pᵀ A P;  V ← V P
   ```

   ```
   The rotation P equals the identity except P_pp = P_qq = cos θ, P_pq = −sin θ, P_qp = sin θ.
   ```

2. **Rotation 1: largest off-diagonal a_12 = 1**

   ```
   θ = ½·atan( 2a_pq / (a_pp − a_qq) )
   ```

   ```
   θ = ½·atan( 2·1 / (4 − 3) ) = 0.553574 rad
   ```

   → A after rotation 1 = (4.618034, 0.000000, 0.525731); (0.000000, 2.381966, 0.850651); (0.525731, 0.850651, 2.000000)

3. **Stopping criterion**

   ```
   stop when max |a_ij| (i ≠ j) < 1e-06  or  50 rotations
   ```

   → largest |off-diagonal| = 3.84e-07 < tolerance 1e-06 after 7 rotation(s)

4. **Eigenpairs (diagonal of the final A; columns of V)**

   ```
   check: max |A·v − λ·v|
   ```

   ```
   λ1 = 4.732051,  v1 = (0.788675, 0.577350, 0.211325)
   λ2 = 3.000000,  v2 = (-0.577350, 0.577350, 0.577350)
   λ3 = 1.267949,  v3 = (0.211325, -0.577350, 0.788675)
   ```

   → residual = 3.03e-07

| rotation | (p,q) | a_pq zeroed | θ (rad) | largest \|off-diagonal\| after |
|---|---|---|---|---|
| 1 | (1,2) | 1 | 0.55357436 | 8.51e-01 |
| 2 | (2,3) | 0.850651 | 0.67497226 | 4.10e-01 |
| 3 | (1,3) | 0.410451 | 0.12194465 | 3.26e-01 |
| 4 | (1,2) | 0.326077 | 0.19291698 | 3.92e-02 |
| 5 | (2,3) | -0.0392203 | -0.02265182 | 7.66e-03 |
| … | | | | |
| 7 | (1,2) | 0.000173533 | 0.00010019 | 3.84e-07 |


### Power method

*Method:* Power method (dominant eigenvalue)  
*Inputs:* A = `2 1; 1 2`, x0 = `1 0`, tolerance = `0.0001`, max_iterations = `100`

**Status: CONVERGED** — CONVERGED in 11 iterations: λ = 3.0000, eigenvector (1.0000, 1.0000)

1. **Iteration formula**

   ```
   y(k) = A·x(k−1);  m_k = entry of y(k) with largest |·|;  x(k) = y(k)/m_k;  λ ≈ m_k
   ```

2. **Iteration 1 in full**

   ```
   y = A·x0
   ```

   ```
   y(1) = (2.0000, 1.0000);  m_1 = 2.0000;  x(1) = y/m = (1.0000, 0.5000)
   ```

   → λ estimate = 2.0000

3. **Stopping criterion**

   ```
   stop when |m_k − m_(k−1)| < 0.0001 and max |x(k) − x(k−1)| < 0.0001, or k = 100
   ```

   → |m_k − m_(k−1)| = 6.77e-05 and max |x(k) − x(k−1)| = 2.26e-05 are both < tolerance 0.0001 at iteration 11

4. **Answer and check**

   ```
   residual = max |A·x − λ·x|
   ```

   ```
   λ = 3.0000,  x = (1.0000, 1.0000)
   ```

   → residual = 4.52e-05

5. **Cross-check (numpy.linalg.eigvals, for verification only)**

   ```
   eigenvalue of largest magnitude
   ```

   ```
   all eigenvalues: 3, 1
   ```

   → expected ≈ 3

| k | x1 | x2 | m_k (scale) | λ estimate | max change in x |
|---|---|---|---|---|---|
| 1 | 1.000000 | 0.500000 | 2.000000 | 2.000000 | 5.00e-01 |
| 2 | 1.000000 | 0.800000 | 2.500000 | 2.500000 | 3.00e-01 |
| 3 | 1.000000 | 0.928571 | 2.800000 | 2.800000 | 1.29e-01 |
| 4 | 1.000000 | 0.975610 | 2.928571 | 2.928571 | 4.70e-02 |
| 5 | 1.000000 | 0.991803 | 2.975610 | 2.975610 | 1.62e-02 |
| … | | | | | |
| 11 | 1.000000 | 0.999989 | 2.999966 | 2.999966 | 2.26e-05 |


### Power method — eigenvalues 3 and −3 (equal magnitude)

*Method:* Power method (dominant eigenvalue)  
*Inputs:* A = `0 3; 3 0`, x0 = `1 0`, tolerance = `0.0001`, max_iterations = `30`

**Status: NOT_CONVERGED** — NOT_CONVERGED: reached the maximum of 30 iterations; the estimates are still changing. Possible causes: two eigenvalues of equal magnitude (e.g. λ and −λ, or a complex pair), or slow convergence. No answer is reported.

1. **Iteration formula**

   ```
   y(k) = A·x(k−1);  m_k = entry of y(k) with largest |·|;  x(k) = y(k)/m_k;  λ ≈ m_k
   ```

2. **Iteration 1 in full**

   ```
   y = A·x0
   ```

   ```
   y(1) = (0.0000, 3.0000);  m_1 = 3.0000;  x(1) = y/m = (0.0000, 1.0000)
   ```

   → λ estimate = 3.0000

3. **Stopping criterion**

   ```
   stop when |m_k − m_(k−1)| < 0.0001 and max |x(k) − x(k−1)| < 0.0001, or k = 30
   ```

   → reached the maximum of 30 iterations; the estimates are still changing. Possible causes: two eigenvalues of equal magnitude (e.g. λ and −λ, or a complex pair), or slow convergence.

| k | x1 | x2 | m_k (scale) | λ estimate | max change in x |
|---|---|---|---|---|---|
| 1 | 0.000000 | 1.000000 | 3.000000 | 3.000000 | 1.00e+00 |
| 2 | 1.000000 | 0.000000 | 3.000000 | 3.000000 | 1.00e+00 |
| 3 | 0.000000 | 1.000000 | 3.000000 | 3.000000 | 1.00e+00 |
| 4 | 1.000000 | 0.000000 | 3.000000 | 3.000000 | 1.00e+00 |
| 5 | 0.000000 | 1.000000 | 3.000000 | 3.000000 | 1.00e+00 |
| … | | | | | |
| 30 | 1.000000 | 0.000000 | 3.000000 | 3.000000 | 1.00e+00 |


### Inverse power method (σ = 0: smallest eigenvalue)

*Method:* Inverse power method (eigenvalue closest to a shift σ)  
*Inputs:* A = `2 1; 1 2`, x0 = `1 0`, shift = `0.0`, tolerance = `0.0001`, max_iterations = `100`

**Status: CONVERGED** — CONVERGED in 10 iterations: λ = 1.0000, eigenvector (1.0000, -1.0000)

1. **Iteration formula**

   ```
   solve (A − σI)·y(k) = x(k−1);  m_k = entry of y(k) with largest |·|;  x(k) = y(k)/m_k;  λ = σ + 1/m_k
   ```

2. **Iteration 1 in full**

   ```
   solve (A − σI)y = x0
   ```

   ```
   y(1) = (0.6667, -0.3333);  m_1 = 0.6667;  x(1) = y/m = (1.0000, -0.5000)
   ```

   → λ estimate = 1.5000 ( = 0 + 1/0.6667 )

3. **Stopping criterion**

   ```
   stop when |m_k − m_(k−1)| < 0.0001 and max |x(k) − x(k−1)| < 0.0001, or k = 100
   ```

   → |m_k − m_(k−1)| = 6.77e-05 and max |x(k) − x(k−1)| = 6.77e-05 are both < tolerance 0.0001 at iteration 10

4. **Answer and check**

   ```
   residual = max |A·x − λ·x|
   ```

   ```
   λ = 1.0000,  x = (1.0000, -1.0000)
   ```

   → residual = 6.77e-05

5. **Cross-check (numpy.linalg.eigvals, for verification only)**

   ```
   eigenvalue closest to σ
   ```

   ```
   all eigenvalues: 3, 1
   ```

   → expected ≈ 1

| k | x1 | x2 | m_k (scale) | λ estimate | max change in x |
|---|---|---|---|---|---|
| 1 | 1.000000 | -0.500000 | 0.666667 | 1.500000 | 5.00e-01 |
| 2 | 1.000000 | -0.800000 | 0.833333 | 1.200000 | 3.00e-01 |
| 3 | 1.000000 | -0.928571 | 0.933333 | 1.071429 | 1.29e-01 |
| 4 | 1.000000 | -0.975610 | 0.976190 | 1.024390 | 4.70e-02 |
| 5 | 1.000000 | -0.991803 | 0.991870 | 1.008197 | 1.62e-02 |
| … | | | | | |
| 10 | 1.000000 | -0.999966 | 0.999966 | 1.000034 | 6.77e-05 |


### Inverse power method — σ equal to an eigenvalue

*Method:* Inverse power method (eigenvalue closest to a shift σ)  
*Inputs:* A = `2 1; 1 2`, x0 = `1 0`, shift = `1`, tolerance = `0.0001`, max_iterations = `50`

**Status: FAILED** — Not computed: A − σI is singular for σ = 1: σ is (numerically) an eigenvalue of A, so (A − σI)y = x has no unique solution. Move σ slightly (e.g. σ + 0.01) — a shift close to an eigenvalue converges quickly.


### Newton forward interpolation

*Method:* Newton forward interpolation (equal spacing)  
*Inputs:* x = `1 2 3 4`, y = `1 8 27 64`, at = `1.5`

**Status: COMPUTED** — P(1.5) = 3.375 (degree-3 polynomial through 4 points)

> ⚠ Shown to 6 significant figures; the result cannot be more accurate than the y data and the assumption that a polynomial describes the function.

1. **Equal spacing check**

   ```
   h = x_(i+1) − x_i must be constant
   ```

   ```
   h = 1 for all 3 gaps
   ```

   → OK

2. **Difference table**

   ```
   Δ^k y_i = Δ^(k−1) y_(i+1) − Δ^(k−1) y_i
   ```

   ```
   see the table below; the formula uses the first row
   ```

3. **Parameter p**

   ```
   p = (x − x0)/h
   ```

   ```
   p = (1.5 − 1) / 1
   ```

   → p = 0.5

4. **Terms of the formula**

   ```
   P(x) = y0 + pΔy0 + p(p−1)/2!·Δ²y0 + …
   ```

   ```
   k=0: [1/0!] · Δ^0y = 1 × 1 = 1   (sum 1)
   k=1: [p/1!] · Δ^1y = 0.5 × 7 = 3.5   (sum 4.5)
   k=2: [p·(p−1)/2!] · Δ^2y = -0.125 × 12 = -1.5   (sum 3)
   k=3: [p·(p−1)·(p−2)/3!] · Δ^3y = 0.0625 × 6 = 0.375   (sum 3.375)
   ```

   → P(1.5) = 3.375

| x | y | Δ^1y | Δ^2y | Δ^3y |
|---|---|---|---|---|
| 1 | 1 | 7 | 12 | 6 |
| 2 | 8 | 19 | 18 |  |
| 3 | 27 | 37 |  |  |
| 4 | 64 |  |  |  |


### Newton backward interpolation

*Method:* Newton backward interpolation (equal spacing)  
*Inputs:* x = `1 2 3 4`, y = `1 8 27 64`, at = `3.5`

**Status: COMPUTED** — P(3.5) = 42.875 (degree-3 polynomial through 4 points)

> ⚠ Shown to 6 significant figures; the result cannot be more accurate than the y data and the assumption that a polynomial describes the function.

1. **Equal spacing check**

   ```
   h = x_(i+1) − x_i must be constant
   ```

   ```
   h = 1 for all 3 gaps
   ```

   → OK

2. **Difference table**

   ```
   ∇^k y_i = ∇^(k−1) y_(i+1) − ∇^(k−1) y_i
   ```

   ```
   see the table below; the formula uses the last row
   ```

3. **Parameter p**

   ```
   p = (x − xn)/h
   ```

   ```
   p = (3.5 − 4) / 1
   ```

   → p = -0.5

4. **Terms of the formula**

   ```
   P(x) = yn + p∇yn + p(p+1)/2!·∇²yn + …
   ```

   ```
   k=0: [1/0!] · ∇^0y = 1 × 64 = 64   (sum 64)
   k=1: [p/1!] · ∇^1y = -0.5 × 37 = -18.5   (sum 45.5)
   k=2: [p·(p+1)/2!] · ∇^2y = -0.125 × 18 = -2.25   (sum 43.25)
   k=3: [p·(p+1)·(p+2)/3!] · ∇^3y = -0.0625 × 6 = -0.375   (sum 42.875)
   ```

   → P(3.5) = 42.875

| x | y | ∇^1y | ∇^2y | ∇^3y |
|---|---|---|---|---|
| 1 | 1 |  |  |  |
| 2 | 8 | 7 |  |  |
| 3 | 27 | 19 | 12 |  |
| 4 | 64 | 37 | 18 | 6 |


### Newton forward — unequal spacing is rejected

*Method:* Newton forward interpolation (equal spacing)  
*Inputs:* x = `1 2 4 5`, y = `1 8 64 125`, at = `3`

**Status: FAILED** — Not computed: x values are not equally spaced (h = 1, but 4 − 2 = 2). Newton forward/backward need equal spacing — use divided-difference interpolation for uneven spacing.


### Divided differences — unequal spacing

*Method:* Newton divided-difference interpolation (any spacing)  
*Inputs:* x = `0 1 3`, y = `1 3 2`, at = `2`

**Status: COMPUTED** — P(2) = 3.33333 (degree-2 polynomial through 3 points)

> ⚠ Shown to 6 significant figures; the result cannot be more accurate than the y data and the assumption that a polynomial describes the function.

1. **Spacing**

   ```
   divided differences allow any distinct x values
   ```

   ```
   uneven spacing
   ```

   → OK

2. **Divided differences**

   ```
   f[xi..xj] = (f[xi+1..xj] − f[xi..xj−1]) / (xj − xi)
   ```

   ```
   f[x0..x1] = (3 − 1) / (1 − 0) = 2
   f[x0..x2] = (-0.5 − 2) / (3 − 0) = -0.833333
   ```

3. **Newton's form**

   ```
   P(x) = f[x0] + (x−x0)f[x0,x1] + (x−x0)(x−x1)f[x0,x1,x2] + …
   ```

   ```
   k=0: 1 · f[x0..x0] = 1 × 1 = 1   (sum 1)
   k=1: (x−0) · f[x0..x1] = 2 × 2 = 4   (sum 5)
   k=2: (x−0)(x−1) · f[x0..x2] = 2 × -0.833333 = -1.66667   (sum 3.33333)
   ```

   → P(2) = 3.33333

| x | f[x] | order 1 | order 2 |
|---|---|---|---|
| 0 | 1 | 2 | -0.833333 |
| 1 | 3 | -0.5 |  |
| 3 | 2 |  |  |

<!-- scl-examples:end -->
