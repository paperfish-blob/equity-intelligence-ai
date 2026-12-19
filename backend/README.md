# Leader Analyst — backend

Nightly, cited, human-approved briefs on why leading US stocks moved. See
`../ai-leader-analyst-spec.md` (what) and `../ai-leader-analyst-plan.md` (how).

## Setup

```bash
cd equity-intelligence-ai/backend
uv sync --python 3.12
cp .env.example .env      # then set GROQ_API_KEY in .env
```

Without credentials for the selected provider the pipeline still runs: every ticker becomes a data card.

### Model provider

`provider` in `../config/analyst.yaml` is `groq` (the default) or `claude`. To use Claude, run
`ant auth login` (or set `ANTHROPIC_API_KEY` in `.env`), set `provider: claude`, and restart the API.

Groq's models and limits are in the `groq:` section of the same file. The defaults (one request at a
time, small output cap) are sized for Groq's base limits; raise `max_parallel` and `draft_max_tokens`
on a paid plan. Run the golden set on both providers to compare them: each eval run records the model
it used.

## Run

```bash
uv run python -m app.cli run                       # full run: presets -> top 10 by move
uv run python -m app.cli run --tickers NVDA,PLTR   # chosen tickers
uv run python -m app.cli run --no-llm              # data cards only, no model calls
uv run uvicorn app.main:app --port 8100            # API for the frontend
```

Run after the close (the launchd job in `../ops/` fires at 05:45 Singapore time = 16:45 ET).
During market hours the Finviz screens show *today's* live movers while prices and news are
cut at the last completed session; the run log says so.

## Pipeline

| Step | Module | Notes |
|---|---|---|
| Select | `pipeline/select.py` | `new_highs` + `top_gainers` presets, limited to the top 10 industries by 1-week performance. Saves a record of the step (industries, each screen's counts and URL, picks and the stocks passed over) in `runs.selection` for the Tonight page |
| Gather | `pipeline/gather.py`, `data/*` | Finviz quote + statements, news (Finviz → Google News → Yahoo), yfinance prices; each fact is an evidence row with a URL. A failed source becomes a `missing:*` row. If Yahoo's daily bar has no close yet, the close comes from its 16:00 quote; if that is missing too, the ticker becomes a data card instead of using the day before |
| Context | `data/breadth.py`, `data/theme_etfs.py` | Market breadth and theme ETF strength, shared by all tickers |
| Draft | `pipeline/draft.py`, `llm.py` | `openai/gpt-oss-120b` on Groq (or `claude-opus-5-5`), structured output, cites `source_id`s only |
| Verify | `pipeline/verify.py` | Source ids exist, numbers match evidence, no undeclared numbers or dates (a catalyst may repeat a number from its headline), catalysts cite fresh news (≤ 5 sessions) and pass a grounding judge (`openai/gpt-oss-20b` on Groq, or `claude-haiku-5-5`) |
| Guardrails | `pipeline/guardrails.py` | Banned-phrase regex + advice classifier (reported insider trades, ratings and product sales are allowed); data card when > 2 claims fail, the move claim fails, or no catalyst is grounded |
| Review | `review.py`, `routers/briefs.py` | approve / edit / reject; nothing ships without it. `explain.py` turns each block into plain language for the page; "This block looks wrong" is saved in `block_flags` and never unblocks anything |

## Eval

```bash
uv run python -m app.cli golden build --n 50   # freeze stored evidence packs
uv run python -m app.cli golden run --label p-02   # re-draft and score against the gates in config/analyst.yaml
uv run python -m app.cli backtest              # theme baskets vs equal weight, +5/+20/+60 sessions
uv run python -m app.cli metrics --days 30     # the spec's success metrics
```

## Tests

```bash
uv run pytest            # offline: fixtures for each failure mode in spec §5
```

Data lives in `../data/` (`analyst.db`, `prices.parquet`); set `ANALYST_DB` to use another file.
