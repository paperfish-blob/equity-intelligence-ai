"""Step 1 — Select: run the presets, merge, rank by change %, keep the top `cap`.

Each run also saves a record of how its stocks were picked (`selection`), shown on the Tonight page.
"""
from __future__ import annotations

import logging
import re
from typing import Callable, Optional

from app.config import Settings
from app.data import finviz
from app.data.finviz import parse_number
from app.data.screener import FILTER_LABELS, PRESETS
from app.models import Candidate
from app.pipeline.sources import DataSources

logger = logging.getLogger(__name__)


class SelectError(RuntimeError):
    pass


def _filters(settings: Settings) -> list[str]:
    return [FILTER_LABELS.get(f, f) for f in settings.base_filters]


def select(settings: Settings, src: DataSources, log: Callable[[str], None] = lambda s: None,
           record: Optional[Callable[[dict], None]] = None) -> list[Candidate]:
    inds, inds_url = src.industries()
    top = inds[: settings.top_industries]
    allowed = {i["name"] for i in top}
    log(f"top {settings.top_industries} industries by 1-week performance: "
        + ", ".join(f"{i['name']} ({i['perf_week']:+.1f}%)" for i in top))
    sel: dict = {
        "kind": "screens", "recorded": "run", "industries_url": inds_url, "top_industries": settings.top_industries,
        "industries": [{"name": i["name"], "perf_week": i["perf_week"]} for i in top],
        "filters": _filters(settings), "screens": [], "cap": settings.cap,
    }

    merged: dict[str, Candidate] = {}
    ok = 0
    for name in settings.presets:
        preset = PRESETS.get(name)
        if preset is None:
            log(f"unknown preset '{name}' skipped")
            continue
        url = finviz.screener_url([*settings.base_filters, *preset.filters], preset.signal, preset.order)
        try:
            res = src.run_preset(preset, settings.base_filters, allowed, settings.screen_limit)
        except Exception as exc:
            log(f"preset {name} failed: {exc}")
            sel["screens"].append({"name": name, "label": preset.label, "url": url, "total": None,
                                   "read": None, "kept": 0, "failed": str(exc)})
            continue
        ok += 1
        log(f"preset {name}: {res.total} matches, {len(res.rows)} in top industries")
        sel["screens"].append({"name": name, "label": preset.label, "url": res.url or url, "total": res.total,
                               "read": res.read, "kept": len(res.rows), "failed": None})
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

    ranked = sorted(merged.values(), key=lambda c: (c.change_pct is not None, c.change_pct or 0), reverse=True)
    out = ranked[: settings.cap]
    for i, c in enumerate(out, 1):
        c.rank = i
    sel["unique"] = len(merged)
    sel["picked"] = [_pick(c) for c in out]
    sel["passed_over"] = [_pick(c) for c in ranked[settings.cap:]]
    if record:
        record(sel)
    if ok == 0:
        raise SelectError("every preset failed; no candidates")
    log(f"selected {len(out)} of {len(merged)} unique candidates")
    return out


def _pick(c: Candidate) -> dict:
    return {"ticker": c.ticker, "change_pct": c.change_pct, "industry": c.industry, "presets": c.presets}


def manual(tickers: list[str]) -> list[Candidate]:
    seen: list[str] = []
    for t in tickers:
        t = t.strip().upper()
        if t and t not in seen:
            seen.append(t)
    return [Candidate(ticker=t, presets=["Manual"], rank=i) for i, t in enumerate(seen, 1)]


def manual_selection(cands: list[Candidate]) -> dict:
    return {"kind": "manual", "recorded": "run", "tickers": [c.ticker for c in cands]}


# ── runs from before the record was saved ──────────────────────────────────────

_TOP = re.compile(r"top (\d+) industries by 1-week performance: (.*)$")
_IND = re.compile(r"(.+?) \(([+-]?\d+(?:\.\d+)?)%\)(?:, |$)")
_PRESET = re.compile(r"preset (\w+): (\d+) matches, (\d+) in top industries")
_FAILED = re.compile(r"preset (\w+) failed: (.*)$")
_SELECTED = re.compile(r"selected (\d+) of (\d+) unique candidates")


def selection_from_log(presets: list[str], log: list[str], cands: list[Candidate],
                       settings: Settings) -> Optional[dict]:
    """Rebuild the record from an older run's log lines and saved candidates. Rows read and the
    stocks passed over were not logged, so those stay unknown."""
    if presets == ["manual"]:
        return manual_selection(sorted(cands, key=lambda c: c.rank)) | {"recorded": "log"}
    lines = [l.split(" ", 1)[1] if l[:1].isdigit() and " " in l else l for l in log]
    sel: dict = {"kind": "screens", "recorded": "log", "industries_url": finviz.GROUPS_URL,
                 "filters": _filters(settings), "screens": [], "cap": settings.cap, "passed_over": None}
    for line in lines:
        if m := _TOP.match(line):
            sel["top_industries"] = int(m.group(1))
            sel["industries"] = [{"name": n, "perf_week": float(v)} for n, v in _IND.findall(m.group(2))]
        elif (m := _PRESET.match(line)) or (m := _FAILED.match(line)):
            p = PRESETS.get(m.group(1))
            url = finviz.screener_url([*settings.base_filters, *p.filters], p.signal, p.order) if p else None
            failed = m.re is _FAILED
            sel["screens"].append({"name": m.group(1), "label": p.label if p else m.group(1), "url": url,
                                   "total": None if failed else int(m.group(2)), "read": None,
                                   "kept": 0 if failed else int(m.group(3)), "failed": m.group(2) if failed else None})
        elif m := _SELECTED.match(line):
            sel["unique"] = int(m.group(2))
    if "industries" not in sel:
        return None
    sel["picked"] = [_pick(c) for c in sorted(cands, key=lambda c: c.rank)]
    sel["live_market"] = any(l.startswith("warning: market is open") for l in lines)
    sel.setdefault("unique", len(cands))
    return sel
