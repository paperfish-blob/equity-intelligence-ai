"""Shared fixtures: a temp database, a fake LLM, and a fake set of data sources."""
from __future__ import annotations

from datetime import date, datetime, timezone

import pandas as pd
import pytest

from app import db
from app.data.breadth import Breadth
from app.data.finviz import NewsRow, QuotePage, Quarter
from app.data.news import NewsResult
from app.data.screener import PresetResult
from app.data.theme_etfs import ThemeStrength
from app.llm import AdviceFlag, AdviceResult, JudgeResult, Usage
from app.models import ClaimValue, DraftClaim, Evidence
from app.pipeline.guardrails import banned_phrases
from app.pipeline.sources import DataSources

SESSION = date(2026, 12, 14)          # a Monday
NOW = datetime(2026, 12, 14, 22, 0, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def temp_db(tmp_path, monkeypatch):
    monkeypatch.setenv("ANALYST_DB", str(tmp_path / "test.db"))
    db.init_db()
    yield


def ev(source_id, value, display, kind="price", field="f", ticker="RKLB", published_at=None, url="https://x"):
    return Evidence(source_id=source_id, ticker=ticker, kind=kind, field=field, value=value, display=display,
                    url=url, source_name="test", fetched_at=NOW.isoformat(), published_at=published_at)


@pytest.fixture
def pack() -> list[Evidence]:
    return [
        ev("px:1d", 8.4, "+8.4%"),
        ev("px:vol_ratio", 2.1, "2.1×"),
        ev("px:52wh", 1.0, "yes"),
        ev("px:close", 41.18, "$41.18"),
        ev("px:vs_sma50", 38.2, "+38.2%"),
        ev("fund:q0:sales", 161.2e6, "$161.2M", kind="fundamental"),
        ev("fund:q0:sales_yoy", 32.0, "+32.0%", kind="fundamental"),
        ev("fund:q0:eps", 0.15, "0.15", kind="fundamental"),
        ev("fund:q0:eps_yoy", 25.0, "+25.0%", kind="fundamental"),
        ev("fund:q0:period", "2026-09-30", "2026-09-30", kind="fundamental"),
        ev("fund:earn_date", "2027-02-24", "2027-02-24", kind="earnings"),
        ev("fund:industry", "Aerospace & Defense", "Aerospace & Defense", kind="fundamental"),
        ev("news:1", "Rocket Lab signs multi-launch agreement with satellite operator",
           "Rocket Lab signs multi-launch agreement with satellite operator", kind="news",
           published_at="2026-12-14T13:05:00+00:00"),
        ev("news:2", "Rocket Lab reports third-quarter results", "Rocket Lab reports third-quarter results",
           kind="news", published_at="2026-12-02T21:05:00+00:00"),      # 8 sessions before SESSION
        ev("theme:space:5d", 5.1, "+5.1%", kind="theme", ticker=None),
        ev("mkt:pct_above_sma50", 58.0, "58.0%", kind="market", ticker=None),
    ]


def claim(section, text, source_ids, values=()):
    return DraftClaim(section=section, text=text, source_ids=list(source_ids),
                      values=[ClaimValue(source_id=s, value=v) for s, v in values])


def good_claims(vs_sma50: float = 38.2) -> list[DraftClaim]:
    return [
        claim("move", "Up 8.4% on 2.1× its 50-day average volume, closing at a new 52-week high.",
              ["px:1d", "px:vol_ratio", "px:52wh"], [("px:1d", 8.4), ("px:vol_ratio", 2.1)]),
        claim("catalyst", "Signed a multi-launch agreement with a satellite operator on Dec 14.", ["news:1"]),
        claim("fundamentals", "Sales grew 32.0% YoY to $161.2M in the quarter ended 2026-09-30.",
              ["fund:q0:sales_yoy", "fund:q0:sales", "fund:q0:period"],
              [("fund:q0:sales_yoy", 32.0), ("fund:q0:sales", 161.2e6)]),
        claim("theme", "Space proxy ETFs are up 5.1% over 5 days.", ["theme:space:5d"], [("theme:space:5d", 5.1)]),
        claim("risk", f"Trades {vs_sma50}% above its 50-day average.", ["px:vs_sma50"], [("px:vs_sma50", vs_sma50)]),
    ]


class FakeLLM:
    """Deterministic stand-in for Claude. Judge supports a claim if it shares 3+ words with a headline."""

    def __init__(self, claims=None, theme="Space", fail_draft=None):
        self.claims = claims if claims is not None else good_claims()
        self.theme = theme
        self.fail_draft = fail_draft
        self.usage = Usage()
        self.draft_model = "fake-draft"
        self.calls = {"draft": 0, "judge": 0, "advice": 0}

    async def draft(self, system, user, schema):
        from app.llm import LLMError

        self.calls["draft"] += 1
        if self.fail_draft:
            raise LLMError(self.fail_draft)
        return schema(claims=self.claims, theme=self.theme)

    async def judge(self, claim_text, headlines):
        self.calls["judge"] += 1
        words = {w.lower().strip(".,") for w in claim_text.split() if len(w) > 3}
        best = max((len(words & {w.lower() for w in h.split()}) for h in headlines), default=0)
        return JudgeResult(supported=best >= 3, quote=headlines[0] if headlines and best >= 3 else "",
                           reason="word overlap" if best >= 3 else "headline does not state this")

    async def advice(self, texts):
        self.calls["advice"] += 1
        flagged = [AdviceFlag(index=i, phrase="opportunity") for i, t in enumerate(texts) if "opportunity" in t.lower()]
        return AdviceResult(flagged=flagged)


def price_frame(n=260, start=20.0, last_jump=1.084, last_vol_mult=2.1) -> pd.DataFrame:
    idx = pd.bdate_range(end="2026-12-14", periods=n)
    close = [start * (1.003 ** i) for i in range(n)]
    close[-1] = close[-2] * last_jump
    vol = [1_000_000.0] * n
    vol[-1] = 1_000_000.0 * last_vol_mult
    return pd.DataFrame({"Open": close, "High": close, "Low": close, "Close": close, "Volume": vol}, index=idx)


def fake_sources(news_down: set[str] = frozenset(), quote_down: set[str] = frozenset()) -> DataSources:
    def quote(t):
        if t in quote_down:
            raise RuntimeError("HTTP 503")
        return QuotePage(
            ticker=t, url=f"https://finviz.com/quote.ashx?t={t}&p=d", fetched_at=NOW, company=f"{t} Corp",
            sector="Industrials", industry="Aerospace & Defense",
            snapshot={"EPS Q/Q": "25.00%", "Sales Q/Q": "32.00%", "EPS/Sales Surpr.": "6.24% 3.88%",
                      "Market Cap": "21.5B", "Earnings": "Feb 24 AMC", "Short Float": "8.10%"},
            news=[NewsRow("Rocket Lab signs multi-launch agreement with satellite operator", "https://n/1",
                          "PR Newswire", NOW.replace(hour=13))],
        )

    def statements(t):
        return [Quarter("2026-09-30", 161.2e6, 0.15, 32.0, 25.0), Quarter("2026-06-30", 148.9e6, 0.17, 28.1, 30.8)]

    def news(t, company, rows, *, lookback_days, limit, now=None, until=None):
        if t in news_down:
            return NewsResult(None, [], ["finviz", "google", "yahoo"])
        return NewsResult("finviz", rows or [], ["finviz"])

    def run_preset(preset, base, allowed, limit):
        rows = [{"ticker": "RKLB", "company": "Rocket Lab", "industry": "Aerospace & Defense", "change": "8.40%",
                 "price": "41.18", "volume": "30,000,000"},
                {"ticker": "JUNK", "company": "Junk Co", "industry": "Shell Companies", "change": "90.00%"}]
        return PresetResult(preset, "https://finviz.com/screener", 2, [r for r in rows if r["industry"] in allowed])

    from app.config import themes as cfg_themes

    def theme_rows(ts, session=None):
        return [ThemeStrength(t, 0.5, 5.1 if t.name == "Space" else 1.0, 3.0, 1 if t.name == "Space" else 2,
                              len(ts), t.etfs) for t in ts]

    return DataSources(
        industries=lambda: ([{"name": "Aerospace & Defense", "perf_week": 6.7}], "https://finviz.com/groups"),
        run_preset=run_preset, quote=quote, statements=statements, news=news,
        prices=lambda tickers: {t: price_frame() for t in tickers},
        breadth=lambda: Breadth(58.0, 61.0, 212, 38, {"sma50": "u", "sma200": "u", "nh": "u", "nl": "u"}),
        themes=theme_rows,
    )
