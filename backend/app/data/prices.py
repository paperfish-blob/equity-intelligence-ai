"""Daily OHLCV from yfinance, and the price/volume facts computed from it (never by the model)."""
from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date
from typing import Optional

import pandas as pd

from app.data import calendar

logger = logging.getLogger(__name__)


def yahoo_url(ticker: str) -> str:
    return f"https://finance.yahoo.com/quote/{ticker}/history"


def with_close(df: pd.DataFrame, meta: dict, session: date) -> pd.DataFrame:
    """`df` plus a row for `session` built from Yahoo's closing quote, if that quote is from `session`.

    For hours after the close Yahoo can serve the daily bar with an empty Close, while the quote
    already carries the 16:00 price. Only call this once `session` has closed.
    """
    price, ts = meta.get("regularMarketPrice"), meta.get("regularMarketTime")
    if not price or ts is None:
        return df
    ts = pd.Timestamp(ts, unit="s", tz="UTC") if isinstance(ts, (int, float)) else pd.Timestamp(ts)
    if ts.tzinfo is None or ts.tz_convert(calendar.ET).date() != session:
        return df
    row = {"Open": float("nan"), "High": meta.get("regularMarketDayHigh") or price,
           "Low": meta.get("regularMarketDayLow") or price, "Close": price,
           "Volume": meta.get("regularMarketVolume") or float("nan")}
    out = df.copy()
    out.loc[pd.Timestamp(session, tz=df.index.tz)] = [row.get(c, float("nan")) for c in df.columns]
    return out


def _fill_last_close(frames: dict[str, pd.DataFrame]) -> None:
    import yfinance as yf

    session = calendar.latest_completed_session()
    late = [t for t, df in frames.items() if df.index[-1].date() < session]

    def one(t: str) -> None:
        try:
            ticker = yf.Ticker(t)
            ticker.history(period="5d")
            frames[t] = with_close(frames[t], ticker.get_history_metadata() or {}, session)
        except Exception as exc:
            logger.warning("closing quote for %s unavailable: %s", t, exc)

    if late:
        with ThreadPoolExecutor(max_workers=6) as pool:
            list(pool.map(one, late))


def download(tickers: list[str], period: str = "1y") -> dict[str, pd.DataFrame]:
    """{ticker: DataFrame[Open, High, Low, Close, Volume]} — tickers with no data are left out."""
    import yfinance as yf

    if not tickers:
        return {}
    raw = yf.download(sorted(set(tickers)), period=period, interval="1d", auto_adjust=True,
                      progress=False, group_by="ticker", threads=True)
    out: dict[str, pd.DataFrame] = {}
    for t in set(tickers):
        try:
            df = raw[t] if isinstance(raw.columns, pd.MultiIndex) else raw
        except KeyError:
            continue
        df = df.dropna(subset=["Close"])
        if not df.empty:
            out[t] = df
    _fill_last_close(out)
    return out


@dataclass
class PriceFacts:
    as_of: str
    close: float
    chg_1d: Optional[float]
    chg_5d: Optional[float]
    volume: float
    avg_vol_50: Optional[float]
    vol_ratio: Optional[float]
    sma50: Optional[float]
    sma200: Optional[float]
    vs_sma50: Optional[float]
    vs_sma200: Optional[float]
    high_52w: float
    new_52w_high: bool


def upto(df: Optional[pd.DataFrame], session) -> Optional[pd.DataFrame]:
    """Rows dated on or before `session` (yfinance adds today's unfinished bar during market hours)."""
    if df is None or session is None:
        return df
    out = df[[ts.date() <= session for ts in df.index]]
    return out if len(out) else None


def _pct(a: float, b: float) -> Optional[float]:
    return round((a / b - 1) * 100, 1) if b else None


def compute(df: pd.DataFrame) -> Optional[PriceFacts]:
    df = df.dropna(subset=["Close"])
    if len(df) < 2:
        return None
    close, high, vol = df["Close"], df["High"], df["Volume"]
    last = float(close.iloc[-1])
    prior_vol = vol.iloc[-51:-1]
    avg50 = float(prior_vol.mean()) if len(prior_vol) >= 20 else None   # today excluded
    sma50 = float(close.iloc[-50:].mean()) if len(close) >= 50 else None
    sma200 = float(close.iloc[-200:].mean()) if len(close) >= 200 else None
    window = high.iloc[-252:]
    prior_high = float(window.iloc[:-1].max()) if len(window) > 1 else float(window.max())
    return PriceFacts(
        as_of=df.index[-1].date().isoformat(),
        close=round(last, 2),
        chg_1d=_pct(last, float(close.iloc[-2])),
        chg_5d=_pct(last, float(close.iloc[-6])) if len(close) >= 6 else None,
        volume=float(vol.iloc[-1]),
        avg_vol_50=avg50,
        vol_ratio=round(float(vol.iloc[-1]) / avg50, 1) if avg50 else None,
        sma50=round(sma50, 2) if sma50 else None,
        sma200=round(sma200, 2) if sma200 else None,
        vs_sma50=_pct(last, sma50) if sma50 else None,
        vs_sma200=_pct(last, sma200) if sma200 else None,
        high_52w=round(float(window.max()), 2),
        new_52w_high=float(high.iloc[-1]) >= prior_high,
    )


def perf(df: pd.DataFrame, sessions: int) -> Optional[float]:
    close = df["Close"].dropna()
    return _pct(float(close.iloc[-1]), float(close.iloc[-1 - sessions])) if len(close) > sessions else None


def chart_series(df: pd.DataFrame, sessions: int = 126) -> dict:
    """The last `sessions` closes with their 50/200-day averages (computed on the full history first)."""
    close, vol = df["Close"].astype(float), df["Volume"].astype(float)
    sma50, sma200 = close.rolling(50).mean(), close.rolling(200).mean()
    tail = slice(-sessions, None)

    def r(s: pd.Series) -> list:
        return [None if pd.isna(v) else round(float(v), 2) for v in s.iloc[tail]]

    return {"dates": [ts.date().isoformat() for ts in df.index[tail]], "close": r(close),
            "sma50": r(sma50), "sma200": r(sma200), "volume": [int(v) for v in vol.iloc[tail].fillna(0)]}
