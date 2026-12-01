"""FCFF projection and the CAPM/credit inputs that set the risk spread pi."""

from __future__ import annotations

import numpy as np
import pandas as pd


def beta_from_prices(stock: pd.Series, bench: pd.Series, min_obs: int = 36):
    """OLS beta on periodic returns, plus its standard error."""
    r = pd.concat([stock, bench], axis=1).pct_change().dropna()
    if len(r) < min_obs:
        raise ValueError(f"only {len(r)} return observations")
    x = r.iloc[:, 1].to_numpy()
    y = r.iloc[:, 0].to_numpy()
    xm, ym = x.mean(), y.mean()
    sxx = np.sum((x - xm) ** 2)
    b = np.sum((x - xm) * (y - ym)) / sxx
    resid = y - ym - b * (x - xm)
    se = np.sqrt(np.sum(resid ** 2) / (len(x) - 2) / sxx)
    return float(b), float(se), len(x)


def credit_from_coverage(coverage: float, table: list) -> dict:
    """Damodaran synthetic rating: highest band whose min_cov is satisfied."""
    if coverage is None or not np.isfinite(coverage):
        raise ValueError("coverage is MISSING; credit spread cannot be set")
    for band in sorted(table, key=lambda d: -d["min_cov"]):
        if coverage >= band["min_cov"]:
            return {"rating": band["rating"], "spread": float(band["spread"]),
                    "coverage": float(coverage)}
    raise ValueError("coverage below the table floor")


def pi_spread(*, w_e, w_d, beta, erp, s_d, tax, r_f):
    """FCFF risk spread: pi = WACC - r_f (after-tax WACC, so the tax term is in).

    pi = w_e*beta*ERP + w_d*(1-T)*s_d - w_d*T*r_f
    """
    equity_term = w_e * beta * erp
    debt_term = w_d * (1.0 - tax) * s_d
    tax_term = -w_d * tax * r_f
    return {
        "pi": equity_term + debt_term + tax_term,
        "equity_term": equity_term,
        "debt_term": debt_term,
        "tax_term": tax_term,
    }


def nwc_level(hist: dict) -> np.ndarray:
    """Non-cash, non-debt working capital from the balance sheet.

        NWC = (current assets - cash) - (current liabilities - current debt)

    Most-recent-first. Returns NaN per year if the balance-sheet lines are
    missing, which the caller must handle rather than silently substituting a
    percentage-of-revenue rule.
    """
    ca = np.asarray(hist.get("current_assets"), dtype=float)
    cl = np.asarray(hist.get("current_liabilities"), dtype=float)
    cash = np.asarray(hist["cash"], dtype=float)
    cdebt = np.asarray(hist.get("current_debt"), dtype=float)
    return (ca - cash) - (cl - cdebt)


def estimate_nwc_intensity(hist: dict, mode: str = "level", n_ratio: int = 3) -> dict:
    """Working-capital intensity: how much NWC is absorbed per dollar of revenue.

    The standard rule is  d(NWC)_t = intensity * (Rev_t - Rev_{t-1}),  with the
    intensity taken from the NWC/revenue level. Holding a fixed percentage of
    *total* revenue instead makes the NWC balance grow without bound and is not
    a standard convention; it is kept only as a labelled alternative.

        level        mean of NWC/Revenue over the last `n_ratio` years
        level_latest NWC/Revenue in the most recent year
        incremental  -sum(dWC) / sum(dRev) from the cash-flow statement
        zero         no working-capital effect
    """
    rev = np.asarray(hist["revenue"], dtype=float)
    n = min(n_ratio, len(rev))

    if mode == "zero":
        return {"ratio": 0.0, "method": "zero", "detail": {}}

    if mode == "incremental":
        # total change across the whole window, not one-year differences
        dwc = np.asarray(hist["dwc"], dtype=float)[:n]
        drev = float(rev[0] - rev[n - 1])
        ratio = float(-np.sum(dwc) / drev) if drev else 0.0
        return {"ratio": ratio, "method": "incremental (cash-flow)",
                "detail": {"sum_dwc": float(np.sum(dwc)), "sum_drev": drev,
                           "warning": "cash-flow dWC is not the balance-sheet NWC "
                                      "change; unstable when revenue growth is small"}}

    nwc = nwc_level(hist)
    if not np.all(np.isfinite(nwc[:n])):
        raise ValueError(
            "working-capital levels missing from the balance sheet; set dwc_mode "
            "explicitly (incremental or zero) rather than substituting a rule")
    ratios = nwc[:n] / rev[:n]
    ratio = float(np.mean(ratios)) if mode == "level" else float(ratios[0])
    return {"ratio": ratio, "method": mode,
            "detail": {"nwc": [float(x) for x in nwc[:n]],
                       "ratio_by_year": [float(x) for x in ratios]}}


