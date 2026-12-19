# Leader Analyst — frontend

SvelteKit 3 + Svelte 5 (runes), TypeScript, Chart.js 4, TradingView Lightweight Charts 4.
A client-side app (`ssr = false`) over the backend API.

## Run

```bash
# terminal 1 — API on :8100
cd equity-intelligence-ai/backend && uv run uvicorn app.main:app --port 8100

# terminal 2 — UI on :5180 (proxies /api to :8100)
cd equity-intelligence-ai/frontend && npm install && npm run dev
```

Open http://localhost:5180. To call an API on another host, set `VITE_API_URL` (and add the UI's
origin to the backend's `ALLOWED_ORIGINS`).

## Pages

| Route | What it does |
|---|---|
| `/` Tonight | Latest run: breadth tiles, a **How tonight's stocks were picked** card (collapsed to one line; opens to the week's strongest industries, each screen's found → kept counts with links, and the picks), each candidate's move, volume, theme, claim checks and review status. **Run now** (optionally for chosen tickers) with a live run log |
| `/brief/[id]` Review | The brief by section with source chips, quarterly table, theme picker, price chart, source panel (headline, age, grounding quote, checks) and a **Sources used in this brief** card (cited facts grouped by web page, with links and "X of Y facts collected from here", plus a collapsible list of what was collected but not used). Data cards show why there is no narrative: each blocked sentence with the words that triggered it, the checks it went through, and a **Checks on this brief** panel. Keys: `⏎` approve · `E` edit · `⌘⏎` save edit · `R` reject · `J`/`K` next/previous. A timer records time with the brief open |
| `/history` | Past briefs by ticker, theme, status and range, with +5/+20/+60 session forward returns |
| `/eval` | The spec's success metrics, golden-set build/run and scores against the gates, theme backtest vs equal weight |

## Check

```bash
npm run check   # svelte-check + TypeScript
npm run build
```

`src/lib/api.ts` holds every API call; `src/lib/types.ts` mirrors `backend/app/models.py`.
