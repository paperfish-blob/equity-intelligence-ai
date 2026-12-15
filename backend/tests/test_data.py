"""Parsers and computations in the data layer, on fixed inputs (no network)."""
from datetime import date, datetime, timezone

import pandas as pd

from app.data import calendar, finviz, prices
from app.data.news import parse_google_rss
from tests.conftest import price_frame

SCREENER_HTML = """
<p class="fv-table_toolbar-count">#1 / 87 Total</p>
<div class="fv-table_row">
  <div class="fv-table_cell" data-column-id="row">1</div>
  <div class="fv-table_cell" data-column-id="ticker" data-ticker="RKLB">RRKLB</div>
  <div class="fv-table_cell" data-column-id="company">Rocket Lab Corp</div>
  <div class="fv-table_cell" data-column-id="industry">Aerospace &amp; Defense</div>
  <div class="fv-table_cell" data-column-id="price">41.18</div>
  <div class="fv-table_cell" data-column-id="change">8.40%</div>
  <div class="fv-table_cell" data-column-id="volume">30,123,456</div>
</div>"""

QUOTE_HTML = """
<h2 class="quote-header_ticker-wrapper_company">Rocket Lab Corp</h2>
<div class="quote-header_categories"><a>Industrials</a><a>Aerospace &amp; Defense</a><a>USA</a></div>
<table class="snapshot-table2"><tr><td>EPS Q/Q</td><td>25.00%</td><td>Earnings</td><td>Feb 24 AMC</td></tr></table>
<table class="snapshot-table2"><tr><td>EPS/Sales Surpr.</td><td><span>6.24%</span><span>3.88%</span></td></tr></table>
<table id="news-table">
  <tr><td>Dec-14-26 08:05AM</td><td><a class="tab-link-news" href="https://pr/1">Rocket Lab signs deal</a>
      <div class="news-link-right"><span>(PR Newswire)</span> -6.13%</div></td></tr>
  <tr><td>07:30AM</td><td><a class="tab-link-news" href="/news/2">Space stocks rise</a></td></tr>
  <tr><td>Dec-11-26 04:10PM</td><td><a class="tab-link-news" href="https://x/3">Older item</a></td></tr>
</table>"""


def test_parse_screener():
    total, rows = finviz.parse_screener_html(SCREENER_HTML)
    assert total == 87
    assert rows[0]["ticker"] == "RKLB" and rows[0]["industry"] == "Aerospace & Defense"
    assert finviz.parse_number(rows[0]["change"]) == 8.4
    assert finviz.parse_number(rows[0]["volume"]) == 30123456
    assert finviz.parse_number("96.13M") == 96.13e6 and finviz.parse_number("-") is None


def test_parse_quote_and_news():
    now = datetime(2026, 12, 14, 22, 0, tzinfo=timezone.utc)
    q = finviz.parse_quote_html(QUOTE_HTML, "rklb", now)
    assert (q.company, q.sector, q.industry) == ("Rocket Lab Corp", "Industrials", "Aerospace & Defense")
    assert q.snapshot["EPS/Sales Surpr."] == "6.24% 3.88%"
    assert [n.title for n in q.news] == ["Rocket Lab signs deal", "Space stocks rise", "Older item"]
    assert q.news[0].published_at == datetime(2026, 12, 14, 13, 5, tzinfo=timezone.utc)   # 08:05 EST
    assert q.news[1].published_at.date() == date(2026, 12, 14)                          # inherits row above
    assert q.news[1].url == "https://finviz.com/news/2"
    assert q.news[0].publisher == "PR Newswire"                                           # price reaction dropped


def test_parse_earnings_picks_nearest_year():
    assert finviz.parse_earnings("Feb 24 AMC", date(2026, 12, 14)) == (date(2027, 2, 24), "amc")
    assert finviz.parse_earnings("Nov 17/b", date(2026, 12, 14)) == (date(2026, 11, 17), "bmo")
    assert finviz.parse_earnings("-", date(2026, 12, 14)) == (None, None)


def test_quarters_yoy():
    cols = list(range(8))
    df = pd.DataFrame(
        [["12/31/2026", "9/30/2026", "6/30/2026", "3/31/2026", "12/31/2025", "9/30/2025", "6/30/2025", "3/31/2025"],
         ["200", "180", "160", "150", "100", "120", "125", "130"],
         ["0.30", "0.20", "-0.10", "0.05", "0.20", "-0.05", "0.10", "0.10"]],
        index=["Period End Date", "Total Revenue", "EPS (Diluted)"], columns=cols)
    q = finviz.quarters_from_statement(df)
    assert q[0].period_end == "2026-12-31" and q[0].revenue == 200e6
    assert q[0].sales_yoy == 100.0 and q[0].eps_yoy == 50.0
    assert q[1].eps_yoy is None              # year-ago EPS was negative -> not meaningful
    assert len(q) == 4


