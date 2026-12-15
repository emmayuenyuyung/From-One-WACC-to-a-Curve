"""Data acquisition, cached to CSV so a run never depends on the network twice.

yfinance needs a writable timezone cache; without one it fails with
`OperationalError: unable to open database file`, which looks like a network
error and is not.

Vendor labels are not stable across yfinance releases. 0.x published
`Total Revenue` and `Diluted Average Shares`; 1.x publishes `Operating Revenue`
and no weighted-average share line at all. Rows are therefore resolved through a
normalised label list rather than one exact string, and every substitution the
installed schema forces is written into the metadata instead of failing with a
bare KeyError.
"""

from __future__ import annotations

import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

DATA = Path(__file__).resolve().parents[1] / "data"
CACHE = DATA / "yf_cache"
CSV = DATA / "csv"
CACHE.mkdir(parents=True, exist_ok=True)
CSV.mkdir(parents=True, exist_ok=True)
ACQUISITION_LOG = CSV / "acquisition_log.jsonl"

# Label lists, newest vendor names last. Resolution is by normalised key, so
# "Depreciation And Amortization" and "DepreciationAndAmortization" are the same.
REVENUE_LABELS = ("Total Revenue", "Operating Revenue", "Total Revenues")
EBIT_LABELS = ("Operating Income", "EBIT")
DA_LABELS = ("Depreciation And Amortization", "Depreciation Amortization Depletion")
CAPEX_LABELS = ("Capital Expenditure", "Capital Expenditures")
DWC_LABELS = ("Change In Working Capital",)
INTEREST_LABELS = ("Interest Expense", "Interest Expense Non Operating")
DEBT_LABELS = ("Total Debt",)
CASH_LABELS = ("Cash And Cash Equivalents",
               "Cash Cash Equivalents And Short Term Investments")
MINORITY_LABELS = ("Minority Interest",)
CURRENT_ASSET_LABELS = ("Current Assets",)
CURRENT_LIABILITY_LABELS = ("Current Liabilities",)
CURRENT_DEBT_LABELS = ("Current Debt And Capital Lease Obligation", "Current Debt")
SHARE_LABELS = ("Diluted Average Shares", "Basic Average Shares", "Diluted Shares")
ORDINARY_SHARE_LABELS = ("Ordinary Shares Number", "Share Issued")


def _log(path: Path, source: str, status: str, url: str | None = None) -> None:
    """Append one per-file acquisition record without altering source values."""
    CSV.mkdir(parents=True, exist_ok=True)
    record = {"retrieved_utc": datetime.now(timezone.utc).isoformat(),
              "file": path.name, "source": source, "cache_status": status, "url": url}
    with ACQUISITION_LOG.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record) + "\n")


def _offline_missing(path: Path, offline: bool) -> None:
    if offline and not path.exists():
        raise FileNotFoundError(f"offline input is missing: {path}")


def _prepare():
    CACHE.mkdir(parents=True, exist_ok=True)
    CSV.mkdir(parents=True, exist_ok=True)
    import yfinance as yf
    yf.set_tz_cache_location(str(CACHE))
    return yf


