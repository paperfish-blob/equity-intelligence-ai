"""Theme strength from the proxy ETFs in config/themes.yaml (average of each theme's ETFs)."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from app.config import Theme
from app.data import prices


@dataclass
class ThemeStrength:
    theme: Theme
    perf_1d: Optional[float]
    perf_5d: Optional[float]
    perf_1m: Optional[float]
    rank_5d: int
    of: int
    etfs: list[str]


def _avg(xs: list[Optional[float]]) -> Optional[float]:
    vals = [x for x in xs if x is not None]
    return round(sum(vals) / len(vals), 1) if vals else None


def compute(themes: tuple[Theme, ...], frames: dict) -> list[ThemeStrength]:
    rows = []
    for t in themes:
        dfs = [frames[e] for e in t.etfs if e in frames]
        rows.append([t, _avg([prices.perf(d, 1) for d in dfs]), _avg([prices.perf(d, 5) for d in dfs]),
                     _avg([prices.perf(d, 21) for d in dfs]), [e for e in t.etfs if e in frames]])
    ranked = sorted([r for r in rows if r[2] is not None], key=lambda r: r[2], reverse=True)
    rank = {id(r[0]): i + 1 for i, r in enumerate(ranked)}
    return [ThemeStrength(r[0], r[1], r[2], r[3], rank.get(id(r[0]), 0), len(ranked), r[4]) for r in rows]


def fetch(themes: tuple[Theme, ...], session=None) -> list[ThemeStrength]:
    etfs = sorted({e for t in themes for e in t.etfs})
    frames = {k: prices.upto(v, session) for k, v in prices.download(etfs, period="3mo").items()}
    # An ETF whose prices stop before the session would describe the wrong week.
    fresh = {k: v for k, v in frames.items() if v is not None and (session is None or v.index[-1].date() >= session)}
    if frames and not fresh:
        raise RuntimeError(f"ETF closes for {session} are not published yet")
    return compute(themes, fresh)
