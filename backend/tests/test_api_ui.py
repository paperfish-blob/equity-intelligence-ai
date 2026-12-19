"""Endpoints the frontend needs beyond the core pipeline."""
import asyncio

from fastapi.testclient import TestClient

from app.config import Settings
from app.data import prices
from app.main import app
from app.pipeline.run import run_nightly
from tests.conftest import SESSION, FakeLLM, fake_sources, good_claims, price_frame


def test_chart_series_shape():
    s = prices.chart_series(price_frame(), sessions=60)
    assert len(s["dates"]) == len(s["close"]) == len(s["sma50"]) == len(s["volume"]) == 60
    assert s["sma50"][-1] is not None and isinstance(s["volume"][0], int)


def test_brief_detail_has_news_age_and_health_reports_llm(monkeypatch):
    asyncio.run(run_nightly(session=SESSION, settings=Settings(), llm=FakeLLM(claims=good_claims(vs_sma50=16.0)),
                            src=fake_sources()))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    from app.data import calendar
    monkeypatch.setattr(calendar, "latest_completed_session", lambda now=None: SESSION)
    with TestClient(app) as client:
        tn = client.get("/api/tonight").json()
        assert tn["selection"]["kind"] == "screens" and tn["selection"]["picked"][0]["ticker"] == "RKLB"
        tb = tn["briefs"][0]
        assert set(tb["facts"]) >= {"px:close", "px:vol_ratio"}
        bid = tb["id"]
        d = client.get(f"/api/briefs/{bid}").json()
        assert d["news_age"] == {"news:1": 0} and d["freshness_days"] == 5
        # Every shared market and theme page is counted, cited or not, so the sources card can show what went unused.
        kinds = {s["kind"] for s in d["shared_sources"]}
        assert kinds == {"market", "theme"} and all(s["count"] >= 1 and s["source_name"] for s in d["shared_sources"])
        shared_ids = {e["source_id"] for e in d["evidence"] if e["ticker"] is None}
        cited = {i for c in d["brief"]["claims"] for i in c["source_ids"]}
        assert shared_ids <= cited and sum(s["count"] for s in d["shared_sources"]) > len(shared_ids)
        unused = {e["source_id"] for e in d["unused_shared"]}
        assert unused and not unused & cited and all(e["ticker"] is None for e in d["unused_shared"])
        assert len(unused) + len(shared_ids) == sum(s["count"] for s in d["shared_sources"])
        assert "llm" in client.get("/api/health").json()
        g = client.get("/api/eval/golden").json()
        assert g["items"] == 0 and g["running"] is False
        assert client.post("/api/eval/golden/run").status_code == 409          # empty set
        assert client.post("/api/eval/golden/build", params={"n": 5}).json()["items"] == 1
        assert client.get("/api/forward").json() == {}                         # nothing 5 sessions old yet
