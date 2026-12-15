"""The pipeline's data dependencies in one place, so tests can swap in fixtures."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from app.data import breadth, finviz, news, prices, screener, theme_etfs


@dataclass
class DataSources:
    industries: Callable = finviz.industries
    run_preset: Callable = screener.run_preset
    quote: Callable = finviz.fetch_quote
    statements: Callable = finviz.quarterly_statements
    news: Callable = news.fetch_news
    prices: Callable = prices.download
    breadth: Callable = breadth.fetch
    themes: Callable = theme_etfs.fetch
