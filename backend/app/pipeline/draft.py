"""Step 4 — Draft: Claude writes claims from the evidence table only, each citing source ids."""
from __future__ import annotations

from datetime import date
from functools import lru_cache
from typing import Literal

from pydantic import BaseModel, create_model

from app.config import NO_THEME, Theme
from app.models import DraftClaim, Evidence

PROMPT_RULES = """You write a short evening research brief explaining why one US stock moved today, for a \
swing trader who already knows the market. You are given an evidence table. It is the only thing you know: \
you have no other facts about this company, its news or the market.

How to write the brief
- Return a list of claims. Each claim is one or two plain sentences, at most 35 words.
- Sections, in this order:
  - move: exactly one claim — the size of today's move, the volume versus average, and whether it was a new 52-week high.
  - catalyst: 0 to 3 claims. Only state a catalyst when a headline in the table directly explains the move \
(earnings, guidance, a contract, an approval, an analyst action, sector news). Restate what the headline says; do \
not add details it does not contain. If no headline explains the move, write no catalyst claims. Never guess.
  - fundamentals: 1 to 3 claims on recent quarterly sales and EPS growth and the last earnings surprise.
  - theme: exactly one claim explaining the theme you chose, citing theme ETF strength (theme:* rows) or the industry.
  - risk: 1 to 3 factual risks visible in the evidence, such as distance above the 50-day average, an upcoming \
earnings date, a short history, losses, or missing data sources.

Citations and numbers — these are checked by code, and failing claims are deleted
- Every claim lists the source_id of every evidence row it relies on.
- Every number you write in a claim must come from a cited row: copy its display text exactly (same rounding, \
same unit) and add {{source_id, value}} to the claim's values, with value copied exactly from the table's value \
column. Never calculate, convert, add or round numbers yourself.
- Exception: a catalyst claim may repeat a number from the headline it cites. Copy it exactly as the headline \
writes it and do not add it to values.
- Dates you write must be dates shown in cited rows.
- Rows marked n/m have no usable number: do not write a number for them.
- If a missing:* row exists, mention that source as unavailable in a risk claim instead of filling the gap.

Tone and limits
- Describe what happened. Never give advice: no buy, sell, hold, short, entry, exit, target, stop, sizing, \
"good setup", "opportunity", "attractive", "undervalued" or similar language, and no predictions.
- No hype words, no exclamation marks, no markdown.

Theme
- Pick exactly one theme from the list below, the one this company's business belongs to. Use "{no_theme}" \
when none fits; do not force a fit.

Themes
{themes}
"""


def system_prompt(themes: tuple[Theme, ...]) -> str:
    lines = "\n".join(f"- {t.name}: {t.definition} Examples: {', '.join(t.examples)}." for t in themes)
    return PROMPT_RULES.format(themes=lines + f"\n- {NO_THEME}: none of the above fits.", no_theme=NO_THEME)


def _fmt_value(v) -> str:
    if v is None:
        return "n/m"
    if isinstance(v, float):
        return repr(round(v, 6))
    return str(v)


def user_message(ticker: str, company: str, run_date: date, items: list[Evidence]) -> str:
    head = f"Ticker: {ticker}" + (f" ({company})" if company else "") + f"\nSession: {run_date.isoformat()}\n"
    rows = ["source_id | field | value | display | published"]
    for e in items:
        pub = e.published_at[:16].replace("T", " ") + " UTC" if e.published_at else ""
        rows.append(f"{e.source_id} | {e.field} | {_fmt_value(e.value)} | {e.display} | {pub}")
    return head + "\nEvidence table:\n" + "\n".join(rows) + "\n\nWrite the brief."


@lru_cache(maxsize=8)
def draft_schema(theme_names: tuple[str, ...]) -> type[BaseModel]:
    """The structured-output model; `theme` is an enum so the model can only pick a listed theme."""
    return create_model(
        "BriefDraft",
        claims=(list[DraftClaim], ...),
        theme=(Literal[theme_names], ...),  # type: ignore[valid-type]
    )
