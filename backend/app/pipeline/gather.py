"""Steps 2–3 — Gather (per ticker) and Context (shared market evidence). No LLM here."""
from __future__ import annotations

import asyncio
import logging
from datetime import date
from typing import Callable

from app.config import Settings, themes
from app.data import calendar, finviz, http, prices
from app.models import Candidate, Evidence
from app.pipeline import evidence as ev
from app.pipeline.sources import DataSources

logger = logging.getLogger(__name__)


def gather_market(src: DataSources, session: date, log: Callable[[str], None]) -> list[Evidence]:
    b = ev.PackBuilder(None, http.utcnow())
    try:
        ev.add_breadth(b, src.breadth())
    except Exception as exc:
        log(f"breadth unavailable: {exc}")
        b.missing("breadth", str(exc)[:120])
    try:
        ev.add_themes(b, src.themes(themes(), session))
    except Exception as exc:
        log(f"theme ETFs unavailable: {exc}")
        b.missing("themes", str(exc)[:120])
    return b.items


def gather_ticker(c: Candidate, run_date: date, frames: dict, settings: Settings, src: DataSources) -> list[Evidence]:
    """Blocking; run in a thread. A failed source becomes a `missing:*` row, never a guess."""
    b = ev.PackBuilder(c.ticker, http.utcnow())

    df = prices.upto(frames.get(c.ticker), run_date)
    facts = prices.compute(df) if df is not None else None
    if facts:
        ev.add_prices(b, facts, c.ticker)
        if stale := ev.stale_prices(b.items, run_date):
            b.missing("latest close", f"prices stop at {stale}")
    else:
        b.missing("prices", "no price history from yfinance")

    quote = None
    try:
        quote = src.quote(c.ticker)
        if quote.company and not c.company:
            c.company = quote.company
        if quote.industry and not c.industry:
            c.industry, c.sector = quote.industry, quote.sector
        ev.add_quote(b, quote, run_date)
    except Exception as exc:
        b.missing("fundamentals", str(exc)[:120])

    try:
        ev.add_quarters(b, src.statements(c.ticker), finviz.quote_url(c.ticker))
    except Exception as exc:
        b.missing("statements", str(exc)[:120])

    res = src.news(c.ticker, c.company, quote.news if quote else None,
                   lookback_days=settings.news_lookback_days, limit=settings.news_per_ticker,
                   until=calendar.session_close_utc(run_date))
    if res.items:
        ev.add_news(b, res.items, res.source)
    else:
        b.missing("news", f"no headlines in the {settings.news_lookback_days} days to the close ({', '.join(res.tried)})")
    return b.items


async def gather_all(cands: list[Candidate], run_date: date, settings: Settings, src: DataSources,
                     log: Callable[[str], None]) -> dict[str, list[Evidence]]:
    try:
        frames = await asyncio.to_thread(src.prices, [c.ticker for c in cands])
    except Exception as exc:
        log(f"price download failed: {exc}")
        frames = {}
    sem = asyncio.Semaphore(settings.concurrency)

    async def one(c: Candidate) -> tuple[str, list[Evidence]]:
        async with sem:
            items = await asyncio.to_thread(gather_ticker, c, run_date, frames, settings, src)
            missing = [e.field for e in items if e.kind == "missing"]
            log(f"gathered {c.ticker}: {len(items)} evidence rows" + (f", missing {', '.join(missing)}" if missing else ""))
            return c.ticker, items

    return dict(await asyncio.gather(*(one(c) for c in cands)))
