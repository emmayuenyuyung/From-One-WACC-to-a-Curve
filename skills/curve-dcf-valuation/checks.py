"""Hard checks for a curve-DCF run. Exit non-zero when any check fails."""
from __future__ import annotations

import numpy as np

MAX_RESIDUAL_BP = 10.0      # par-repricing / zero-equivalent residual tolerance
IDENTITY_TOL = 1e-9         # pi = WACC - z10 must hold by construction
SLACK_TOL = 1e-9            # monotone / convex slacks


def run_checks(curve, rows, curve_info: dict, cfg: dict, failures=None) -> dict:
    """Hard checks for one run.

    ``failures`` is the list of tickers whose valuation raised. A run where some
    tickers succeeded and others failed is PARTIAL, not a pass: it gets its own
    failed check so the overall verdict and the exit code cannot report success.
    """
    failures = list(failures or [])
    if not isinstance(failures, (list, tuple)):
        failures = [failures]
    checks, failed = {}, []

    def add(name, ok, detail):
        checks[name] = {"pass": bool(ok), "detail": detail}
        if not ok:
            failed.append(name)

    add("solver_converged", curve.info["converged"],
        f"iterations={curve.info.get('iterations')} kkt={curve.info['residual']:.2e}")

    worst = float(np.max(np.abs(curve.residuals_bp)))
    add("repricing_residual", worst <= MAX_RESIDUAL_BP,
        f"worst={worst:.2f} bp (limit {MAX_RESIDUAL_BP:.0f})")

    d = np.asarray(curve.d, float)
    mono = float(np.min(-np.diff(d)))
    conv = float(np.min(np.diff(d, 2)))
    add("curve_monotone", mono >= -SLACK_TOL, f"min slack={mono:.2e}")
    add("curve_convex", conv >= -SLACK_TOL, f"min slack={conv:.2e}")

    add("companies_computed", len(rows) > 0, f"{len(rows)} computed")

    failed_tickers = []
    for f in failures:
        if isinstance(f, dict):
            failed_tickers.append(str(f.get("ticker", "unknown")))
        else:
            failed_tickers.append(str(f))
    add("all_tickers_computed", not failed_tickers,
        f"{len(rows)} computed, {len(failed_tickers)} failed"
        + (f": {', '.join(failed_tickers)}" if failed_tickers else ""))

    g = float(cfg["dcf"]["g"])
    for r in rows:
        t = r["ticker"]
        ident = abs(r["pi"] - (r["wacc_cc"] - r["z10"]))
        add(f"{t}_pi_identity", ident <= IDENTITY_TOL, f"|err|={ident:.2e}")

        add(f"{t}_value_positive", r["V_curve"] > 0 and np.isfinite(r["V_curve"]),
            f"V_C={r['V_curve']:.2f}")

        add(f"{t}_y_eff_range", g < r["y_eff"] < 0.5,
            f"y_eff={r['y_eff']:.4%} g={g:.2%}")

        add(f"{t}_growth_below_f30", r["implied_growth"] < r["f30"],
            f"g*={r['implied_growth']:.2%} f30={r['f30']:.2%}")

    if failed_tickers and rows:
        status = "partial"
    elif failed_tickers:
        status = "failed"
    else:
        status = "ok"

    return {
        "pass": len(failed) == 0,
        "status": status,
        "failed_tickers": failed_tickers,
        "failed": failed,
        "tolerance": {"max_residual_bp": MAX_RESIDUAL_BP,
                      "identity": IDENTITY_TOL, "slack": SLACK_TOL},
        "checks": checks,
        "worst_residual_bp": worst,
        "companies": [r["ticker"] for r in rows],
    }
