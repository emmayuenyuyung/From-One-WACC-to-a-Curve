"""Reverse DCF with an explicit enterprise-value/equity bridge."""
from __future__ import annotations

import copy

import numpy as np
from scipy.optimize import brentq

import pipeline
from dcf import gordon


def _solve(fn, lo: float, hi: float) -> dict:
    try:
        flo, fhi = float(fn(lo)), float(fn(hi))
        if not np.isfinite(flo) or not np.isfinite(fhi) or flo * fhi > 0:
            return {"feasible": False, "lower": lo, "upper": hi,
                    "f_lower": flo, "f_upper": fhi, "reason": "no sign change"}
        root = float(brentq(fn, lo, hi, xtol=1e-12, rtol=1e-12, maxiter=200))
        return {"feasible": True, "root": root, "lower": lo, "upper": hi,
                "residual": float(fn(root))}
    except Exception as exc:
        return {"feasible": False, "lower": lo, "upper": hi, "reason": str(exc)}


def reverse_dcf(ci: dict, curve, cfg: dict, base_value: dict) -> dict:
    """Infer market-implied growth and flat rate, or return structured infeasibility."""
    hist = ci["company"]["history"]
    shares = float(base_value["shares"])
    price = float(base_value["price"])
    target_ev = (price * shares + base_value["net_debt"]
                 + base_value["minorities"])
    reverse_cfg = cfg["reverse"]

    def curve_value_at_growth(growth: float) -> float:
        local = copy.deepcopy(cfg)
        local["dcf"]["g"] = float(growth)
        return float(pipeline.value_company(ci, curve, local)["dec"]["V_curve"])

    guard = float(base_value["guard"])
    lo, hi = reverse_cfg["growth_bounds"]
    hi = min(float(hi), guard)
    growth = _solve(lambda g: curve_value_at_growth(g) - target_ev, float(lo), hi)

    fcf = np.asarray(base_value["fcf"], dtype=float)
    n = int(cfg["dcf"]["N"])
    g = float(cfg["dcf"]["g"])
    flat = _solve(lambda y: gordon(y, fcf, n, g) - target_ev,
                  g + float(reverse_cfg["bracket_epsilon"]),
                  float(reverse_cfg["flat_rate_upper"]))

    return {
        "ticker": ci["company"]["ticker"],
        "market_price": price,
        "diluted_shares": shares,
        "target_ev": float(target_ev),
        "implied_growth": growth,
        "implied_flat_rate": flat,
        "y_eff": float(base_value["y_eff"]),
        "wacc_bottom_up": float(base_value["wacc_annual_equivalent"]),
        "wacc_continuous": float(base_value["wacc"]),
        "growth_guard": guard,
    }


def roundtrip_checks(ci: dict, curve, cfg: dict, base_value: dict) -> dict:
    """Recover a synthetic growth and flat rate through the same equations."""
    known_growth = 0.020
    local = copy.deepcopy(cfg)
    local["dcf"]["g"] = known_growth
    target = pipeline.value_company(ci, curve, local)
    synthetic_price = ((target["dec"]["V_curve"] - target["net_debt"]
                        - target["minorities"]) / target["shares"])
    target["price"] = float(synthetic_price)
    recovered = reverse_dcf(ci, curve, cfg, target)
    growth_root = recovered["implied_growth"].get("root", np.nan)
    growth_gap = abs(growth_root - known_growth) if np.isfinite(growth_root) else np.inf

    fcf = np.asarray(base_value["fcf"], dtype=float)
    n = int(cfg["dcf"]["N"])
    g = float(cfg["dcf"]["g"])
    known_rate = 0.070
    target_ev = gordon(known_rate, fcf, n, g)
    synthetic = dict(base_value)
    synthetic["price"] = float((target_ev - base_value["net_debt"]
                                - base_value["minorities"]) / base_value["shares"])
    recovered_rate = reverse_dcf(ci, curve, cfg, synthetic)
    rate_root = recovered_rate["implied_flat_rate"].get("root", np.nan)
    rate_gap = abs(rate_root - known_rate) if np.isfinite(rate_root) else np.inf
    return {
        "growth_known": known_growth,
        "growth_recovered": growth_root,
        "growth_abs_gap": growth_gap,
        "growth_pass": bool(growth_gap < 1e-8),
        "rate_known": known_rate,
        "rate_recovered": rate_root,
        "rate_abs_gap": rate_gap,
        "rate_pass": bool(rate_gap < 1e-8),
    }
