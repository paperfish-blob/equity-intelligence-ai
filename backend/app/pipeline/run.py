"""One nightly run: Select → Gather → Context → Draft → Verify → Guardrails → Store.

Nothing is final until the trader reviews it: every brief is stored as pending_review.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import date
from typing import Optional

from app import db
from app.config import FOOTER, NO_THEME, Settings, settings as load_settings, theme_names, themes
from app.data import calendar
from app.llm import LLM, LLMError
from app.models import Brief, Candidate, Claim, Evidence
from app.pipeline import draft as drafting
from app.pipeline import guardrails, select as selecting
from app.pipeline.evidence import stale_prices
from app.pipeline.gather import gather_all, gather_market
from app.pipeline.sources import DataSources
from app.pipeline.verify import verify

logger = logging.getLogger(__name__)


def missing_sources(items: list[Evidence]) -> list[str]:
    return [e.display for e in items if e.kind == "missing"]


def session_move(cand: Candidate, items: list[Evidence]) -> Optional[float]:
    """The session's close-to-close move from our own price facts; the screener's (possibly live) figure otherwise."""
    px = next((e for e in items if e.source_id == "px:1d" and isinstance(e.value, (int, float))), None)
    return round(float(px.value), 2) if px else cand.change_pct


async def brief_for(
    cand: Candidate, items: list[Evidence], session: date, run_id: int, settings: Settings, llm: Optional[LLM],
) -> Brief:
    """Draft, verify and guard one ticker. Any failure shrinks the brief to a data card."""
    base = dict(run_id=run_id, ticker=cand.ticker, company=cand.company, date=session.isoformat(),
                footer=FOOTER, prompt_version=settings.prompt_version, presets=cand.presets,
                change_pct=session_move(cand, items), missing_sources=missing_sources(items))
    claims: list[Claim] = []
    theme: Optional[str] = None
    error: Optional[str] = None
    if llm is None:
        error = f"no {settings.provider_name} credentials configured"
    elif stale := stale_prices(items, session):
        # Yesterday's move would pass every check and still be wrong, so don't draft at all.
        error = f"prices stop at {stale}; the {session.isoformat()} close is not available yet"
    else:
        try:
            names = tuple(theme_names())
            out = await llm.draft(drafting.system_prompt(themes()),
                                  drafting.user_message(cand.ticker, cand.company, session, items),
                                  drafting.draft_schema(names))
            theme = out.theme
            claims = await verify(out.claims, items, session, llm, settings.freshness_trading_days)
            by_id = {e.source_id: e for e in items if e.kind != "missing"}
            guardrails.check_theme(claims, theme, by_id)
            await guardrails.apply_advice_filter(claims, llm)
        except LLMError as exc:
            error = str(exc)
        except Exception as exc:              # a bug for one ticker must not sink the night
            logger.exception("brief for %s failed", cand.ticker)
            claims, theme, error = [], None, f"internal error: {type(exc).__name__}: {exc}"
    decision = guardrails.decide(claims, settings, error)
    return Brief(**base, mode=decision.mode, claims=claims,
                 theme_suggested=theme if theme and theme != NO_THEME else None,
                 fallback_reasons=decision.reasons, model=llm.draft_model if llm else None)


async def run_nightly(
    *, llm: Optional[LLM], tickers: Optional[list[str]] = None, session: Optional[date] = None,
    settings: Optional[Settings] = None, src: Optional[DataSources] = None, run_id: Optional[int] = None,
) -> int:
    settings = settings or load_settings()
    src = src or DataSources()
    session = session or calendar.latest_completed_session()
    presets = ["manual"] if tickers else settings.presets
    run_id = run_id or db.create_run(session.isoformat(), presets)

    def log(line: str) -> None:
        logger.info("run %s: %s", run_id, line)
        db.append_run_log(run_id, line)

    try:
        log(f"session {session.isoformat()}")
        live = not tickers and calendar.market_live()
        if live:
            log(f"warning: market is open, so Finviz screens show today's live movers, not {session.isoformat()}; "
                "prices and news are cut at that session")
        if tickers:
            cands = selecting.manual(tickers)
            db.save_selection(run_id, selecting.manual_selection(cands))
        else:
            cands = await asyncio.to_thread(selecting.select, settings, src, log,
                                            lambda sel: db.save_selection(run_id, sel | {"live_market": live}))
        if not cands:
            log("no candidates tonight")
            db.finish_run(run_id, "done", usage=llm.usage.as_dict() if llm else {})
            return run_id

        market = await asyncio.to_thread(gather_market, src, session, log)
        packs = await gather_all(cands, session, settings, src, log)
        db.save_candidates(run_id, cands)          # after gather: company/industry filled in
        db.save_evidence(run_id, market)
        for t, items in packs.items():
            db.save_evidence(run_id, items)

        sem = asyncio.Semaphore(settings.concurrency)

        async def one(c: Candidate) -> Brief:
            async with sem:
                b = await brief_for(c, packs[c.ticker] + market, session, run_id, settings, llm)
                db.save_brief(b)
                ok = sum(1 for x in b.claims if x.status == "verified")
                log(f"{c.ticker}: {b.mode}" + (f" ({ok}/{len(b.claims)} claims verified)" if b.claims else "")
                    + (f" — {'; '.join(b.fallback_reasons)}" if b.fallback_reasons else ""))
                return b

        briefs = await asyncio.gather(*(one(c) for c in cands))
        n_dc = sum(1 for b in briefs if b.mode == "data_card")
        log(f"done: {len(briefs)} briefs, {n_dc} data cards")
        db.finish_run(run_id, "done", usage=llm.usage.as_dict() if llm else {})
    except Exception as exc:
        logger.exception("run %s failed", run_id)
        db.append_run_log(run_id, f"failed: {exc}")
        db.finish_run(run_id, "failed", error=str(exc), usage=llm.usage.as_dict() if llm else {})
    return run_id


def has_credentials(settings: Optional[Settings] = None) -> bool:
    """Whether the configured provider has credentials. Claude's don't count when Groq is selected."""
    import os

    if (settings or load_settings()).provider == "groq":
        return bool(os.getenv("GROQ_API_KEY"))
    return bool(os.getenv("ANTHROPIC_API_KEY") or os.getenv("ANTHROPIC_AUTH_TOKEN") or os.getenv("ANTHROPIC_PROFILE")
                or _has_cli_profile())


def make_llm(settings: Settings) -> Optional[LLM]:
    """Client for the configured provider, or None without credentials (briefs fall back to data cards)."""
    try:
        from app.llm import ClaudeLLM, GroqLLM

        if not has_credentials(settings):
            return None
        return GroqLLM(settings) if settings.provider == "groq" else ClaudeLLM(settings)
    except Exception as exc:                  # pragma: no cover - defensive
        logger.warning("%s client unavailable: %s", settings.provider_name, exc)
        return None


def _has_cli_profile() -> bool:
    from pathlib import Path

    return (Path.home() / ".config" / "anthropic").exists()
