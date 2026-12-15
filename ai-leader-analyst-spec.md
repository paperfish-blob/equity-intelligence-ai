# AI Leader Analyst: product spec

2026-12-13 · sam · Draft v0.1

The AI Leader Analyst writes a short, sourced brief each evening on why a leading US stock or theme is moving. It is built on top of an existing personal trading dashboard. The trader's own scanner picks the stocks. The analyst gathers price, earnings and news data, writes a thesis tagged with a market theme, and the trader approves or edits it. Every number cites its source. It explains what is happening and never says what to buy or sell. Numbers marked *(guess)* are estimates to be checked in v1.

## Goals and non-goals

**Goals**
- Cut nightly research on scanner hits from about 2 hours to about 20 minutes *(guess)*.
- Give every brief a traceable source for every number and catalyst.
- Tag each stock with a theme that matches the trader's own theme taxonomy.
- Show a full AI PM loop: problem, workflow, eval, guardrails and measured value.

**Non-goals**
- No buy, sell, hold, price targets or position sizing.
- No order placement or broker connection.
- No intraday or real-time alerts. Briefs run once after the close.
- No multi-user product, billing or public launch in v1.

## 1. Real user problem

Swing and momentum traders lose hours each night working out *why* a stock on their scanner is moving, and whether it belongs to a real theme. The data they need is spread across charts, screeners, news, earnings reports and SEC filings. By the time they have pieced it together, they are tired and their notes are inconsistent.

**Primary user:** a self-directed US swing trader who already runs a nightly scanner. The first user is the dashboard's owner.

**Job to be done:** "After the close, tell me why each leader is moving, with evidence, so I can decide what to watch tomorrow."

## 2. Before and after

| Step | Before (manual) | After (with the analyst) |
|---|---|---|
| Pick names | Run scanner, export list | Same scanner; top hits go to the analyst |
| Find the catalyst | Search news, X, Finviz per ticker | Brief lists catalysts with linked sources |
| Check fundamentals | Open earnings reports, copy EPS and sales growth | Brief shows quarterly YoY EPS and sales, each cited |
| Assign a theme | From memory, inconsistent | Suggested theme from a fixed list; trader confirms |
| Record notes | Scattered notes, often skipped | Saved brief per ticker per day, searchable |
| Time per night | About 2 hours *(guess)* | About 20 minutes of review *(guess)* |

## 3. AI workflow

The workflow runs once after the US close, and a person approves every brief before it is saved as final.

1. **Select.** The dashboard's scanner and Yearly Leaders page produce the day's candidates. v1 takes the top 10 *(guess)*.
2. **Gather.** Deterministic code (no LLM) pulls price and volume, quarterly EPS and sales, recent earnings dates, news headlines and filing links. Each item is stored with its source URL and timestamp.
3. **Context.** The analyst adds market context from the Market Breadth page (share of stocks above their 50 and 200 day averages) and the Historical Theme page.
4. **Draft.** Claude writes the brief from the gathered data only: the move in one line, catalysts, a fundamentals snapshot, a theme tag from a fixed list, and open risks. Each claim carries a source ID.
5. **Verify.** A checker compares every number and date in the draft with the gathered data. Any mismatch or missing citation fails the claim.
6. **Review.** The trader sees the brief with failed claims flagged. They approve it, edit it or reject it. Edits are logged for eval.
7. **Store.** Approved briefs are saved by ticker and date so later theme calls can be scored.

## 4. Eval

Eval runs at three levels: are the facts right, is the theme call useful, and does the trader trust it.

| Level | What is checked | How | Target for v1 *(guess)* |
|---|---|---|---|
| Factual accuracy | EPS, sales growth, prices, earnings dates | Automated match against gathered source data | 98% of numeric claims match |
| Citation coverage | Every claim has a valid source | Automated check for a source ID on each claim | 100% of shipped claims cited |
| Catalyst grounding | Catalysts exist in the cited article | LLM-as-judge plus a weekly 20-brief human spot check | 95% grounded |
| Theme quality | Theme tag matches the trader's call | Compare with the trader's final tag after review | 80% agreement |
| Theme usefulness | Do tagged themes lead the market afterward | Backtest theme baskets with the Historical Scanner's 5, 20 and 60 day forward returns | Beat the equal-weight scanner list *(to be tested)* |
| Trust | Is the brief usable as is | Share approved with no or light edits | 70% approved with light edits |

A fixed golden set of 50 past ticker-days *(guess)* is re-run on every prompt or model change before it ships.

## 5. Failure modes

The worst failure is a confident, wrong number or catalyst, because the trader may act on it.

