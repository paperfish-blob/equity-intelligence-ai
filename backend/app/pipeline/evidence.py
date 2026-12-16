"""Turn fetched data into Evidence rows. Pure functions: every number is computed here, in
Python, with a display string the model must copy rather than recompute."""
from __future__ import annotations

from datetime import date, datetime
from typing import Optional

from app.config import Theme
from app.data import finviz, prices
from app.data.breadth import Breadth
from app.data.finviz import NewsRow, QuotePage, Quarter
from app.data.theme_etfs import ThemeStrength
from app.models import Evidence


def fmt_pct(v: float) -> str:
    return f"{v:+.1f}%"


def fmt_ratio(v: float) -> str:
    return f"{v:.1f}×"


def fmt_money(v: float) -> str:
    a = abs(v)
    sign = "-" if v < 0 else ""
    if a >= 1e12:
        return f"{sign}${a / 1e12:.2f}T"
    if a >= 1e9:
        return f"{sign}${a / 1e9:.2f}B"
    if a >= 1e6:
        return f"{sign}${a / 1e6:.1f}M"
    return f"{sign}${a:,.2f}"


class PackBuilder:
    """Collects evidence for one ticker (or for the shared market context when ticker is None)."""

    def __init__(self, ticker: Optional[str], fetched_at: datetime):
        self.ticker = ticker
        self.fetched_at = fetched_at.replace(microsecond=0).isoformat()
        self.items: list[Evidence] = []

    def add(self, source_id: str, kind: str, field: str, value, display: str, source_name: str,
            url: Optional[str] = None, published_at: Optional[str] = None,
            fetched_at: Optional[str] = None) -> None:
        self.items.append(Evidence(
            source_id=source_id, ticker=self.ticker, kind=kind, field=field, value=value, display=display,
            url=url, source_name=source_name, fetched_at=fetched_at or self.fetched_at, published_at=published_at,
        ))

    def missing(self, source: str, reason: str) -> None:
        self.add(f"missing:{source}", "missing", source, None, f"{source} unavailable: {reason}", "pipeline")


def stale_prices(items: list[Evidence], session: date) -> Optional[str]:
    """The date the price rows stop at, when that is before `session`; None when they are current."""
    asof = next((str(e.value) for e in items if e.source_id == "px:asof" and e.value), None)
    return asof if asof and asof < session.isoformat() else None


# ── per-ticker ──────────────────────────────────────────────────────────────────

def add_prices(b: PackBuilder, f: prices.PriceFacts, ticker: str) -> None:
    url, src = prices.yahoo_url(ticker), "yfinance"
    b.add("px:asof", "price", "session date", f.as_of, f.as_of, src, url)
    b.add("px:close", "price", "close", f.close, fmt_money(f.close), src, url)
    if f.chg_1d is not None:
        b.add("px:1d", "price", "1-day change", f.chg_1d, fmt_pct(f.chg_1d), src, url)
    if f.chg_5d is not None:
        b.add("px:5d", "price", "5-day change", f.chg_5d, fmt_pct(f.chg_5d), src, url)
    if f.vol_ratio is not None:
        b.add("px:vol_ratio", "price", "volume vs 50-day average volume", f.vol_ratio, fmt_ratio(f.vol_ratio), src, url)
    if f.vs_sma50 is not None:
        b.add("px:vs_sma50", "price", "close vs 50-day average", f.vs_sma50, fmt_pct(f.vs_sma50), src, url)
    if f.vs_sma200 is not None:
        b.add("px:vs_sma200", "price", "close vs 200-day average", f.vs_sma200, fmt_pct(f.vs_sma200), src, url)
    b.add("px:high52", "price", "52-week high", f.high_52w, fmt_money(f.high_52w), src, url)
    b.add("px:52wh", "price", "made a new 52-week high today", 1.0 if f.new_52w_high else 0.0,
          "yes" if f.new_52w_high else "no", src, url)


def add_quote(b: PackBuilder, q: QuotePage, run_date: date) -> None:
    src, url = "Finviz quote", q.url
    snap = q.snapshot
    b.add("fund:industry", "fundamental", "industry", q.industry, q.industry or "-", src, url)
    for sid, key, label in (("fund:eps_qoq", "EPS Q/Q", "EPS growth, latest quarter vs year-ago quarter"),
                            ("fund:sales_qoq", "Sales Q/Q", "sales growth, latest quarter vs year-ago quarter"),
                            ("fund:short_float", "Short Float", "short interest as % of float")):
        v = finviz.parse_number(snap.get(key))
        if v is not None:
            b.add(sid, "fundamental", label, v, fmt_pct(v) if sid != "fund:short_float" else f"{v:.1f}%", src, url)
    surpr = (snap.get("EPS/Sales Surpr.") or "").split()
    for sid, raw, label in (("fund:eps_surprise", surpr[0] if surpr else None, "EPS surprise vs estimate, last report"),
                            ("fund:sales_surprise", surpr[1] if len(surpr) > 1 else None, "sales surprise vs estimate, last report")):
        v = finviz.parse_number(raw)
        if v is not None:
            b.add(sid, "fundamental", label, v, fmt_pct(v), src, url)
    mc = finviz.parse_number(snap.get("Market Cap"))
    if mc is not None:
        b.add("fund:mktcap", "fundamental", "market cap", mc, fmt_money(mc), src, url)
    edate, timing = finviz.parse_earnings(snap.get("Earnings"), run_date)
    if edate:
        b.add("fund:earn_date", "earnings", f"earnings date ({timing or 'time n/a'})", edate.isoformat(),
              edate.isoformat(), src, url)
        days = (edate - run_date).days
        if days >= 0:
            b.add("fund:days_to_earn", "earnings", "calendar days until next earnings", float(days), f"{days} days", src, url)
        else:
            b.add("fund:days_since_earn", "earnings", "calendar days since last earnings", float(-days), f"{-days} days", src, url)