def project_fcff(hist: dict, cfg: dict, nwc_ratio: float = 0.0) -> pd.DataFrame:
    """Build the explicit-horizon FCFF path.

        FCF_t = EBIT_t(1-T) + D&A_t - CapEx_t - dNWC_t
        dNWC_t = nwc_ratio * (Rev_t - Rev_{t-1})

    hist keys, most-recent-first: revenue, ebit, da, capex (positive outflow).
    """
    N = cfg["N"]
    g = cfg["g"]
    tax = cfg["tax"]
    n_ratio = cfg["ratios_from"]
    lo, hi = cfg["growth_clamp"]
    fade = cfg["growth_fade_years"]

    rev = np.asarray(hist["revenue"], float)
    ebit = np.asarray(hist["ebit"], float)
    da = np.asarray(hist["da"], float)
    capex = np.asarray(hist["capex"], float)

    m = slice(0, n_ratio)
    margin = float(np.mean(ebit[m] / rev[m]))
    da_r = float(np.mean(da[m] / rev[m]))
    capex_r = float(np.mean(capex[m] / rev[m]))

    base = float(rev[0])
    if n_ratio >= 2:
        cagr = (rev[0] / rev[n_ratio - 1]) ** (1.0 / (n_ratio - 1)) - 1.0
    else:
        cagr = g
    cagr = float(np.clip(cagr, lo, hi))

    years = np.arange(1, N + 1)
    growth = np.where(years <= fade,
                      cagr + (g - cagr) * (years - 1) / max(fade - 1, 1),
                      g)

    revenue = base * np.cumprod(1.0 + growth)
    rev_prev = np.concatenate([[base], revenue[:-1]])
    delta_rev = revenue - rev_prev
    dnwc = nwc_ratio * delta_rev           # positive = NWC absorbs cash

    ebit_p = revenue * margin
    nopat = ebit_p * (1.0 - tax)
    da_p = revenue * da_r
    capex_p = revenue * capex_r
    fcff = nopat + da_p - capex_p - dnwc

    return pd.DataFrame({
        "year": years, "growth": growth, "revenue": revenue,
        "ebit": ebit_p, "nopat": nopat, "da": da_p, "capex": capex_p,
        "delta_rev": delta_rev, "dnwc": dnwc, "fcff": fcff,
    })


def realised_ratios(hist: dict, n: int = 3) -> pd.DataFrame:
    rev = np.asarray(hist["revenue"], float)
    out = pd.DataFrame({
        "ebit_margin": np.asarray(hist["ebit"], float)[:n] / rev[:n],
        "da_pct": np.asarray(hist["da"], float)[:n] / rev[:n],
        "capex_pct": np.asarray(hist["capex"], float)[:n] / rev[:n],
        "dwc_pct": np.asarray(hist["dwc"], float)[:n] / rev[:n],
    })
    try:
        out["nwc_pct"] = nwc_level(hist)[:n] / rev[:n]
    except (KeyError, TypeError):
        pass
    return out