def fetch_anchors(cfg: dict, date: str, force: bool = False, offline: bool = False) -> dict:
    """Treasury anchors on the last trading day <= date.

    Two sources, deliberately different in convention:
      fred  -- 11 constant-maturity series. 1m/3m/6m are bond-equivalent yields
               on bills (no coupon), so they enter as 'zero' rows.
      yahoo -- 4 tickers; ^IRX is a BANK DISCOUNT rate and needs eq (4).
    """
    source = cfg.get("data_source", "yahoo")
    if source == "fred":
        path = CSV / "fred_cmt.csv"
        if not path.exists() and offline:
            raise FileNotFoundError(
                f"{path} missing; fetch https://fred.stlouisfed.org/graph/fredgraph.csv?id="
                + ",".join(a["series"] for a in cfg["anchors"]))
        if not path.exists():
            url = ("https://fred.stlouisfed.org/graph/fredgraph.csv?id="
                   + ",".join(a["series"] for a in cfg["anchors"]))
            pd.read_csv(url).to_csv(path, index=False)
            _log(path, "FRED", "download", url)
        else:
            _log(path, "FRED", "cache", None)
        df = pd.read_csv(path, parse_dates=["observation_date"]).set_index("observation_date")
        series = [a["series"] for a in cfg["anchors"]]
        # FRED publishes calendar rows, including holidays with empty values. Take
        # the last observation on or before the date that is complete for all eleven
        # series, so a holiday or a partially-published day resolves to the previous
        # complete trading day rather than to a row of NaNs.
        complete = df.loc[:date, series].dropna(how="any")
        if complete.empty:
            raise ValueError(f"no complete FRED observation on or before {date}")
        asof = str(complete.index[-1].date())
        row = complete.loc[complete.index[-1]]
        anchors = [{"tenor": float(a["tenor"]), "kind": a["kind"],
                    "value": float(row[a["series"]]) / 100.0,
                    "label": a.get("label", a["series"]),
                    "source_id": a["series"]}
                   for a in cfg["anchors"]]
        return {"anchors": anchors, "asof": asof, "source": "fred (csv cache)"}

    spec = cfg.get("anchors_yahoo", cfg.get("anchors", []))
    out = CSV / f"anchors_{date}.csv"
    if out.exists() and not force:
        df = pd.read_csv(out, index_col=0, parse_dates=True)
        src = "cache"
        _log(out, "yfinance", "cache", None)
    else:
        _offline_missing(out, offline)
        yf = _prepare()
        tickers = [a["ticker"] for a in spec]
        raw = yf.download(tickers, start=(pd.Timestamp(date) - pd.Timedelta(days=12)).strftime("%Y-%m-%d"),
                          end=(pd.Timestamp(date) + pd.Timedelta(days=1)).strftime("%Y-%m-%d"),
                          progress=False, auto_adjust=False, threads=False)
        close = raw["Close"] if isinstance(raw.columns, pd.MultiIndex) else raw[["Close"]]
        close = close.dropna(how="all")
        if close.empty:
            raise RuntimeError("no anchor data returned")
        close.to_csv(out)
        df, src = close, "download"
        _log(out, "yfinance", "download", "Yahoo Finance download API")

    row = df.loc[:date].iloc[-1]
    asof = str(df.loc[:date].index[-1].date())
    anchors = [{"tenor": float(a["tenor"]), "kind": a["kind"],
                "value": float(row[a["ticker"]]) / 100.0,
                "label": a.get("label", a["ticker"]),
                "source_id": a["ticker"]}
               for a in spec]
    return {"anchors": anchors, "asof": asof, "source": src}


def fetch_price(tickers, date: str, force: bool = False, offline: bool = False):
    key = "-".join(t.replace("^", "") for t in tickers)
    out = CSV / f"price_{key}_{date}.csv"
    if out.exists() and not force:
        df = pd.read_csv(out, index_col=0, parse_dates=True)
        _log(out, "yfinance", "cache", None)
        df = df.dropna(how="all")
        return df.loc[:date].iloc[-1], str(df.loc[:date].index[-1].date())
    _offline_missing(out, offline)
    yf = _prepare()
    raw = yf.download(list(tickers), start=(pd.Timestamp(date) - pd.Timedelta(days=12)).strftime("%Y-%m-%d"),
                      end=(pd.Timestamp(date) + pd.Timedelta(days=1)).strftime("%Y-%m-%d"),
                      progress=False, auto_adjust=False, threads=False)
    close = raw["Close"] if isinstance(raw.columns, pd.MultiIndex) else raw[["Close"]]
    close.to_csv(out)
    _log(out, "yfinance unadjusted close", "download", "Yahoo Finance download API")
    close = close.dropna(how="all")
    return close.loc[:date].iloc[-1], str(close.loc[:date].index[-1].date())


def fetch_history(tickers, start: str, end: str, interval="1mo", force: bool = False,
                  offline: bool = False):
    key = "-".join(t.replace("^", "") for t in tickers)
    out = CSV / f"hist_{key}_{interval}_{start}_{end}.csv"
    if out.exists() and not force:
        _log(out, "yfinance adjusted total-return close", "cache", None)
        return pd.read_csv(out, index_col=0, parse_dates=True)
    _offline_missing(out, offline)
    yf = _prepare()
    raw = yf.download(list(tickers), start=start, end=end, interval=interval,
                      progress=False, auto_adjust=True, threads=False)
    close = raw["Close"] if isinstance(raw.columns, pd.MultiIndex) else raw[["Close"]]
    close.to_csv(out)
    _log(out, "yfinance adjusted total-return close", "download", "Yahoo Finance download API")
    return close


def _key(label) -> str:
    """Normalise a statement label: case, spaces and punctuation do not matter."""
    return re.sub(r"[^a-z0-9]", "", str(label).lower())


def _row_label(df: pd.DataFrame, names) -> str | None:
    """First row of `df` matching any of `names` under normalisation."""
    if df is None or len(getattr(df, "index", [])) == 0:
        return None
    index = {_key(i): i for i in df.index}
    for n in names:
        hit = index.get(_key(n))
        if hit is not None:
            return hit
    return None


