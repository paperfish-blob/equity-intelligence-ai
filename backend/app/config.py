"""Paths and settings, loaded from equity-intelligence-ai/config/*.yaml."""
from __future__ import annotations

import os
import re
from functools import lru_cache
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel

ROOT = Path(__file__).resolve().parents[2]          # equity-intelligence-ai/
CONFIG_DIR = Path(os.getenv("ANALYST_CONFIG_DIR", ROOT / "config"))
DATA_DIR = Path(os.getenv("ANALYST_DATA_DIR", ROOT / "data"))

NO_THEME = "No clear theme"
FOOTER = "For research only. Not investment advice."


class Theme(BaseModel):
    name: str
    definition: str
    etfs: list[str]
    examples: list[str] = []

    @property
    def slug(self) -> str:
        return re.sub(r"[^a-z0-9]+", "_", self.name.lower()).strip("_")


class Models(BaseModel):
    draft: str = "claude-opus-5-5"
    judge: str = "claude-haiku-5-5"


class GroqSettings(BaseModel):
    draft: str = "openai/gpt-oss-120b"
    judge: str = "openai/gpt-oss-20b"
    draft_effort: str = "medium"
    draft_max_tokens: int = 3500
    max_parallel: int = 1


class Gates(BaseModel):
    numeric_match: float = 0.98
    citation_coverage: float = 1.0
    catalyst_grounding: float = 0.95
    advice_leaks: int = 0
    fallback_rate: float = 0.20


class Settings(BaseModel):
    presets: list[str] = ["new_highs", "top_gainers"]
    top_industries: int = 10
    base_filters: list[str] = ["ind_stocksonly", "sh_avgvol_o500", "sh_price_o5"]
    screen_limit: int = 100
    cap: int = 10
    news_per_ticker: int = 8
    news_lookback_days: int = 7
    freshness_trading_days: int = 5
    fallback_max_failed_claims: int = 2
    light_edit_chars: int = 80
    provider: Literal["claude", "groq"] = "groq"
    models: Models = Models()
    draft_effort: str = "medium"
    groq: GroqSettings = GroqSettings()
    prompt_version: str = "p-02"
    concurrency: int = 3
    gates: Gates = Gates()

    @property
    def provider_name(self) -> str:
        return self.provider.capitalize()


@lru_cache
def settings() -> Settings:
    path = CONFIG_DIR / "analyst.yaml"
    data = yaml.safe_load(path.read_text()) if path.exists() else {}
    return Settings(**(data or {}))


@lru_cache
def themes() -> tuple[Theme, ...]:
    data = yaml.safe_load((CONFIG_DIR / "themes.yaml").read_text())
    return tuple(Theme(**t) for t in data["themes"])


def theme_names() -> list[str]:
    return [t.name for t in themes()] + [NO_THEME]


def db_path() -> Path:
    return Path(os.getenv("ANALYST_DB", DATA_DIR / "analyst.db"))