| Failure | Example | Severity | Likely cause |
|---|---|---|---|
| Invented catalyst | "Up on FDA approval" when no such news exists | High | Model fills a gap with a plausible story |
| Wrong fundamentals | EPS growth +45% when the report says +25% | High | Wrong quarter, wrong fiscal mapping, or arithmetic |
| Stale news | Cites last quarter's guidance as today's catalyst | Medium | Date filter missing or weak |
| Theme drift | Tags a bank as "AI infrastructure" | Medium | Loose theme list or keyword matching |
| Advice leakage | "Looks like a good entry" | High (compliance) | Model's default tone |
| Data outage | Earnings API is down or rate limited | Low | External dependency |
| Overtrust | Trader stops reading sources | Medium | Brief always looks polished |

## 6. Guardrails and fallback

The rule is simple: no source, no claim. When a check fails, the brief gets smaller, not more creative.

- **Grounded drafting.** The model only sees gathered data and must quote source IDs. It has no open web search when drafting.
- **Numbers from code, not the model.** Growth rates and returns are computed in Python and passed in. The model copies them and does not calculate them.
- **Claim-level verify.** Any claim that fails the numeric or date check is removed and shown to the trader as "unverified".
- **Data-only fallback.** If more than 2 claims fail, or the catalyst cannot be grounded, the brief falls back to a data card: price move, volume, fundamentals table and links. No narrative.
- **Freshness window.** News older than 5 trading days *(guess)* cannot be called a catalyst.
- **No-advice filter.** A banned-phrase check plus an LLM classifier blocks buy, sell, target and entry language. Every brief carries a footer: "For research only. Not investment advice."
- **Human approval.** Nothing is marked final without the trader's approval.
- **Outage handling.** If a data source fails, the brief says which source is missing instead of guessing.

## 7. Business value

The value is time saved and better-organized research, at a cost of a few dollars a month.

- **Time.** About 1.5 hours saved per trading night *(guess)*, or roughly 30 hours a month.
- **Quality.** Consistent theme tags and a searchable record of past theses, which makes review and backtesting possible.
- **Cost.** About 10 briefs a night on Claude is likely a few dollars a month in API cost *(guess, check current pricing)*. Data comes from free or existing feeds where possible.
- **Wider market (later).** The same workflow could serve paid newsletter writers or trading communities. This is a hypothesis, not a v1 goal.
- **Portfolio value.** It is a complete AI PM case study: a real problem, a measured workflow, an eval plan, named failure modes and working guardrails.

## v1 scope

v1 is a single-user feature inside the existing dashboard, built in about 3 to 4 weeks *(guess)*.

| In v1 | Later |
|---|---|
| Nightly briefs for the top 10 scanner hits | On-demand brief for any ticker |
| Fixed list of about 15 themes *(guess)* | Themes suggested and grown by the model |
| Sources: price and volume, quarterly EPS and sales, earnings dates, news headlines | Full filings, earnings call transcripts, social sentiment |
| Verify step, data-only fallback, no-advice filter | Confidence scores per claim |
| Approve, edit or reject screen in the dashboard | Email or Slack digest |
| Golden set and weekly theme backtest | Live eval dashboard |

## Success metrics

v1 succeeds if, after 4 weeks of nightly use, the trader spends far less time and still trusts the facts. All targets are guesses to be reset after week 1.

| Type | Metric | Target |
|---|---|---|
| North star | Review time per night | 30 minutes or less, from about 2 hours |
| Quality | Numeric claims that match source | 98% or more |
| Quality | Shipped claims with a valid citation | 100% |
| Adoption | Briefs approved with no or light edits | 70% or more |
| Adoption | Nights the analyst is used | 4 of 5 trading days |
| Outcome | Theme tags that agree with the trader | 80% or more |
| Guardrail | Briefs with advice language that reach the trader | 0 |
| Guardrail | Briefs that fall back to data only | Under 20% (higher means the drafting is weak) |

## Assumptions and open questions

This spec is based on a description of the trading dashboard, not on its code.

**Assumptions**
- The dashboard's FastAPI backend can expose the scanner, breadth, theme and yearly leaders data as an API.
- The Historical Scanner already stores forward returns that can score theme calls.
- Time figures (2 hours before, 20 minutes after) are estimates. Week 1 should log real times.

**Open questions**
- [ ] Which news and earnings data sources are affordable and allowed to be stored?
- [ ] What is the fixed theme list for v1, and who maintains it?
- [ ] How many scanner hits per night is the right cap: 5, 10 or 20?
- [ ] Should rejected briefs be kept as negative eval examples?