def test_price_facts():
    f = prices.compute(price_frame())
    assert f.chg_1d == 8.4 and f.vol_ratio == 2.1 and f.new_52w_high
    assert f.vs_sma50 is not None and f.vs_sma50 > 0 and f.as_of == "2026-12-14"


def test_calendar():
    assert calendar.trading_days_old(date(2026, 12, 2), date(2026, 12, 14)) == 8
    assert calendar.trading_days_old(date(2026, 12, 14), date(2026, 12, 14)) == 0
    assert calendar.add_sessions(date(2026, 12, 23), 1) == date(2026, 12, 24)
    assert calendar.add_sessions(date(2026, 12, 24), 1) == date(2026, 12, 28)      # Christmas closed
    et = calendar.ET
    assert calendar.latest_completed_session(datetime(2026, 12, 14, 17, 0, tzinfo=et)) == date(2026, 12, 14)
    assert calendar.latest_completed_session(datetime(2026, 12, 14, 10, 0, tzinfo=et)) == date(2026, 12, 11)
    assert calendar.latest_completed_session(datetime(2026, 12, 13, 12, 0, tzinfo=et)) == date(2026, 12, 11)


def test_google_rss():
    xml = b"""<rss><channel><item><title>Rocket Lab wins deal - Reuters</title><source>Reuters</source>
    <link>https://r/1</link><pubDate>Mon, 14 Dec 2026 13:05:00 GMT</pubDate></item></channel></rss>"""
    rows = parse_google_rss(xml)
    assert rows[0].title == "Rocket Lab wins deal" and rows[0].publisher == "Reuters"


# --- session cut-offs and news relevance ------------------------------------------------------

def test_prices_cut_at_session():
    from datetime import date
    from app.data import prices
    df = price_frame_for_test()
    cut = prices.upto(df, date(2026, 12, 11))
    assert cut.index[-1].date() == date(2026, 12, 11)
    assert prices.compute(cut).as_of == "2026-12-11"


def price_frame_for_test():
    import pandas as pd
    idx = pd.bdate_range(end="2026-12-14", periods=260)
    return pd.DataFrame({"Open": 10.0, "High": 11.0, "Low": 9.0, "Close": [10 + i * 0.01 for i in range(260)],
                         "Volume": 1e6}, index=idx)


def test_news_window_ends_at_session_close():
    from datetime import datetime, timezone
    from app.data import calendar, news
    from app.data.finviz import NewsRow
    close = calendar.session_close_utc(__import__("datetime").date(2026, 12, 11))
    assert close == datetime(2026, 12, 11, 21, 0, tzinfo=timezone.utc)
    rows = [NewsRow("after close", "u1", "p", datetime(2026, 12, 14, 12, tzinfo=timezone.utc)),
            NewsRow("before close", "u2", "p", datetime(2026, 12, 11, 14, tzinfo=timezone.utc))]
    res = news.fetch_news("X", "X Corp", rows, lookback_days=7, limit=8,
                          now=datetime(2026, 12, 14, 16, tzinfo=timezone.utc), until=close)
    assert [r.title for r in res.items] == ["before close"]


def test_google_headlines_must_name_the_company():
    from app.data import news
    assert news.is_about("ADTRAN (NASDAQ:ADTN) Shares Up 9.5% - Here's Why", "ADTN", "ADTRAN Holdings Inc")
    assert news.is_about("Adtran wins 5G deal", "ADTN", "ADTRAN Holdings Inc")
    assert not news.is_about("Harmonic Inc. (HLIT) Stock Price, News, Quote & History", "ADTN", "ADTRAN Holdings Inc")
    assert not news.is_about("Marvell Technology Declares Quarterly Dividend", "ADTN", "ADTRAN Holdings Inc")
    assert news.is_about("Rocket Lab lands new launch contract", "RKLB", "Rocket Lab USA Inc")
    assert not news.is_about("Rocket fuel prices climb", "RKLB", "Rocket Lab USA Inc")


def test_market_live():
    from datetime import datetime, timezone
    from app.data import calendar
    assert calendar.market_live(datetime(2026, 12, 14, 16, 23, tzinfo=timezone.utc))      # Mon 11:23 ET
    assert not calendar.market_live(datetime(2026, 12, 14, 22, 0, tzinfo=timezone.utc))  # Mon 17:00 ET
    assert not calendar.market_live(datetime(2026, 12, 13, 16, 0, tzinfo=timezone.utc))  # Sunday
