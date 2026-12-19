"""End to end on fake sources: run → store → API → review → metrics."""
import asyncio

from fastapi.testclient import TestClient

from app import db
from app.config import Settings
from app.main import app
from app.pipeline.run import run_nightly
from tests.conftest import SESSION, FakeLLM, fake_sources, good_claims


def llm(**kw):
    """A fake draft whose numbers match the synthetic price data (+16.0% above the 50-day)."""
    return FakeLLM(claims=good_claims(vs_sma50=16.0), **kw)


def run(**kw):
    return asyncio.run(run_nightly(session=SESSION, settings=Settings(), **kw))


def test_select_keeps_top_industries_only():
    run_id = run(llm=llm(), src=fake_sources())
    assert [c.ticker for c in db.get_candidates(run_id)] == ["RKLB"]     # JUNK is outside the top industries
    assert db.get_candidates(run_id)[0].presets == ["New high", "Top gainer"]


def test_run_saves_how_its_stocks_were_picked():
    from app.pipeline.select import selection_from_log
    run_id = run(llm=llm(), src=fake_sources())
    sel = db.get_selection(run_id)
    assert sel["kind"] == "screens" and sel["recorded"] == "run" and sel["live_market"] is False
    assert sel["industries"] == [{"name": "Aerospace & Defense", "perf_week": 6.7}]
    assert [(s["name"], s["total"], s["kept"], s["failed"]) for s in sel["screens"]] == \
        [("new_highs", 2, 1, None), ("top_gainers", 2, 1, None)]
    assert sel["unique"] == 1 and [p["ticker"] for p in sel["picked"]] == ["RKLB"] and sel["passed_over"] == []
    assert sel["filters"] == ["stocks only", "average volume over 500K shares", "price over $5"]
    # Older runs have no record; the log and saved candidates rebuild the same picture.
    r = db.get_run(run_id)
    old = selection_from_log(r.presets, r.log, db.get_candidates(run_id), Settings())
    keep = ("industries", "unique", "picked", "live_market", "top_industries")
    assert {k: old[k] for k in keep} == {k: sel[k] for k in keep} and old["recorded"] == "log"
    assert [(s["total"], s["kept"]) for s in old["screens"]] == [(2, 1), (2, 1)]


def test_manual_run_saves_the_typed_tickers():
    run_id = run(llm=llm(), src=fake_sources(), tickers=["rklb"])
    assert db.get_selection(run_id) == {"kind": "manual", "recorded": "run", "tickers": ["RKLB"]}


def test_init_db_adds_the_selection_column_to_an_old_database(tmp_path):
    import sqlite3
    p = tmp_path / "old.db"
    with sqlite3.connect(p) as c:
        c.execute("CREATE TABLE runs (id INTEGER PRIMARY KEY, date TEXT NOT NULL, status TEXT NOT NULL, "
                  "started_at TEXT NOT NULL, finished_at TEXT, presets TEXT NOT NULL DEFAULT '[]', error TEXT, "
                  "log TEXT NOT NULL DEFAULT '[]', usage TEXT NOT NULL DEFAULT '{}')")
    db.init_db(p)
    with sqlite3.connect(p) as c:
        assert "selection" in {r[1] for r in c.execute("PRAGMA table_info(runs)")}


def test_full_run_produces_verified_narrative():
    run_id = run(llm=llm(), src=fake_sources())
    r = db.get_run(run_id)
    assert r.status == "done" and r.n_briefs == 1 and r.n_data_cards == 0, r.log
    b = db.list_briefs(run_id=run_id)[0]
    assert b.mode == "narrative" and b.status == "pending_review" and b.theme_suggested == "Space"
    assert all(c.status == "verified" for c in b.claims)
    ev = {e.source_id for e in db.get_evidence(run_id, "RKLB")}
    assert {"px:1d", "fund:q0:sales_yoy", "news:1", "mkt:pct_above_sma50", "theme:space:5d"} <= ev
    assert all(e.url for e in db.get_evidence(run_id, "RKLB") if e.kind != "missing")


def test_news_outage_falls_back_and_names_the_source():
    run_id = run(llm=llm(), src=fake_sources(news_down={"RKLB"}))
    b = db.list_briefs(run_id=run_id)[0]
    assert b.mode == "data_card"
    assert any(m.startswith("news unavailable") for m in b.missing_sources)
    assert "no catalyst could be grounded in a cited headline" in b.fallback_reasons


def test_no_llm_gives_data_cards():
    run_id = run(llm=None, tickers=["RKLB", "rklb", "NVDA"], src=fake_sources(quote_down={"NVDA"}))
    briefs = db.list_briefs(run_id=run_id)
    assert {b.ticker for b in briefs} == {"RKLB", "NVDA"}
    assert all(b.mode == "data_card" and "no Groq credentials" in b.fallback_reasons[0] for b in briefs)
    nvda = next(b for b in briefs if b.ticker == "NVDA")
    assert any(m.startswith("fundamentals unavailable") for m in nvda.missing_sources)


def test_refusal_becomes_data_card():
    run_id = run(llm=llm(fail_draft="model declined (refusal, category=None)"), src=fake_sources())
    b = db.list_briefs(run_id=run_id)[0]
    assert b.mode == "data_card" and "declined" in b.fallback_reasons[0]


def test_api_review_and_metrics():
    run_id = run(llm=llm(), src=fake_sources())
    with TestClient(app) as client:
        t = client.get("/api/tonight").json()
        assert t["run"]["id"] == run_id and len(t["briefs"]) == 1 and t["market"]
        bid = t["briefs"][0]["id"]

        detail = client.get(f"/api/briefs/{bid}").json()
        assert {e["source_id"] for e in detail["evidence"]} >= {"px:1d", "theme:space:5d"}

        bad = client.post(f"/api/briefs/{bid}/review", json={"action": "approve", "theme_final": "Not a theme"})
        assert bad.status_code == 422

        res = client.post(f"/api/briefs/{bid}/review", json={
            "action": "edit", "theme_final": "Aerospace & defense", "seconds_open": 95,
            "edits": [{"id": "c5", "text": "Trades 16.0% above its 50-day average, its widest gap this year."}]})
        assert res.status_code == 200, res.text
        body = res.json()
        assert body["status"] == "edited" and body["theme_final"] == "Aerospace & defense"
        assert next(c for c in body["claims"] if c["id"] == "c5")["edited"]

        m = client.get("/api/metrics", params={"days": 3650}).json()
        by_name = {x["metric"]: x for x in m["metrics"]}
        assert by_name["Shipped claims with a valid citation"]["actual"] == 1.0
        assert by_name["Theme tags that agree with the trader"]["actual"] == 0.0
        assert by_name["Approved with no or light edits"]["actual"] == 1.0   # a small edit is a light edit
        assert by_name["Advice language that reached the trader"]["actual"] == 0
        assert by_name["Review time per night"]["actual"] is not None

        hist = client.get("/api/briefs", params={"status": "approved,edited"}).json()
        assert [h["ticker"] for h in hist] == ["RKLB"]


def test_golden_set_rerun():
    from app.eval import golden

    run(llm=llm(), src=fake_sources())
    assert golden.build("t", 50) == 1
    scores = asyncio.run(golden.run("t", llm(), Settings()))
    assert scores["items"] == 1 and scores["numeric_match"] == 1.0 and scores["passed"]
