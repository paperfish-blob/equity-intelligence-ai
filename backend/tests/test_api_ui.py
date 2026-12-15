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
        tb = client.get("/api/tonight").json()["briefs"][0]
        assert set(tb["facts"]) >= {"px:close", "px:vol_ratio"}
        bid = tb["id"]
        d = client.get(f"/api/briefs/{bid}").json()
        assert d["news_age"] == {"news:1": 0} and d["freshness_days"] == 5
        assert "llm" in client.get("/api/health").json()
        g = client.get("/api/eval/golden").json()
        assert g["items"] == 0 and g["running"] is False
        assert client.post("/api/eval/golden/run").status_code == 409          # empty set
        assert client.post("/api/eval/golden/build", params={"n": 5}).json()["items"] == 1
        assert client.get("/api/forward").json() == {}                         # nothing 5 sessions old yet
