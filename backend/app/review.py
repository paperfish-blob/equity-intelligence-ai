"""Step 7 — Review: approve, edit or reject. Edits are logged with a size for the trust metric."""
from __future__ import annotations

import difflib

from app import db
from app.config import NO_THEME, theme_names
from app.models import Brief, ReviewRequest


class ReviewError(ValueError):
    pass


def _text(b: Brief) -> str:
    return "\n".join(f"[{c.id}] {c.text}" for c in b.shipped_claims)


def edited_chars(before: str, after: str) -> int:
    """Characters inserted or deleted between two texts."""
    n = 0
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, before, after, autojunk=False).get_opcodes():
        if op != "equal":
            n += max(i2 - i1, j2 - j1)
    return n


def apply_review(brief: Brief, req: ReviewRequest) -> Brief:
    if req.theme_final is not None and req.theme_final not in theme_names():
        raise ReviewError(f"unknown theme '{req.theme_final}'")
    before = _text(brief)
    b = brief.model_copy(deep=True)
    by_id = {c.id: c for c in b.claims}

    if req.action == "edit":
        for e in req.edits:
            c = by_id.get(e.id)
            if c is None:
                raise ReviewError(f"unknown claim {e.id}")
            if c.text != e.text.strip():
                c.text, c.edited = e.text.strip(), True
                c.status = "verified"          # the trader's own words; kept as theirs, not re-checked
        b.claims = [c for c in b.claims if c.id not in set(req.removed_claim_ids)]

    theme = req.theme_final if req.theme_final is not None else b.theme_suggested
    b.theme_final = None if theme == NO_THEME else theme
    changed = edited_chars(before, _text(b))
    if req.action == "edit" and changed == 0 and b.theme_final == brief.theme_suggested:
        b.status = "approved"                  # an "edit" that changed nothing is an approval
    else:
        b.status = {"approve": "approved", "edit": "edited", "reject": "rejected"}[req.action]

    diff = {"before": before, "after": _text(b), "removed": req.removed_claim_ids, "note": req.note,
            "theme_suggested": brief.theme_suggested, "theme_final": b.theme_final}
    db.save_review(b, req.action, changed, req.seconds_open, diff)
    return b
