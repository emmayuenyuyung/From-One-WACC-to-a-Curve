# Method

## 1. Curve fit

Eleven constant-maturity Treasury yields (1m, 3m, 6m, 1y, 2y, 3y, 5y, 7y, 10y, 20y, 30y)
are converted into an observation system on monthly discount factors `d_m`, `m = 1..360`.
The first three are zero-coupon bill rows; the rest are semi-annual par-bond rows.

```
min_d  sum_i w_i (A_i d - b_i)^2  +  lambda * ||D3 d||^2
s.t.   d_m - d_{m+1} >= 0            (no arbitrage)
       D2 d >= 0                     (convexity prior)
       d_min <= d_m <= 1             (bounds)
```

`lambda` smooths changes in curvature; the base value is 1, chosen as the least smoothing
that keeps the curve stable to solver tolerance. The problem is strictly convex
(`Q = 2(A'WA + lambda D3'D3) + eps I`), so the solution is unique.

## 2. Corporate level

```
z_a  = -ln d(a) / a
pi   = WACC_cc - z_10
D(t) = exp(-pi t) d(t)
```

so the corporate zero rate equals WACC at ten years. WACC is bottom-up:

```
WACC_cc = r_f + [ w_e beta ERP + w_d (1-T) s_d - w_d T r_f ]
```

The bracket is `pi`; equity earns `r_f + beta ERP`, debt costs `r_f + s_d` and receives the
tax shield `T`. Because the bracket contains `-w_d T r_f`, `pi` moves slightly with the
curve's 10y zero.

## 3. Value ladder

One FCFF forecast, three discounting choices:

| Rung | Explicit period | Terminal |
|---|---|---|
| `V_F` | one WACC, annual compounding | Gordon at WACC |
| `V_T` | curve to 30y | WACC tail |
| `V_C` | curve to 30y | curve's own `f30` |

The terminal value is not one Gordon formula on the curve. `V_C` discounts the explicit
FCFF on `D(t) = exp(-pi t) d(t)` and then continues the same path to 30 years, with a
geometric tail beyond it:

```
TV_N = sum_{k=1..30-N} fcf_N (1+g)^k D(N+k)/D(N)
       + fcf_N (1+g)^(30-N) * D(30)/D(N) * q/(1-q)
q    = (1+g) exp(-f30)
```

`f30` is the **FCFF perpetuity rate**, not the Treasury forward. It is the average 20–30y
forward on the fitted curve, shifted by the same `pi` that shifts the curve:

```
f30 = (30 z30 - 20 z20)/10 + pi
```

The `+ pi` is not optional. `D(t)` already carries `exp(-pi t)`, so a perpetuity discounted
on the corporate curve must use the corporate forward. Taking the formula above without
`+ pi` moves `V_C` by about +25% on the 2026-06-30 curve, which is why it is written out
here rather than described as "the curve's own forward".

The forward is held flat after year 30. In code, `f30` is the average of the final ten
years, `ln(d[240]/d[360])/10 + pi`; the last monthly forward and the last yearly forward
are materially different at the grid boundary and are exposed by `forward_candidates` but
not written to the run outputs. `V_T` is the same construction with `f30` replaced by
`WACC_cc`.

`y_eff` is the flat rate at which the Gordon model reproduces `V_C`; it is a model-equivalent
rate, not a market-implied one.

## 4. Reverse DCF

```
EV_mkt = price * diluted shares + net debt + minorities
g*: V_C(g*; D(t), pi) = EV_mkt
y*: V_F(y*; g fixed)  = EV_mkt
```

`g*` is solved with the curve and `pi` fixed and is required to lie below `f30`; `y*` is the
flat rate that reproduces the market EV at the registered growth.

## 5. FCFF

```
FCFF_t = EBIT_t (1 - T) + D&A_t - CapEx_t - delta NWC_t
```

Revenue starts from historical CAGR and fades linearly to `g` over five years; EBIT, D&A and
CapEx use three-year average ratios; `delta NWC = NWC intensity * delta Revenue`. Tax is
applied to EBIT so the interest tax shield is not double counted with WACC.

## 6. What the checks do and do not prove

They prove that the curve reprices its inputs, stays arbitrage-free, and that the level
identity holds. They do not prove that the inputs are right or that the model is the right
model; those are judgement calls documented in the report.
