# Plan: AI Leader Analyst (equity-intelligence-ai)

## Context

`equity-intelligence-ai/ai-leader-analyst-spec.md` (Draft v0.1) defines a nightly, human-approved, fully cited brief on why each leading US stock is moving. Today the folder holds only that spec.

**Rule: self-contained.** Nothing in `equity-intelligence-ai/` imports, calls, reads or copies from `trading-dashboard/`. There are no HTTP calls to its API, no reads of its parquet files and no copied files. The dashboard (`trading-dashboard/backend`, `trading-dashboard/frontend-modern`) is only a **reference** for the technical approach and the UI stack. Every feature the analyst needs is rewritten here, at the smallest size the analyst needs.

**Decisions made**
- A separate app with its own FastAPI backend and SvelteKit frontend, both in `equity-intelligence-ai/`.
- Candidates come from **rewritten versions of two workflow presets**: 52-week new highs and top gainers, each limited to the top 10 industries. These are live screens, so each run stores its candidate list and full evidence pack. Replays and the golden set use the stored packs.
- **LLM: Claude**, as the spec says, through the Anthropic Python SDK. Load the `claude-api` skill when implementing, for exact model IDs, structured output, prompt caching and pricing.
- **Storage: SQLite** (`data/analyst.db`). A small local price cache lives under `data/` for backtests.

## What gets rewritten, and the reference it follows

The reference column names files to **read for the approach only**. Nothing is imported or copied from them.

| Feature (new module) | Data source / library | Reference to read |
|---|---|---|
| Top industries by performance (`data/industries.py`) | `finvizfinance.group.performance` | `services/market_data.py:_sync_fetch_top_industries` |
| Screener presets: new highs, top gainers (`data/screener.py`) | `finvizfinance.screener.overview` with filters `52-Week High/Low=New High`, signal `Top Gainers`, order `Change` desc, limit 80, industry allowlist = top 10 | `services/workflow_screener_comp.py:_sync_run_nh`, `_sync_run_top_gainers`, `_run_finviz_screen` |
| Fundamentals snapshot (`data/fundamentals.py`) | `finvizfinance.quote` (EPS/Sales Q/Q, surprise, earnings date, industry, description) | `market_data.py:_sync_fetch_fundamentals`, `_parse_finviz_fundament`, `_parse_finviz_earnings` |
| Quarterly EPS and sales with YoY (`data/fundamentals.py`) | `finvizfinance.quote.Statements` (income statement, quarterly). YoY = row i vs row i+4 | `market_data.py:_fetch_quarterly_revenue` |
| Per-ticker news (`data/news.py`) | Finviz quote news → Google News RSS (`"<company name>" stock when:7d`) → yfinance `Ticker.news` / `Search`, first non-empty, semaphore of 4, TTL cache | `services/news_sources.py` |
| Price and volume (`data/prices.py`) | `yfinance.download` 1y daily OHLCV. Computes the 1D/5D move, volume ÷ 50-day average, and distance from the 50 and 200 day averages | `services/brief_service.py:fetch_benchmarks` |
| Market breadth (`data/breadth.py`) | Finviz screener **counts**: share of stocks above their SMA50 and SMA200, new highs vs new lows | `market_data.py:_count_screener_fast`, `fetch_sma50/200`, `fetch_nhnl` |
| Theme ETF strength (`data/theme_etfs.py`) | `yfinance.download` for the ETFs in `config/themes.yaml`, 1D/5D/1M change | `etf_config.THEME_GROUPS`, `services/themes_service.py` |
| Trading-day calendar (`data/calendar.py`) | `pandas_market_calendars` NYSE (holidays, freshness windows, forward-return offsets) | `services/market_holidays.py` |
| Forward returns for backtest (`eval/theme_backtest.py`) | `yfinance.download` for stored candidate tickers, cached to `data/prices.parquet` | `services/scan_engine.py` `FWD_HORIZONS` / `_enrich` |

