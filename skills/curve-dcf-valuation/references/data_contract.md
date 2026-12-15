# Data contract

## Curve

| Item | Requirement |
|---|---|
| Source | FRED constant-maturity series `DGS1MO DGS3MO DGS6MO DGS1 DGS2 DGS3 DGS5 DGS7 DGS10 DGS20 DGS30` |
| As-of | all eleven on the last **complete** observation date on or before the valuation date; rows with missing yields (holidays) are skipped |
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
| `capex` | subtraction | **negative in the cached file** (raw vendor sign); the loader flips it to a positive outflow in memory, which is the convention every consumer sees |
| `current_assets` | NWC | required, no fallback |
| `current_liabilities` | NWC | required, no fallback |
| `cash` | net debt | USD |
| `current_debt` | net debt | zero allowed with a disclosed substitution |
| `total_debt` | weights | USD |
| `interest` | credit band | positive |
| `minorities` | EV bridge | zero allowed with a disclosed substitution |
| `diluted_shares` | per-share | absolute count, positive; weighted-average when the vendor publishes it, otherwise the balance-sheet ordinary share count, recorded as a substitution |

Rows are matched by a normalised label list, not one exact vendor string, so a vendor
rename (`Total Revenue` → `Operating Revenue`) is a disclosed substitution rather than a
crash. Statement columns are aligned by date, not by position.

Metadata: the statements' reporting currency (`financial_currency`) must be USD. The trading
`currency` alone is not enough: a USD-traded ADR can report its accounts in another currency.
`price` is the last unadjusted close **at or before** the
valuation date, and `price_asof` records which session that was.

## Market data

Monthly adjusted total returns for the ticker and SPY over five years, used for beta. The
valuation price is the unadjusted close, multiplied by registered diluted shares.

## Fiscal year

Defaults to the calendar year 2025. Any company with a non-December year-end, or whose
10-K is filed after the valuation cutoff, needs an explicit `fiscal_year_overrides` entry.
The loader selects the latest annual period whose ISO year matches the registered year and
raises when no period matches. It does **not** verify the month of the year-end, and it
does not check that the filing date precedes the valuation date: the fetched payload can
contain a look-ahead period, which only the year match keeps out of the run.

## EDGAR (not implemented)

An SEC companyfacts cross-check is described in earlier drafts but is **not shipped** and
produces no `missing_cik` or `point_in_time_verified` field. Do not expect it in a run.

## What is not shipped

No cached statements, prices or FRED history are committed: `data/` is git-ignored, so a
working tree may contain caches while the repository does not. The loader fetches and
caches them locally on first use, and the acquisition log records whether each file was a
download or a cache hit.
