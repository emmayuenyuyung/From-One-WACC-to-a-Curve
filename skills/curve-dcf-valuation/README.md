# curve-dcf-valuation

Value a company on a fitted discount curve instead of a single WACC. The curve is
solved from 11 constant-maturity Treasury yields with monotonicity and convexity
constraints, shifted to a corporate curve by `pi = WACC - z10`, and used to discount
projected FCFF. You get `V_F` (one WACC), `V_T` (curve plus WACC tail) and `V_C`
(curve with its own terminal forward), plus a reverse DCF and a check report.

## Team Skill layout

This is a Swarm Skill: four roles run as a gated pipeline.

| Role | Responsibility |
|---|---|
| `data-steward` | fetch inputs, enforce the data contract, disclose substitutions |
| `curve-fitter` | fit the QP, report residuals and feasibility |
| `valuation-analyst` | WACC, π, the value ladder and the reverse DCF |
| `verifier` | recompute value independently and sign off the checks |

The topology and gates are in `workflow.md`, budgets and failure behaviour in `bind.md`,
and the startup dependency check in `dependencies.yaml`. A single agent can run the same
four stages in order; the report then says `mode: single-agent (degraded)`.

## Quick start

```bash
pip install -r requirements.txt
python run.py --ticker PEP --date 2026-06-30 --out outputs/pep
```

Expected output (first run fetches and caches FRED and Yahoo data, about 20 s):

```
wrote outputs/pep
    PEP  V_C $157.97  V_F $178.41  pi 1.203%  y_eff 6.152%
  checks: PASS (0 failed)  25.7s
```

That block is a snapshot, not a contract: prices, statements and the FRED curve are fetched
live, so a rerun on another date will print different numbers. On a clean machine the share
count may also come from the balance-sheet ordinary shares rather than a weighted average
(the loader records this as a substitution), which moves per-share value by roughly 1%.

Several names:

```bash
python run.py --ticker CL --ticker KO --date 2026-06-30 --out outputs/two
```

## Optional extras

These are off by default. `SKILL.md` instructs the agent to ask before enabling them.

```bash
python run.py --ticker PEP --date 2026-06-30 --out outputs/pep --sensitivity
python run.py --ticker PEP --date 2026-06-30 --out outputs/pep --bootstrap 200
```

| Extra | What it adds | Time |
|---|---|---|
| `--sensitivity` | λ ∈ {0.1, 1, 10} refits and π anchored at 5y / 10y / 15y | ≈ 3 s |
| `--bootstrap N` | N resamples of daily 11-point curve changes with exact refits | ≈ 0.55 s per draw |

## What is in the output folder

`valuations.csv`, `curve_diagnostics.json`, `checks.json`, `run.json`, plus
`sensitivity_lambda.csv`, `sensitivity_anchor.csv` or `bootstrap.csv` when requested.
`checks.json` is the one to read first: it lists the measured value and tolerance for
every check, and `run.json` records whether the run passed.

## Checks

The run exits non-zero if any of these fail: solver convergence, anchor repricing
residual ≤ 10 bp, monotone and convex discount factors, that at least one company produced
a row, `pi = WACC - z10` to 1e-9, positive finite value, `g < y_eff < 50%`, and implied
growth below the terminal forward.

## Data source versions

`yfinance` 0.x and 1.x are both supported. 1.x renamed `Total Revenue` to
`Operating Revenue` and stopped publishing a weighted-average share line; statement rows
are resolved through a normalised label list and the loader records every substitution it
had to make in `data/csv/company_<ticker>_meta.csv`.

## Scope

US-listed non-financial companies with annual statements and a USD reporting currency.
Banks, insurers, REITs and non-USD filers are out of scope. Single-name valuation only;
no portfolio allocation.

Values depend on the retrieval date because prices and statements are fetched live.
The published example in the parent repository was generated on 2026-12-01.

## Configuration

`configs/basic.yaml` holds the 11 anchors, tax rate, ERP, credit table, smoothing `λ`,
terminal growth `g`, and fiscal-year overrides. The solver tolerance is 1e-10: at 1e-12
some anchor sets stall at the iteration cap without meeting tolerance.

## Licence

MIT. FRED data is public; Yahoo Finance data is used under its terms and cached locally,
not redistributed. Method follows the project report in the parent repository.
