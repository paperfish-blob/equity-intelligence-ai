"""Explanations are read back from stored messages, so these run the real checks to produce them."""
import asyncio

import pytest
from fastapi.testclient import TestClient

from app import db
from app.config import Settings
from app.explain import explain_brief, explain_claim, explain_reason
from app.llm import AdviceFlag, AdviceResult, LLMError
from app.main import app
from app.models import Brief
from app.pipeline import guardrails
from app.pipeline.run import run_nightly
from app.pipeline.verify import verify
from tests.conftest import SESSION, FakeLLM, claim, fake_sources, good_claims


class FlagAll(FakeLLM):
    async def advice(self, texts):
        return AdviceResult(flagged=[AdviceFlag(index=i, phrase=t.split()[0]) for i, t in enumerate(texts)])


class Down(FakeLLM):
    async def judge(self, claim_text, headlines):
        raise LLMError("timeout")

    async def advice(self, texts):
        raise LLMError("timeout")


def checked(pack, c, llm=None):
    llm = llm or FakeLLM()
    out = asyncio.run(verify([c], pack, SESSION, llm, 5))
    guardrails.check_theme(out, "Space", {e.source_id: e for e in pack})
    asyncio.run(guardrails.apply_advice_filter(out, llm))
    return explain_claim(out[0])


@pytest.mark.parametrize("c,llm,check,title", [
    (claim("risk", "A good entry here.", ["px:1d"]), None, "advice", "Sounds like advice."),
    (claim("risk", "Trades above average.", ["px:1d"]), FlagAll(), "advice", "Sounds like advice."),
    (claim("risk", "Trades above average.", ["px:1d"]), Down(), "advice", "Couldn't be checked for advice."),
    (claim("risk", "Up 99.9%.", ["px:1d"]), None, "number", "Number not confirmed."),
    (claim("risk", "Up strongly.", ["px:1d"], [("px:1d", 45.0)]), None, "number", "Wrong number."),
    (claim("risk", "In aerospace.", ["fund:industry"], [("fund:industry", 1.0)]), None, "number", "No number to check."),
    (claim("risk", "Next earnings on March 3.", ["fund:earn_date"]), None, "date", "Date not found."),
    (claim("risk", "Up strongly.", []), None, "source", "No source."),
    (claim("risk", "Up strongly.", ["px:nope"]), None, "source", "Unknown source."),
    (claim("catalyst", "Rose on demand.", ["px:1d"]), None, "news", "No headline."),
    (claim("catalyst", "Rocket Lab reports third-quarter results.", ["news:2"]), None, "news", "News is too old."),
    (claim("catalyst", "Rose after an FDA approval.", ["news:1"]), None, "news", "Headline doesn't say this."),
    (claim("catalyst", "Rose after an FDA approval.", ["news:1"]), Down(), "news", "Couldn't be checked against the headline."),
    (claim("theme", "Space is strong.", ["px:1d"]), None, "theme", "No evidence for the theme."),
])
def test_every_block_message_has_an_explanation(pack, c, llm, check, title):
    e = checked(pack, c, llm)
    assert (e["reasons"][0]["check"], e["reasons"][0]["title"]) == (check, title)
    assert e["checks"][check] == "blocked"
    assert all(t in c.text for r in e["reasons"] for t in r["triggers"])      # so the page can highlight them


def test_later_checks_are_not_reported_as_passed(pack):
    e = checked(pack, claim("catalyst", "Up 99.9% on demand.", ["news:1"]))
    assert e["checks"] == {"source": "passed", "number": "blocked", "date": "passed", "news": "not_run", "advice": "not_run"}


def test_unknown_message_is_shown_as_is():
    assert explain_reason("something new")["text"] == "something new"


def brief_with(claims, settings=Settings()):
    return Brief(run_id=1, ticker="RKLB", date=SESSION.isoformat(), mode="data_card", footer="", prompt_version="t",
                 claims=claims, fallback_reasons=guardrails.decide(claims, settings).reasons)


