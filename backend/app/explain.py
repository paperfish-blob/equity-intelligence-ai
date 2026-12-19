"""Plain-language reasons a draft was blocked, for the Review page.

Everything is worked out from the stored brief, so briefs saved before this module existed are
explained too. The patterns match the messages written by pipeline/verify.py and
pipeline/guardrails.py; tests/test_explain.py runs the real checks to keep the two in step.
"""
from __future__ import annotations

import re
from datetime import date
from typing import Optional

from app.config import Settings
from app.models import Brief, Claim, Evidence
from app.pipeline.evidence import stale_prices
from app.pipeline.verify import mentions_date, number_tokens

# The order the pipeline runs them in. A sentence blocked in one stage never reaches the next.
STAGES = {"source": 0, "number": 0, "date": 0, "news": 1, "theme": 2, "advice": 3}
NO_CATALYST = "no catalyst could be grounded"


def _advice_words(m: re.Match) -> tuple:
    words = [w.strip() for w in m.group(1).split(", ")]
    quoted = " and ".join(f"“{w}”" for w in words)
    return ("advice", "Sounds like advice.",
            f"The word filter blocks {quoted} because a brief must never tell you to buy or sell.", words)


_RULES = [(re.compile(p, re.S), fn) for p, fn in (
    (r"advice language blocked: (.+)", _advice_words),
    (r"advice classifier: '(.*)'$", lambda m: (
        "advice", "Sounds like advice.", f"The AI advice check read “{m.group(1)}” as a recommendation.", [m.group(1)])),
    (r"advice classifier unavailable", lambda m: (
        "advice", "Couldn't be checked for advice.", "The AI advice check didn't respond, so nothing is shown unchecked.", [])),
    (r"number (.+) is not backed by a cited value", lambda m: (
        "number", "Number not confirmed.", f"“{m.group(1)}” couldn't be matched to the data this sentence cites.", [m.group(1)])),
    (r"value (\S+) does not match (\S+) \((.*)\)$", lambda m: (
        "number", "Wrong number.", f"The AI used {m.group(1)}, but the source says {m.group(3)}.", [])),
    (r"(\S+) has no numeric value to cite", lambda m: (
        "number", "No number to check.", f"The source it cites ({m.group(1)}) doesn't contain that number.", [])),
    (r"date '(.+)' does not appear", lambda m: (
        "date", "Date not found.", f"“{m.group(1)}” isn't in the source this sentence cites.", [m.group(1)])),
    (r"cites no source", lambda m: ("source", "No source.", "The AI didn't say where this came from.", [])),
    (r"cites unknown source (\S+)", lambda m: (
        "source", "Unknown source.", f"It cites {m.group(1)}, which the app never collected.", [])),
    (r"a catalyst must cite a news headline", lambda m: (
        "news", "No headline.", "A reason for the move must point to a news headline.", [])),
    (r"(\S+) is (\d+) trading days old; catalysts must be within (\d+)", lambda m: (
        "news", "News is too old.", f"The headline is {m.group(2)} trading days old. The limit is {m.group(3)}.", [])),
    (r"grounding check unavailable", lambda m: (
        "news", "Couldn't be checked against the headline.", "The second AI check didn't respond.", [])),
    (r"grounding judge: not supported by the cited headline", lambda m: (
        "news", "Headline doesn't say this.", "A second AI compared this with the headline and found no support for it.", [])),
    (r"theme claim must cite", lambda m: (
        "theme", "No evidence for the theme.", "It must cite the stock's industry or the theme's ETFs.", [])),
)]


def explain_reason(reason: str) -> dict:
    for pattern, fn in _RULES:
        if m := pattern.match(reason):
            check, title, text, triggers = fn(m)
            return {"check": check, "title": title, "text": text, "triggers": triggers}
    return {"check": "source", "title": "Failed a check.", "text": reason, "triggers": []}


def _applies(c: Claim) -> list[str]:
    return [k for k in STAGES if (k != "news" or c.section == "catalyst") and (k != "theme" or c.section == "theme")]


def explain_claim(c: Claim) -> dict:
    reasons: list[dict] = []
    for r in map(explain_reason, c.fail_reasons):
        if r not in reasons:
            reasons.append(r)
    failed = {r["check"] for r in reasons}
    reached = min((STAGES[k] for k in failed), default=max(STAGES.values()))
    checks = {k: "blocked" if k in failed else "passed" if STAGES[k] <= reached else "not_run" for k in _applies(c)}
    return {"claim_id": c.id, "section": c.section, "reasons": reasons, "checks": checks}


