"""Groq provider: the real SDK against a fake HTTP server, plus provider selection."""
import asyncio
import json

import groq
import httpx
import pytest

from app.config import Settings, theme_names
from app.llm import ClaudeLLM, GroqLLM, JudgeResult, LLMError, strict_schema
from app.pipeline.draft import draft_schema
from app.pipeline.run import has_credentials, make_llm, run_nightly
from app import db
from tests.conftest import SESSION, fake_sources, good_claims

JUDGE_OK = {"supported": True, "quote": "signs agreement", "reason": "stated"}


def reply(content, finish="stop", cached=0):
    return httpx.Response(200, json={
        "id": "x", "object": "chat.completion", "created": 1, "model": "m",
        "choices": [{"index": 0, "finish_reason": finish, "logprobs": None,
                     "message": {"role": "assistant",
                                 "content": content if isinstance(content, str) else json.dumps(content)}}],
        "usage": {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120,
                  "prompt_tokens_details": {"cached_tokens": cached}}})


def error(status, code, headers=None):
    return httpx.Response(status, headers=headers, json={"error": {"message": code, "type": "t", "code": code}})


def make(handler, settings=None):
    """GroqLLM wired to `handler` (a function, or a list of responses served in order)."""
    sent = []

    def serve(request):
        sent.append(json.loads(request.content))
        return handler(sent[-1]) if callable(handler) else handler[len(sent) - 1]

    client = groq.AsyncGroq(api_key="test", max_retries=2,
                            http_client=httpx.AsyncClient(transport=httpx.MockTransport(serve)))
    return GroqLLM(settings or Settings(provider="groq"), client), sent


def objects(node):
    if isinstance(node, dict):
        if "properties" in node:
            yield node
        for v in node.values():
            yield from objects(v)


def test_strict_schema_closes_every_object():
    found = list(objects(strict_schema(draft_schema(tuple(theme_names())))))
    assert len(found) == 3                                  # brief, claim, claim value
    assert all(o["additionalProperties"] is False and set(o["required"]) == set(o["properties"]) for o in found)


def test_judge_request_and_usage():
    llm, sent = make([reply(JUDGE_OK, cached=40)])
    assert asyncio.run(llm.judge("Signed a deal.", ["Rocket Lab signs agreement"])).supported
    body = sent[0]
    assert body["model"] == "openai/gpt-oss-20b" and body["reasoning_effort"] == "low"
    assert body["response_format"]["json_schema"]["strict"] is True
    assert "Rocket Lab signs agreement" in body["messages"][1]["content"]
    assert (llm.usage.input_tokens, llm.usage.cache_read_input_tokens, llm.usage.output_tokens) == (60, 40, 20)


def test_other_models_use_best_effort_mode():
    s = Settings(provider="groq", groq={"judge": "some/other-model"})
    llm, sent = make([reply(JUDGE_OK)], s)
    asyncio.run(llm.judge("c", ["h"]))
    assert sent[0]["response_format"]["json_schema"]["strict"] is False and "reasoning_effort" not in sent[0]


@pytest.mark.parametrize("first", [
    error(400, "json_validate_failed"),
    reply({"supported": "maybe"}),
    error(429, "rate_limit_exceeded", {"retry-after": "0.01"}),
])
def test_recoverable_failures_are_retried(first):
    llm, sent = make([first, reply(JUDGE_OK)])
    assert isinstance(asyncio.run(llm.judge("c", ["h"])), JudgeResult) and len(sent) == 2


@pytest.mark.parametrize("responses, message", [
    ([error(400, "json_validate_failed")] * 2, "no valid structured output"),
    ([error(401, "invalid_api_key")], "call failed"),
    ([reply("", finish="length")], "truncated"),
])
def test_other_failures_raise_llm_error(responses, message):
    llm, sent = make(responses)
    with pytest.raises(LLMError, match=message):
        asyncio.run(llm.judge("c", ["h"]))
    assert len(sent) == len(responses)


def test_full_run_on_groq():
    def handler(body):
        name = body["response_format"]["json_schema"]["name"]
        return reply({"BriefDraft": {"claims": [c.model_dump() for c in good_claims(vs_sma50=16.0)], "theme": "Space"},
                      "JudgeResult": JUDGE_OK, "AdviceResult": {"flagged": []}}[name])

    s = Settings(provider="groq")
    llm, sent = make(handler, s)
    run_id = asyncio.run(run_nightly(llm=llm, tickers=["RKLB"], session=SESSION, settings=s, src=fake_sources()))
    b = db.list_briefs(run_id=run_id)[0]
    assert b.mode == "narrative" and b.model == "openai/gpt-oss-120b", b.fallback_reasons
    assert [x["model"] for x in sent] == ["openai/gpt-oss-120b", "openai/gpt-oss-20b", "openai/gpt-oss-20b"]


def test_provider_setting_picks_client_and_key(monkeypatch):
    claude, groq_ = Settings(provider="claude"), Settings(provider="groq")
    assert Settings().provider == "groq"
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    assert isinstance(make_llm(claude), ClaudeLLM)
    assert not has_credentials(groq_) and make_llm(groq_) is None       # a Claude key is not a Groq key
    monkeypatch.setenv("GROQ_API_KEY", "test")
    assert isinstance(make_llm(groq_), GroqLLM)