Every fetcher returns the value plus provenance: `(value, source_url, fetched_at, published_at?)`. This is what makes "no source, no claim" enforceable.

## Repo layout

```
equity-intelligence-ai/
  ai-leader-analyst-spec.md
  README.md
  config/themes.yaml          # ~15 v1 themes: name, definition, proxy ETFs, example tickers
  config/analyst.yaml         # presets, cap=10, freshness=5 trading days, fallback threshold=2
  data/                       # analyst.db, prices.parquet (gitignored)
  backend/
    pyproject.toml            # uv; fastapi, uvicorn, pydantic v2, anthropic, finvizfinance,
                              # yfinance, pandas, pyarrow, pandas_market_calendars, cachetools,
                              # pyyaml, python-dotenv, pytest
    .env.example              # ANTHROPIC_API_KEY, ALLOWED_ORIGINS
    app/main.py               # FastAPI app + CORS + routers
    app/models.py             # Pydantic: Candidate, Evidence, Claim, Brief, Review, RunSummary
    app/db.py                 # SQLite schema + repository helpers
    app/cache.py              # TTLCache helpers
    app/data/                 # industries, screener, fundamentals, news, prices, breadth,
                              # theme_etfs, calendar  (table above)
    app/pipeline/select.py    # 1 Select
    app/pipeline/gather.py    # 2 Gather (no LLM)
    app/pipeline/context.py   # 3 Context
    app/pipeline/draft.py     # 4 Draft (Claude)
    app/pipeline/verify.py    # 5 Verify
    app/pipeline/guardrails.py# advice filter, freshness, fallback
    app/pipeline/run.py       # one nightly run
    app/llm.py                # Anthropic client wrapper (draft, judge, classifier)
    app/routers/runs.py       # POST /api/runs, GET /api/runs/{id}
    app/routers/briefs.py     # GET /api/briefs?date=, GET /api/briefs/{id}, POST /api/briefs/{id}/review
    app/routers/metrics.py    # GET /api/metrics
    app/eval/golden.py
    app/eval/theme_backtest.py
    app/cli.py                # python -m app.cli run|golden|backtest
    tests/                    # fixtures + unit tests per failure mode
  frontend/                   # new SvelteKit app (see Frontend)
```

## Backend pipeline (spec §3)

1. **Select.** Run the `new_highs` and `top_gainers` presets, union by symbol and drop duplicates. Rank by Change % desc with Perf Week as tiebreak, then take `cap` (10). Store the rows in `candidates` with the preset name and raw row.
2. **Gather (deterministic).** For each ticker, run fundamentals, quarterly statements, news and prices in parallel (`asyncio.gather` with `to_thread` and a semaphore). Python computes every derived number. Each fact becomes an **Evidence** row: `source_id` (for example `fund:NVDA:eps_yoy_q0`, `news:NVDA:3`, `px:NVDA:vol_ratio`), `kind`, `field`, `value`, `display`, `url`, `fetched_at`, `published_at`. A failed source writes a `missing:<source>` evidence row and is never guessed.
3. **Context.** Add market evidence (`mkt:pct_above_sma50`, `mkt:pct_above_sma200`, `mkt:nh_nl`) and theme ETF strength (`theme:<name>:5d`).
4. **Draft (Claude).** Use one call per ticker with strict structured output:
   `{move_line, claims:[{id, section: move|catalyst|fundamentals|theme|risk, text, source_ids[], values:[{source_id, field, value}]}], theme: <enum from themes.yaml>, theme_source_ids[]}`.
   The system prompt holds the rules, the theme list and the no-advice policy, and is prompt-cached. The user message holds only the evidence table. No web search. A larger model drafts, and a small model runs the judge and the classifier. Check current IDs and pricing with the `claude-api` skill.
5. **Verify** (per claim):
   - Every `source_id` exists in the evidence.
   - Each `values[].value` equals the evidence value at its displayed precision.
   - Each number or date that a regex finds in `text` must be listed in that claim's `values`. This catches numbers the model added without evidence.
   - A catalyst must cite news published within 5 NYSE trading days and must pass an LLM grounding judge ("does this headline support this claim?", answered yes/no with a quote).
   - A failed claim is marked `unverified` and removed from the shipped text but kept for review.
