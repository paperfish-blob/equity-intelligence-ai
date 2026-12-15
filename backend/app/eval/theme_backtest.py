"""Theme backtest: do tagged theme baskets beat the night's equal-weight candidates afterwards?

Forward return = close `h` NYSE sessions after the brief date / close on the brief date - 1.
Prices come from yfinance and are cached in data/prices.parquet. This is a research check
on the theme calls, not a trading signal.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from statistics import mean
from typing import Optional

import pandas as pd

from app import db
from app.config import DATA_DIR
from app.data import calendar

HORIZONS = (5, 20, 60)
CACHE = DATA_DIR / "prices.parquet"


def load_closes(tickers: list[str], start: date) -> pd.DataFrame:
    import yfinance as yf

    cached = pd.read_parquet(CACHE) if CACHE.exists() else pd.DataFrame()
    raw = yf.download(sorted(tickers), start=(start - timedelta(days=7)).isoformat(), interval="1d",
                      auto_adjust=True, progress=False, group_by="column", threads=True)
    fresh = raw["Close"] if isinstance(raw.columns, pd.MultiIndex) else raw[["Close"]].rename(columns={"Close": tickers[0]})
    fresh.index = pd.DatetimeIndex(fresh.index).tz_localize(None)
    merged = fresh.combine_first(cached) if not cached.empty else fresh
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    merged.sort_index().to_parquet(CACHE)
    return merged


def fwd_return(closes: pd.DataFrame, ticker: str, d: date, h: int) -> Optional[float]:
    end = calendar.add_sessions(d, h)
    if ticker not in closes.columns or end is None:
        return None
    s = closes[ticker].dropna()
    s.index = pd.DatetimeIndex(s.index).date
    if d not in s.index or end not in s.index:
        return None
    return round((float(s[end]) / float(s[d]) - 1) * 100, 2)


def run(save: bool = True) -> dict:
    briefs = db.list_briefs(limit=20000)
    if not briefs:
        return {"horizons": list(HORIZONS), "tagged": {}, "equal_weight": {}, "by_theme": {}, "n": 0}
    closes = load_closes(sorted({b.ticker for b in briefs}), min(date.fromisoformat(b.date) for b in briefs))

    tagged = {h: [] for h in HORIZONS}
    allc = {h: [] for h in HORIZONS}
    by_theme: dict[str, dict[int, list[float]]] = defaultdict(lambda: {h: [] for h in HORIZONS})
    for b in briefs:
        d = date.fromisoformat(b.date)
        for h in HORIZONS:
            r = fwd_return(closes, b.ticker, d, h)
            if r is None:
                continue
            allc[h].append(r)
            if b.status in ("approved", "edited") and b.mode == "narrative" and b.theme_final:
                tagged[h].append(r)
                by_theme[b.theme_final][h].append(r)

    def summary(xs: dict[int, list[float]]) -> dict:
        return {str(h): {"mean": round(mean(v), 2) if v else None, "n": len(v)} for h, v in xs.items()}

    out = {"horizons": list(HORIZONS), "tagged": summary(tagged), "equal_weight": summary(allc),
           "by_theme": {t: summary(v) for t, v in sorted(by_theme.items())}, "n": len(briefs)}
    if save:
        db.save_eval_run("backtest", out, label="theme backtest")
    return out


def forward_for(briefs: list) -> dict[int, dict[str, Optional[float]]]:
    """{brief_id: {"5": %, "20": %, "60": %}} for briefs old enough to have a +5 session return."""
    last = calendar.latest_completed_session()
    due = [b for b in briefs if b.id and (e := calendar.add_sessions(date.fromisoformat(b.date), HORIZONS[0])) and e <= last]
    if not due:
        return {}
    closes = load_closes(sorted({b.ticker for b in due}), min(date.fromisoformat(b.date) for b in due))
    return {b.id: {str(h): fwd_return(closes, b.ticker, date.fromisoformat(b.date), h) for h in HORIZONS} for b in due}
