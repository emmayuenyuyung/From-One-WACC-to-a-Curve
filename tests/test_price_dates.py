"""Date-specific prices must not be served from the ticker-keyed statement cache."""
from __future__ import annotations

import pytest

from conftest import company_history, meta_frame, write_company, write_price


def test_cached_company_uses_price_for_requested_date(loader, tmp_path):
    write_company(tmp_path, meta=meta_frame(price=100.0, price_asof="2026-06-30"))
    write_price(tmp_path, "2026-07-15", close=123.45)

    out = loader.fetch_company("TEST", {"missing_data_policy": {}}, "2026-07-15", offline=True)

    assert out["meta"]["price"] == pytest.approx(123.45)
    assert out["meta"]["price_asof"] == "2026-07-15"


def test_missing_price_for_new_date_is_not_silently_replaced(loader, tmp_path):
    write_company(tmp_path, meta=meta_frame(price=100.0, price_asof="2026-06-30"))
    write_price(tmp_path, "2026-06-30", close=100.0)

    with pytest.raises(FileNotFoundError):
        loader.fetch_company("TEST", {"missing_data_policy": {}}, "2026-07-15", offline=True)
