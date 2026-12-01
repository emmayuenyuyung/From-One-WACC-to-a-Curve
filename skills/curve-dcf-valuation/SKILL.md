---
name: curve-dcf-valuation
description: |
  Fit a shape-constrained discount curve to 11 Treasury anchors and value a
  company's FCFF on it, producing V_F/V_T/V_C, a reverse DCF and a check report.
  Use when a DCF needs a term structure instead of one WACC, or when an existing
  curve fit must be audited. Not for banks, insurers, REITs, non-USD filers, or
  portfolio allocation.
version: "1.0"
---

# Curve-consistent DCF valuation

Replaces the single-rate DCF with a discount curve `d(t)` fitted to 11 constant-maturity
Treasury yields, shifted to a corporate curve by a spread `pi`, and used to value
projected FCFF. The output is a value ladder `V_F -> V_T -> V_C`, a reverse DCF against
the market price, and a machine-readable check report.

## When to use this

- A DCF where the terminal value dominates and one WACC is doing too much work.
- You need an auditable curve fit: residuals, monotonicity, convexity, dual activity.
- You want to know what flat rate a market price implies, not just a point value.

## When not to use it

- Banks, insurers, REITs, or any business where FCFF from EBIT is not meaningful.
- Non-USD filers, or companies without annual statements for the selected fiscal year.
- Portfolio allocation or position sizing. This is a single-name valuation only.
- If the user wants a quick multiple-based price, this is the wrong tool.

## Inputs

Required:

| Input | Form | Notes |
|---|---|---|
| `--ticker` | repeatable | US-listed, annual statements available |
| `--date` | `YYYY-MM-DD` | valuation date; anchors and price use this as-of date |
| `--out` | path | new folder; created if missing |

Optional:

| Input | Form | Default |
|---|---|---|
| `--config` | YAML | `configs/basic.yaml` |
| `--offline` | flag | off; requires cached FRED and company files |
| `--sensitivity` | flag | off; adds a λ and π-anchor grid (≈3 s) |
| `--bootstrap` | integer | 0; N curve draws at ≈0.55 s each |

Network is required unless `--offline` and the caches exist. FRED and Yahoo Finance are
fetched at run time and cached under `data/csv/`.

## Workflow

1. **Confirm the inputs.** Echo back ticker(s), date and output folder. If the fiscal
   year is not December, confirm the override before running (see `configs/basic.yaml`).
2. **Ask about optional extras.** Before running, ask the user:
   *"Do you also want the sensitivity grid (λ and π anchor), and a curve bootstrap?
   They add about 3 seconds and 0.55 s per draw respectively."*
   Run only what they ask for. Do not enable them silently.
3. **Fit the curve.** Build the 11-anchor observation system and solve the QP
   (monotone, convex, D3 smoothness). Record residuals and constraint activity.
4. **Value each company.** Bottom-up WACC, `pi = WACC - z10`, FCFF projection, and the
   three-rung ladder. Solve the reverse DCF against the market enterprise value.
5. **Run the checks.** Any hard failure means the run is not usable; report which check
   failed and do not present the valuation as a result.
6. **Report.** Give the per-share values, `y_eff`, the worst residual, and the check
   status. Point to the output folder. Do not characterise the value as a recommendation.

## Outputs

Written into `--out`:

| File | Content |
|---|---|
| `valuations.csv` | one row per ticker: price, V_F/V_T/V_C, WACC, π, z10, y_eff, f30, TV share, implied growth and flat rate |
| `curve_diagnostics.json` | anchor yields, residuals (bp), zero rates, solver status |
| `checks.json` | pass/fail per check with the measured value and tolerance |
| `run.json` | date, tickers, runtime, library versions, whether optional extras ran |
| `sensitivity_lambda.csv` | only with `--sensitivity` |
| `sensitivity_anchor.csv` | only with `--sensitivity` |
| `bootstrap.csv` | only with `--bootstrap N`: p5/median/p95 and % vs base |

Exit code is 0 only when every hard check passes.

## Checks

| Check | Pass condition |
|---|---|
| `solver_converged` | interior-point KKT residual below the configured tolerance |
| `repricing_residual` | worst anchor residual ≤ 10 bp |
| `curve_monotone` | `d_m - d_{m+1} >= 0` at every month |
| `curve_convex` | second difference `>= 0` at every interior month |
| `<ticker>_pi_identity` | `|pi - (WACC - z10)| <= 1e-9` |
| `<ticker>_value_positive` | finite, positive per-share value |
| `<ticker>_y_eff_range` | `g < y_eff < 50%` |
| `<ticker>_growth_below_f30` | implied growth below the terminal forward rate |

## Failure modes

- **Missing cache in offline mode** — the message names the missing file; rerun online
  or supply the file.
- **Non-December fiscal year** — the default year is wrong; add a `fiscal_year_overrides`
  entry. The run will usually fail the period check rather than silently mis-value.
- **Missing current assets/liabilities** — hard failure by design; there is no NWC
  fallback for these two fields.
- **Solver not converged** — do not relax the tolerance silently. Report it; the curve is
  usually still usable but the run is flagged.
- **EDGAR cross-check missing** — companies outside the CIK table still value; the
  cross-check is reported as unavailable, not as a failure.

## Files

| Path | Purpose |
|---|---|
| `run.py` | entry point |
| `checks.py` | hard checks and report |
| `pipeline.py` | curve, WACC, FCFF, ladder |
| `reverse.py` | reverse DCF |
| `curveqp/` | observation system and QP solver |
| `dcf/` | FCFF projection and value functions |
| `dataio/` | FRED and Yahoo Finance fetchers with caching |
| `configs/basic.yaml` | anchors, tax, ERP, credit table, λ, g |
| `references/method.md` | formulas and the π construction |
| `references/data_contract.md` | required fields and conventions |

## Limitations

- Single-name, annual-frequency, USD, non-financial.
- The curve is fitted to 11 points; between anchors it is a prior, not data.
- The terminal value uses a constant growth rate chosen by the user, not estimated.
- Sensitivity and bootstrap are optional and deterministic re-calibrations, not a
  confidence interval for the model choice.

## Data and licensing

FRED series are public; Yahoo Finance data is subject to its terms and is cached locally,
not redistributed. Damodaran ERP and credit tables are attributed in `references/method.md`.
