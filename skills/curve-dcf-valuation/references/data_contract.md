# Data contract

## Curve

| Item | Requirement |
|---|---|
| Source | FRED constant-maturity series `DGS1MO DGS3MO DGS6MO DGS1 DGS2 DGS3 DGS5 DGS7 DGS10 DGS20 DGS30` |
| As-of | all eleven on the same observation date, on or before the valuation date |
| Units | percent per annum; the loader converts to decimal |
| Kinds | 1m/3m/6m are bill (zero-coupon) rows; 1y–30y are semi-annual par rows |

The loader caches the full FRED CSV under `data/csv/fred_cmt.csv`.

## Company

Annual statements for the registered fiscal year, one row per fiscal year:

| Field | Used for | Convention |
|---|---|---|
| `revenue` | growth, ratios | USD, positive |
| `ebit` | FCFF, interest coverage | USD |
| `da` | add-back | positive |
| `capex` | subtraction | **negative** (raw yfinance sign) |
| `current_assets` | NWC | required, no fallback |
| `current_liabilities` | NWC | required, no fallback |
| `cash` | net debt | USD |
| `current_debt` | net debt | zero allowed with a disclosed substitution |
| `total_debt` | weights | USD |
| `interest` | credit band | positive |
| `minorities` | EV bridge | zero allowed with a disclosed substitution |
| `diluted_shares` | per-share | absolute count, positive |

Metadata: `currency` must be USD, `price` must be the unadjusted close on the valuation
date, and `price_asof` must not be after it.

## Market data

Monthly adjusted total returns for the ticker and SPY over five years, used for beta. The
valuation price is the unadjusted close, multiplied by registered diluted shares.

## Fiscal year

Defaults to the calendar year 2025. Any company with a non-December year-end, or whose
10-K is filed after the valuation cutoff, needs an explicit `fiscal_year_overrides` entry.
The quality gate fails the run when the selected period is not the registered year.

## EDGAR

An optional cross-check against SEC companyfacts. Companies without a CIK entry are still
valued; the cross-check is reported as `missing_cik` and `point_in_time_verified` stays
false. The check is evidence about data quality, not a valuation input.

## What is not shipped

No cached statements, prices or FRED history are committed. The loader fetches and caches
them locally; `data/csv/` is ignored by git.