def _day(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d.day} {d:%b}"


def _causes(b: Brief, max_failed: int) -> list[dict]:
    """Why this is a data card, most useful first."""
    out = []
    text = " | ".join(b.fallback_reasons)
    failed = [c for c in b.claims if c.status == "unverified"]
    catalysts = [c for c in b.claims if c.section == "catalyst"]
    if "draft unavailable: prices stop at" in text:
        out.append({"key": "old_prices", "text": f"The {_day(b.date)} closing price isn't available yet. "
                    "The AI doesn't write about a move until it has the right day's price."})
    elif "draft unavailable: " in text:
        out.append({"key": "no_draft", "text": "The AI couldn't write a draft: "
                    + text.split("draft unavailable: ", 1)[1].split(" | ")[0] + "."})
    if NO_CATALYST in text:
        n = len(catalysts)
        if n:
            out.append({"key": "no_reason", "text":
                        f"The AI suggested {n} reason{'s' if n > 1 else ''} for this move, and "
                        f"{'it was' if n == 1 else 'both were' if n == 2 else 'all were'} blocked. "
                        "A brief needs at least one reason that passes every check."})
        elif not out:
            out.append({"key": "no_reason", "text": "The AI found no headline that explains this move. "
                        "A brief needs at least one reason backed by recent news."})
    if "draft claims failed verification" in text:
        out.append({"key": "too_many", "text": f"{len(failed)} of {len(b.claims)} sentences were blocked. "
                    f"More than {max_failed} means the draft can't be trusted."})
    if "move line" in text and b.claims:
        out.append({"key": "move", "text": "The sentence about the price move was blocked, so nothing built on it is shown."})
    return out


_EXAMPLE_ORDER = {"fundamentals": 0, "move": 1, "risk": 2, "theme": 3}


def number_example(claims: list[Claim], by_id: dict[str, Evidence]) -> Optional[dict]:
    """One number from a sentence that passed, with the source value it matched, to show the check working."""
    for c in sorted(claims, key=lambda c: _EXAMPLE_ORDER.get(c.section, 9)):
        if c.status != "verified" or c.edited or c.section == "catalyst":
            continue
        tokens = number_tokens(c.text)
        for v in c.values:
            e = by_id.get(v.source_id)
            if e is None or not isinstance(e.value, (int, float)):
                continue
            for t in tokens:
                if abs(abs(t.value) - abs(float(e.value))) <= t.tol:
                    return {"text": t.text, "source_id": e.source_id, "display": e.display}
    return None


def check_results(b: Brief, claims: list[dict], evidence: list[Evidence]) -> dict:
    """What each check found on this brief, for the checks panel: counts per check plus a few real examples."""
    per_check = {}
    for k in STAGES:
        states = [c["checks"][k] for c in claims if k in c["checks"]]
        per_check[k] = {"applies": len(states), "passed": states.count("passed"), "blocked": states.count("blocked")}
    return {
        "per_check": per_check,
        "numbers": {"total": sum(c.checks.numbers_total for c in b.claims),
                    "ok": sum(c.checks.numbers_ok for c in b.claims)},
        "number_example": number_example(b.claims, {e.source_id: e for e in evidence}),
        "date_sentences": sum(1 for c in b.claims if mentions_date(c.text)),
        "source_tags": sum(len(c.source_ids) for c in b.claims),
    }


def explain_brief(b: Brief, evidence: list[Evidence], settings: Settings) -> dict:
    claims = [explain_claim(c) for c in b.claims]
    totals: Optional[dict[str, Optional[int]]] = None       # None for a check no sentence needed
    if claims:
        states = {k: [c["checks"][k] for c in claims if k in c["checks"]] for k in STAGES}
        totals = {k: v.count("blocked") if v else None for k, v in states.items()}
    return {
        "results": check_results(b, claims, evidence),
        "causes": _causes(b, settings.fallback_max_failed_claims) if b.mode == "data_card" else [],
        "blocked": [c for c in claims if c["reasons"]],
        "checks": totals,
        "prices_as_of": stale_prices(evidence, date.fromisoformat(b.date)),
        "max_blocked": settings.fallback_max_failed_claims,
    }
