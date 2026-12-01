"""Observation matrices for par-bond and bill anchors.

Two instrument kinds, deliberately treated differently:

* a par bond pays y/2 per 100 every half year and 100 at maturity, and trades
  at 100, so  (y/2) * sum_{k=1..n} d_{k/2} + d_tau = 1  with n = 2*tau;
* a bill pays nothing before maturity, so its row is a unit vector and its
  target is the bill's price over 100, not 1.

Feeding the bill through the par identity would inject a spurious coupon --
that is the whole reason this module has two constructors.
"""

from __future__ import annotations

import numpy as np


def par_row(y: float, tau: float, M: int) -> np.ndarray:
    """Coefficient row of the semi-annual par-bond identity."""
    row = np.zeros(M)
    n = int(round(2 * tau))
    for k in range(1, n + 1):
        row[6 * k - 1] += y / 2.0
    row[int(round(12 * tau)) - 1] += 1.0
    return row


def unit_row(month: int, M: int) -> np.ndarray:
    """Row selecting a single discount factor."""
    row = np.zeros(M)
    row[month - 1] = 1.0
    return row


def bill_price(discount_rate: float, days: int = 91,
               basis_days: int = 360) -> float:
    """Price per 100 of face from a bank discount rate (the ^IRX convention)."""
    return 100.0 * (1.0 - discount_rate * days / basis_days)


def annual_par_row(y: float, tau: float, M: int) -> np.ndarray:
    """Annual-coupon variant, used only by the T2 convention discriminator."""
    row = np.zeros(M)
    for k in range(1, int(round(tau)) + 1):
        row[12 * k - 1] += y
    row[int(round(12 * tau)) - 1] += 1.0
    return row


def build(anchors, M: int, bill_days: int = 91,
          bill_month: int = 3):
    """Assemble (A, b, meta) from a list of anchor dicts.

    Each anchor dict: {tenor, kind: 'bill'|'par'|'zero', value} where value is a
    decimal yield (par yield, bank discount rate, or bond-equivalent yield
    depending on kind).

    'bill' is the Yahoo ^IRX convention: a bank discount rate, converted to a
    price. 'zero' is the FRED constant-maturity convention for bills: a
    bond-equivalent yield, so the discount factor is (1+y/2)^(-2t) with no
    coupon. The two differ by 10-18 bp on the same instrument, which is why
    they are separate kinds rather than one.
    """
    rows, targets, meta = [], [], []
    for a in anchors:
        tau = float(a["tenor"])
        if a["kind"] == "bill":
            row = unit_row(bill_month, M)
            target = bill_price(float(a["value"]), bill_days) / 100.0
        elif a["kind"] == "zero":
            row = unit_row(int(round(12 * tau)), M)
            target = (1.0 + float(a["value"]) / 2.0) ** (-2.0 * tau)
        elif a["kind"] == "par":
            row = par_row(float(a["value"]), tau, M)
            target = 1.0
        else:
            raise ValueError(f"unknown anchor kind {a['kind']!r}")
        rows.append(row)
        targets.append(target)
        meta.append({"tenor": tau, "kind": a["kind"], "value": float(a["value"])})
    return np.vstack(rows), np.array(targets), meta


def price_from_schedule(y: float, tau: float, d: np.ndarray) -> float:
    """Reprice a semi-annual par bond per 100 of par on a monthly grid.

    Independent of the observation matrix: the schedule is rebuilt from
    (y, tau) only, which is what makes T2 a real check rather than a
    tautology.
    """
    pv = 0.0
    n = int(round(2 * tau))
    for k in range(1, n + 1):
        month = 6 * k
        if month > len(d):
            raise ValueError("maturity beyond the grid")
        pv += (y / 2.0) * 100.0 * d[month - 1]
    pv += 100.0 * d[int(round(12 * tau)) - 1]
    return pv
