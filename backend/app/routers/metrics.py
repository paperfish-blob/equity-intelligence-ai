import asyncio
from typing import Optional

from fastapi import APIRouter

from fastapi import HTTPException

from app import db
from app.config import settings
from app.eval import golden, theme_backtest
from app.metrics import success_metrics
from app.pipeline.run import has_credentials, make_llm

router = APIRouter(prefix="/api", tags=["eval"])
_golden: dict[str, asyncio.Task] = {}


@router.get("/metrics")
def metrics(days: int = 28) -> dict:
    return success_metrics(settings(), days)


@router.get("/eval/runs")
def eval_runs(kind: Optional[str] = None, limit: int = 20) -> list[dict]:
    return db.list_eval_runs(kind, limit)


@router.post("/eval/backtest")
async def backtest() -> dict:
    return await asyncio.to_thread(theme_backtest.run)


@router.get("/forward")
async def forward(since: Optional[str] = None, limit: int = 500) -> dict:
    """Forward returns (+5/+20/+60 sessions) for briefs since a date; empty until a brief is 5 sessions old."""
    briefs = db.list_briefs(since=since, limit=limit)
    try:
        out = await asyncio.to_thread(theme_backtest.forward_for, briefs)
    except Exception as exc:
        raise HTTPException(502, f"price download failed: {exc}")
    return {str(k): v for k, v in out.items()}


@router.get("/eval/golden")
def golden_status(set_name: str = "v1") -> dict:
    task = _golden.get(set_name)
    return {"set": set_name, "items": len(db.get_golden_items(set_name)), "running": bool(task and not task.done()),
            "llm": has_credentials(), "provider": settings().provider}


@router.post("/eval/golden/build")
def golden_build(set_name: str = "v1", n: int = 50) -> dict:
    return {"set": set_name, "items": golden.build(set_name, n)}


@router.post("/eval/golden/run", status_code=202)
async def golden_run(set_name: str = "v1", label: str = "") -> dict:
    """Re-draft the frozen set with the current prompt and model; scores land in /api/eval/runs."""
    if _golden.get(set_name) and not _golden[set_name].done():
        raise HTTPException(409, "this golden set is already running")
    if not db.get_golden_items(set_name):
        raise HTTPException(409, f"golden set '{set_name}' is empty; build it first")
    llm = make_llm(settings())
    if llm is None:
        raise HTTPException(503, f"no {settings().provider_name} credentials configured")
    _golden[set_name] = asyncio.create_task(golden.run(set_name, llm, settings(), label))
    return {"set": set_name, "started": True}
