"""Golden set: frozen ticker-day evidence packs, re-drafted on every prompt or model change.

`build` freezes the most recent stored ticker-days. `run` re-drafts each pack with the current
prompt and model, verifies it with the same code as production, and checks the spec's gates.
"""
from __future__ import annotations

import asyncio
from datetime import date

from app import db
from app.config import Settings
from app.llm import LLM
from app.metrics import claim_quality
from app.models import Candidate
from app.pipeline.run import brief_for


def build(set_name: str, n: int = 50) -> int:
    briefs = db.list_briefs(limit=5000)
    seen, items = set(), []
    for b in briefs:                                    # newest first
        key = (b.run_id, b.ticker)
        if key in seen or not db.get_evidence(b.run_id, b.ticker, include_shared=False):
            continue
        seen.add(key)
        items.append((b.run_id, b.ticker, b.date))
        if len(items) >= n:
            break
    return db.save_golden_items(set_name, items)


async def run(set_name: str, llm: LLM, settings: Settings, label: str = "") -> dict:
    rows = db.get_golden_items(set_name)
    if not rows:
        raise ValueError(f"golden set '{set_name}' is empty; run `golden build` first")
    sem = asyncio.Semaphore(settings.concurrency)
    companies = {}

    async def one(r):
        if r["run_id"] not in companies:
            companies[r["run_id"]] = {c.ticker: c for c in db.get_candidates(r["run_id"])}
        cand = companies[r["run_id"]].get(r["ticker"]) or Candidate(ticker=r["ticker"])
        items = db.get_evidence(r["run_id"], r["ticker"])
        async with sem:
            return await brief_for(cand, items, date.fromisoformat(r["date"]), r["run_id"], settings, llm)

    briefs = await asyncio.gather(*(one(r) for r in rows))
    q = claim_quality(briefs)
    q["fallback_rate"] = round(sum(b.mode == "data_card" for b in briefs) / len(briefs), 4)
    g = settings.gates
    gates = {
        "numeric_match": q["numeric_match"] is not None and q["numeric_match"] >= g.numeric_match,
        "citation_coverage": q["citation_coverage"] is None or q["citation_coverage"] >= g.citation_coverage,
        "catalyst_grounding": q["catalyst_grounding"] is None or q["catalyst_grounding"] >= g.catalyst_grounding,
        "advice_leaks": q["advice_leaks"] <= g.advice_leaks,
        "fallback_rate": q["fallback_rate"] < g.fallback_rate,
    }
    scores = {"set": set_name, "items": len(briefs), **q, "gates": gates, "passed": all(gates.values()),
              "usage": llm.usage.as_dict()}
    db.save_eval_run("golden", scores, label=label or set_name, prompt_version=settings.prompt_version,
                     model=llm.draft_model)
    return scores
