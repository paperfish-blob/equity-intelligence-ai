"""Step 6 — Guardrails: no-advice filter, theme check, and the data-only fallback decision.

The rule: when a check fails, the brief gets smaller, not more creative.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from app.config import NO_THEME, Settings
from app.llm import LLM, LLMError
from app.models import Claim, Evidence
from app.pipeline.verify import _fail, theme_claim_ok

_TRADE = r"(?:buy|buying|sell|selling)"
_RATING = r"(?:strong buy|buy|sell|hold|outperform|overweight|underweight|neutral)"

# Reported third-party actions are facts, not advice: "raised its price target", "upgraded the
# shares to Buy", "an officer proposed selling 10,034 shares", "chips it is allowed to sell".
# They are removed before the banned-phrase scan; the AI classifier still reads the full sentence.
_REPORTED = re.compile(
    r"\b(?:raised|lifted|boosted|cut|lowered|trimmed|reiterated|set|initiated|kept)\s+(?:its|their|the|a)\s+"
    r"(?:\$?\d[\d.,]*\s+)?price target\b"
    r"|\b(?:upgraded|downgraded|initiated|reiterated|rated|rates|rating)\b[^.;]{0,40}?\b" + _RATING + r"\b"
    r"|\b(?:raised|lifted|cut|lowered|moved)\s+(?:[\w.&'-]+\s+){0,4}?to\s+(?:an?\s+)?" + _RATING + r"\b"
    # an insider or holder trading
    r"|\b(?:officer|executive|director|insider|chairman|founder|ceo|cfo|coo|evp|svp|president|holder|shareholder)s?\b"
    r"[^.;,]{0,40}?\b" + _TRADE + r"\b"
    r"|\b(?:propos|disclos|report|fil|complet)(?:e|es|ed|ing)\s+(?:to\s+)?" + _TRADE + r"\b"
    # a company selling its products or buying a business
    r"|\b(?:allowed|permitted|licensed|authori[sz]ed|approved|approval|cleared|agreed|agreement|deal|contract|licen[sc]e|"
    r"began|begin|begins|started|stopped|halted|banned|barred|blocked)\s+(?:to\s+|from\s+)?" + _TRADE + r"\b",
    re.I)

# Words that turn the same phrase into a suggestion: "investors should follow the director and buy".
_SUGGESTS = re.compile(r"\b(?:should|could|may|might|must|consider|recommend\w*|suggest\w*|time to|worth|you|we|"
                       r"investors?|traders?)\b", re.I)

BANNED = re.compile(
    r"\b(?:"
    r"buy(?:ing)?|sell(?!-?off|-side)(?:ing)?|short(?:ing)?(?![-\s]term|\s+(?:interest|float|squeeze|sellers?|position|pressure|covering|history))|"
    r"go(?:ing)? long|accumulate|take profits?|trim(?:ming)? (?:the |a )?position|"
    r"entry (?:point|price|level)|exit (?:point|price|level)|price target|target price|"
    r"stop[- ]loss|stop level|position siz(?:e|ing)|"
    r"(?:good|great|ideal|attractive|compelling) (?:setup|entry|opportunity|trade|buy|price)|"
    r"buying opportunity|worth (?:buying|owning|watching for)|should (?:buy|sell|consider|own)|"
    r"(?:under|over)valued|upside (?:to|potential)|load up|back up the truck|must[- ]own"
    r")\b",
    re.I,
)


def banned_phrases(text: str) -> list[str]:
    cleaned = " ".join(x if _SUGGESTS.search(x) else _REPORTED.sub(" ", x) for x in re.split(r"(?<=[.;!?])\s+", text))
    return sorted({m.group(0).lower() for m in BANNED.finditer(cleaned)})


async def apply_advice_filter(claims: list[Claim], llm: LLM) -> None:
    """Regex first (deterministic), then the classifier over what survived."""
    for c in claims:
        if c.status == "verified" and (hits := banned_phrases(c.text)):
            _fail(c, "advice", f"advice language blocked: {', '.join(hits)}")
    live = [c for c in claims if c.status == "verified"]
    if not live:
        return
    try:
        res = await llm.advice([c.text for c in live])
    except LLMError as exc:
        # Can't confirm the text is advice-free -> nothing ships as narrative.
        for c in live:
            _fail(c, "advice", f"advice classifier unavailable ({exc})")
        return
    for f in res.flagged:
        if 0 <= f.index < len(live):
            _fail(live[f.index], "advice", f"advice classifier: '{f.phrase}'")


def check_theme(claims: list[Claim], theme: str, by_id: dict[str, Evidence]) -> None:
    for c in claims:
        if c.section == "theme" and c.status == "verified" and theme != NO_THEME and not theme_claim_ok(c, by_id):
            _fail(c, "theme", "theme claim must cite theme ETF strength or the industry")


@dataclass
class Decision:
    mode: str                  # narrative | data_card
    reasons: list[str]


def decide(claims: list[Claim], settings: Settings, draft_error: str | None = None) -> Decision:
    if draft_error:
        return Decision("data_card", [f"draft unavailable: {draft_error}"])
    reasons = []
    failed = [c for c in claims if c.status == "unverified"]
    if len(failed) > settings.fallback_max_failed_claims:
        reasons.append(f"{len(failed)} of {len(claims)} draft claims failed verification "
                       f"(limit {settings.fallback_max_failed_claims})")
    move = [c for c in claims if c.section == "move"]
    if not move or move[0].status != "verified":
        reasons.append("the move line failed verification")
    if not any(c.section == "catalyst" and c.status == "verified" for c in claims):
        reasons.append("no catalyst could be grounded in a cited headline")
    if any(c.fail_kind == "advice" and c.section == "move" for c in claims):
        reasons.append("advice language in the move line")
    return Decision("data_card" if reasons else "narrative", reasons)
