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

`f30` is the average 20–30y forward on the shifted curve, `f30 = (30 z30 - 20 z20)/10`.
It is not the 30y spot rate.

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
