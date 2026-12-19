import asyncio
from typing import Optional

from fastapi import APIRouter, HTTPException

from app import db
from app.config import settings
from app.data import calendar
from app.models import RunRequest, RunSummary
from app.pipeline.run import make_llm, run_nightly
from app.pipeline.select import selection_from_log

router = APIRouter(prefix="/api", tags=["runs"])
_tasks: set[asyncio.Task] = set()


@router.post("/runs", response_model=RunSummary, status_code=202)
async def start_run(req: RunRequest) -> RunSummary:
    """Start a run in the background ("Run now"). Poll GET /api/runs/{id} for progress."""
    if db.latest_run(status="running"):
        raise HTTPException(409, "a run is already in progress")
    s = settings()
    session = calendar.latest_completed_session()
    run_id = db.create_run(session.isoformat(), ["manual"] if req.tickers else s.presets)
    task = asyncio.create_task(run_nightly(llm=make_llm(s), tickers=req.tickers, session=session,
                                           settings=s, run_id=run_id))
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)
    return db.get_run(run_id)


@router.get("/runs", response_model=list[RunSummary])
def list_runs(limit: int = 30) -> list[RunSummary]:
    return db.list_runs(limit)


@router.get("/runs/{run_id}", response_model=RunSummary)
def get_run(run_id: int) -> RunSummary:
    run = db.get_run(run_id)
    if run is None:
        raise HTTPException(404, f"run {run_id} not found")
    return run


@router.get("/tonight")
def tonight(run_id: Optional[int] = None) -> dict:
    """The Tonight page: latest run, its briefs, and the shared market evidence for the tiles."""
    run = db.get_run(run_id) if run_id else (db.latest_run(status="done") or db.latest_run())
    if run is None:
        return {"run": None, "briefs": [], "market": [], "reviewed": 0, "review_seconds": 0, "selection": None}
    briefs = db.list_briefs(run_id=run.id)
    briefs.sort(key=lambda b: (b.change_pct is None, -(b.change_pct or 0)))
    market = [e for e in db.get_evidence(run.id, None) if e.source_id.startswith("mkt:") or e.kind == "missing"]
    reviews = [r for r in db.list_reviews(since=run.date) if r["run_id"] == run.id]
    return {
        "run": run, "briefs": [b.model_dump(exclude={"footer"}) | {"facts": _facts(run.id, b.ticker)} for b in briefs],
        "market": market,
        "selection": db.get_selection(run.id)
        or selection_from_log(run.presets, run.log, db.get_candidates(run.id), settings()),
        "reviewed": sum(b.status != "pending_review" for b in briefs),
        "review_seconds": sum(r["seconds_open"] for r in reviews),
    }


_FACTS = ("px:close", "px:vol_ratio", "px:52wh", "fund:industry")


def _facts(run_id: int, ticker: str) -> dict:
    """A few display values per ticker for the Tonight table."""
    return {e.source_id: e.display for e in db.get_evidence(run_id, ticker, include_shared=False)
            if e.source_id in _FACTS}