6. **Guardrails:**
   - A banned-phrase regex (buy, sell, entry, target, stop, "good setup", …) plus a small-model classifier. Any hit drops the claim. A hit in the move line forces a fallback.
   - Data-only fallback when more than 2 claims fail or no catalyst is grounded. It shows a data card of the move, volume, fundamentals table and links.
   - The missing-source notice comes from the `missing:*` evidence rows.
   - The footer "For research only. Not investment advice."
7. **Store.** The brief status starts as `pending_review` and becomes final only through a review POST.

**SQLite tables:** `runs` · `candidates` · `evidence` · `briefs` (status: pending_review|approved|edited|rejected|fallback, draft_json, final_json, theme_suggested, theme_final) · `claims` (verify_status, fail_reason) · `reviews` (action, diff, seconds_open, edited_chars) · `eval_runs` (kind, prompt_version, model, scores_json).

**Scheduling:** a macOS `launchd` plist in `ops/` runs `python -m app.cli run` at 16:30 ET on weekdays. It skips NYSE holidays through `data/calendar.py`. The UI also has a "Run now" button.

## Frontend (`equity-intelligence-ai/frontend`, written new)

Use the same stack as the reference: SvelteKit 2, Svelte 5 runes, Vite 5, TypeScript, Chart.js 4 and lightweight-charts 4. Run `npm create svelte` fresh. All files are written new. `frontend-modern` is only read for its patterns.

- `src/app.css`: our own design tokens (`--surface`, `--ink`, `--accent`, `--border`, up/down colors), written new in the same restrained light style.
- `src/lib/api.ts`: a typed `get<T>`/`post<T>` with `PUBLIC_API_URL` (default `http://localhost:8100`) and an `api = {…}` object. This follows the reference pattern, written fresh.
- Components to write: `PageHeader`, `StatusChip`, `SourceChip` (opens the URL or the evidence value), `ClaimList` (verified, unverified struck through with a reason), `DataCard` (fallback view), `FundamentalsTable`, `EpsSalesYoYChart` (Chart.js), `PriceChart` (lightweight-charts), `ThemeSelect`, `Drawer`, `Skeleton`.
- Pages:
  - `/` **Tonight**: run status, and the night's briefs with status chips and suggested themes.
  - `/brief/[id]` **Review**: move line, claims by section with source chips, a theme dropdown, and Approve, Edit inline and Reject buttons. A timer records `seconds_open` for the north-star metric.
  - `/history`: filter by ticker, theme and date.
  - `/eval`: the spec's success-metrics table, golden-set scores, and theme backtest vs equal-weight.

### UI mockups (sample data)

**Tonight `/`**
```
TONIGHT  Mon 14 Dec 2026 · Run #42 · finished 16:41 ET            [ Run now ]
[Above 50d 58%] [Above 200d 61%] [New hi/lo 212/38] [Reviewed 6 of 10 · 14m]
TICKER  MOVE    VOL×  PRESET      SUGGESTED THEME     CLAIMS  STATUS
NVDA    +6.2%   2.4×  New high    Semiconductors      9/9     ● Approved
RKLB    +8.4%   2.1×  Top gainer  Space & defense     6/7     ○ Pending   →
HIMS    +9.3%   4.2×  Top gainer  —                   —       ▢ Data card →
ALAB    +7.0%   2.7×  New high    AI infrastructure   —       ⚠ News missing
```

**Review `/brief/[id]`**: left column has Move, Catalysts, Fundamentals (with a quarterly table), Theme dropdown + "why", Risks and the footer. Each claim shows ✓ or ✗ UNVERIFIED with a reason and source chips such as `[news:2]` `[fund:q0]`. The right column has a price chart (50d/200d) and a source panel that opens on chip click: headline, publisher, age, link, grounding-judge result, freshness. The bottom bar has Reject / Edit / Approve ⏎ and a review timer in the header.

