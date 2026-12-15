"""Claude calls: draft a brief, judge a catalyst, classify advice language.

Everything goes through structured outputs, so the pipeline never parses free text.
`LLM` is a protocol so tests and offline runs can swap in a fake.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Protocol, TypeVar

import anthropic
from pydantic import BaseModel

from app.config import Settings

logger = logging.getLogger(__name__)
T = TypeVar("T", bound=BaseModel)


class LLMError(RuntimeError):
    """The model produced no usable output (refusal, truncation, API failure)."""


class JudgeResult(BaseModel):
    supported: bool
    quote: str
    reason: str


class AdviceFlag(BaseModel):
    index: int
    phrase: str


class AdviceResult(BaseModel):
    flagged: list[AdviceFlag]


@dataclass
class Usage:
    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_input_tokens: int = 0
    cache_creation_input_tokens: int = 0
    refusals: int = 0
    by_model: dict[str, int] = field(default_factory=dict)

    def add(self, model: str, u) -> None:
        self.calls += 1
        self.by_model[model] = self.by_model.get(model, 0) + 1
        for k in ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"):
            setattr(self, k, getattr(self, k) + (getattr(u, k, 0) or 0))

    def as_dict(self) -> dict:
        return self.__dict__.copy()


class LLM(Protocol):
    usage: Usage
    draft_model: str

    async def draft(self, system: str, user: str, schema: type[T]) -> T: ...
    async def judge(self, claim: str, headlines: list[str]) -> JudgeResult: ...
    async def advice(self, texts: list[str]) -> AdviceResult: ...


JUDGE_SYSTEM = (
    "You check whether a claim about why a stock moved is supported by the given headlines. "
    "Answer supported=true only if at least one headline directly states the fact in the claim. "
    "A headline that is merely related, speculative or about a different company does not support it. "
    "quote: the exact headline words that support the claim, or an empty string."
)

ADVICE_SYSTEM = (
    "You review sentences from a stock research note that must never give investment advice. "
    "Flag a sentence if it recommends or implies buying, selling, holding, shorting, sizing a position, "
    "an entry or exit point, a price target, a stop level, or calls something a good or bad trade, setup or "
    "opportunity. Factual statements about prices, volume, fundamentals, news or risks are not advice. "
    "Return the zero-based index of each flagged sentence and the phrase that makes it advice."
)


class ClaudeLLM:
    """Draft on the configured draft model (with server-side refusal fallback); judge and
    classify on the smaller judge model."""

    def __init__(self, settings: Settings, client: anthropic.AsyncAnthropic | None = None):
        self.client = client or anthropic.AsyncAnthropic()
        self.draft_model = settings.models.draft
        self.judge_model = settings.models.judge
        self.effort = settings.draft_effort
        self.usage = Usage()

    def _check(self, model: str, resp) -> None:
        self.usage.add(model, resp.usage)
        if resp.stop_reason == "refusal":
            self.usage.refusals += 1
            cat = getattr(getattr(resp, "stop_details", None), "category", None)
            raise LLMError(f"model declined (refusal, category={cat})")
        if resp.stop_reason == "max_tokens":
            raise LLMError("output truncated at max_tokens")
        if getattr(resp, "parsed_output", None) is None:
            raise LLMError("no structured output returned")

    async def draft(self, system: str, user: str, schema: type[T]) -> T:
        try:
            resp = await self.client.beta.messages.parse(
                model=self.draft_model,
                max_tokens=16000,
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
                # Stable rules + theme list first, cached across the night's ten calls.
                system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
                messages=[{"role": "user", "content": user}],
                output_config={"effort": self.effort},
                output_format=schema,
            )
        except anthropic.APIError as exc:
            raise LLMError(f"draft call failed: {exc}") from exc
        self._check(self.draft_model, resp)
        return resp.parsed_output

    async def _small(self, system: str, user: str, schema: type[T]) -> T:
        try:
            resp = await self.client.messages.parse(
                model=self.judge_model,
                max_tokens=4000,
                system=system,
                messages=[{"role": "user", "content": user}],
                output_config={"effort": "low"},
                output_format=schema,
            )
        except anthropic.APIError as exc:
            raise LLMError(f"{schema.__name__} call failed: {exc}") from exc
        self._check(self.judge_model, resp)
        return resp.parsed_output

    async def judge(self, claim: str, headlines: list[str]) -> JudgeResult:
        user = "Claim:\n" + claim + "\n\nHeadlines:\n" + "\n".join(f"- {h}" for h in headlines)
        return await self._small(JUDGE_SYSTEM, user, JudgeResult)

    async def advice(self, texts: list[str]) -> AdviceResult:
        user = "\n".join(f"[{i}] {t}" for i, t in enumerate(texts))
        return await self._small(ADVICE_SYSTEM, user, AdviceResult)
