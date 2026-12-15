"""The currency gate must read the statements' currency, not the trading currency."""
from __future__ import annotations

import pytest

from conftest import meta_frame, write_company, write_price


def _prepare(tmp_path):
    write_company(tmp_path, meta=meta_frame(currency="USD", financial_currency="EUR"))
    write_price(tmp_path, "2026-06-30", close=100.0)


def test_foreign_reporting_currency_is_blocked(loader, tmp_path):
    _prepare(tmp_path)

    with pytest.raises(ValueError) as excinfo:
        loader.fetch_company("TEST", {"missing_data_policy": {}}, "2026-06-30", offline=True)

    assert "reports in EUR" in str(excinfo.value)


def test_usd_statements_pass(loader, tmp_path):
    write_company(tmp_path, meta=meta_frame(currency="USD", financial_currency="USD"))
    write_price(tmp_path, "2026-06-30", close=100.0)

    out = loader.fetch_company("TEST", {"missing_data_policy": {}}, "2026-06-30", offline=True)

    assert out["meta"]["financial_currency"] == "USD"


def test_legacy_cache_without_financial_currency_falls_back(loader, tmp_path):
    meta = meta_frame(currency="USD", financial_currency="USD")
    meta.pop("financial_currency")
    write_company(tmp_path, meta=meta)
    write_price(tmp_path, "2026-06-30", close=100.0)

    out = loader.fetch_company("TEST", {"missing_data_policy": {}}, "2026-06-30", offline=True)

    assert out["meta"]["currency"] == "USD"
