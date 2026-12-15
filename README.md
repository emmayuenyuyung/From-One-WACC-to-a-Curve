# From One WACC to a Discount Curve

A reusable procedure that values a company on a **shape-constrained discount curve** instead
of a single WACC, plus the presentation and results from the IEDA 4000H project.

Built with the openJiuwen / JiuwenSwarm agent framework:
**https://github.com/openJiuwen-ai/jiuwenswarm**

## What is here

| Path | What it is |
|---|---|
| [`skills/curve-dcf-valuation/`](skills/curve-dcf-valuation/) | The reusable Team Skill (4 gated roles): one command on a ticker returns valuations, a reverse DCF and a check report |
| [`deck/`](deck/) | The 17-slide presentation, its PDF, and the build scripts |
| [`report/report.pdf`](report/report.pdf) | Written report: method, results, robustness, evaluation, reuse |
| [`outputs/fresh_case_PEP/`](outputs/fresh_case_PEP/) and [`outputs/fresh_case_PG/`](outputs/fresh_case_PG/) | Evidence: two companies never used in development, run through the packaged skill from a clean copy |
| [`COMMUNITY.md`](COMMUNITY.md) | Submission record: repository, tag, commit, ZIP, openJiuwen link |

## Quick start

```bash
cd skills/curve-dcf-valuation
pip install -r requirements.txt
python run.py --ticker PEP --date 2026-06-30 --out ../../outputs/pep
```

The first run fetches and caches FRED and Yahoo data (about 20 s); later runs take about 4 s.
The command prints the value ladder and the check status, and writes four files into the
output folder. Exit code is 0 only when every check passes and every requested ticker was
valued; a run with one failed ticker among several is marked `partial` and exits non-zero.

Optional extras, off by default (the Skill instructs the agent to ask first):

```bash
python run.py --ticker PEP --date 2026-06-30 --out ../../outputs/pep --sensitivity    # ~3 s
python run.py --ticker PEP --date 2026-06-30 --out ../../outputs/pep --bootstrap 200  # ~2 min
```

## Tests

```bash
pip install -r requirements-dev.txt
python -m pytest tests
```

Fourteen offline regression tests (no network, no real cache): the price is resolved for the
requested valuation date even when the statement cache is older; a FRED holiday or partial
row resolves to the last complete observation; the currency gate reads the statements'
reporting currency; a good ticker plus a failed ticker is `partial` and exits non-zero; and
sensitivity/bootstrap refits record convergence and leave failed draws out of the percentile.

## The method in four lines

1. Fit 360 monthly discount factors to 11 Treasury anchors under monotonicity, convexity and
   a curvature penalty (a strictly convex QP).
2. Shift the curve by `pi = WACC - z10`, so the corporate curve meets WACC at ten years.
3. Discount one FCFF forecast three ways: `V_F` (one WACC), `V_T` (curve + WACC tail),
   `V_C` (curve with its own terminal forward).
4. Invert the model against the market price to get implied growth and implied flat rate.

Full formulas: [`skills/curve-dcf-valuation/references/method.md`](skills/curve-dcf-valuation/references/method.md).

## Fresh-case evidence

Two companies outside the six-name study were valued from a clean copy of the package
(no `data/` directory) with the tagged release, on 2026-12-15, both with `--sensitivity`:

`outputs/fresh_case_PEP/`

| Item | Value |
|---|---|
| Ticker | PEP (first use: no cached data, no code change) |
| Valuation date | 2026-06-30 |
| `V_C` / `V_F` | $157.97 / $178.41 |
| `pi`, `z10` | 1.203%, 4.428% |
| `y_eff` | 6.152% |
| Checks | PASS (0 failed), worst anchor residual 4.91 bp |
| Runtime | 35.09 s, first run with download |

`outputs/fresh_case_PG/`

| Item | Value |
|---|---|
| Ticker | PG (June fiscal year, exercises the `fiscal_year_overrides` entry) |
| Valuation date | 2026-06-30 |
| `V_C` / `V_F` | $150.97 / $167.31 |
| `pi`, `z10` | 1.528%, 4.428% |
| `y_eff` | 6.504% |
| Checks | PASS (0 failed), worst anchor residual 4.91 bp |
| Runtime | 15.78 s, first run with download |

`run.json` records the date, tickers, library versions and runtime; `checks.json` records
each check with its measured value and tolerance. Both runs were made with `yfinance` 1.3.0,
whose statement labels differ from the 0.x names the first release expected.

## Scope and limitations

- US-listed, non-financial, USD, annual statements. Banks, insurers and REITs are out of scope.
- Single-name valuation. No portfolio allocation.
- The curve is fitted to 11 points; between anchors it is a prior, not data.
- Terminal growth `g` is a user convention, not an estimate.
- Values depend on the retrieval date, because prices and statements are fetched live.
- Sensitivity and bootstrap outputs are deterministic re-calibrations, not confidence
  intervals for the model choice.

## Presentation

- Deck: <https://emmayuenyuyung.github.io/From-One-WACC-to-a-Curve/deck/>
- PDF: [deck/From_One_WACC_to_a_Discount_Curve.pdf](deck/From_One_WACC_to_a_Discount_Curve.pdf)

## Data and attribution

FRED constant-maturity series are public. Yahoo Finance data is used under its terms and is
cached locally, not redistributed. Damodaran provides the ERP and credit-spread inputs.
The method, code and errors are the author's.

## Licence

MIT — see [LICENSE](LICENSE).
