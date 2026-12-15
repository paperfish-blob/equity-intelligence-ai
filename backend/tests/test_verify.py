"""Verify step: the spec §5 failure modes must be caught."""
import asyncio

import pytest

from app.config import Settings
from app.pipeline import guardrails
from app.pipeline.verify import bad_dates, check_claim, date_refs, number_tokens, verify
from tests.conftest import SESSION, FakeLLM, claim, good_claims


def by_id(pack):
    return {e.source_id: e for e in pack}


@pytest.mark.parametrize("text,expected", [
    ("Up 8.4% today", [8.4]),
    ("Sales of $161.2M", [161.2e6]),
    ("on 2.1× volume", [2.1]),
    ("down -3.2% and EPS of −$0.05", [-3.2, -0.05]),
    ("the 50-day average and 52-week high in Q3 2026", []),     # labels and plain integers are not values
    ("market cap $21.5 billion", [21.5e9]),
])
def test_number_tokens(text, expected):
    assert [round(t.value, 6) for t in number_tokens(text)] == pytest.approx(expected)


def test_good_claims_all_verify(pack):
    claims = asyncio.run(verify(good_claims(), pack, SESSION, FakeLLM(), 5))
    assert [c.status for c in claims] == ["verified"] * 5, [c.fail_reasons for c in claims]
    assert claims[1].judge_quote


def test_wrong_fundamentals_number(pack):
    """'EPS +45%' when the report says +25% — both the declared value and the text number fail."""
    c = check_claim(claim("fundamentals", "EPS grew 45.0% YoY.", ["fund:q0:eps_yoy"], [("fund:q0:eps_yoy", 45.0)]),
                    "c1", by_id(pack), SESSION)
    assert c.status == "unverified" and c.fail_kind == "number"
    assert any("does not match" in r for r in c.fail_reasons)


def test_number_in_text_without_cited_value(pack):
    """The model writes a number it never declared: caught even if the declared values are right."""
    c = check_claim(claim("move", "Up 8.4% after a 12.5% jump last week.", ["px:1d"], [("px:1d", 8.4)]),
                    "c1", by_id(pack), SESSION)
    assert c.status == "unverified" and "12.5%" in c.fail_reasons[0]


def test_rounded_number_still_matches(pack):
    c = check_claim(claim("fundamentals", "Sales grew 32% YoY.", ["fund:q0:sales_yoy"], [("fund:q0:sales_yoy", 32.0)]),
                    "c1", by_id(pack), SESSION)
    assert c.status == "verified"


def test_unknown_source_id(pack):
    c = check_claim(claim("move", "Up strongly.", ["px:made_up"]), "c1", by_id(pack), SESSION)
    assert c.status == "unverified" and c.fail_kind == "source"


def test_invented_catalyst_fails_grounding(pack):
    """'Up on FDA approval' citing a headline that says nothing of the sort."""
    claims = asyncio.run(verify([claim("catalyst", "Shares rose after an FDA approval for its new drug.", ["news:1"])],
                                pack, SESSION, FakeLLM(), 5))
    assert claims[0].status == "unverified" and claims[0].fail_kind == "catalyst"
    assert "grounding judge" in claims[0].fail_reasons[0]


def test_catalyst_must_cite_news(pack):
    c = check_claim(claim("catalyst", "Rose on strong demand.", ["px:1d"]), "c1", by_id(pack), SESSION)
    assert c.status == "unverified" and c.fail_kind == "catalyst"


def test_stale_news_cannot_be_a_catalyst(pack):
    """Last quarter's results, 8 trading days old, cited as today's catalyst."""
    llm = FakeLLM()
    claims = asyncio.run(verify([claim("catalyst", "Rocket Lab reports third-quarter results.", ["news:2"])],
                                pack, SESSION, llm, 5))
    assert claims[0].status == "unverified"
    assert "trading days old" in claims[0].fail_reasons[0]
    assert llm.calls["judge"] == 0          # stale news never reaches the judge


def test_dates_must_come_from_cited_rows(pack):
    refs = date_refs([by_id(pack)["fund:earn_date"]], SESSION)
    assert bad_dates("Next earnings on 24 Feb.", refs) == []
    assert bad_dates("Next earnings on Feb 25.", refs) == ["Feb 25"]
    assert bad_dates("Session of Dec 14.", refs) == []                  # the session date is always allowed
    c = check_claim(claim("risk", "Next earnings on March 3.", ["fund:earn_date"]), "c1", by_id(pack), SESSION)
    assert c.fail_kind == "date"


@pytest.mark.parametrize("text,blocked", [
    ("Looks like a good entry after the breakout.", True),
    ("Traders could buy the pullback.", True),
    ("The stock is undervalued versus peers.", True),
    ("A price target of $60 implies upside to the shares.", True),
    ("Morgan Stanley raised its price target to $60.", False),
    ("Upgraded the shares to Buy from Hold.", False),
    ("Short interest is 8.1% of float.", False),
    ("Shares recovered from last week's sell-off.", False),
    ("Sell-side estimates rose after the report.", False),
])
def test_banned_phrases(text, blocked):
    assert bool(guardrails.banned_phrases(text)) is blocked


def test_advice_filter_regex_and_classifier(pack):
    claims = asyncio.run(verify(good_claims(), pack, SESSION, FakeLLM(), 5))
    claims[4].text = "Looks like a good entry after the breakout."
    claims[3].text = "Space names are a rare opportunity this week."
    asyncio.run(guardrails.apply_advice_filter(claims, FakeLLM()))
    assert claims[4].fail_kind == "advice" and "regex" not in claims[4].fail_reasons[0]
    assert claims[3].fail_kind == "advice" and "classifier" in claims[3].fail_reasons[0]


def test_fallback_decision(pack):
    s = Settings()
    good = asyncio.run(verify(good_claims(), pack, SESSION, FakeLLM(), 5))
    assert guardrails.decide(good, s).mode == "narrative"

    bad = good_claims()
    bad[2] = claim("fundamentals", "EPS grew 45.0%.", ["fund:q0:eps_yoy"], [("fund:q0:eps_yoy", 45.0)])
    bad[3] = claim("theme", "Up 99.9%.", ["theme:space:5d"])
    bad[4] = claim("risk", "Earnings on March 3.", ["fund:earn_date"])
    claims = asyncio.run(verify(bad, pack, SESSION, FakeLLM(), 5))
    d = guardrails.decide(claims, s)
    assert d.mode == "data_card" and "3 of 5 draft claims failed" in d.reasons[0]

    no_cat = [c for c in good_claims() if c.section != "catalyst"]
    claims = asyncio.run(verify(no_cat, pack, SESSION, FakeLLM(), 5))
    assert guardrails.decide(claims, s).reasons == ["no catalyst could be grounded in a cited headline"]

    assert guardrails.decide([], s, draft_error="model declined").mode == "data_card"
