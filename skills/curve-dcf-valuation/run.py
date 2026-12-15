"""Run the shape-constrained discount-curve DCF for one or more tickers.

    python run.py --ticker PEP --date 2026-06-30 --out outputs/pep
    python run.py --ticker PEP --date 2026-06-30 --out outputs/pep --sensitivity
    python run.py --ticker PEP --date 2026-06-30 --out outputs/pep --bootstrap 200

Writes valuations, reverse-DCF results, curve diagnostics, a check report, and a
run manifest into the output folder. Exit code 1 if a hard check fails.
"""
from __future__ import annotations

import argparse
import copy
import json
import math
import sys
import time
from datetime import datetime, timezone
from importlib import metadata
from pathlib import Path

import numpy as np
import pandas as pd
import scipy
import yaml

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import pipeline as core
from checks import run_checks
from curveqp import build as build_observation
from curveqp import fit as fit_curve
from dcf.fcff import pi_spread
from reverse import reverse_dcf


def _pkg_version(name: str) -> str:
    """Installed version of a distribution, or 'unknown' outside a normal install."""
    try:
        return metadata.version(name)
    except Exception:
        return "unknown"


def exit_code(checks: dict, failures) -> int:
    """0 only when every check passed and every requested ticker was valued.

    A run with some tickers computed and others failed is partial; it must not
    exit 0, and checks.json carries status 'partial' with the failed tickers.
    """
    return 0 if checks.get("pass") and not failures else 1


def fit_with(cfg: dict, anchors: list[dict], lam: float, tol: float = 1e-10):
    bill = cfg.get("bill", {})
    M = cfg["grid"]["M"]
    A, b, _ = build_observation(anchors, M,
                                bill_days=bill.get("days", 91),
                                bill_month=bill.get("place_at_month", 3))
    q = cfg["qp"]
    return fit_curve(A, b, M, lam=lam, omega=q.get("omega"),
                     d_min=cfg["grid"]["d_min"], convexity=q["convexity"],
                     ridge=q["ridge"], prior_order=q.get("prior_order", 3), tol=tol)


def z_at(curve, t: float) -> float:
    return float(-math.log(curve.d_at(t)) / t)


def reprice_company(ci: dict, curve, cfg: dict) -> dict:
    """Rebuild WACC/pi from this curve's 10y zero (keeps WACC = curve at 10y)."""
    r_f = z_at(curve, 10.0)
    spread = pi_spread(w_e=ci["w_e"], w_d=ci["w_d"], beta=ci["beta"],
                       erp=cfg["capm"]["erp"], s_d=ci["credit"]["spread"],
                       tax=cfg["dcf"]["tax"], r_f=r_f)
    wacc_cc = float(r_f + spread["pi"])
    local = dict(ci)
    local["pi"] = dict(ci["pi"])
    local["pi"]["pi"] = wacc_cc - r_f
    local["r_f"] = r_f
    local["wacc"] = wacc_cc
    local["wacc_annual_equivalent"] = float(math.expm1(wacc_cc))
    return local


def value_rows(tickers, cfg, curve, date, offline):
    rows, failures, curves = [], [], {}
    for t in tickers:
        try:
            ci = core.company_inputs(t, cfg, date, curve, offline=offline)
            v = core.value_company(ci, curve, cfg)
            rev = reverse_dcf(ci, curve, cfg, v)
            curves[t] = (ci, v, rev)
            rows.append({
                "ticker": t,
                "status": "computed",
                "price": float(v["price"]),
                "V_flat": float(v["per_share"]["V_flat"]),
                "V_tail": float(v["per_share"]["V_tail"]),
                "V_curve": float(v["per_share"]["V_curve"]),
                "wacc_cc": float(v["wacc"]),
                "wacc_annual": float(v["wacc_annual_equivalent"]),
                "pi": float(ci["pi"]["pi"]),
                "z10": float(ci["r_f"]),
                "y_eff": float(v["y_eff"]),
                "f30": float(v["f30"]),
                "tv_share": float(v["tv_share"]),
                "implied_growth": float(rev["implied_growth"]["root"]),
                "implied_flat_rate": float(rev["implied_flat_rate"]["root"]),
                "market_ev": float(rev["target_ev"]),
            })
        except Exception as exc:
            failures.append({"ticker": t, "status": "failed",
                             "error": f"{type(exc).__name__}: {exc}"})
    return rows, failures, curves


