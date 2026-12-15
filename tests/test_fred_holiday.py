"""FRED holiday handling: the anchor row must be the last complete observation."""
from __future__ import annotations

import math

import pytest

from conftest import complete_values, fred_cfg, write_fred


def test_holiday_row_is_skipped(loader, tmp_path):
    path = tmp_path / "fred_cmt.csv"
    write_fred(path, [
        ("2026-07-01", complete_values(4.00)),
        ("2026-07-02", complete_values(4.10)),
        ("2026-07-03", [None] * 11),   # market holiday, published as empty cells
        ("2026-07-06", complete_values(4.20)),
    ])

    got = loader.fetch_anchors(fred_cfg(), "2026-07-03", offline=True)

    assert got["asof"] == "2026-07-02"
    assert all(math.isfinite(a["value"]) for a in got["anchors"])
    assert got["anchors"][0]["value"] == pytest.approx(0.0410)


def test_partial_row_is_skipped(loader, tmp_path):
    path = tmp_path / "fred_cmt.csv"
    partial = complete_values(4.00)
    partial[3] = None                       # one series missing
    write_fred(path, [
        ("2026-07-01", complete_values(4.00)),
        ("2026-07-02", partial),
    ])

    got = loader.fetch_anchors(fred_cfg(), "2026-07-02", offline=True)

    assert got["asof"] == "2026-07-01"


def test_no_complete_observation_fails(loader, tmp_path):
    path = tmp_path / "fred_cmt.csv"
    write_fred(path, [("2026-07-03", [None] * 11)])

    with pytest.raises(ValueError):
        loader.fetch_anchors(fred_cfg(), "2026-07-03", offline=True)
