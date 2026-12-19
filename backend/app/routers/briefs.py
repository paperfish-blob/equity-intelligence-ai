from datetime import date
from typing import Optional

from fastapi import APIRouter, HTTPException

from app import db
from app.config import NO_THEME, settings, themes
from app.data import calendar
from app.explain import explain_brief
from app.models import Brief, FlagRequest, ReviewRequest
from app.review import ReviewError, apply_review

router = APIRouter(prefix="/api", tags=["briefs"])


@router.get("/briefs", response_model=list[Brief])
def list_briefs(date: Optional[str] = None, run_id: Optional[int] = None, ticker: Optional[str] = None,
                theme: Optional[str] = None, status: Optional[str] = None, since: Optional[str] = None,
                limit: int = 200) -> list[Brief]:
    """History. `status` is comma-separated, e.g. approved,edited."""
    statuses = [s.strip() for s in status.split(",")] if status else None
    return db.list_briefs(date=date, run_id=run_id, ticker=ticker.upper() if ticker else None,
                          theme=theme, statuses=statuses, since=since, limit=limit)


@router.get("/briefs/{brief_id}")
def get_brief(brief_id: int) -> dict:
    """A brief with its evidence pack: the ticker's rows plus any shared rows it cites."""
    b = db.get_brief(brief_id)
    if b is None:
        raise HTTPException(404, f"brief {brief_id} not found")
    own = db.get_evidence(b.run_id, b.ticker, include_shared=False)
    cited = {s for c in b.claims for s in c.source_ids}
    all_shared = db.get_evidence(b.run_id, None)
    shared = [e for e in all_shared if e.source_id in cited]
    # The shared facts no sentence cites, for the sources card's "Collected but not used" details.
    unused_shared = [e for e in all_shared if e.source_id not in cited and e.kind != "missing"]
    # Market and theme facts the AI also saw, counted by page, so the sources card can say what went unused.
    shared_sources: dict[tuple, int] = {}
    for e in all_shared:
        if e.ticker is None and e.kind != "missing":
            k = (e.url, e.kind, e.source_name)
            shared_sources[k] = shared_sources.get(k, 0) + 1
    siblings = [{"id": x.id, "ticker": x.ticker, "status": x.status, "mode": x.mode}
                for x in db.list_briefs(run_id=b.run_id)]
    d = date.fromisoformat(b.date)
    news_age = {e.source_id: calendar.trading_days_old(date.fromisoformat(e.published_at[:10]), d)
                for e in own if e.kind == "news" and e.published_at}
    return {"brief": b, "evidence": own + shared, "run_briefs": siblings, "news_age": news_age,
            "shared_sources": [{"url": u, "kind": k, "source_name": s, "count": n}
                               for (u, k, s), n in shared_sources.items()],
            "unused_shared": unused_shared,
            "freshness_days": settings().freshness_trading_days,
            "explain": explain_brief(b, own, settings()), "flags": db.get_block_flags(brief_id)}


@router.put("/briefs/{brief_id}/claims/{claim_id}/flag")
def flag_block(brief_id: int, claim_id: str, req: FlagRequest) -> dict:
    """Record that the trader thinks a block was wrong. The sentence stays blocked."""
    b = db.get_brief(brief_id)
    if b is None or not any(c.id == claim_id and c.status == "unverified" for c in b.claims):
        raise HTTPException(404, f"no blocked sentence {claim_id} in brief {brief_id}")
    db.set_block_flag(brief_id, claim_id, req.flagged)
    return {"flags": db.get_block_flags(brief_id)}


@router.post("/briefs/{brief_id}/review", response_model=Brief)
def review(brief_id: int, req: ReviewRequest) -> Brief:
    b = db.get_brief(brief_id)
    if b is None:
        raise HTTPException(404, f"brief {brief_id} not found")
    try:
        return apply_review(b, req)
    except ReviewError as exc:
        raise HTTPException(422, str(exc))


@router.get("/themes")
def list_themes() -> list[dict]:
    return [{"name": t.name, "definition": t.definition, "etfs": t.etfs} for t in themes()] + \
           [{"name": NO_THEME, "definition": "None of the listed themes fits.", "etfs": []}]
