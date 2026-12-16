"""Prices that stop before the session must be completed from the closing quote, or stop the draft."""
import asyncio
from datetime import date

import pandas as pd
import pytest

from app import db
from app.config import Settings, themes
from app.data import prices, theme_etfs
from app.pipeline.run import run_nightly
from tests.conftest import SESSION, FakeLLM, fake_sources, price_frame

NEXT = date(2026, 12, 15)
QUOTE = {"regularMarketPrice": 17.44, "regularMarketDayHigh": 18.88, "regularMarketVolume": 2371464,
         "regularMarketTime": pd.Timestamp("2026-12-15 16:00:01", tz="America/New_York")}


def test_closing_quote_completes_the_missing_bar():
    df = price_frame()
    out = prices.with_close(df, QUOTE, NEXT)
    f = prices.compute(out)
    assert f.as_of == "2026-12-15" and f.close == 17.44 and f.volume == 2371464
    assert f.chg_1d == prices._pct(17.44, float(df["Close"].iloc[-1]))
    assert len(df) == 260 and len(out) == 261                     # the input is left alone


@pytest.mark.parametrize("meta", [
    {}, {"regularMarketPrice": 17.44}, QUOTE | {"regularMarketPrice": None},
    QUOTE | {"regularMarketTime": pd.Timestamp("2026-12-14 16:00", tz="America/New_York")},   # yesterday's quote
])
def test_unusable_quotes_change_nothing(meta):
    assert len(prices.with_close(price_frame(), meta, NEXT)) == 260


def test_old_prices_stop_the_draft_and_are_named():
    """The fake prices end on 14 Dec; a run for 15 Dec must not present that day's move as today's."""
    llm = FakeLLM()
    run_id = asyncio.run(run_nightly(llm=llm, tickers=["RKLB"], session=NEXT, settings=Settings(), src=fake_sources()))
    b = db.list_briefs(run_id=run_id)[0]
    assert b.mode == "data_card" and llm.calls["draft"] == 0
    assert "prices stop at 2026-12-14" in b.fallback_reasons[0]
    assert b.missing_sources == ["latest close unavailable: prices stop at 2026-12-14"]


def test_old_theme_etf_prices_are_not_used(monkeypatch):
    monkeypatch.setattr(prices, "download", lambda tickers, period: {t: price_frame() for t in tickers})
    assert theme_etfs.fetch(themes(), SESSION)
    with pytest.raises(RuntimeError, match="not published"):
        theme_etfs.fetch(themes(), NEXT)
