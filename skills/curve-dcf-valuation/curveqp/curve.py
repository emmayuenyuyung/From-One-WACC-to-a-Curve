"""The shape-constrained discount-factor QP.

    min_d  sum_i w_i (A_i d - b_i)^2  +  lambda * ||D2 d||^2
    s.t.   d_m - d_{m+1} >= 0                (no-arbitrage: forwards >= 0)
           D2 d >= 0                          (convexity PRIOR, not arbitrage)
           d_min <= d_m <= 1

`D2` is the second-difference operator. The curve object carries the primal
solution, the multipliers, the repricing residuals, forwards and zero rates,
because the dual activity map is a deliverable and not a debug print.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from .solve import solve_qp


@dataclass
class Curve:
    d: np.ndarray
    z: np.ndarray
    lam: float
    A: np.ndarray
    b: np.ndarray
    meta: list
    M: int
    d_min: float
    convexity: bool
    info: dict
    n_mono: int = 0
    n_conv: int = 0
    n_low: int = 0
    n_up: int = 0
    extras: dict = field(default_factory=dict)

    # -- diagnostics ------------------------------------------------------
    @property
    def residuals(self) -> np.ndarray:
        """Price residual per 100 of par (so 1 unit = 100 bp)."""
        return (self.A @ self.d - self.b) * 100.0

    @property
    def residuals_bp(self) -> np.ndarray:
        """Price residual in basis points: 1 bp = 0.01 per 100 of par."""
        return self.residuals * 100.0

    @property
    def forward(self) -> np.ndarray:
        """Continuously compounded forward for each month, f_m = 12 ln(d_{m-1}/d_m)."""
        d_prev = np.concatenate([[1.0], self.d[:-1]])
        return 12.0 * np.log(d_prev / self.d)

    @property
    def months(self) -> np.ndarray:
        return np.arange(1, self.M + 1)

    @property
    def t(self) -> np.ndarray:
        return self.months / 12.0

    def zero_rate(self) -> np.ndarray:
        return -np.log(self.d) / self.t

    def d_at(self, t_years):
        """Discount factor at a time in years, by linear interpolation in t."""
        return np.interp(t_years, self.t, self.d)

    def activity(self) -> dict:
        """Which constraint families bind, and where (rows with z > tol)."""
        tol = 1e-6
        z = self.z
        out = {}
        out["mono"] = np.where(z[: self.n_mono] > tol)[0]
        s = self.n_mono
        out["conv"] = np.where(z[s: s + self.n_conv] > tol)[0]
        s += self.n_conv
        out["lower"] = np.where(z[s: s + self.n_low] > tol)[0]
        s += self.n_low
        out["upper"] = np.where(z[s: s + self.n_up] > tol)[0]
        return out


def _difference(M: int, order: int = 2) -> np.ndarray:
    """Finite-difference operator of the given order.

    order 2: curvature of d. Leaves a near-null direction along which the
    objective is flat and the long-end forwards can move by tens of bp.
    order 3: change in curvature. It is that direction which is penalised, and
    on 2026-06-30 it is what makes the fit reproducible to 0.02 in value.
    """
    if order not in (2, 3):
        raise ValueError("prior order must be 2 or 3")
    D = np.zeros((M - order, M))
    coeffs = {2: (1.0, -2.0, 1.0), 3: (-1.0, 3.0, -3.0, 1.0)}[order]
    for i in range(M - order):
        D[i, i:i + order + 1] = coeffs
    return D


def _second_difference(M: int) -> np.ndarray:
    return _difference(M, 2)


def fit(A, b, M, lam, omega=None, d_min=0.05, convexity=True,
        ridge=1e-12, tol=1e-12, prior_order=2):
    """Solve the curve QP and return a populated Curve."""
    A = np.asarray(A, float)
    b = np.asarray(b, float)
    lam = float(lam)          # YAML can hand back a string for 1e-2 style floats
    k = A.shape[0]
    omega = np.ones(k) if omega is None else np.asarray(omega, float)
    W = np.diag(omega)

    D2 = _difference(M, prior_order)
    Q = 2.0 * (A.T @ W @ A + lam * (D2.T @ D2)) + ridge * np.eye(M)
    c = -2.0 * A.T @ W @ b

    rows, h = [], []
    # monotonicity: d non-increasing  <=>  (d_m - d_{m+1}) >= 0
    #   written as G d <= h:  -d_m + d_{m+1} <= 0
    for m in range(M - 1):
        r = np.zeros(M)
        r[m] = -1.0
        r[m + 1] = 1.0
        rows.append(r)
        h.append(0.0)
    n_mono = len(rows)
    # convexity
    if convexity:
        for j in range(1, M - 1):
            r = np.zeros(M)
            r[j - 1] = -1.0
            r[j] = 2.0
            r[j + 1] = -1.0
            rows.append(r)
            h.append(0.0)
    n_conv = len(rows) - n_mono
    # lower bounds
    for m in range(M):
        r = np.zeros(M)
        r[m] = -1.0
        rows.append(r)
        h.append(-d_min)
    n_low = M
    # upper bounds
    for m in range(M):
        r = np.zeros(M)
        r[m] = 1.0
        rows.append(r)
        h.append(1.0)
    n_up = M

    G = np.vstack(rows)
    h = np.asarray(h, float)

    d, z, info = solve_qp(Q, c, G, h, tol=tol)
    return Curve(d=d, z=z, lam=lam, A=A, b=b, meta=[], M=M, d_min=d_min,
                 convexity=convexity, info=info, n_mono=n_mono,
                 n_conv=n_conv, n_low=n_low, n_up=n_up,
                 extras={"Q": Q, "c": c, "D2": D2, "prior_order": prior_order})


def lambda_path(A, b, M, lams, **kw):
    """Fit the whole smoothness path; returns list of (lam, Curve)."""
    return [(lam, fit(A, b, M, lam, **kw)) for lam in lams]


def worst_residual_bp(curve: Curve) -> float:
    return float(np.max(np.abs(curve.residuals_bp)))