**Data card**: shows why there is no brief (catalyst not grounded / N claims failed), the move and volume line, the fundamentals table, headlines from the last 5 trading days and missing sources. Buttons: Reject / Write my own note / Approve card.

**History `/history`**: filters for ticker, theme, status and month. Rows show date, ticker, final theme, move, +5D/+20D forward return and review status.

**Eval `/eval`**: the spec's success-metrics table (target, actual, weekly sparkline, ✓/✗), the golden-set version with a Run button, and the theme backtest (tagged vs equal-weight at +5D/+20D/+60D).

## Eval (spec §4)

- **Golden set:** `cli golden build` freezes 50 stored ticker-day evidence packs. `cli golden run --prompt-version X` re-drafts them and scores numeric match (≥98%), citation coverage (100%), catalyst grounding (≥95%) and advice leakage (0). Run it before any prompt or model change, and fail if a score falls below target.
- **Theme agreement and trust** come from `reviews`.
- **Theme backtest:** 5, 20 and 60 trading-day forward returns per approved theme basket vs the equal-weight basket of that night's candidates. Prices come from our own `data/prices.parquet` cache.

## Step 0 after approval: PNG mockups

1. Write static HTML mockups in `equity-intelligence-ai/mockups/`, one per screen: `tonight.html`, `review.html`, `data-card.html`, `history.html`, `eval.html`. They use the new `app.css` tokens and sample data, with no JS framework.
2. Render each one with headless Chrome:
   `"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" --headless --hide-scrollbars --window-size=1440,1000 --screenshot=mockups/png/<name>.png mockups/<name>.html`
3. Show the PNGs and adjust them from feedback before building the real frontend. The same markup and CSS then seeds the SvelteKit components.

## Milestones (about 4 weeks)

| Week | Deliverable |
|---|---|
| 0 (1–2 days) | Scaffold the backend and frontend, SQLite schema, `themes.yaml`. Start logging real manual research time. |
| 1 | Rewrite the data layer (screener, industries, fundamentals, statements, news, prices, breadth, theme ETFs, calendar) with provenance. Select, Gather and Context end to end, plus the **data-only card** UI. |
| 2 | Draft with Claude, Verify and Guardrails, with unit tests for each failure mode in spec §5. |
| 3 | Review UI (approve, edit, reject, timer), history, launchd schedule. |
| 4 | Golden set, theme backtest, `/eval` page. Reset targets from week-1 data. |

## Open items (defaults chosen so work can start)

- Theme list: write about 15 themes in `themes.yaml` (for example Semiconductors, AI infrastructure, Aerospace & Defense, Biotech, Nuclear/Uranium, Gold Miners, …) with proxy ETFs. The trader maintains it.
- Finviz scraping can rate-limit: use a semaphore, retries (3 attempts, as in the reference) and TTL caches.
- Rejected briefs are kept with `negative=true` for eval.
- News storage covers only the headline, publisher, URL and timestamp.

## Verification

1. `cd equity-intelligence-ai/backend && uv sync && uv run uvicorn app.main:app --port 8100` starts with **no** `trading-dashboard` process running.
2. `grep -rn "trading-dashboard" equity-intelligence-ai/` returns nothing (no cross-folder references).
3. `uv run pytest` must catch or correctly fall back on each fixture case: a wrong EPS figure (+45% vs +25%), an invented FDA catalyst, 8-day-old news, "looks like a good entry", and a news source outage.
4. `uv run python -m app.cli run --tickers NVDA,PLTR`. The evidence rows carry URLs, and every shipped claim has valid `source_ids`. Then `uv run python -m app.cli run` with no tickers runs the full Select step.
5. `cd frontend && npm install && npm run dev -- --port 5180`. Approve one brief, edit one and reject one, then confirm `reviews` rows and that `/eval` updates. `npm run check` passes.
6. `cli golden run` prints scores against the targets.
