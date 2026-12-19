# AI Leader Analyst

Every evening, AI Leader Analyst writes a short, sourced brief on why a leading US stock or theme is moving. Each brief covers:

- the move in one line
- the catalysts behind it
- a snapshot of fundamentals (quarterly YoY EPS and sales)
- a theme tag from a fixed list
- open risks

Every number and catalyst links to its source. A person approves, edits or rejects each brief before it is saved.

It explains what is happening. It never says what to buy or sell.

## How it works

1. **Select:** Finviz screens (new highs and top gainers) pick the day's leaders from this week's 10 strongest industries. On the Tonight page, the **How tonight's stocks were picked** card shows each step: the industries, what each screen found and kept, and the picks.
2. **Gather:** plain code with no LLM pulls prices, quarterly EPS and sales, and news. Each fact is stored as evidence with its source URL.
3. **Draft:** a model on Groq (or Claude, if you switch) writes the brief from that evidence only and cites a source for each claim.
4. **Verify:** checks confirm that every number matches the evidence and that each catalyst is backed by recent news. Guardrails block anything that reads as advice.
5. **Review:** the trader approves, edits or rejects each brief in the web app. Beside each brief, the **Sources used in this brief** card groups the cited facts by the web page they came from, links to each page, and lists what the AI was given but no sentence cites.

If a brief fails verification, the ticker gets a **data card** instead: the facts without a written story.

<img src="docs/system-flow.png" width="600" alt="System flow: you start a run; code picks stocks and gathers facts; AI drafts the brief; code and a second AI check every sentence; the stock gets a full brief or a data card; you approve, edit or reject; your decision is saved for the History page, Eval page and theme backtest.">

## Repository layout

| Path | What it holds |
|---|---|
| [`backend/`](backend/README.md) | Python 3.12 + FastAPI: the pipeline, the API, eval tools and tests |
| [`frontend/`](frontend/README.md) | SvelteKit + Svelte 5 app with the Tonight, Review, History and Eval pages |
| `config/` | `analyst.yaml` (model settings and eval gates) and `themes.yaml` (the theme list) |
| `ops/` | A macOS launchd job for the nightly run |
| `mockups/` | Static HTML and PNG mockups of each page |
| `docs/` | `system-flow.png` (the diagram above), its source `system-flow.html`, and dated past versions in `flow-history/` |
| `ai-leader-analyst-spec.md` | Product spec: problem, workflow, eval and guardrails |
| `ai-leader-analyst-plan.md` | Build plan |

The database and price cache are stored in `data/` and are not committed.

## Quick start

You need [uv](https://docs.astral.sh/uv/), Node.js and a [Groq API key](https://console.groq.com/keys).

### First-time setup

From the top folder of the repo:

```bash
cd backend
uv sync --python 3.12
cp .env.example .env        # then set GROQ_API_KEY in .env

cd ../frontend
npm install
```

### Run the app

Use two terminals, both starting from the top folder of the repo.

**Terminal 1: backend (port 8100)**

```bash
cd backend
uv run uvicorn app.main:app --port 8100
```

**Terminal 2: frontend (port 5180)**

```bash
cd frontend
npm run dev
```

Open http://localhost:5180. The top bar should say "API connected" and "Groq ready". The dev server forwards `/api` calls to port 8100.

Press `Ctrl+C` in each terminal to stop. Restart the backend after changing `backend/.env` or `config/analyst.yaml`.

### Create briefs

On the Tonight page, type tickers such as `NVDA, PLTR` and click **Run now**. Leave the box empty for a full run of the top 10 movers, which can take 10 minutes or more on Groq's base rate limits.

Or run the pipeline from `backend/`:

```bash
uv run python -m app.cli run --tickers NVDA,PLTR   # chosen tickers
uv run python -m app.cli run                       # full run: top 10 movers
uv run python -m app.cli run --no-llm              # data cards only, no model calls
```

Without model credentials the pipeline still runs, but every ticker becomes a data card.

### Use Claude instead of Groq

Run `ant auth login` (or set `ANTHROPIC_API_KEY` in `backend/.env`), set `provider: claude` in `config/analyst.yaml`, then restart the backend.

## Tests

```bash
cd backend && uv run pytest          # offline, uses fixtures
cd frontend && npm run check         # svelte-check + TypeScript
```

For eval commands (golden set, theme backtest, metrics) and the nightly schedule, see [backend/README.md](backend/README.md).