def test_causes_say_why_there_is_no_brief(pack):
    blocked = [claim("catalyst", "Rose after an FDA approval.", ["news:1"]), claim("catalyst", "Rose on demand.", ["px:1d"])]
    rest = [c for c in good_claims() if c.section != "catalyst"]
    out = explain_brief(brief_with(asyncio.run(verify(rest + blocked, pack, SESSION, FakeLLM(), 5))), pack, Settings())
    assert [c["key"] for c in out["causes"]] == ["no_reason"]
    assert "2 reasons" in out["causes"][0]["text"] and "both were blocked" in out["causes"][0]["text"]
    assert out["checks"]["news"] == 2 and out["checks"]["advice"] == 0 and out["prices_as_of"] is None

    out = explain_brief(brief_with(asyncio.run(verify(rest, pack, SESSION, FakeLLM(), 5))), pack, Settings())
    assert "found no headline" in out["causes"][0]["text"]
    assert out["checks"]["news"] is None                    # no reason was given, so that check did not pass


def test_detail_endpoint_explains_and_saves_flags():
    bad = good_claims(vs_sma50=16.0)
    bad[1] = claim("catalyst", "A good entry after the multi-launch agreement with satellite operator.", ["news:1"])
    asyncio.run(run_nightly(llm=FakeLLM(claims=bad), session=SESSION, settings=Settings(), src=fake_sources()))
    with TestClient(app) as client:
        bid = db.list_briefs()[0].id
        d = client.get(f"/api/briefs/{bid}").json()
        assert d["flags"] == [] and [b["claim_id"] for b in d["explain"]["blocked"]] == ["c2"]
        url = f"/api/briefs/{bid}/claims/c2/flag"
        assert client.put(url, json={"flagged": True}).json() == {"flags": ["c2"]}
        assert client.put(url, json={"flagged": True}).json() == {"flags": ["c2"]}
        d = client.get(f"/api/briefs/{bid}").json()
        assert d["flags"] == ["c2"] and d["brief"]["claims"][1]["status"] == "unverified"    # a flag never unblocks
        assert client.put(url, json={"flagged": False}).json() == {"flags": []}
        assert client.put(f"/api/briefs/{bid}/claims/c1/flag", json={"flagged": True}).status_code == 404  # not blocked


def test_old_prices_are_the_stated_cause():
    from datetime import date

    asyncio.run(run_nightly(llm=FakeLLM(), tickers=["RKLB"], session=date(2026, 12, 15), settings=Settings(), src=fake_sources()))
    b = db.list_briefs()[0]
    out = explain_brief(b, db.get_evidence(b.run_id, "RKLB"), Settings())
    assert [c["key"] for c in out["causes"]] == ["old_prices"] and "15 Dec" in out["causes"][0]["text"]
    assert out["prices_as_of"] == "2026-12-14" and out["checks"] is None


def test_results_count_each_check_and_quote_a_real_number(pack):
    claims = asyncio.run(verify(good_claims(), pack, SESSION, FakeLLM(), 5))
    r = explain_brief(brief_with(claims), pack, Settings())["results"]
    assert r["per_check"]["advice"] == {"applies": 5, "passed": 5, "blocked": 0}
    assert r["per_check"]["news"] == {"applies": 1, "passed": 1, "blocked": 0}
    assert r["numbers"] == {"total": 6, "ok": 6} and r["source_tags"] == 9
    assert r["date_sentences"] == 2                       # "Dec 14" and "2026-09-30"
    ex = r["number_example"]                              # from the fundamentals sentence, matched to its source
    assert (ex["text"], ex["source_id"]) == ("32.0%", "fund:q0:sales_yoy")


def test_results_keep_checks_an_earlier_block_stopped_apart_from_passes(pack):
    rest = [c for c in good_claims() if c.section != "catalyst"]
    blocked = claim("catalyst", "Up 99.9% after the multi-launch agreement with a satellite operator.", ["news:1"])
    claims = asyncio.run(verify(rest + [blocked], pack, SESSION, FakeLLM(), 5))
    r = explain_brief(brief_with(claims), pack, Settings())["results"]
    assert r["per_check"]["number"]["blocked"] == 1
    assert r["per_check"]["news"] == {"applies": 1, "passed": 0, "blocked": 0}   # never reached, not passed
    assert r["date_sentences"] == 1


def test_mentions_date():
    from app.pipeline.verify import mentions_date

    assert mentions_date("Reported on Dec 14.") and mentions_date("Quarter ended 2026-09-30.")
    assert mentions_date("Signed on 3 December.") and mentions_date("Since March 2026.")
    assert not mentions_date("Up 8.4% on 2.1× its 50-day average.")
