from datetime import date
from typing import Optional

from cachetools import TTLCache
from fastapi import APIRouter, HTTPException

from app.data import prices

router = APIRouter(prefix="/api", tags=["prices"])
_cache: TTLCache = TTLCache(maxsize=128, ttl=3600)


@router.get("/prices/{ticker}")
def price_history(ticker: str, until: Optional[str] = None, sessions: int = 126) -> dict:
    """Daily closes with 50/200-day averages for the Review chart, cut at the brief's session."""
    t = ticker.upper()
    key = (t, until, sessions)
    if key not in _cache:
        df = prices.download([t], period="2y").get(t)
        df = prices.upto(df, date.fromisoformat(until) if until else None)
        if df is None:
            raise HTTPException(404, f"no price history for {t}")
        _cache[key] = {"ticker": t, "url": prices.yahoo_url(t), **prices.chart_series(df, sessions)}
    return _cache[key]