def add_quarters(b: PackBuilder, quarters: list[Quarter], url: str) -> None:
    src = "Finviz statements"
    for i, q in enumerate(quarters):
        p = f"fund:q{i}"
        label = "latest quarter" if i == 0 else f"{i} quarter{'s' if i > 1 else ''} before latest"
        if q.period_end:
            b.add(f"{p}:period", "fundamental", f"period end ({label})", q.period_end, q.period_end, src, url)
        if q.revenue is not None:
            b.add(f"{p}:sales", "fundamental", f"sales ({label})", q.revenue, fmt_money(q.revenue), src, url)
        if q.sales_yoy is not None:
            b.add(f"{p}:sales_yoy", "fundamental", f"sales YoY ({label})", q.sales_yoy, fmt_pct(q.sales_yoy), src, url)
        if q.eps is not None:
            b.add(f"{p}:eps", "fundamental", f"diluted EPS ({label})", q.eps, f"{q.eps:.2f}", src, url)
        if q.eps is not None and q.eps_yoy is None:
            b.add(f"{p}:eps_yoy", "fundamental", f"EPS YoY ({label})", None,
                  "n/m (year-ago EPS not positive or not available)", src, url)
        elif q.eps_yoy is not None:
            b.add(f"{p}:eps_yoy", "fundamental", f"EPS YoY ({label})", q.eps_yoy, fmt_pct(q.eps_yoy), src, url)


def add_news(b: PackBuilder, rows: list[NewsRow], source: str) -> None:
    names = {"finviz": "Finviz news", "google": "Google News", "yahoo": "Yahoo Finance"}
    for i, r in enumerate(rows, 1):
        b.add(f"news:{i}", "news", "headline", r.title, r.title,
              f"{r.publisher} via {names.get(source, source)}" if r.publisher else names.get(source, source),
              r.url, r.published_at.replace(microsecond=0).isoformat())


# ── shared market context ───────────────────────────────────────────────────────

def add_breadth(b: PackBuilder, br: Breadth) -> None:
    src = "Finviz screener count"
    if br.pct_above_sma50 is not None:
        b.add("mkt:pct_above_sma50", "market", "% of US stocks above their 50-day average",
              br.pct_above_sma50, f"{br.pct_above_sma50:.1f}%", src, br.urls.get("sma50"))
    if br.pct_above_sma200 is not None:
        b.add("mkt:pct_above_sma200", "market", "% of US stocks above their 200-day average",
              br.pct_above_sma200, f"{br.pct_above_sma200:.1f}%", src, br.urls.get("sma200"))
    if br.new_highs is not None:
        b.add("mkt:new_highs", "market", "US stocks at a new 52-week high", float(br.new_highs), str(br.new_highs), src, br.urls.get("nh"))
    if br.new_lows is not None:
        b.add("mkt:new_lows", "market", "US stocks at a new 52-week low", float(br.new_lows), str(br.new_lows), src,
              br.urls.get("nl"))


def add_themes(b: PackBuilder, rows: list[ThemeStrength]) -> None:
    for r in rows:
        p, url = f"theme:{r.theme.slug}", prices.yahoo_url(r.etfs[0]) if r.etfs else None
        src = f"yfinance ({', '.join(r.etfs)})"
        if r.perf_5d is not None:
            b.add(f"{p}:5d", "theme", f"{r.theme.name} proxy ETFs, 5-day change", r.perf_5d, fmt_pct(r.perf_5d), src, url)
            b.add(f"{p}:rank", "theme", f"{r.theme.name} rank by 5-day change (1 = strongest theme)", float(r.rank_5d), f"{r.rank_5d} of {r.of}", src, url)
        if r.perf_1m is not None:
            b.add(f"{p}:1m", "theme", f"{r.theme.name} proxy ETFs, 1-month change", r.perf_1m, fmt_pct(r.perf_1m), src, url)


def theme_slug_map(themes: tuple[Theme, ...]) -> dict[str, str]:
    return {t.slug: t.name for t in themes}
