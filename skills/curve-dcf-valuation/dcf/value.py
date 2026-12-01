"""Valuation on the curve, the curve-integrated terminal value, and the two
counterfactuals that attribute the difference to the long rate or to the shape.

The ladder, each step changing exactly one thing:

    V_flat   a single rate everywhere: the analyst's DCF, Gordon terminal value
    V_tail   the curve for discounting, but the perpetuity rate forced to that
             same single rate
    V_curve  the curve for discounting and the curve's own long forward for the
             perpetuity

V_tail - V_flat is the shape effect. V_curve - V_tail is the long-rate effect:
the gap between the average rate a flat DCF uses and the forward rate the
perpetuity should be priced at.

A flat model calibrated to a rate reproduces Gordon exactly (that is test T5),
so there is no separate "terminal-value construction" term to report -- an
earlier draft of this module implied there was, and it was wrong.
"""

from __future__ import annotations

import numpy as np
from scipy.optimize import brentq

HORIZON_YEARS = 30.0   # last grid point; beyond it the forward is held constant


class FlatCurve:
    """Adapter giving a flat curve the same interface as a fitted one."""

    def __init__(self, r_discrete: float):
        self.r = float(r_discrete)
        self.f_last = float(np.log1p(self.r))

    def d_at(self, t):
        return (1.0 + self.r) ** (-np.asarray(t, dtype=float))


def discount_fn(curve, pi: float):
    """FCFF discount factor D(t) = exp(-pi t) * d_hat(t)."""
    def D(t):
        return np.exp(-pi * np.asarray(t, dtype=float)) * curve.d_at(t)
    return D


def _forward_between(curve, months_back: int) -> float:
    """Annualised forward over the last `months_back` months: ln(d1/d2)/years."""
    d = curve.d
    years = months_back / 12.0
    return float(np.log(d[-1 - months_back] / d[-1]) / years)


def fcff_forward_30(curve, pi: float) -> float:
    """Perpetuity rate at the end of the grid, on the FCFF curve.

    Taken as the average forward over the final TEN years. The alternatives are
    the last monthly forward and the last yearly forward, and on the
    2026-06-30 curve they disagree materially (9.4%, 8.2% and 6.2%
    respectively before pi) because both short-window estimates sit on the
    boundary of the grid, where four par prices leave the curve only loosely
    determined. The ten-year average is used; `forward_candidates` reports the
    other two so the choice is visible rather than buried.
    """
    return float(_forward_between(curve, 120) + pi)


def forward_candidates(curve, pi: float) -> dict:
    return {
        "monthly": float(_forward_between(curve, 1) + pi),
        "yearly": float(_forward_between(curve, 12) + pi),
        "ten_year": fcff_forward_30(curve, pi),
    }


def terminal_value(D, f30: float, fcf_n: float, N: int, g: float) -> dict:
    """Equation (14): finite sum to 30 years plus the exact geometric tail."""
    kap = int(round(HORIZON_YEARS - N))
    if kap < 1:
        raise ValueError("horizon must be shorter than 30 years")
    if g >= f30:
        raise ValueError(
            f"growth {g:.4%} is not below the perpetuity rate {f30:.4%}")

    Dn = D(N)
    total = 0.0
    for k in range(1, kap + 1):
        total += fcf_n * (1.0 + g) ** k * D(N + k) / Dn

    q = (1.0 + g) * np.exp(-f30)
    tail = fcf_n * (1.0 + g) ** kap * (D(N + kap) / Dn) * q / (1.0 - q)
    return {
        "tv": float(total + tail),
        "sum_part": float(total),
        "tail_part": float(tail),
        "q": float(q),
        "tail_multiplier": float(q / (1.0 - q)),
        "kappa": kap,
    }


def value_on_curve(curve, pi: float, fcff, N: int, g: float,
                   f30_override: float | None = None) -> dict:
    """Explicit horizon plus the curve-integrated terminal value."""
    fcff = np.asarray(fcff, float)
    D = discount_fn(curve, pi)
    f30 = fcff_forward_30(curve, pi) if f30_override is None else float(f30_override)
    tv = terminal_value(D, f30, fcff[-1], N, g)
    t = np.arange(1, N + 1)
    pv_explicit = float(np.sum(fcff * D(t)))
    Dn = float(D(N))
    tv_pv = tv["tv"] * Dn
    ev = pv_explicit + tv_pv
    return {
        "ev": ev,
        "pv_explicit": pv_explicit,
        "tv_pv": float(tv_pv),
        "tv_share": float(tv_pv / ev),
        "f30": float(f30),
        "gamma": tv,
        "D": D,
    }


def gordon(r: float, fcff, N: int, g: float) -> float:
    """The analyst's DCF: one rate, one Gordon terminal value."""
    fcff = np.asarray(fcff, float)
    if r <= g:
        return np.inf
    t = np.arange(1, N + 1)
    tv = fcff[-1] * (1.0 + g) / (r - g)
    return float(np.sum(fcff * (1.0 + r) ** (-t)) + tv * (1.0 + r) ** (-N))


def effective_flat_rate(ev_target: float, fcff, N: int, g: float,
                        lo: float | None = None, hi: float = 0.5) -> float:
    """y_eff: the single rate at which the flat model reproduces ev_target."""
    lo = g + 1e-4 if lo is None else lo
    f = lambda r: gordon(r, fcff, N, g) - ev_target
    if f(lo) * f(hi) > 0:
        raise ValueError("y_eff is not bracketed; check for non-positive FCF")
    return float(brentq(f, lo, hi, xtol=1e-14, rtol=1e-14, maxiter=200))


def bridge(ev: float, net_debt: float, minorities: float,
           preferred: float, diluted_shares: float) -> dict:
    equity = ev - net_debt - minorities - preferred
    return {"equity": float(equity),
            "per_share": float(equity / diluted_shares)}


def decomposition(curve, pi: float, fcff, N: int, g: float,
                  wacc_cc: float) -> dict:
    """Three-value ladder using a continuously compounded WACC consistently.

    The flat Gordon model is an annual-compounding formula, so it receives
    exp(wacc_cc)-1. The curve and terminal-forward override receive wacc_cc.
    """
    fcff = np.asarray(fcff, float)
    wacc_annual = float(np.expm1(wacc_cc))
    v_curve = value_on_curve(curve, pi, fcff, N, g)
    v_tail = value_on_curve(curve, pi, fcff, N, g,
                            f30_override=float(wacc_cc))
    v_flat = gordon(wacc_annual, fcff, N, g)
    return {
        "V_flat": float(v_flat),
        "V_tail": float(v_tail["ev"]),
        "V_curve": float(v_curve["ev"]),
        "delta_shape": float(v_tail["ev"] - v_flat),
        "delta_long_rate": float(v_curve["ev"] - v_tail["ev"]),
        "pct_shape": float(v_tail["ev"] / v_flat - 1.0),
        "pct_long_rate": float(v_curve["ev"] / v_tail["ev"] - 1.0),
        "pct_total": float(v_curve["ev"] / v_flat - 1.0),
        "tv_share": float(v_curve["tv_share"]),
        "f30": float(v_curve["f30"]),
    }