def sensitivity(tickers, cfg, cu, date, offline, base_rows):
    base = {r["ticker"]: r["V_curve"] for r in base_rows}
    lam_rows, anchor_rows = [], []
    anchors = cu["anchors"]["anchors"]
    for lam in (0.1, 1.0, 10.0):
        curve = fit_with(cfg, anchors, lam)
        converged = bool(curve.info.get("converged", False))
        kkt = float(curve.info.get("residual", float("nan")))
        for t in tickers:
            ci = core.company_inputs(t, cfg, date, curve, offline=offline)
            v = core.value_company(ci, curve, cfg)
            lam_rows.append({"ticker": t, "lambda": lam,
                             "converged": converged, "kkt_residual": kkt,
                             "V_curve": float(v["per_share"]["V_curve"]),
                             "d_pct": float(v["per_share"]["V_curve"]) / base[t] - 1.0})
    base_converged = bool(cu["curve"].info.get("converged", False))
    base_kkt = float(cu["curve"].info.get("residual", float("nan")))
    for a in (5.0, 10.0, 15.0):
        z = z_at(cu["curve"], a)
        for t in tickers:
            ci = core.company_inputs(t, cfg, date, cu["curve"], offline=offline)
            local = dict(ci)
            local["pi"] = dict(ci["pi"])
            local["pi"]["pi"] = float(ci["wacc"]) - z
            v = core.value_company(local, cu["curve"], cfg)
            anchor_rows.append({"ticker": t, "anchor_years": a, "z_a": z,
                                 "pi": float(ci["wacc"]) - z,
                                 "converged": base_converged, "kkt_residual": base_kkt,
                                 "V_curve": float(v["per_share"]["V_curve"]),
                                 "d_pct": float(v["per_share"]["V_curve"]) / base[t] - 1.0})
    return pd.DataFrame(lam_rows), pd.DataFrame(anchor_rows)


