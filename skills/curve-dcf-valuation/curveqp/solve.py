"""Convex QP with linear inequality constraints, via an infeasible-start
primal-dual interior-point method.

    minimise    0.5 d'Qd + c'd
    subject to  G d <= h

Why hand-rolled: the only solver available in this environment is SciPy, and
`scipy.optimize.minimize` does not return trustworthy multipliers, which this
project needs (the dual activity map is a deliverable). An explicit
Mehrotra predictor-corrector gives both the primal solution and the
multipliers, and it doubles as the "second, independent implementation" that
the checks compare the curve against.

Convention: z >= 0 are the multipliers of G d <= h, so that
    Q d + c + G' z = 0   at the solution.
"""

from __future__ import annotations

import numpy as np
from scipy.linalg import cho_factor, cho_solve


def solve_qp(Q, c, G, h, tol=1e-12, max_iter=200, step=0.995, d0=None):
    Q = np.asarray(Q, dtype=float)
    c = np.asarray(c, dtype=float)
    G = np.asarray(G, dtype=float)
    h = np.asarray(h, dtype=float)

    n = Q.shape[0]
    m = G.shape[0]

    # Feasible start: strictly decreasing and strictly convex in m, which puts
    # every monotonicity and convexity slack strictly positive. Starting at
    # d = 0 instead puts 717 slacks exactly on zero and the primal residual
    # then decays only at the step-length rate, which does not converge.
    if d0 is None:
        idx = np.arange(1, n + 1, dtype=float)
        d = 1.0 - 1e-3 * idx - 1e-6 * idx ** 2
    else:
        d = np.asarray(d0, dtype=float).copy()

    s = h - G @ d
    if np.any(s <= 0):
        s = np.maximum(s, 1e-6)
    z = np.ones(m)

    scale_c = 1.0 + np.max(np.abs(c))
    scale_h = 1.0 + np.max(np.abs(h))

    rd = Q @ d + c + G.T @ z
    rp = G @ d + s - h
    mu = float(s @ z) / m

    for it in range(max_iter):
        resid = max(np.max(np.abs(rd)) / scale_c,
                    np.max(np.abs(rp)) / scale_h,
                    mu)
        if resid < tol:
            break

        zs = z / s
        H = Q + G.T @ (zs[:, None] * G)
        H = 0.5 * (H + H.T)
        chol = _cho_with_jitter(H)

        def newton_solve(rc):
            rhs = -rd + G.T @ ((rc - z * rp) / s)
            dd = cho_solve(chol, rhs)
            ds = -rp - G @ dd
            dz = (-rc - z * ds) / s
            return dd, ds, dz

        # predictor: centring target 0
        dd, ds, dz = newton_solve(s * z)
        a_p = _max_step(s, ds)
        a_d = _max_step(z, dz)
        mu_aff = float((s + a_p * ds) @ (z + a_d * dz)) / m
        sigma = (max(mu_aff, 0.0) / mu) ** 3

        # corrector
        rc = s * z + ds * dz - sigma * mu
        dd, ds, dz = newton_solve(rc)

        a_p = min(1.0, step * _max_step(s, ds))
        a_d = min(1.0, step * _max_step(z, dz))
        d = d + a_p * dd
        s = s + a_p * ds
        z = z + a_d * dz

        rd = Q @ d + c + G.T @ z
        rp = G @ d + s - h
        mu = float(s @ z) / m

    resid = max(np.max(np.abs(rd)) / scale_c,
                np.max(np.abs(rp)) / scale_h, mu)
    info = {
        "iterations": it + 1,
        "mu": mu,
        "residual": resid,
        "dual_infeas": float(np.max(np.abs(rd)) / scale_c),
        "primal_infeas": float(np.max(np.abs(rp)) / scale_h),
        "max_violation": float(np.max(G @ d - h)),
        "converged": bool(resid < tol),
    }
    return d, z, info


def _max_step(v, dv):
    """Largest a in (0, 1] with v + a*dv > 0 elementwise."""
    i = dv < 0
    if not np.any(i):
        return 1.0
    return min(1.0, float(np.min(-v[i] / dv[i])))


def _cho_with_jitter(H, tries=10):
    """Cholesky of a matrix that should be PD but can lose positivity to
    round-off when the barrier weights span many orders of magnitude."""
    scale = max(1.0, float(np.trace(H)) / H.shape[0])
    jitter = 0.0
    for k in range(tries):
        try:
            return cho_factor(H + jitter * np.eye(H.shape[0]), lower=True)
        except np.linalg.LinAlgError:
            jitter = scale * 1e-13 * (10.0 ** k)
    raise np.linalg.LinAlgError("H is not positive definite even with jitter")
