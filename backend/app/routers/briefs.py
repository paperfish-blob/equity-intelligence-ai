from datetime import date
from typing import Optional

from fastapi import APIRouter, HTTPException

from app import db
from app.config import NO_THEME, settings, themes
from app.data import calendar
from app.models import Brief, ReviewRequest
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
    shared = [e for e in db.get_evidence(b.run_id, None) if e.source_id in cited]
    siblings = [{"id": x.id, "ticker": x.ticker, "status": x.status, "mode": x.mode}
                for x in db.list_briefs(run_id=b.run_id)]
    d = date.fromisoformat(b.date)
    news_age = {e.source_id: calendar.trading_days_old(date.fromisoformat(e.published_at[:10]), d)
                for e in own if e.kind == "news" and e.published_at}
    return {"brief": b, "evidence": own + shared, "run_briefs": siblings, "news_age": news_age,
            "freshness_days": settings().freshness_trading_days}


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
