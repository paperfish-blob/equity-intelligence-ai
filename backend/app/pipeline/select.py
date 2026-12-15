"""Step 1 — Select: run the presets, merge, rank by change %, keep the top `cap`."""
from __future__ import annotations

import logging
from typing import Callable

from app.config import Settings
from app.data.finviz import parse_number
from app.data.screener import PRESETS
from app.models import Candidate
from app.pipeline.sources import DataSources

logger = logging.getLogger(__name__)


class SelectError(RuntimeError):
    pass


def select(settings: Settings, src: DataSources, log: Callable[[str], None] = lambda s: None) -> list[Candidate]:
    inds, _ = src.industries()
    top = inds[: settings.top_industries]
    allowed = {i["name"] for i in top}
    log(f"top {settings.top_industries} industries by 1-week performance: "
        + ", ".join(f"{i['name']} ({i['perf_week']:+.1f}%)" for i in top))

    merged: dict[str, Candidate] = {}
    ok = 0
    for name in settings.presets:
        preset = PRESETS.get(name)
        if preset is None:
            log(f"unknown preset '{name}' skipped")
            continue
        try:
            res = src.run_preset(preset, settings.base_filters, allowed, settings.screen_limit)
        except Exception as exc:
            log(f"preset {name} failed: {exc}")
            continue
        ok += 1
        log(f"preset {name}: {res.total} matches, {len(res.rows)} in top industries")
        for row in res.rows:
            t = row["ticker"].upper()
            c = merged.get(t) or Candidate(
                ticker=t, company=row.get("company", ""), sector=row.get("sector", ""),
                industry=row.get("industry", ""), price=parse_number(row.get("price")),
                change_pct=parse_number(row.get("change")), volume=parse_number(row.get("volume")),
            )
            if preset.label not in c.presets:
                c.presets.append(preset.label)
            merged[t] = c
    if ok == 0:
        raise SelectError("every preset failed; no candidates")

    ranked = sorted(merged.values(), key=lambda c: (c.change_pct is not None, c.change_pct or 0), reverse=True)
    out = ranked[: settings.cap]
    for i, c in enumerate(out, 1):
        c.rank = i
    log(f"selected {len(out)} of {len(merged)} unique candidates")
    return out


def manual(tickers: list[str]) -> list[Candidate]:
    seen: list[str] = []
    for t in tickers:
        t = t.strip().upper()
        if t and t not in seen:
            seen.append(t)
    return [Candidate(ticker=t, presets=["Manual"], rank=i) for i, t in enumerate(seen, 1)]
