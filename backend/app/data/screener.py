"""Candidate presets: 52-week new highs and top gainers, each kept to the top-N industries.

Follows the approach of the reference dashboard's workflow presets, rewritten against
our own Finviz client.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Optional

from app.data import finviz

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Preset:
    name: str
    label: str
    filters: tuple[str, ...] = ()
    signal: str = ""
    order: str = "-change"


# Plain words for the base filters, for the Tonight page's "how the stocks were picked" card.
FILTER_LABELS = {
    "ind_stocksonly": "stocks only",
    "sh_price_o5": "price over $5",
    "sh_avgvol_o500": "average volume over 500K shares",
}

PRESETS = {
    "new_highs": Preset("new_highs", "New high", filters=("ta_highlow52w_nh",)),
    "top_gainers": Preset("top_gainers", "Top gainer", signal="ta_topgainers"),
}


@dataclass
class PresetResult:
    preset: Preset
    url: str
    total: int
    rows: list[dict]           # kept rows, in screener order (change % desc)
    read: Optional[int] = None  # rows read before the industry filter (at most the screen limit)


def run_preset(preset: Preset, base_filters: list[str], allowed_industries: set[str], limit: int) -> PresetResult:
    res = finviz.screen([*base_filters, *preset.filters], preset.signal, preset.order, limit)
    kept = [r for r in res.rows if r.get("industry") in allowed_industries]
    logger.info("%s: %s matches, %d read, %d in top industries", preset.name, res.total, len(res.rows), len(kept))
    return PresetResult(preset, res.url, res.total or 0, kept, read=len(res.rows))
