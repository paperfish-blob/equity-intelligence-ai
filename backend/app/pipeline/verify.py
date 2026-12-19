"""Step 5 — Verify: check every drafted claim against the evidence it cites.

Deterministic checks (no model):
  * every cited source_id exists in the evidence pack;
  * each declared value equals its evidence value at the evidence's displayed precision;
  * every value-like number in the text (has %, ×, $, a decimal point or a K/M/B/T suffix)
    matches one of the claim's cited values — catches numbers the model added on its own;
  * every date in the text matches a date in a cited row (or the session date);
  * catalyst claims cite only news published within the freshness window.
Model checks: catalyst grounding (does the cited headline state the claim?) and the advice
classifier, run in guardrails.py.

Plain integers ("50-day", "3 of 19", "41 days") are not checked; they are labels or counts
copied from display text, and checking them would reject most well-formed sentences.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from datetime import date, datetime
from typing import Optional
from zoneinfo import ZoneInfo

from app.data.calendar import trading_days_old
from app.llm import LLM, LLMError
from app.models import Claim, ClaimChecks, ClaimValue, DraftClaim, Evidence

logger = logging.getLogger(__name__)
ET = ZoneInfo("America/New_York")

_MULT = {"k": 1e3, "m": 1e6, "b": 1e9, "t": 1e12, "mn": 1e6, "bn": 1e9, "thousand": 1e3, "million": 1e6, "billion": 1e9, "trillion": 1e12}

_NUM = re.compile(
    r"(?<![\w.])(?P<dollar>-?\$)?(?P<sign>[-+−])?(?P<dollar2>\$)?"
    r"(?P<int>\d{1,3}(?:,\d{3})+|\d+)(?P<dec>\.\d+)?"
    r"(?:\s?(?P<suffix>(?:[KMBT]|[mb]n)(?![A-Za-z])|(?i:thousand|million|billion|trillion)))?"
    r"(?P<unit>\s?%|\s?percent|×|x(?![A-Za-z]))?",
)


@dataclass
class NumToken:
    text: str
    value: float
    tol: float
    unit: str = ""       # "$", "%", "×" or "" — a headline's $86 does not support 86%


def number_tokens(text: str) -> list[NumToken]:
    """Value-like numbers in text. '8.4%' -> 8.4, '$161.2M' -> 161.2e6, '2.1×' -> 2.1."""
    out = []
    for m in _NUM.finditer(text):
        dollar = bool(m.group("dollar") or m.group("dollar2"))
        dec, suffix, unit = m.group("dec"), m.group("suffix"), m.group("unit")
        if not (dollar or dec or suffix or unit):
            continue
        whole = m.group("int").replace(",", "")
        decimals = len(dec) - 1 if dec else 0
        mult = _MULT.get(suffix.lower(), 1.0) if suffix else 1.0
        val = float(whole + (dec or "")) * mult
        if (m.group("sign") in ("-", "−")) or (m.group("dollar") or "").startswith("-"):
            val = -val
        kind = "$" if dollar else "" if not unit else "×" if unit in ("×", "x") else "%"
        out.append(NumToken(m.group(0).strip(), val, 0.5 * 10 ** -decimals * mult + 1e-9, kind))
    return out


def display_tolerance(display: str) -> float:
    toks = number_tokens(display)
    if toks:
        return toks[0].tol
    m = re.search(r"\d+(?:\.(\d+))?", display or "")
    return 0.5 * 10 ** -(len(m.group(1)) if m and m.group(1) else 0) + 1e-9


_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
_MON = r"(Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\.?"
_DAY_MON = re.compile(rf"\b(\d{{1,2}})\s+{_MON}\b")
_MON_DAY = re.compile(rf"\b{_MON}\s+(\d{{1,2}})(?!\d)(?:st|nd|rd|th)?\b")
_MON_YEAR = re.compile(rf"\b{_MON}\s+(\d{{4}})\b")
_ISO = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")


def _month(s: str) -> int:
    return _MONTHS.index(s[:3].lower()) + 1


@dataclass
class DateRefs:
    month_days: set[tuple[int, int]]
    year_months: set[tuple[int, int]]
    full: set[date]


def date_refs(items: list[Evidence], session: date) -> DateRefs:
    days: set[date] = {session}
    for e in items:
        if isinstance(e.value, str) and _ISO.fullmatch(e.value):
            days.add(date.fromisoformat(e.value))
        if e.published_at:
            days.add(datetime.fromisoformat(e.published_at).astimezone(ET).date())
    return DateRefs({(d.month, d.day) for d in days}, {(d.year, d.month) for d in days}, days)


def bad_dates(text: str, refs: DateRefs) -> list[str]:
    bad = []
    for m in _ISO.finditer(text):
        try:
            if date(int(m.group(1)), int(m.group(2)), int(m.group(3))) not in refs.full:
                bad.append(m.group(0))
        except ValueError:
            bad.append(m.group(0))
    stripped = _ISO.sub(" ", text)
    for m in _MON_YEAR.finditer(stripped):
        if (int(m.group(2)), _month(m.group(1))) not in refs.year_months:
            bad.append(m.group(0))
    for m in _DAY_MON.finditer(stripped):
        if (_month(m.group(2)), int(m.group(1))) not in refs.month_days:
            bad.append(m.group(0))
    for m in _MON_DAY.finditer(stripped):
        if (_month(m.group(1)), int(m.group(2))) not in refs.month_days:
            bad.append(m.group(0))
    return bad


def mentions_date(text: str) -> bool:
    """Whether the text has any date that bad_dates would check."""
    stripped = _ISO.sub(" ", text)
    return bool(_ISO.search(text) or _MON_YEAR.search(stripped) or _DAY_MON.search(stripped) or _MON_DAY.search(stripped))


def _fail(c: Claim, kind: str, reason: str) -> None:
    c.status = "unverified"
    c.fail_reasons.append(reason)
    c.fail_kind = c.fail_kind or kind  # type: ignore[assignment]


# Some models write narrow spaces and non-breaking hyphens, which would slip past the patterns above.
_TYPOGRAPHY = str.maketrans({"\u202f": " ", "\u00a0": " ", "\u2009": " ", "\u2010": "-", "\u2011": "-"})


def check_claim(dc: DraftClaim, cid: str, by_id: dict[str, Evidence], session: date) -> Claim:
    """All deterministic checks for one claim."""
    c = Claim(id=cid, section=dc.section, text=dc.text.translate(_TYPOGRAPHY).strip(), source_ids=list(dict.fromkeys(dc.source_ids)),
              values=list(dc.values))
    checks = ClaimChecks()

    # Declared values must be cited too.
    for v in c.values:
        if v.source_id not in c.source_ids:
            c.source_ids.append(v.source_id)

    if not c.source_ids:
        _fail(c, "source", "cites no source")
    for sid in c.source_ids:
        if sid not in by_id:
            _fail(c, "source", f"cites unknown source {sid}")

    # A catalyst restates a headline, so it may repeat the headline's own numbers. Other sections
    # may not: their numbers must come from the price and financial data.
    headline = [t for s in c.source_ids if dc.section == "catalyst" and s in by_id and by_id[s].kind == "news"
                for t in number_tokens(str(by_id[s].value))]

    resolved: list[float] = []
    for v in c.values:
        e = by_id.get(v.source_id)
        checks.values_total += 1
        if e is None:
            continue
        if e.kind == "news" and headline:
            checks.values_ok += 1               # the text itself is checked against the headline below
            continue
        if not isinstance(e.value, (int, float)):
            _fail(c, "number", f"{v.source_id} has no numeric value to cite")
            continue
        if abs(float(v.value) - float(e.value)) <= display_tolerance(e.display):
            checks.values_ok += 1
            resolved.append(float(e.value))
        else:
            _fail(c, "number", f"value {v.value:g} does not match {v.source_id} ({e.display})")

    for tok in number_tokens(c.text):
        checks.numbers_total += 1
        if any(abs(abs(tok.value) - abs(r)) <= tok.tol for r in resolved) \
                or any(tok.unit == h.unit and abs(abs(tok.value) - abs(h.value)) <= 1e-6 * abs(h.value) for h in headline):
            checks.numbers_ok += 1
        else:
            _fail(c, "number", f"number {tok.text} is not backed by a cited value")

    cited = [by_id[s] for s in c.source_ids if s in by_id]
    for d in bad_dates(c.text, date_refs(cited, session)):
        _fail(c, "date", f"date '{d}' does not appear in the cited sources")

    if c.section == "catalyst":
        news = [e for e in cited if e.kind == "news"]
        if not news:
            _fail(c, "catalyst", "a catalyst must cite a news headline")
    c.checks = checks
    return c


def check_freshness(c: Claim, by_id: dict[str, Evidence], session: date, max_days: int) -> None:
    for sid in c.source_ids:
        e = by_id.get(sid)
        if e is None or e.kind != "news" or not e.published_at:
            continue
        pub = datetime.fromisoformat(e.published_at).astimezone(ET).date()
        age = trading_days_old(pub, session)
        if age > max_days:
            _fail(c, "catalyst", f"{sid} is {age} trading days old; catalysts must be within {max_days}")


async def check_grounding(c: Claim, by_id: dict[str, Evidence], llm: LLM) -> None:
    headlines = [str(by_id[s].value) for s in c.source_ids if s in by_id and by_id[s].kind == "news"]
    try:
        res = await llm.judge(c.text, headlines)
    except LLMError as exc:
        _fail(c, "catalyst", f"grounding check unavailable ({exc})")
        return
    if res.supported:
        c.judge_quote = res.quote or None
    else:
        _fail(c, "catalyst", f"grounding judge: not supported by the cited headline ({res.reason})")


async def verify(draft_claims: list[DraftClaim], items: list[Evidence], session: date, llm: LLM,
                 freshness_days: int) -> list[Claim]:
    by_id = {e.source_id: e for e in items if e.kind != "missing"}
    claims = [check_claim(dc, f"c{i}", by_id, session) for i, dc in enumerate(draft_claims, 1)]
    for c in claims:
        if c.section == "catalyst" and c.status == "verified":
            check_freshness(c, by_id, session, freshness_days)
    for c in claims:
        if c.section == "catalyst" and c.status == "verified":
            await check_grounding(c, by_id, llm)
    return claims


def theme_claim_ok(c: Claim, by_id: dict[str, Evidence]) -> bool:
    return any(s.startswith("theme:") or s == "fund:industry" for s in c.source_ids if s in by_id)


__all__ = ["verify", "check_claim", "number_tokens", "bad_dates", "date_refs", "ClaimValue"]
