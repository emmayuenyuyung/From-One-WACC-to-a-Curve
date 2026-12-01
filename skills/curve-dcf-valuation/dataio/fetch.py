"""Data acquisition, cached to CSV so a run never depends on the network twice.

yfinance needs a writable timezone cache; without one it fails with
`OperationalError: unable to open database file`, which looks like a network
error and is not.
"""

from __future__ import annotations

import json
import os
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
        asof = str(df.loc[:date].index[-1].date())
        row = df.loc[asof]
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
        return df.loc[:date].iloc[-1], str(df.loc[:date].index[-1].date())
    _offline_missing(out, offline)
    yf = _prepare()
    raw = yf.download(list(tickers), start=(pd.Timestamp(date) - pd.Timedelta(days=12)).strftime("%Y-%m-%d"),
                      end=(pd.Timestamp(date) + pd.Timedelta(days=1)).strftime("%Y-%m-%d"),
                      progress=False, auto_adjust=False, threads=False)
    close = raw["Close"] if isinstance(raw.columns, pd.MultiIndex) else raw[["Close"]]
    close.to_csv(out)
    _log(out, "yfinance unadjusted close", "download", "Yahoo Finance download API")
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


def _line(df: pd.DataFrame, names, periods: int) -> np.ndarray:
    """Most-recent-first array of `periods` values for the first name present."""
    if isinstance(names, str):
        names = [names]
    for n in names:
        if n in df.index:
            vals = df.loc[n].to_numpy(dtype=float)[:periods]
            if np.all(np.isnan(vals)):
                continue
            return vals
    raise KeyError(f"none of {names} present")


def fetch_company(ticker: str, cfg: dict, price_date: str,
                  periods: int = 4, force: bool = False, offline: bool = False) -> dict:
    """Statements plus market data for one name, with the data gate applied."""
    cache = CSV / f"company_{ticker}.csv"
    meta_cache = CSV / f"company_{ticker}_meta.csv"
    if cache.exists() and meta_cache.exists() and not force:
        _log(cache, "yfinance company statements", "cache", None)
        _log(meta_cache, "yfinance market metadata", "cache", None)
        hist = pd.read_csv(cache, index_col=0)
        meta = pd.read_csv(meta_cache, index_col=0)["value"]
        meta = {k: _num(v) for k, v in meta.items()}
    else:
        _offline_missing(cache, offline)
        _offline_missing(meta_cache, offline)
        yf = _prepare()
        t = yf.Ticker(ticker)
        fin, bs, cf = t.financials, t.balance_sheet, t.cashflow
        info = t.info

        def pct(x):
            return [str(c) if not isinstance(c, str) else c for c in x]

        hist = pd.DataFrame({
            "revenue": _line(fin, "Total Revenue", periods),
            "ebit": _line(fin, ["Operating Income", "EBIT"], periods),
            "da": _line(cf, ["Depreciation And Amortization",
                             "Depreciation Amortization Depletion"], periods),
            "capex": _line(cf, "Capital Expenditure", periods),
            "dwc": _line(cf, "Change In Working Capital", periods),
            "interest": _line(fin, ["Interest Expense",
                                    "Interest Expense Non Operating"], periods),
            "total_debt": _line(bs, "Total Debt", periods),
            "cash": _line(bs, ["Cash And Cash Equivalents",
                               "Cash Cash Equivalents And Short Term Investments"], periods),
            "minorities": _line(bs, "Minority Interest", periods) if "Minority Interest" in bs.index else np.zeros(periods),
            "diluted_shares": _line(fin, ["Diluted Average Shares",
                                          "Basic Average Shares"], periods),
            # working-capital LEVELS, needed for the standard delta-NWC rule
            "current_assets": _line(bs, "Current Assets", periods) if "Current Assets" in bs.index else np.full(periods, np.nan),
            "current_liabilities": _line(bs, "Current Liabilities", periods) if "Current Liabilities" in bs.index else np.full(periods, np.nan),
            "current_debt": _line(bs, ["Current Debt And Capital Lease Obligation", "Current Debt"], periods) if (
                "Current Debt And Capital Lease Obligation" in bs.index or "Current Debt" in bs.index) else np.zeros(periods),
        }, index=[str(c.date()) for c in fin.columns[:periods]])

        substitutions = []
        if "Minority Interest" not in bs.index:
            substitutions.append("minorities=0: source field absent")
        elif np.isnan(hist["minorities"].to_numpy(dtype=float)).all():
            substitutions.append("minorities=0: source field unavailable")
        if not any(x in bs.index for x in ("Current Debt And Capital Lease Obligation", "Current Debt")):
            substitutions.append("current_debt=0: source field absent")
        elif np.isnan(hist["current_debt"].to_numpy(dtype=float)).all():
            substitutions.append("current_debt=0: source field unavailable")
        if "Diluted Average Shares" not in fin.index and "Basic Average Shares" in fin.index:
            substitutions.append("diluted_shares uses Basic Average Shares: diluted field unavailable")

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
            "sector": str(info.get("sector") or ""),
            "beta_yahoo": float(info.get("beta") or np.nan),
            "market_cap": market_cap,
            "substitutions": json.dumps(substitutions),
        }
        hist.to_csv(cache)
        pd.DataFrame({"value": pd.Series(info_meta)}).to_csv(meta_cache)
        _log(cache, "yfinance company statements", "download", "Yahoo Finance Ticker API")
        _log(meta_cache, "yfinance market metadata", "download", "Yahoo Finance Ticker info")
        meta = info_meta

    substitutions = meta.get("substitutions", [])
    if isinstance(substitutions, str):
        try:
            substitutions = json.loads(substitutions)
        except json.JSONDecodeError:
            substitutions = [substitutions]
    meta["substitutions"] = list(substitutions)

    # ---- data gate ------------------------------------------------------
    if meta["currency"] != "USD":
        raise ValueError(f"Q1 currency gate: {ticker} is {meta['currency']}, not USD")
    if np.any(hist["capex"].to_numpy() > 0):
        raise ValueError("Q4 sign gate: CapEx is positive; normalise before use")
    hist = hist.copy()
    hist["capex"] = -hist["capex"].to_numpy()          # store as a positive outflow
    if np.any(np.isnan(hist["dwc"].to_numpy())):
        raise ValueError("Q5 gate: change in working capital missing")
    for field in ("minorities", "current_debt"):
        if field not in hist.columns:
            hist[field] = 0.0
            if not any(s.startswith(f"{field}=0") for s in meta["substitutions"]):
                meta["substitutions"].append(f"{field}=0: source field absent")
        elif np.isnan(hist[field].to_numpy(dtype=float)).all():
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
