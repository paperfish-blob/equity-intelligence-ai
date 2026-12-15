"""The spec's success metrics, computed from runs, briefs and reviews."""
from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from typing import Optional

from app import db
from app.config import Settings
from app.models import Brief
from app.pipeline.guardrails import banned_phrases


def _ratio(n: float, d: float) -> Optional[float]:
    return round(n / d, 4) if d else None


def claim_quality(briefs: list[Brief]) -> dict:
    """Numeric match over every drafted value and number; citation coverage and advice over shipped claims."""
    v_tot = v_ok = n_tot = n_ok = shipped = cited = leaks = cat_tot = cat_ok = 0
    for b in briefs:
        for c in b.claims:
            v_tot += c.checks.values_total
            v_ok += c.checks.values_ok
            n_tot += c.checks.numbers_total
            n_ok += c.checks.numbers_ok
            if c.section == "catalyst" and not c.edited:
                cat_tot += 1
                cat_ok += c.status == "verified"
        for c in b.shipped_claims:
            if c.edited:
                continue
            shipped += 1
            cited += bool(c.source_ids)
            leaks += bool(banned_phrases(c.text))
    return {
        "numeric_match": _ratio(v_ok + n_ok, v_tot + n_tot),
        "citation_coverage": _ratio(cited, shipped),
        "catalyst_grounding": _ratio(cat_ok, cat_tot),
        "advice_leaks": leaks,
        "shipped_claims": shipped,
    }


def success_metrics(settings: Settings, days: int = 28, today: Optional[date] = None) -> dict:
    today = today or date.today()
    since = (today - timedelta(days=days)).isoformat()
    briefs = db.list_briefs(since=since, limit=10000)
    drafts = [db.get_draft(b.id) for b in briefs if b.id]
    reviews = db.list_reviews(since=since)
    runs = [r for r in db.list_runs(limit=500) if r.date >= since and r.status == "done"]

    per_night: dict[str, int] = defaultdict(int)
    for r in reviews:
        per_night[r["brief_date"]] += r["seconds_open"]
    nights_with_runs = {r.date for r in runs}
    nights_used = {d for d in per_night if d in nights_with_runs}

    latest = {}
    for r in reviews:                          # last review per brief wins
        latest[r["brief_id"]] = r
    light = sum(1 for r in latest.values()
                if r["action"] == "approve" or (r["action"] == "edit" and r["edited_chars"] <= settings.light_edit_chars))
    reviewed = [b for b in briefs if b.status != "pending_review"]
    themed = [b for b in reviewed if b.mode == "narrative" and b.status != "rejected"]
    agree = sum(1 for b in themed if b.theme_final == b.theme_suggested)

    q = claim_quality([d for d in drafts if d])
    review_minutes = _ratio(sum(per_night.values()) / 60, len(per_night))
    return {
        "window_days": days, "since": since, "briefs": len(briefs), "nights": len(nights_with_runs),
        "metrics": [
            {"type": "North star", "metric": "Review time per night", "target": "≤ 30 min",
             "actual": review_minutes, "unit": "min", "met": review_minutes is not None and review_minutes <= 30},
            {"type": "Quality", "metric": "Numeric claims that match source", "target": "≥ 98%",
             "actual": q["numeric_match"], "unit": "ratio",
             "met": q["numeric_match"] is not None and q["numeric_match"] >= settings.gates.numeric_match},
            {"type": "Quality", "metric": "Shipped claims with a valid citation", "target": "100%",
             "actual": q["citation_coverage"], "unit": "ratio",
             "met": q["citation_coverage"] is not None and q["citation_coverage"] >= settings.gates.citation_coverage},
            {"type": "Adoption", "metric": "Approved with no or light edits", "target": "≥ 70%",
             "actual": _ratio(light, len(latest)), "unit": "ratio",
             "met": bool(latest) and light / len(latest) >= 0.70},
            {"type": "Adoption", "metric": "Nights the analyst is used", "target": "4 of 5",
             "actual": _ratio(len(nights_used), len(nights_with_runs)), "unit": "ratio",
             "met": bool(nights_with_runs) and len(nights_used) / len(nights_with_runs) >= 0.8},
            {"type": "Outcome", "metric": "Theme tags that agree with the trader", "target": "≥ 80%",
             "actual": _ratio(agree, len(themed)), "unit": "ratio",
             "met": bool(themed) and agree / len(themed) >= 0.80},
            {"type": "Guardrail", "metric": "Advice language that reached the trader", "target": "0",
             "actual": q["advice_leaks"], "unit": "count", "met": q["advice_leaks"] == 0},
            {"type": "Guardrail", "metric": "Briefs that fell back to data only", "target": "< 20%",
             "actual": _ratio(sum(b.mode == "data_card" for b in briefs), len(briefs)), "unit": "ratio",
             "met": bool(briefs) and sum(b.mode == "data_card" for b in briefs) / len(briefs) < settings.gates.fallback_rate},
        ],
    }
