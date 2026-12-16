"""Command line: python -m app.cli run | golden build | golden run | backtest | metrics"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys

from dotenv import load_dotenv

load_dotenv()

from app import db  # noqa: E402
from app.config import settings  # noqa: E402
from app.data import calendar  # noqa: E402


def _print(obj) -> None:
    print(json.dumps(obj, indent=2, default=str))


def cmd_run(args) -> int:
    from app.pipeline.run import make_llm, run_nightly

    s = settings()
    session = calendar.latest_completed_session()
    tickers = [t for t in (args.tickers or "").split(",") if t.strip()] or None
    if args.scheduled and not tickers:
        if not calendar.is_session(session):
            return 0
        prior = db.latest_run(date=session.isoformat(), status="done")
        if prior:
            print(f"session {session} already has run #{prior.id}; skipping")
            return 0
    llm = None if args.no_llm else make_llm(s)
    if llm is None:
        print(f"note: no {s.provider_name} credentials (or --no-llm); every brief will be a data card", file=sys.stderr)
    run_id = asyncio.run(run_nightly(llm=llm, tickers=tickers, session=session, settings=s))
    run = db.get_run(run_id)
    print("\n".join(run.log))
    print(f"\nrun #{run_id}: {run.status} — {run.n_briefs} briefs, {run.n_data_cards} data cards")
    return 0 if run.status == "done" else 1


def cmd_golden(args) -> int:
    from app.eval import golden

    if args.action == "build":
        print(f"golden set '{args.set}': {golden.build(args.set, args.n)} items")
        return 0
    from app.pipeline.run import make_llm

    s = settings()
    llm = make_llm(s)
    if llm is None:
        fix = "set GROQ_API_KEY" if s.provider == "groq" else "ant auth login   # or set ANTHROPIC_API_KEY"
        print(f"golden run needs {s.provider_name} credentials: {fix}", file=sys.stderr)
        return 2
    scores = asyncio.run(golden.run(args.set, llm, settings(), args.label))
    _print(scores)
    return 0 if scores["passed"] else 1


def cmd_backtest(args) -> int:
    from app.eval import theme_backtest

    _print(theme_backtest.run())
    return 0


def cmd_metrics(args) -> int:
    from app.metrics import success_metrics

    _print(success_metrics(settings(), args.days))
    return 0


def main(argv=None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    p = argparse.ArgumentParser(prog="python -m app.cli")
    sub = p.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("run", help="run the nightly pipeline for the latest completed NYSE session")
    r.add_argument("--tickers", help="comma-separated tickers; skips Select")
    r.add_argument("--no-llm", action="store_true", help="gather only; every brief is a data card")
    r.add_argument("--scheduled", action="store_true", help="skip if not a session or already run (for launchd)")
    r.set_defaults(fn=cmd_run)

    g = sub.add_parser("golden", help="build or run the golden set")
    g.add_argument("action", choices=["build", "run"])
    g.add_argument("--set", default="v1")
    g.add_argument("--n", type=int, default=50)
    g.add_argument("--label", default="")
    g.set_defaults(fn=cmd_golden)

    sub.add_parser("backtest", help="theme backtest vs equal-weight candidates").set_defaults(fn=cmd_backtest)
    m = sub.add_parser("metrics", help="print the success metrics")
    m.add_argument("--days", type=int, default=28)
    m.set_defaults(fn=cmd_metrics)

    args = p.parse_args(argv)
    db.init_db()
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
