"""Finviz pages, read directly: quote page (snapshot + news), screener grid, group performance.

One quote-page request yields fundamentals, the earnings date and the news table. The
screener parser targets Finviz's current div-based grid (``.fv-table_row`` cells keyed by
``data-column-id``) and its ``"#1 / 87 Total"`` counter. Quarterly statements come from
finvizfinance's Statements endpoint, which still works.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import Optional
from urllib.parse import urlencode, urljoin
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup

from app.data import http

logger = logging.getLogger(__name__)

BASE = "https://finviz.com/"
ET = ZoneInfo("America/New_York")
PAGE_SIZE = 20


def quote_url(ticker: str) -> str:
    return f"{BASE}quote.ashx?t={ticker.upper()}&p=d"


# ── number parsing ─────────────────────────────────────────────────────────────

_SUFFIX = {"K": 1e3, "M": 1e6, "B": 1e9, "T": 1e12}


def parse_number(raw: Optional[str]) -> Optional[float]:
    """'209.78%' -> 209.78, '96.13M' -> 96130000.0, '27,563,678' -> 27563678.0, '-' -> None."""
    if raw is None:
        return None
    s = raw.strip().replace(",", "").replace("%", "")
    if s in ("", "-", "N/A"):
        return None
    mult = 1.0
    if s[-1:].upper() in _SUFFIX:
        mult, s = _SUFFIX[s[-1].upper()], s[:-1]
    try:
        return float(s) * mult
    except ValueError:
        return None


# ── quote page ─────────────────────────────────────────────────────────────────

@dataclass
class NewsRow:
    title: str
    url: str
    publisher: str
    published_at: datetime          # tz-aware UTC


@dataclass
class QuotePage:
    ticker: str
    url: str
    fetched_at: datetime
    company: str = ""
    sector: str = ""
    industry: str = ""
    snapshot: dict[str, str] = field(default_factory=dict)
    news: list[NewsRow] = field(default_factory=list)


_NEWS_FULL = re.compile(r"^([A-Za-z]{3}-\d{2}-\d{2})\s+(\d{1,2}:\d{2}[AP]M)$")
_NEWS_TODAY = re.compile(r"^Today\s+(\d{1,2}:\d{2}[AP]M)$", re.I)
_NEWS_TIME = re.compile(r"^(\d{1,2}:\d{2}[AP]M)$")


def _parse_news_rows(soup: BeautifulSoup, now: datetime) -> list[NewsRow]:
    table = soup.select_one("#news-table")
    if table is None:
        return []
    today_et = now.astimezone(ET).date()
    current: Optional[date] = None
    out: list[NewsRow] = []
    for tr in table.select("tr"):
        tds = tr.select("td")
        link = tr.select_one("a.tab-link-news") or tr.select_one("a")
        if not tds or link is None:
            continue
        stamp = tds[0].get_text(" ", strip=True)
        if m := _NEWS_FULL.match(stamp):
            current = datetime.strptime(m.group(1), "%b-%d-%y").date()
            clock = m.group(2)
        elif m := _NEWS_TODAY.match(stamp):
            current, clock = today_et, m.group(1)
        elif (m := _NEWS_TIME.match(stamp)) and current is not None:
            clock = m.group(1)          # same day as the row above
        else:
            continue
        t = datetime.strptime(clock, "%I:%M%p").time()
        published = datetime.combine(current, t, tzinfo=ET).astimezone(timezone.utc)
        right = tr.select_one(".news-link-right")
        raw = right.get_text(" ", strip=True) if right else ""
        m = re.search(r"\(([^)]*)\)", raw)              # "(Business Wire) -6.13%" -> "Business Wire"
        publisher = m.group(1).strip() if m else raw.strip("()")
        title = " ".join(link.get_text(" ", strip=True).split())
        if title:
            out.append(NewsRow(title, urljoin(BASE, link.get("href", "")), publisher, published))
    return out


def parse_quote_html(html: str, ticker: str, now: datetime) -> QuotePage:
    soup = BeautifulSoup(html, "html.parser")
    page = QuotePage(ticker=ticker.upper(), url=quote_url(ticker), fetched_at=now)

    name = soup.select_one(".quote-header_ticker-wrapper_company")
    page.company = name.get_text(" ", strip=True) if name else ""
    cats = soup.select_one("div.quote-header_categories")
    if cats:
        links = [a.get_text(strip=True) for a in cats.select("a")]
        page.sector = links[0] if links else ""
        page.industry = links[1] if len(links) > 1 else ""

    cells = [td.get_text(" ", strip=True) for t in soup.select("table.snapshot-table2") for td in t.select("td")]
    page.snapshot = dict(zip(cells[0::2], cells[1::2]))
    page.news = _parse_news_rows(soup, now)
    return page


def fetch_quote(ticker: str) -> QuotePage:
    now = http.utcnow()
    resp = http.get(quote_url(ticker))
    page = parse_quote_html(resp.text, ticker, now)
    if not page.snapshot:
        raise http.FetchError(f"Finviz quote page for {ticker} has no snapshot table")
    return page


_EARN = re.compile(r"^\s*([A-Za-z]{3})\s+(\d{1,2})\s*(?:/\s*([abAB])|\s+(AMC|BMO|amc|bmo))?\s*$")
_MONTHS = {m: i for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}


def parse_earnings(raw: Optional[str], ref: date) -> tuple[Optional[date], Optional[str]]:
    """'Feb 12 AMC' / 'Feb 12/a' -> (date, 'amc'). Finviz omits the year: take the one closest to ref."""
    m = _EARN.match(raw or "")
    if not m or (month := _MONTHS.get(m.group(1).lower())) is None:
        return None, None
    timing = None
    if m.group(3):
        timing = "amc" if m.group(3).lower() == "a" else "bmo"
    elif m.group(4):
        timing = m.group(4).lower()
    best: Optional[date] = None
    for year in (ref.year - 1, ref.year, ref.year + 1):
        try:
            cand = date(year, month, int(m.group(2)))
        except ValueError:
            continue
        if best is None or abs((cand - ref).days) < abs((best - ref).days):
            best = cand
    return best, timing


# ── screener ───────────────────────────────────────────────────────────────────

_TOTAL = re.compile(r"([\d,]+)\s*Total")


@dataclass
class ScreenResult:
    url: str
    total: Optional[int]
    rows: list[dict]


def screener_url(filters: list[str], signal: str = "", order: str = "-change", start: int = 1) -> str:
    params = {"v": "111", "f": ",".join(filters), "o": order}
    if signal:
        params["s"] = signal
    if start > 1:
        params["r"] = str(start)
    return f"{BASE}screener.ashx?{urlencode(params, safe=',-')}"


def parse_screener_html(html: str) -> tuple[Optional[int], list[dict]]:
    soup = BeautifulSoup(html, "html.parser")
    counter = soup.select_one(".fv-table_toolbar-count")
    total = None
    if counter and (m := _TOTAL.search(counter.get_text(" ", strip=True))):
        total = int(m.group(1).replace(",", ""))
    rows = []
    for tr in soup.select(".fv-table_row"):
        row = {}
        for cell in tr.select(".fv-table_cell"):
            cid = cell.get("data-column-id")
            if cid == "ticker":
                row["ticker"] = cell.get("data-ticker") or cell.get_text(strip=True)
            elif cid and cid != "row":
                row[cid] = cell.get_text(strip=True)
        if row.get("ticker"):
            rows.append(row)
    return total, rows


def screen(filters: list[str], signal: str = "", order: str = "-change", limit: int = 100) -> ScreenResult:
    first_url = screener_url(filters, signal, order)
    total, rows = parse_screener_html(http.get(first_url).text)
    if total is None:
        raise http.FetchError(f"no result counter on {first_url} (blocked or layout changed)")
    want = min(limit, total)
    start = PAGE_SIZE + 1
    while len(rows) < want:
        _, more = parse_screener_html(http.get(screener_url(filters, signal, order, start)).text)
        if not more:
            break
        rows.extend(more)
        start += PAGE_SIZE
    return ScreenResult(url=first_url, total=total, rows=rows[:want])


def count(filters: list[str]) -> tuple[int, str]:
    """Matching-stock count from the screener counter (one request)."""
    url = screener_url(filters)
    total, _ = parse_screener_html(http.get(url).text)
    if total is None:
        raise http.FetchError(f"no result counter on {url} (blocked or layout changed)")
    return total, url


# ── industry group performance ─────────────────────────────────────────────────

GROUPS_URL = f"{BASE}groups.ashx?g=industry&v=140&o=-perf1w"


def parse_groups_html(html: str) -> list[dict]:
    soup = BeautifulSoup(html, "html.parser")
    table = soup.select_one("table.groups_table")
    if table is None:
        return []
    trs = table.select("tr")
    header = [c.get_text(strip=True) for c in trs[0].select("th,td")] if trs else []
    out = []
    for tr in trs[1:]:
        cells = [c.get_text(strip=True) for c in tr.select("td")]
        if len(cells) == len(header):
            out.append(dict(zip(header, cells)))
    return out


def industries() -> tuple[list[dict], str]:
    """All Finviz industries with perf_week (float %), sorted by 1-week performance."""
    rows = parse_groups_html(http.get(GROUPS_URL).text)
    if not rows:
        raise http.FetchError("Finviz industry table not found")
    out = [{"name": r["Name"], "perf_week": parse_number(r.get("Perf Week")),
            "perf_month": parse_number(r.get("Perf Month")), "change": parse_number(r.get("Change %"))}
           for r in rows]
    out.sort(key=lambda r: r["perf_week"] if r["perf_week"] is not None else float("-inf"), reverse=True)
    return out, GROUPS_URL


# ── quarterly statements ───────────────────────────────────────────────────────

@dataclass
class Quarter:
    period_end: Optional[str]          # ISO date
    revenue: Optional[float]           # USD
    eps: Optional[float]
    sales_yoy: Optional[float] = None  # % vs same quarter a year earlier
    eps_yoy: Optional[float] = None    # None when the prior-year EPS is <= 0 (not meaningful)


def _row(df, *patterns: str):
    for label in df.index:
        if any(label.lower().strip() == p or label.lower().startswith(p) for p in patterns):
            return df.loc[label]
    return None


def quarters_from_statement(df, n: int = 4) -> list[Quarter]:
    """Newest-first quarters with YoY growth (row i vs row i+4). Revenue arrives in millions."""
    rev, eps, end = _row(df, "total revenue"), _row(df, "eps (diluted)"), _row(df, "period end date")
    cols = list(df.columns)
    rows = []
    for col in cols:
        r = parse_number(str(rev[col])) if rev is not None else None
        e = parse_number(str(eps[col])) if eps is not None else None
        iso = None
        if end is not None:
            try:
                iso = datetime.strptime(str(end[col]).strip(), "%m/%d/%Y").date().isoformat()
            except ValueError:
                pass
        rows.append(Quarter(iso, r * 1e6 if r is not None else None, e))
    for i, q in enumerate(rows):
        if i + 4 < len(rows):
            prev = rows[i + 4]
            if q.revenue is not None and prev.revenue:
                q.sales_yoy = round((q.revenue - prev.revenue) / abs(prev.revenue) * 100, 1)
            if q.eps is not None and prev.eps is not None and prev.eps > 0:
                q.eps_yoy = round((q.eps - prev.eps) / prev.eps * 100, 1)
    return rows[:n]


def quarterly_statements(ticker: str) -> list[Quarter]:
    from finvizfinance.quote import Statements

    df = Statements().get_statements(ticker.upper(), statement="I", timeframe="Q")
    if df is None or df.empty:
        raise http.FetchError(f"no quarterly income statement for {ticker}")
    return quarters_from_statement(df)
