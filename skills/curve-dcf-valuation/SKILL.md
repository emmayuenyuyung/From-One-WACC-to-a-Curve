---
name: curve-dcf-valuation
description: |
  Fit a shape-constrained discount curve to 11 Treasury anchors and value FCFF on it,
  producing V_F/V_T/V_C, a reverse DCF and a check report.
  Use when a DCF needs a term structure instead of one WACC, or when a curve fit must be audited.
  Not for banks, insurers, REITs, non-USD filers, or portfolio allocation.
version: "1.1"
kind: swarm-skill
roles:
  - id: data-steward
    kind: ai_agent
    purpose: Fetch FRED and company inputs, enforce the data contract and disclose substitutions.
    skills: []
    tools: [python]
  - id: curve-fitter
    kind: ai_agent
    purpose: Fit the 11-anchor QP and report residuals, feasibility and solver status.
    skills: []
    tools: [python]
  - id: valuation-analyst
    kind: ai_agent
    purpose: Build WACC, pi and the V_F/V_T/V_C ladder, then solve the reverse DCF.
    skills: []
    tools: [python]
  - id: verifier
    kind: ai_agent
    purpose: Recompute value by an independent route and sign off the check report.
    skills: []
    tools: [python]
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

## Roles

| id | Purpose | When dispatched | Input | Role file |
|---|---|---|---|---|
| `data-steward` | fetch inputs and enforce the data contract | every run, first | tickers, date, config | [roles/data-steward.md](roles/data-steward.md) |
| `curve-fitter` | fit the QP and report feasibility | after the data gate passes | anchor yields, config | [roles/curve-fitter.md](roles/curve-fitter.md) |
| `valuation-analyst` | WACC, π, ladder, reverse DCF | after the fit gate passes | curve report, company inputs | [roles/valuation-analyst.md](roles/valuation-analyst.md) |
| `verifier` | independent recomputation and check sign-off | after the level gate passes | run folder, inputs | [roles/verifier.md](roles/verifier.md) |

Gates and failure behaviour are in [workflow.md](workflow.md) and [bind.md](bind.md).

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

0. **Pre-flight: check dependencies.** Read [dependencies.yaml](dependencies.yaml); confirm
   Python and the packages in `requirements.txt`. Report anything missing and let the user
   decide whether to continue. If subagents are unavailable, run the same four stages as a
   single agent and label the report `mode: single-agent (degraded)`.
   The company loader resolves statement rows through a normalised label list, so both the
   yfinance 0.x names (`Total Revenue`, `Diluted Average Shares`) and the 1.x names
   (`Operating Revenue`, no weighted-average share line) work; every substitution the
   installed schema forces is recorded in the company metadata.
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
| `valuations.csv` | one row per ticker: `price`, `V_flat` (= `V_F`), `V_tail` (= `V_T`), `V_curve` (= `V_C`), `wacc_cc`, `wacc_annual`, `pi`, `z10`, `y_eff`, `f30`, `tv_share`, `implied_growth`, `implied_flat_rate`, `market_ev`; a failed ticker carries `status=failed` and `error` instead |
| `curve_diagnostics.json` | anchor yields, residuals (bp), zero rates, solver status |
| `checks.json` | pass/fail per check with the measured value and tolerance |
| `run.json` | date, tickers, runtime, library versions, whether optional extras ran |
| `sensitivity_lambda.csv` | only with `--sensitivity` |
| `sensitivity_anchor.csv` | only with `--sensitivity` |
| `bootstrap.csv` | only with `--bootstrap N`: p5/median/p95 and % vs base |

Exit code is 0 only when every hard check passes and every requested ticker was valued.
A run with one failed ticker among several is marked `partial` in `checks.json` and
`run.json`, and exits non-zero.

## Checks

| Check | Pass condition |
|---|---|
| `solver_converged` | interior-point KKT residual below the configured tolerance |
| `repricing_residual` | worst anchor residual ≤ 10 bp |
| `curve_monotone` | `d_m - d_{m+1} >= 0` at every month |
| `curve_convex` | second difference `>= 0` at every interior month |
| `companies_computed` | at least one ticker produced a valuation row |
| `all_tickers_computed` | every requested ticker produced a row; a partial run fails this check |
| `<ticker>_pi_identity` | `|pi - (WACC - z10)| <= 1e-9` |
| `<ticker>_value_positive` | finite, positive per-share value |
| `<ticker>_y_eff_range` | `g < y_eff < 50%` |
| `<ticker>_growth_below_f30` | implied growth below the terminal forward rate |

## Failure modes

- **Missing cache in offline mode** — the message names the missing file; rerun online
  or supply the file.
- **Partial run** — with several tickers, one raising does not hide behind the others: the
  failed ticker is listed, the run is `partial`, and the exit code is 1.
- **Date-specific prices** — the statement cache is keyed by ticker only; the price is
  always resolved from the date-keyed price file for the requested valuation date.
- **Holiday anchors** — FRED rows with missing yields are skipped, so a holiday resolves to
  the last complete observation.
- **Non-December fiscal year** — the default year is wrong; add a `fiscal_year_overrides`
  entry. The run will usually fail the period check rather than silently mis-value.
- **Missing current assets/liabilities** — hard failure by design; there is no NWC
  fallback for these two fields.
- **Solver not converged** — do not relax the tolerance silently. Report it; the curve is
  usually still usable but the run is flagged.
- **Vendor statement schema changes** — rows are resolved through a normalised label list,
  not one exact string. If a required field still cannot be found, G1 blocks with the field
  name and the labels tried; the cache records which substitutions the schema forced.

## Files

| Path | Purpose |
|---|---|
| `run.py` | entry point |
| `checks.py` | hard checks and report |
| `workflow.md` | pipeline topology and gate definitions |
| `bind.md` | budgets, behaviour rules and failure handling |
| `dependencies.yaml` | startup dependency check |
| `roles/` | one file per role, with inline persona |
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
