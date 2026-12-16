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

1. **Select:** Finviz screens (new highs and top gainers) pick the day's leaders.
2. **Gather:** plain code with no LLM pulls prices, quarterly EPS and sales, and news. Each fact is stored as evidence with its source URL.
3. **Draft:** a model on Groq (or Claude, if you switch) writes the brief from that evidence only and cites a source for each claim.
4. **Verify:** checks confirm that every number matches the evidence and that each catalyst is backed by recent news. Guardrails block anything that reads as advice.
5. **Review:** the trader approves, edits or rejects each brief in the web app.

If a brief fails verification, the ticker gets a **data card** instead: the facts without a written story.

## Repository layout

| Path | What it holds |
|---|---|
| [`backend/`](backend/README.md) | Python 3.12 + FastAPI: the pipeline, the API, eval tools and tests |
| [`frontend/`](frontend/README.md) | SvelteKit + Svelte 5 app with the Tonight, Review, History and Eval pages |
| `config/` | `analyst.yaml` (model settings and eval gates) and `themes.yaml` (the theme list) |
| `ops/` | A macOS launchd job for the nightly run |
| `mockups/` | Static HTML and PNG mockups of each page |
| `ai-leader-analyst-spec.md` | Product spec: problem, workflow, eval and guardrails |
| `ai-leader-analyst-plan.md` | Build plan |

The database and price cache are stored in `data/` and are not committed.

## Quick start

You need [uv](https://docs.astral.sh/uv/) and Node.js.

**Terminal 1: API on port 8100**

```bash
cd backend
uv sync --python 3.12
cp .env.example .env        # then set GROQ_API_KEY in .env
uv run uvicorn app.main:app --port 8100
```

**Terminal 2: web app on port 5180**

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:5180. The dev server forwards `/api` calls to port 8100.

To create some briefs, run the pipeline from `backend/`:

```bash
uv run python -m app.cli run --tickers NVDA,PLTR   # chosen tickers
uv run python -m app.cli run                       # full run: top 10 movers
uv run python -m app.cli run --no-llm              # data cards only, no model calls
```

You can also start a run from the app with **Run now**. Without model credentials the pipeline still runs, but every ticker becomes a data card.

To use Claude instead of Groq, run `ant auth login` (or set `ANTHROPIC_API_KEY` in `backend/.env`), set `provider: claude` in `config/analyst.yaml`, then restart the API.

## Tests

```bash
cd backend && uv run pytest          # offline, uses fixtures
cd frontend && npm run check         # svelte-check + TypeScript
```

For eval commands (golden set, theme backtest, metrics) and the nightly schedule, see [backend/README.md](backend/README.md).
