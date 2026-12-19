"""Per-ticker headlines: Finviz (already on the quote page) -> Google News RSS -> yfinance.

The first source with headlines inside the lookback window wins. Only the headline,
publisher, link and timestamp are kept — never article bodies.
"""
from __future__ import annotations

import logging
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from typing import Optional
from urllib.parse import urlencode

from app.data import http
from app.data.finviz import NewsRow

logger = logging.getLogger(__name__)


@dataclass
class NewsResult:
    source: Optional[str]            # "finviz" | "google" | "yahoo" | None when nothing found
    items: list[NewsRow]
    tried: list[str]


def google_rss_url(ticker: str, company: str) -> str:
    # A bare ticker is ambiguous, so search the company name when we have it.
    q = f'"{company}" stock' if company else f"{ticker} stock"
    return "https://news.google.com/rss/search?" + urlencode(
        {"q": f"{q} when:7d", "hl": "en-US", "gl": "US", "ceid": "US:en"}
    )


def parse_google_rss(xml_bytes: bytes) -> list[NewsRow]:
    root = ET.fromstring(xml_bytes)
    out = []
    for it in root.findall(".//item"):
        title = it.findtext("title") or ""
        publisher = it.findtext("source") or ""
        if publisher and title.endswith(f" - {publisher}"):
            title = title[: -len(publisher) - 3]
        try:
            ts = parsedate_to_datetime(it.findtext("pubDate") or "").astimezone(timezone.utc)
        except (TypeError, ValueError):
            continue
        out.append(NewsRow(" ".join(title.split()), it.findtext("link") or "", publisher, ts))
    return out


def _google(ticker: str, company: str) -> list[NewsRow]:
    return parse_google_rss(http.get(google_rss_url(ticker, company)).content)


def _yahoo(ticker: str, company: str) -> list[NewsRow]:
    import yfinance as yf

    out = []
    for item in yf.Ticker(ticker).news or []:
        c = item.get("content", item)
        title = c.get("title")
        url = (c.get("canonicalUrl") or {}).get("url") or c.get("link") or ""
        publisher = (c.get("provider") or {}).get("displayName") or c.get("publisher") or ""
        ts_raw = c.get("pubDate") or c.get("providerPublishTime")
        try:
            ts = (datetime.fromtimestamp(ts_raw, tz=timezone.utc) if isinstance(ts_raw, (int, float))
                  else datetime.fromisoformat(str(ts_raw).replace("Z", "+00:00")))
        except (TypeError, ValueError):
            continue
        if title:
            out.append(NewsRow(title, url, publisher, ts))
    return out


_SUFFIXES = {"inc", "inc.", "corp", "corp.", "corporation", "co", "co.", "company", "holdings", "group",
             "ltd", "ltd.", "plc", "sa", "nv", "ag", "se", "the", "class", "a", "b", "&", "-"}


def name_keys(ticker: str, company: str) -> list[str]:
    """Words that must appear in a search-engine headline for it to be about this company."""
    words = [w.strip(",.()") for w in (company or "").split()]
    core = [w for w in words if w and w.lower() not in _SUFFIXES]
    if not core:
        return []
    # One distinctive word ("ADTRAN", "Marvell") is enough; a short or common first word
    # ("Rocket", "Apple Hospitality") needs the second word too.
    if len(core) == 1 or len(core[0]) >= 7:
        return [core[0]] if len(core[0]) >= 3 else []
    return [f"{core[0]} {core[1]}"]


def is_about(title: str, ticker: str, company: str) -> bool:
    if re.search(rf"(?<![A-Za-z]){re.escape(ticker)}(?![A-Za-z])", title):   # "(NASDAQ:ADTN)", "ADTN shares"
        return True
    low = title.lower()
    return any(k.lower() in low for k in name_keys(ticker, company))


def fetch_news(
    ticker: str, company: str, finviz_rows: Optional[list[NewsRow]], *,
    lookback_days: int, limit: int, now: Optional[datetime] = None, until: Optional[datetime] = None,
) -> NewsResult:
    """Headlines published in (`until` - lookback, `until`]. `until` is the session close, so news that
    came out after the move cannot be offered as its cause."""
    now = now or http.utcnow()
    end = min(until, now) if until else now
    start = end - timedelta(days=lookback_days)
    tried: list[str] = []
    sources = [("finviz", lambda: finviz_rows or []), ("google", lambda: _google(ticker, company)),
               ("yahoo", lambda: _yahoo(ticker, company))]
    for name, fn in sources:
        tried.append(name)
        try:
            rows = fn()
        except Exception as exc:                       # one source failing is not fatal
            logger.warning("news: %s failed for %s: %s", name, ticker, exc)
            continue
        if name == "google":                           # a name search returns other companies too
            rows = [r for r in rows if is_about(r.title, ticker, company)]
        rows = sorted((r for r in rows if start <= r.published_at <= end + timedelta(minutes=5)),
                      key=lambda r: r.published_at, reverse=True)
        if rows:
            return NewsResult(name, rows[:limit], tried)
    return NewsResult(None, [], tried)
