"""Offline regression tests for the curve-dcf-valuation skill.

Every test builds its own CSV fixtures in ``tmp_path`` and points the loader at
them, so the suite never touches the network and never reads the real cache.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

REPO = Path(__file__).resolve().parents[1]
SKILL = REPO / "skills" / "curve-dcf-valuation"
if str(SKILL) not in sys.path:
    sys.path.insert(0, str(SKILL))


ANCHORS = [
    ("DGS1MO", "1m", 0.0833333, "zero"),
    ("DGS3MO", "3m", 0.25, "zero"),
    ("DGS6MO", "6m", 0.5, "zero"),
    ("DGS1", "1y", 1.0, "par"),
    ("DGS2", "2y", 2.0, "par"),
    ("DGS3", "3y", 3.0, "par"),
    ("DGS5", "5y", 5.0, "par"),
    ("DGS7", "7y", 7.0, "par"),
    ("DGS10", "10y", 10.0, "par"),
    ("DGS20", "20y", 20.0, "par"),
    ("DGS30", "30y", 30.0, "par"),
]


def fred_cfg():
    return {
        "data_source": "fred",
        "anchors": [{"tenor": t, "kind": k, "series": s, "label": lab}
                    for s, lab, t, k in ANCHORS],
    }


def company_history(index=("2025-06-30",)) -> pd.DataFrame:
    """One or more annual rows, raw (negative) capex sign, as stored in the cache."""
    n = len(index)
    data = {
        "revenue": [100.0] * n,
        "ebit": [15.0] * n,
        "da": [3.0] * n,
        "capex": [-4.0] * n,
        "dwc": [-1.0] * n,
        "interest": [1.0] * n,
        "total_debt": [30.0] * n,
        "cash": [5.0] * n,
        "minorities": [0.0] * n,
        "diluted_shares": [10.0] * n,
        "current_assets": [20.0] * n,
        "current_liabilities": [15.0] * n,
        "current_debt": [2.0] * n,
    }
    return pd.DataFrame(data, index=list(index))


def meta_frame(**overrides) -> dict:
    meta = {
        "ticker": "TEST",
        "price": 100.0,
        "price_asof": "2026-06-30",
        "price_adjustment": "unadjusted_close",
        "shares_out": 10.0,
        "currency": "USD",
        "financial_currency": "USD",
        "sector": "Consumer Defensive",
        "beta_yahoo": 0.5,
        "market_cap": 1000.0,
        "yfinance_version": "1.3.0",
        "substitutions": "[]",
    }
    meta.update(overrides)
    return meta


def write_company(tmp_path, history=None, meta=None):
    """Write company_TEST.csv and company_TEST_meta.csv into tmp_path."""
    hist = company_history() if history is None else history
    hist.to_csv(tmp_path / "company_TEST.csv")
    pd.DataFrame({"value": pd.Series(meta_frame() if meta is None else meta)}).to_csv(
        tmp_path / "company_TEST_meta.csv")


def write_price(tmp_path, date, close):
    pd.DataFrame({"TEST": [close]}, index=[pd.Timestamp(date)]).to_csv(
        tmp_path / f"price_TEST_{date}.csv")


@pytest.fixture()
def loader(tmp_path, monkeypatch):
    """Point dataio.fetch at a temporary cache directory."""
    from dataio import fetch

    monkeypatch.setattr(fetch, "CSV", tmp_path)
    monkeypatch.setattr(fetch, "CACHE", tmp_path / "yf_cache")
    monkeypatch.setattr(fetch, "ACQUISITION_LOG", tmp_path / "acquisition_log.jsonl")
    return fetch


def write_fred(path, rows):
    """rows: list of (date, [11 values or None])."""
    cols = ["observation_date"] + [s for s, *_ in ANCHORS]
    frame = []
    for date, values in rows:
        frame.append([date] + list(values))
    pd.DataFrame(frame, columns=cols).to_csv(path, index=False)


def complete_values(level=4.0):
    """FRED stores percent; the loader divides by 100."""
    return [level] * 11
