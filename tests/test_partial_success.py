"""Partial success: one computed ticker plus one failed ticker is not a PASS."""
from __future__ import annotations

import numpy as np
import pytest

import run as run_module
from checks import run_checks

CFG = {"dcf": {"g": 0.025}}
GOOD_ROW = {
    "ticker": "GOOD", "pi": 0.01, "wacc_cc": 0.05, "z10": 0.04,
    "V_curve": 100.0, "y_eff": 0.05, "implied_growth": 0.02, "f30": 0.06,
}


class StubCurve:
    def __init__(self):
        self.info = {"converged": True, "iterations": 1, "residual": 1e-12}
        self.residuals_bp = np.array([0.0, 0.5])
        self.d = np.linspace(1.0, 0.9, 10)   # linear: second difference zero


def _checks(failures, rows=None):
    rows = [GOOD_ROW] if rows is None else rows
    return run_checks(StubCurve(), rows, {}, CFG, failures=failures)


def test_all_computed_is_ok():
    out = _checks([])
    assert out["pass"] is True
    assert out["status"] == "ok"
    assert out["failed_tickers"] == []


def test_partial_run_is_not_pass():
    out = _checks([{"ticker": "BAD", "status": "failed", "error": "boom"}])
    assert out["pass"] is False
    assert out["status"] == "partial"
    assert out["failed_tickers"] == ["BAD"]
    assert "all_tickers_computed" in out["failed"]
    assert out["checks"]["companies_computed"]["pass"] is True
    assert out["checks"]["all_tickers_computed"]["pass"] is False


def test_all_failed_is_failed_status():
    out = _checks([{"ticker": "BAD", "error": "boom"}], rows=[])
    assert out["status"] == "failed"
    assert out["pass"] is False


def test_exit_code_is_nonzero_for_partial():
    out = _checks([{"ticker": "BAD", "error": "boom"}])
    assert run_module.exit_code(out, [{"ticker": "BAD"}]) == 1
    ok = _checks([])
    assert run_module.exit_code(ok, []) == 0
    assert run_module.exit_code(ok, [{"ticker": "BAD"}]) == 1