def _column_key(value) -> str:
    """Calendar-date key for a statement column label."""
    try:
        return str(pd.Timestamp(value).date())
    except (TypeError, ValueError):
        return str(value)


def _cell(df: pd.DataFrame, names, column) -> float:
    """Value of the first matching row at `column`, matched by date, else NaN.

    Matching the column by date rather than by position is what keeps a shorter
    or lagging balance sheet from shifting a fiscal year onto the wrong figure.
    """
    row = _row_label(df, names)
    if row is None:
        return float("nan")
    wanted = _column_key(column)
    hits = [c for c in df.columns if _column_key(c) == wanted]
    if not hits:
        return float("nan")
    try:
        return float(df.at[row, hits[0]])
    except (TypeError, ValueError):
        return float("nan")


def _all_nan(values) -> bool:
    return all(not np.isfinite(v) for v in values)


def fetch_company(ticker: str, cfg: dict, price_date: str,
                  periods: int = 4, force: bool = False, offline: bool = False) -> dict:
    """Statements plus market data for one name, with the data gate applied."""
    cache = CSV / f"company_{ticker}.csv"
    meta_cache = CSV / f"company_{ticker}_meta.csv"
    from_cache = False
    if cache.exists() and meta_cache.exists() and not force:
        from_cache = True
        _log(cache, "yfinance company statements", "cache", None)
        _log(meta_cache, "yfinance market metadata", "cache", None)
        hist = pd.read_csv(cache, index_col=0)
        meta = pd.read_csv(meta_cache, index_col=0)["value"]
        meta = {k: _num(v) for k, v in meta.items()}
    else:
        _offline_missing(cache, offline)
        _offline_missing(meta_cache, offline)
        yf = _prepare()
        version = str(getattr(yf, "__version__", "unknown"))
        t = yf.Ticker(ticker)
        fin, bs, cf = t.financials, t.balance_sheet, t.cashflow
        info = t.info

        if fin is None or getattr(fin, "empty", True) or len(fin.columns) == 0:
            raise ValueError(f"{ticker}: Yahoo returned no annual income statement")

        # Dates come from the income statement; the other statements are read by
        # date, so a lagging or longer balance sheet cannot shift a fiscal year.
        columns = [c for c in list(fin.columns)[:periods] if pd.notna(c)]
        if not columns:
            raise ValueError(f"{ticker}: income statement has no dated columns")

        spec = [
            ("revenue", fin, REVENUE_LABELS, True),
            ("ebit", fin, EBIT_LABELS, True),
            ("da", cf, DA_LABELS, True),
            ("capex", cf, CAPEX_LABELS, True),
            ("dwc", cf, DWC_LABELS, True),
            ("interest", fin, INTEREST_LABELS, True),
            ("total_debt", bs, DEBT_LABELS, True),
            ("cash", bs, CASH_LABELS, True),
            ("minorities", bs, MINORITY_LABELS, False),
            ("current_assets", bs, CURRENT_ASSET_LABELS, True),
            ("current_liabilities", bs, CURRENT_LIABILITY_LABELS, True),
            ("current_debt", bs, CURRENT_DEBT_LABELS, False),
        ]

        data, substitutions, unresolved = {}, [], []
        for field, frame, labels, required in spec:
            values = [_cell(frame, labels, c) for c in columns]
            data[field] = values
            if _all_nan(values) and required:
                unresolved.append(f"{field} (tried {', '.join(labels)})")

        # Shares: the vendor stopped publishing a weighted-average line in 1.x.
        shares = [_cell(fin, SHARE_LABELS, c) for c in columns]
        if _all_nan(shares):
            shares = [_cell(bs, ORDINARY_SHARE_LABELS, c) for c in columns]
            if _all_nan(shares):
                unresolved.append(
                    "diluted_shares (tried "
                    + ", ".join(SHARE_LABELS) + " in the income statement and "
                    + ", ".join(ORDINARY_SHARE_LABELS) + " in the balance sheet)")
            else:
                substitutions.append(
                    "diluted_shares uses balance-sheet 'Ordinary Shares Number' "
                    "(period-end count): the installed yfinance schema publishes "
                    "no weighted-average share line")
        elif _row_label(fin, ("Diluted Average Shares",)) is None:
            substitutions.append("diluted_shares uses Basic Average Shares: "
                                 "diluted field unavailable")
        data["diluted_shares"] = shares

        if unresolved:
            raise ValueError(f"{ticker}: required annual field(s) unavailable from "
                             f"Yahoo: " + "; ".join(unresolved))
        if _row_label(fin, ("Total Revenue",)) is None:
            substitutions.append(
                "revenue uses income-statement 'Operating Revenue': 'Total Revenue' "
                "is absent from the installed yfinance schema")

        hist = pd.DataFrame(data, index=[_column_key(c) for c in columns])

        px, asof = fetch_price([ticker], price_date, offline=offline)
        shares_out = float(info.get("sharesOutstanding") or np.nan)
        market_cap = float(info.get("marketCap") or np.nan)
        if not np.isfinite(shares_out) and np.isfinite(market_cap):
            substitutions.append("shares_out derived from market_cap/price: shares field missing")
            shares_out = market_cap / float(px[ticker])
        info_meta = {
            "ticker": ticker,
            "price": float(px[ticker]),
            "price_asof": asof,
            "price_adjustment": "unadjusted_close",
            "shares_out": shares_out,
            "currency": str(info.get("currency") or ""),
            "financial_currency": str(info.get("financialCurrency") or ""),
            "sector": str(info.get("sector") or ""),
            "beta_yahoo": float(info.get("beta") or np.nan),
            "market_cap": market_cap,
            "yfinance_version": version,
            "substitutions": json.dumps(substitutions),
        }
        hist.to_csv(cache)
        pd.DataFrame({"value": pd.Series(info_meta)}).to_csv(meta_cache)
        _log(cache, "yfinance company statements", "download", "Yahoo Finance Ticker API")
        _log(meta_cache, "yfinance market metadata", "download", "Yahoo Finance Ticker info")
        meta = info_meta

    # Prices are date-specific and statements are not. The company metadata cache is
    # keyed only by ticker, so a cached price can belong to an earlier valuation date;
    # always resolve the price from the date-keyed price file for the requested date.
    if from_cache:
        px, asof = fetch_price([ticker], price_date, offline=offline)
        meta["price"] = float(px[ticker])
        meta["price_asof"] = asof

    substitutions = meta.get("substitutions", [])
    if isinstance(substitutions, str):
        try:
            substitutions = json.loads(substitutions)
        except json.JSONDecodeError:
            substitutions = [substitutions]
    meta["substitutions"] = list(substitutions)

    # ---- data gate ------------------------------------------------------
    # Gate on the currency the statements are reported in, not the trading currency:
    # a USD-traded ADR can report its accounts in another currency. Older caches do
    # not carry financial_currency, so fall back to the trading currency for them.
    financial_currency = meta.get("financial_currency")
    if not isinstance(financial_currency, str) or not financial_currency:
        financial_currency = meta.get("currency", "")
    if financial_currency != "USD":
        raise ValueError(f"Q1 currency gate: {ticker} reports in "
                         f"{financial_currency}, not USD")
    if np.any(hist["capex"].to_numpy(dtype=float) > 0):
        raise ValueError("Q4 sign gate: CapEx is positive; normalise before use")
    hist = hist.copy()
    hist["capex"] = -hist["capex"].to_numpy(dtype=float)  # store as a positive outflow
    if np.any(np.isnan(hist["dwc"].to_numpy(dtype=float))):
        raise ValueError("Q5 gate: change in working capital missing")

    policy = (cfg or {}).get("missing_data_policy", {}) or {}
    for field in ("minorities", "current_debt"):
        if field not in hist.columns:
            if policy.get(field) == "fail":
                raise ValueError(f"Q2 gate: {ticker} has no {field} column and "
                                 f"missing_data_policy says fail")
            hist[field] = 0.0
            if not any(s.startswith(f"{field}=0") for s in meta["substitutions"]):
                meta["substitutions"].append(f"{field}=0: source field absent")
        elif np.isnan(hist[field].to_numpy(dtype=float)).all():
            if policy.get(field) == "fail":
                raise ValueError(f"Q2 gate: {ticker} has no {field} value and "
                                 f"missing_data_policy says fail")
            hist[field] = 0.0
            if not any(s.startswith(f"{field}=0") for s in meta["substitutions"]):
                meta["substitutions"].append(f"{field}=0: source field unavailable")
        elif hist[field].isna().any():
            missing_periods = [str(i) for i, value in hist[field].items() if not np.isfinite(float(value))]
            hist[field] = hist[field].fillna(0.0)
            if not any(s.startswith(f"{field}=0") for s in meta["substitutions"]):
                meta["substitutions"].append(
                    f"{field}=0: unavailable for {', '.join(missing_periods)}")

    return {"ticker": ticker, "history": hist, "meta": meta}


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return v
