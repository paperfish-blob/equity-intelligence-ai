"""Market breadth from Finviz screener counts (US stocks only)."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from app.data import finviz

STOCKS = "ind_stocksonly"


@dataclass
class Breadth:
    pct_above_sma50: Optional[float]
    pct_above_sma200: Optional[float]
    new_highs: Optional[int]
    new_lows: Optional[int]
    urls: dict[str, str]


def _share(above: list[str], below: list[str]) -> tuple[Optional[float], str]:
    a, url = finviz.count([STOCKS, *above])
    b, _ = finviz.count([STOCKS, *below])
    return (round(a / (a + b) * 100, 1) if a + b else None), url


def fetch() -> Breadth:
    s50, u50 = _share(["ta_sma50_pa"], ["ta_sma50_pb"])
    s200, u200 = _share(["ta_sma200_pa"], ["ta_sma200_pb"])
    nh, unh = finviz.count([STOCKS, "ta_highlow52w_nh"])
    nl, unl = finviz.count([STOCKS, "ta_highlow52w_nl"])
    return Breadth(s50, s200, nh, nl, {"sma50": u50, "sma200": u200, "nh": unh, "nl": unl})
