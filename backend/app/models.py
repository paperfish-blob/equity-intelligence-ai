"""Pydantic models shared by the pipeline, the store and the API."""
from __future__ import annotations

from typing import Literal, Optional, Union

from pydantic import BaseModel, Field

Section = Literal["move", "catalyst", "fundamentals", "theme", "risk"]
EvidenceKind = Literal["price", "fundamental", "earnings", "news", "market", "theme", "missing"]
BriefMode = Literal["narrative", "data_card"]
BriefStatus = Literal["pending_review", "approved", "edited", "rejected"]
ReviewAction = Literal["approve", "edit", "reject"]


class Candidate(BaseModel):
    ticker: str
    company: str = ""
    sector: str = ""
    industry: str = ""
    price: Optional[float] = None
    change_pct: Optional[float] = None
    volume: Optional[float] = None
    presets: list[str] = []
    rank: int = 0


class Evidence(BaseModel):
    """One sourced fact. Every number or catalyst in a brief must point at one of these."""
    source_id: str                       # e.g. "px:1d", "fund:q0:sales_yoy", "news:2", "mkt:pct_above_sma50"
    ticker: Optional[str] = None         # None for market-wide and theme evidence
    kind: EvidenceKind
    field: str
    value: Union[float, str, None] = None
    display: str
    url: Optional[str] = None
    source_name: str
    fetched_at: str
    published_at: Optional[str] = None   # news only


# ── Draft (model output) ────────────────────────────────────────────────────────

class ClaimValue(BaseModel):
    source_id: str
    value: float


class DraftClaim(BaseModel):
    section: Section
    text: str
    source_ids: list[str]
    values: list[ClaimValue]


# The model's structured output also carries `theme` (an enum built from themes.yaml)
# — see pipeline/draft.py, which creates that model at runtime.


# ── Verified brief ──────────────────────────────────────────────────────────────

class ClaimChecks(BaseModel):
    values_total: int = 0
    values_ok: int = 0
    numbers_total: int = 0
    numbers_ok: int = 0


class Claim(BaseModel):
    id: str
    section: Section
    text: str
    source_ids: list[str]
    values: list[ClaimValue] = []
    status: Literal["verified", "unverified"] = "verified"
    fail_reasons: list[str] = []
    fail_kind: Optional[Literal["source", "number", "date", "catalyst", "advice", "theme"]] = None
    checks: ClaimChecks = ClaimChecks()
    judge_quote: Optional[str] = None
    edited: bool = False


class Brief(BaseModel):
    id: Optional[int] = None
    run_id: int
    ticker: str
    company: str = ""
    date: str
    mode: BriefMode
    status: BriefStatus = "pending_review"
    claims: list[Claim] = []
    theme_suggested: Optional[str] = None
    theme_final: Optional[str] = None
    fallback_reasons: list[str] = []
    missing_sources: list[str] = []
    footer: str
    prompt_version: str
    model: Optional[str] = None
    presets: list[str] = []
    change_pct: Optional[float] = None
    created_at: Optional[str] = None
    updated_at: Optional[str] = None

    @property
    def shipped_claims(self) -> list[Claim]:
        return [c for c in self.claims if c.status == "verified"] if self.mode == "narrative" else []


# ── API payloads ────────────────────────────────────────────────────────────────

class RunRequest(BaseModel):
    tickers: Optional[list[str]] = Field(None, description="Skip Select and brief these tickers")


class RunSummary(BaseModel):
    id: int
    date: str
    status: Literal["running", "done", "failed"]
    started_at: str
    finished_at: Optional[str] = None
    presets: list[str] = []
    n_candidates: int = 0
    n_briefs: int = 0
    n_data_cards: int = 0
    error: Optional[str] = None
    log: list[str] = []


class ClaimEdit(BaseModel):
    id: str
    text: str


class FlagRequest(BaseModel):
    flagged: bool


class ReviewRequest(BaseModel):
    action: ReviewAction
    theme_final: Optional[str] = None
    edits: list[ClaimEdit] = []
    removed_claim_ids: list[str] = []
    seconds_open: int = Field(0, ge=0)
    note: Optional[str] = None
