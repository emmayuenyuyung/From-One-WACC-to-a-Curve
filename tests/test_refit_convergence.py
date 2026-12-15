"""Sensitivity and bootstrap must report convergence of every refit and exclude failures."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

import run as run_module
from conftest import complete_values, fred_cfg

ANCHORS = [{"tenor": float(t), "kind": "par", "value": 0.04}
           for t in (0.0833333, 0.25, 0.5, 1, 2, 3, 5, 7, 10, 20, 30)]


class StubCurve:
    def __init__(self, converged=True, value=100.0):
        self.info = {"converged": converged, "residual": 1e-12 if converged else 1e-3}
        self.value = value

    def d_at(self, t):
        return float(np.exp(-0.04 * np.asarray(t)))


def test_sensitivity_records_convergence(monkeypatch):
    calls = {"n": 0}

    def fake_fit_with(cfg, anchors, lam):
        calls["n"] += 1
        return StubCurve(converged=(lam != 1.0))

    monkeypatch.setattr(run_module, "fit_with", fake_fit_with)
    monkeypatch.setattr(run_module.core, "company_inputs",
                        lambda *a, **k: {"pi": {"pi": 0.01}, "wacc": 0.05})
    monkeypatch.setattr(run_module.core, "value_company",
                        lambda ci, curve, cfg: {"per_share": {"V_curve": curve.value}})

    base = [{"ticker": "T", "V_curve": 99.0}]
    cu = {"curve": StubCurve(), "anchors": {"anchors": ANCHORS}}
    lam_df, anchor_df = run_module.sensitivity(["T"], {}, cu, "2026-06-30", True, base)

    assert set(["converged", "kkt_residual"]).issubset(lam_df.columns)
    failed = lam_df.loc[lam_df["lambda"] == 1.0, "converged"].tolist()
    assert failed == [False]
    assert lam_df.loc[lam_df["lambda"] == 0.1, "converged"].tolist() == [True]
    assert anchor_df["converged"].all()


def test_bootstrap_excludes_failed_draws(monkeypatch, tmp_path):
    csv_dir = tmp_path / "data" / "csv"
    csv_dir.mkdir(parents=True)
    rows = [("2026-06-01", complete_values(4.0)),
            ("2026-06-02", complete_values(4.1)),
            ("2026-06-03", complete_values(4.2)),
            ("2026-06-04", complete_values(4.3))]
    from conftest import write_fred
    write_fred(csv_dir / "fred_cmt.csv", rows)
    monkeypatch.setattr(run_module, "HERE", tmp_path)

    # 4 draws: twice converged (value 101), twice not converged.
    sequence = [StubCurve(True, 101.0), StubCurve(False), StubCurve(True, 101.0),
                StubCurve(False)]
    state = {"i": 0}

    def fake_fit_with(cfg, anchors, lam):
        curve = sequence[state["i"]]
        state["i"] += 1
        return curve

    monkeypatch.setattr(run_module, "fit_with", fake_fit_with)
    monkeypatch.setattr(run_module.core, "company_inputs", lambda *a, **k: {})
    monkeypatch.setattr(run_module, "reprice_company", lambda ci, curve, cfg: ci)
    monkeypatch.setattr(run_module.core, "value_company",
                        lambda ci, curve, cfg: {"per_share": {"V_curve": curve.value}})

    cfg = {"qp": {"lambda": 1.0}, "anchors": fred_cfg()["anchors"]}
    cu = {"curve": StubCurve(), "anchors": {"anchors": ANCHORS}}
    base = [{"ticker": "T", "V_curve": 99.0}]

    out = run_module.bootstrap(["T"], cfg, cu, "2026-06-30", True, base, draws=4)
    row = out.iloc[0]
    assert row["draws"] == 4
    assert row["converged_draws"] == 2
    assert row["failed_draws"] == 2
    assert row["p5"] == pytest.approx(101.0)
    assert row["p95"] == pytest.approx(101.0)
    assert row["p5_pct"] == pytest.approx(101.0 / 99.0 - 1)
