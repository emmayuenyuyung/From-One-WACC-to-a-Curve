"""Stage B orchestration: curve -> pi -> FCFF -> value -> bridge."""

from __future__ import annotations

import numpy as np
import pandas as pd
import yaml

from curveqp import build, fit
from curveqp.curve import lambda_path
from dcf import (beta_from_prices, credit_from_coverage, pi_spread,
                 project_fcff, realised_ratios, decomposition,
                 effective_flat_rate, bridge, gordon, forward_candidates,
                 estimate_nwc_intensity)
from dataio.fetch import fetch_anchors, fetch_company, fetch_history


def load_config(path) -> dict:
    with open(path, "r", encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def build_curve(cfg: dict, date: str, force: bool = False, tol=None, offline: bool = False):
    got = fetch_anchors(cfg, date, force=force, offline=offline)
    bill = cfg.get("bill", {})
    A, b, _ = build(got["anchors"], cfg["grid"]["M"],
                    bill_days=bill.get("days", 91),
                    bill_month=bill.get("place_at_month", 3))
    q = cfg["qp"]
    kw = dict(omega=q.get("omega"), d_min=cfg["grid"]["d_min"],
              convexity=q["convexity"], ridge=q["ridge"],
              prior_order=q.get("prior_order", 2),
              tol=q.get("tol", 1e-12) if tol is None else tol)
    curve = fit(A, b, cfg["grid"]["M"], lam=q["lambda"], **kw)
    path = lambda_path(A, b, cfg["grid"]["M"], q["lambda_path"], **kw)
    return {"curve": curve, "anchors": got, "path": path, "A": A, "b": b,
            "prior_order": kw["prior_order"], "tol": kw["tol"]}


def _select_history(hist: pd.DataFrame, ticker: str, cfg: dict) -> pd.DataFrame:
    """Select the registered fiscal year and keep only periods at or before it."""
    fiscal_year = int(cfg.get("fiscal_year_overrides", {}).get(ticker, 2025))
    matches = [i for i, period in enumerate(hist.index) if str(period).startswith(str(fiscal_year))]
    if not matches:
        raise ValueError(f"{ticker}: no annual period for registered fiscal year {fiscal_year}")
    return hist.iloc[matches[0]:].copy()


def company_inputs(ticker: str, cfg: dict, date: str, curve, force: bool = False,
                   offline: bool = False):
    c = fetch_company(ticker, cfg, date, force=force, offline=offline)
    hist = _select_history(c["history"], ticker, cfg)
    meta = c["meta"]
    c = dict(c)
    c["history"] = hist

    # Beta uses adjusted monthly total-return histories.
    px = fetch_history([ticker, cfg["capm"]["beta_benchmark"]],
                       start=_minus_years(date, cfg["capm"]["beta_window_years"]),
                       end=date, interval=cfg["capm"]["beta_frequency"],
                       force=force, offline=offline)
    beta, beta_se, n_obs = beta_from_prices(px[ticker], px[cfg["capm"]["beta_benchmark"]])

    # Market equity uses the same unadjusted close and diluted share count as
    # the per-share bridge. Current metadata share counts are never substituted.
    r_f = float(-np.log(curve.d_at(10.0)) / 10.0)
    shares = float(hist["diluted_shares"].iloc[0])
    equity = float(meta["price"]) * shares
    debt = float(hist["total_debt"].iloc[0])
    w_e = equity / (equity + debt)
    w_d = debt / (equity + debt)

    coverage = float(hist["ebit"].iloc[0] / hist["interest"].iloc[0])
    credit = credit_from_coverage(coverage, cfg["credit"]["table"])
    pi = pi_spread(w_e=w_e, w_d=w_d, beta=beta, erp=cfg["capm"]["erp"],
                   s_d=credit["spread"], tax=cfg["dcf"]["tax"], r_f=r_f)
    # pi_spread is a continuously compounded spread. Convert the resulting
    # bottom-up WACC to an annual equivalent for the flat Gordon model, then
    # return to continuous compounding so every discount factor uses one basis.
    wacc_annual_equivalent = float(np.expm1(r_f + pi["pi"]))
    wacc_cc = float(np.log1p(wacc_annual_equivalent))
    pi["pi_bottom_up_raw"] = pi["pi"]
    pi["wacc_bu_annual_equivalent"] = wacc_annual_equivalent
    pi["pi"] = wacc_cc - r_f

    return {"company": c, "beta": beta, "beta_se": beta_se, "n_obs": n_obs,
            "r_f": r_f, "equity": equity, "debt": debt, "w_e": w_e, "w_d": w_d,
            "coverage": coverage, "credit": credit, "pi": pi,
            "wacc": wacc_cc, "wacc_annual_equivalent": wacc_annual_equivalent,
            "shares": shares, "price": float(meta["price"]),
            "market_equity_basis": "unadjusted_close x registered diluted shares"}


def value_company(ci: dict, curve, cfg: dict):
    hist = ci["company"]["history"]
    meta = ci["company"]["meta"]
    dcf = cfg["dcf"]

    fcff_hist = {
        "revenue": hist["revenue"].to_numpy(),
        "ebit": hist["ebit"].to_numpy(),
        "da": hist["da"].to_numpy(),
        "capex": hist["capex"].to_numpy(),
        "dwc": hist["dwc"].to_numpy(),
        "cash": hist["cash"].to_numpy(),
    }
    for k in ("current_assets", "current_liabilities", "current_debt"):
        if k in hist.columns:
            fcff_hist[k] = hist[k].to_numpy()

    nwc = estimate_nwc_intensity(fcff_hist, mode=dcf.get("dwc_mode", "level"),
                                 n_ratio=dcf["ratios_from"])
    proj = project_fcff(fcff_hist, dcf, nwc_ratio=nwc["ratio"])
    fcf = proj["fcff"].to_numpy()

    pi = ci["pi"]["pi"]
    wacc = ci["wacc"]
    N, g = dcf["N"], dcf["g"]
    f30 = float(curve.forward[-1] + pi)          # replaced below by the 10y average
    cands = forward_candidates(curve, pi)
    f30 = cands["ten_year"]
    guard = f30 - 0.015
    if g > guard:
        raise ValueError(f"growth guard: g={g:.4%} > f30-150bp={guard:.4%}")

    dec = decomposition(curve, pi, fcf, N, g, wacc)
    y_eff = effective_flat_rate(dec["V_curve"], fcf, N, g)

    net_debt = ci["debt"] - float(hist["cash"].iloc[0])
    minorities = float(hist["minorities"].iloc[0]) if np.isfinite(hist["minorities"].iloc[0]) else 0.0
    shares = float(hist["diluted_shares"].iloc[0])      # absolute number of shares

    out = {}
    for key in ("V_flat", "V_tail", "V_curve"):
        out[key] = bridge(dec[key], net_debt, minorities, 0.0, shares)["per_share"]

    return {
        "ticker": ci["company"]["ticker"],
        "price": meta["price"],
        "projection": proj,
        "fcf": fcf,
        "nwc": nwc,
        "ratios": realised_ratios(fcff_hist, dcf["ratios_from"]),
        "pi": ci["pi"], "wacc": wacc,
        "wacc_annual_equivalent": ci["wacc_annual_equivalent"],
        "r_f": ci["r_f"],
        "y_eff": y_eff, "f30": f30, "guard": guard, "candidates": cands,
        "dec": dec, "per_share": out,
        "net_debt": net_debt, "minorities": minorities, "shares": shares,
        "tv_share": dec["tv_share"],
    }


def _minus_years(date: str, years: int) -> str:
    import pandas as pd
    return str((pd.Timestamp(date) - pd.DateOffset(years=years)).date())
