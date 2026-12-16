"""Model calls: draft a brief, judge a catalyst, classify advice language.

`provider` in config/analyst.yaml picks the client: ClaudeLLM or GroqLLM.

Everything goes through structured outputs, so the pipeline never parses free text.
`LLM` is a protocol so tests and offline runs can swap in a fake.
"""
from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Protocol, TypeVar

import anthropic
import groq
from pydantic import BaseModel, ValidationError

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
    "Reporting what someone else did is not advice either, even when it contains the words buy or sell: an analyst "
    "firm changing its rating or price target, an insider or fund trading or filing to trade shares, or a company "
    "selling products or buying a business. Flag those only if the sentence also urges the reader to act. "
    "Return the zero-based index of each flagged sentence and the phrase that makes it advice."
)


def _judge_message(claim: str, headlines: list[str]) -> str:
    return "Claim:\n" + claim + "\n\nHeadlines:\n" + "\n".join(f"- {h}" for h in headlines)


def _advice_message(texts: list[str]) -> str:
    return "\n".join(f"[{i}] {t}" for i, t in enumerate(texts))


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
        return await self._small(JUDGE_SYSTEM, _judge_message(claim, headlines), JudgeResult)

    async def advice(self, texts: list[str]) -> AdviceResult:
        return await self._small(ADVICE_SYSTEM, _advice_message(texts), AdviceResult)


# Groq guarantees schema-valid output (constrained decoding) only on these models. Any other model
# gets best-effort mode, where a bad reply is caught by validation below.
GROQ_STRICT_MODELS = frozenset({
    "openai/gpt-oss-120b", "openai/gpt-oss-20b", "qwen/qwen3.8-27b", "meta-models/muse-spark-open",
})
GROQ_SCHEMA_ATTEMPTS = 2


def strict_schema(schema: type[BaseModel]) -> dict:
    """JSON schema in the form Groq's strict mode needs: closed objects with every field required."""
    def close(node):
        if isinstance(node, dict):
            if "properties" in node:
                node["additionalProperties"] = False
                node["required"] = list(node["properties"])
            for v in node.values():
                close(v)
        elif isinstance(node, list):
            for v in node:
                close(v)
        return node

    return close(schema.model_json_schema())


def _groq_error_code(exc: groq.APIError) -> str | None:
    body = exc.body if isinstance(exc.body, dict) else {}
    err = body.get("error", body)
    return err.get("code") if isinstance(err, dict) else None


class GroqLLM:
    """The same three calls on Groq. Requests are capped at `max_parallel`, and the SDK waits out
    429s, because Groq's base limits are low enough for a single night's run to hit them."""

    def __init__(self, settings: Settings, client: groq.AsyncGroq | None = None):
        self.cfg = settings.groq
        self.client = client or groq.AsyncGroq(max_retries=6)
        self.draft_model = self.cfg.draft
        self.judge_model = self.cfg.judge
        self.usage = Usage()
        self._sem = asyncio.Semaphore(self.cfg.max_parallel)

    async def _call(self, model: str, system: str, user: str, schema: type[T], *, effort: str, max_tokens: int) -> T:
        kwargs = {}
        if model.startswith("openai/gpt-oss"):
            kwargs = {"reasoning_effort": effort, "include_reasoning": False}
        problem = ""
        for _ in range(GROQ_SCHEMA_ATTEMPTS):
            try:
                async with self._sem:
                    resp = await self.client.chat.completions.create(
                        model=model,
                        max_completion_tokens=max_tokens,
                        messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
                        response_format={"type": "json_schema", "json_schema": {
                            "name": schema.__name__, "strict": model in GROQ_STRICT_MODELS,
                            "schema": strict_schema(schema)}},
                        **kwargs,
                    )
            except groq.APIError as exc:
                if _groq_error_code(exc) != "json_validate_failed":
                    raise LLMError(f"{schema.__name__} call failed: {exc}") from exc
                problem = "Groq rejected the model's JSON"
                continue
            self._add_usage(model, resp.usage)
            choice = resp.choices[0]
            if choice.finish_reason == "length":
                raise LLMError("output truncated at max_completion_tokens")
            try:
                return schema.model_validate_json(choice.message.content or "")
            except ValidationError as exc:
                problem = f"{exc.error_count()} schema errors"
        raise LLMError(f"no valid structured output after {GROQ_SCHEMA_ATTEMPTS} attempts ({problem})")

    def _add_usage(self, model: str, u) -> None:
        # Groq counts cached tokens inside prompt_tokens; Usage keeps them apart, as Claude reports them.
        details = getattr(u, "prompt_tokens_details", None)
        cached = getattr(details, "cached_tokens", 0) or 0
        self.usage.add(model, SimpleNamespace(
            input_tokens=(getattr(u, "prompt_tokens", 0) or 0) - cached,
            output_tokens=getattr(u, "completion_tokens", 0), cache_read_input_tokens=cached))

    async def draft(self, system: str, user: str, schema: type[T]) -> T:
        return await self._call(self.draft_model, system, user, schema,
                                effort=self.cfg.draft_effort, max_tokens=self.cfg.draft_max_tokens)

    async def _small(self, system: str, user: str, schema: type[T]) -> T:
        return await self._call(self.judge_model, system, user, schema, effort="low", max_tokens=2000)

    async def judge(self, claim: str, headlines: list[str]) -> JudgeResult:
        return await self._small(JUDGE_SYSTEM, _judge_message(claim, headlines), JudgeResult)

    async def advice(self, texts: list[str]) -> AdviceResult:
        return await self._small(ADVICE_SYSTEM, _advice_message(texts), AdviceResult)