def bootstrap(tickers, cfg, cu, date, offline, base_rows, draws, seed=20261201):
    path = HERE / "data" / "csv" / "fred_cmt.csv"
    if not path.exists():
        raise FileNotFoundError(f"{path} missing; run once online to cache FRED history")
    series = [a["series"] for a in cfg["anchors"]]
    df = (pd.read_csv(path, parse_dates=["observation_date"])
          .set_index("observation_date").sort_index())
    end = pd.Timestamp(date)
    w = df.loc[(df.index >= end - pd.DateOffset(years=2)) & (df.index <= end), series].dropna()
    changes = w.diff().dropna().to_numpy() / 100.0

    rng = np.random.default_rng(seed)
    anchors = cu["anchors"]["anchors"]
    base = {r["ticker"]: r["V_curve"] for r in base_rows}
    base_ci = {t: core.company_inputs(t, cfg, date, cu["curve"], offline=offline) for t in tickers}
    vals = {t: [] for t in tickers}
    failed_draws = 0
    for _ in range(draws):
        shift = changes[int(rng.integers(0, len(changes)))]
        pert = copy.deepcopy(anchors)
        for i, a in enumerate(pert):
            a["value"] = float(a["value"]) + float(shift[i])
        curve = fit_with(cfg, pert, float(cfg["qp"]["lambda"]))
        if not curve.info.get("converged", False):
            # A draw whose refit did not converge is not a valuation. Count it,
            # leave it out of the percentiles, and report the count in the output.
            failed_draws += 1
            continue
        for t in tickers:
            ci = reprice_company(base_ci[t], curve, cfg)
            vals[t].append(float(core.value_company(ci, curve, cfg)["per_share"]["V_curve"]))

    rows = []
    converged_draws = draws - failed_draws
    for t in tickers:
        s = np.asarray(vals[t])
        if len(s) == 0:
            q = [np.nan, np.nan, np.nan]
        else:
            q = np.percentile(s, [5, 50, 95])
        rows.append({"ticker": t, "base": base[t], "draws": draws,
                     "converged_draws": converged_draws, "failed_draws": failed_draws,
                     "p5": float(q[0]), "median": float(q[1]), "p95": float(q[2]),
                     "p5_pct": float(q[0] / base[t] - 1) if len(s) else float("nan"),
                     "p95_pct": float(q[2] / base[t] - 1) if len(s) else float("nan")})
    return pd.DataFrame(rows)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ticker", action="append", required=True,
                    help="repeatable, e.g. --ticker CL --ticker KO")
    ap.add_argument("--date", required=True, help="valuation date YYYY-MM-DD")
    ap.add_argument("--out", required=True)
    ap.add_argument("--config", default=str(HERE / "configs" / "basic.yaml"))
    ap.add_argument("--offline", action="store_true")
    ap.add_argument("--sensitivity", action="store_true",
                    help="optional: lambda and pi-anchor grid (about 3 s)")
    ap.add_argument("--bootstrap", type=int, default=0,
                    help="optional: N curve draws (about 0.55 s each)")
    args = ap.parse_args()

    t0 = time.perf_counter()
    out = Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    cfg = core.load_config(args.config)

    cu = core.build_curve(cfg, args.date, offline=args.offline)
    rows, failures, _ = value_rows(args.ticker, cfg, cu["curve"], args.date, args.offline)

    curve_info = {
        "worst_residual_bp": float(np.max(np.abs(cu["curve"].residuals_bp))),
        "residuals_bp": cu["curve"].residuals_bp.tolist(),
        "converged": bool(cu["curve"].info["converged"]),
        "kkt_residual": float(cu["curve"].info["residual"]),
        "zero_rates": {f"{t:g}y": z_at(cu["curve"], t) for t in (1, 2, 3, 5, 7, 10, 20, 30)},
        "anchors": [{"label": a["label"], "tenor": a["tenor"], "value": a["value"]}
                    for a in cu["anchors"]["anchors"]],
    }

    checks = run_checks(cu["curve"], rows, curve_info, cfg, failures=failures)

    pd.DataFrame(rows + failures).to_csv(out / "valuations.csv", index=False)
    (out / "curve_diagnostics.json").write_text(json.dumps(curve_info, indent=2), encoding="utf-8")
    (out / "checks.json").write_text(json.dumps(checks, indent=2), encoding="utf-8")

    if args.sensitivity:
        lam_df, anchor_df = sensitivity(args.ticker, cfg, cu, args.date, args.offline, rows)
        lam_df.to_csv(out / "sensitivity_lambda.csv", index=False)
        anchor_df.to_csv(out / "sensitivity_anchor.csv", index=False)

    if args.bootstrap:
        boot_df = bootstrap(args.ticker, cfg, cu, args.date, args.offline, rows, args.bootstrap)
        boot_df.to_csv(out / "bootstrap.csv", index=False)

    manifest = {
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "valuation_date": args.date,
        "tickers": args.ticker,
        "offline": bool(args.offline),
        "sensitivity": bool(args.sensitivity),
        "bootstrap_draws": int(args.bootstrap),
        "runtime_s": round(time.perf_counter() - t0, 2),
        "python": sys.version.split()[0],
        "numpy": np.__version__,
        "pandas": pd.__version__,
        "scipy": scipy.__version__,
        "pyyaml": yaml.__version__,
        "yfinance": _pkg_version("yfinance"),
        "checks_pass": checks["pass"],
        "status": checks["status"],
        "failed_tickers": checks["failed_tickers"],
        "outputs": ["valuations.csv", "curve_diagnostics.json", "checks.json"],
    }
    (out / "run.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    import os
    print(f"wrote {os.path.relpath(out, Path.cwd())}")
    for r in rows:
        print(f"  {r['ticker']:>5}  V_C ${r['V_curve']:.2f}  V_F ${r['V_flat']:.2f}  "
              f"pi {r['pi']*100:.3f}%  y_eff {r['y_eff']*100:.3f}%")
    for f in failures:
        print(f"  {f['ticker']:>5}  FAILED  {f['error']}")
    print(f"  checks: {'PASS' if checks['pass'] else 'FAIL'} "
          f"({len(checks['failed'])} failed)  status: {checks['status']}  "
          f"{manifest['runtime_s']}s")
    return exit_code(checks, failures)


if __name__ == "__main__":
    raise SystemExit(main())
