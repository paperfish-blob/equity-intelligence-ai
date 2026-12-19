"""SQLite store. One connection per call keeps it safe across FastAPI worker threads."""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator, Optional

from app.config import db_path
from app.models import Brief, Candidate, Evidence, RunSummary

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  date TEXT NOT NULL,
  status TEXT NOT NULL,
  started_at TEXT NOT NULL,
  finished_at TEXT,
  presets TEXT NOT NULL DEFAULT '[]',
  error TEXT,
  log TEXT NOT NULL DEFAULT '[]',
  usage TEXT NOT NULL DEFAULT '{}',
  selection TEXT                     -- how the stocks were picked (JSON), from select.py
);
CREATE TABLE IF NOT EXISTS candidates (
  run_id INTEGER NOT NULL REFERENCES runs(id),
  ticker TEXT NOT NULL,
  rank INTEGER NOT NULL,
  data TEXT NOT NULL,
  PRIMARY KEY (run_id, ticker)
);
CREATE TABLE IF NOT EXISTS evidence (
  run_id INTEGER NOT NULL REFERENCES runs(id),
  ticker TEXT,                       -- NULL = market / theme evidence shared by the run
  source_id TEXT NOT NULL,
  data TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS evidence_run_ticker ON evidence(run_id, ticker);
CREATE TABLE IF NOT EXISTS briefs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  run_id INTEGER NOT NULL REFERENCES runs(id),
  ticker TEXT NOT NULL,
  date TEXT NOT NULL,
  mode TEXT NOT NULL,
  status TEXT NOT NULL,
  theme_suggested TEXT,
  theme_final TEXT,
  negative INTEGER NOT NULL DEFAULT 0,  -- rejected briefs kept as negative eval examples
  draft TEXT NOT NULL,                  -- the brief as produced by the pipeline
  final TEXT,                           -- the brief after review
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  UNIQUE (run_id, ticker)
);
CREATE INDEX IF NOT EXISTS briefs_date ON briefs(date);
CREATE TABLE IF NOT EXISTS reviews (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  brief_id INTEGER NOT NULL REFERENCES briefs(id),
  action TEXT NOT NULL,
  edited_chars INTEGER NOT NULL DEFAULT 0,
  seconds_open INTEGER NOT NULL DEFAULT 0,
  diff TEXT NOT NULL DEFAULT '{}',
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS block_flags (   -- "this block looks wrong"; a record only, it never unblocks
  brief_id INTEGER NOT NULL REFERENCES briefs(id),
  claim_id TEXT NOT NULL,
  created_at TEXT NOT NULL,
  PRIMARY KEY (brief_id, claim_id)
);
CREATE TABLE IF NOT EXISTS golden_items (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  set_name TEXT NOT NULL,
  run_id INTEGER NOT NULL,
  ticker TEXT NOT NULL,
  date TEXT NOT NULL,
  UNIQUE (set_name, run_id, ticker)
);
CREATE TABLE IF NOT EXISTS eval_runs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  kind TEXT NOT NULL,                 -- golden | backtest
  label TEXT,
  prompt_version TEXT,
  model TEXT,
  scores TEXT NOT NULL,
  created_at TEXT NOT NULL
);
"""


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


@contextmanager
def connect(path: Optional[Path] = None) -> Iterator[sqlite3.Connection]:
    p = path or db_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(p, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


# Columns added after the first release, for databases made before them.
_ADDED = {"runs": {"selection": "TEXT"}}


def init_db(path: Optional[Path] = None) -> None:
    with connect(path) as c:
        c.executescript(SCHEMA)
        for table, cols in _ADDED.items():
            have = {r["name"] for r in c.execute(f"PRAGMA table_info({table})")}
            for col, typ in cols.items():
                if col not in have:
                    c.execute(f"ALTER TABLE {table} ADD COLUMN {col} {typ}")


# ── runs ────────────────────────────────────────────────────────────────────────

def create_run(date: str, presets: list[str]) -> int:
    with connect() as c:
        cur = c.execute(
            "INSERT INTO runs (date, status, started_at, presets) VALUES (?, 'running', ?, ?)",
            (date, now_iso(), json.dumps(presets)),
        )
        return int(cur.lastrowid)


def append_run_log(run_id: int, line: str) -> None:
    with connect() as c:
        row = c.execute("SELECT log FROM runs WHERE id = ?", (run_id,)).fetchone()
        log = json.loads(row["log"]) if row else []
        log.append(f"{now_iso()[11:19]}Z {line}")
        c.execute("UPDATE runs SET log = ? WHERE id = ?", (json.dumps(log), run_id))


def finish_run(run_id: int, status: str, error: Optional[str] = None, usage: Optional[dict] = None) -> None:
    with connect() as c:
        c.execute(
            "UPDATE runs SET status = ?, finished_at = ?, error = ?, usage = ? WHERE id = ?",
            (status, now_iso(), error, json.dumps(usage or {}), run_id),
        )


def save_selection(run_id: int, selection: dict) -> None:
    with connect() as c:
        c.execute("UPDATE runs SET selection = ? WHERE id = ?", (json.dumps(selection), run_id))


def get_selection(run_id: int) -> Optional[dict]:
    with connect() as c:
        row = c.execute("SELECT selection FROM runs WHERE id = ?", (run_id,)).fetchone()
        return json.loads(row["selection"]) if row and row["selection"] else None


def _run_summary(c: sqlite3.Connection, row: sqlite3.Row) -> RunSummary:
    counts = c.execute(
        "SELECT COUNT(*) n, SUM(mode = 'data_card') dc FROM briefs WHERE run_id = ?", (row["id"],)
    ).fetchone()
    n_cand = c.execute("SELECT COUNT(*) FROM candidates WHERE run_id = ?", (row["id"],)).fetchone()[0]
    return RunSummary(
        id=row["id"], date=row["date"], status=row["status"], started_at=row["started_at"],
        finished_at=row["finished_at"], presets=json.loads(row["presets"]), n_candidates=n_cand,
        n_briefs=counts["n"] or 0, n_data_cards=counts["dc"] or 0, error=row["error"],
        log=json.loads(row["log"]),
    )


def get_run(run_id: int) -> Optional[RunSummary]:
    with connect() as c:
        row = c.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
        return _run_summary(c, row) if row else None


def list_runs(limit: int = 30) -> list[RunSummary]:
    with connect() as c:
        rows = c.execute("SELECT * FROM runs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [_run_summary(c, r) for r in rows]


def latest_run(date: Optional[str] = None, status: Optional[str] = None) -> Optional[RunSummary]:
    q, args = "SELECT * FROM runs WHERE 1=1", []
    if date:
        q, args = q + " AND date = ?", args + [date]
    if status:
        q, args = q + " AND status = ?", args + [status]
    with connect() as c:
        row = c.execute(q + " ORDER BY id DESC LIMIT 1", args).fetchone()
        return _run_summary(c, row) if row else None


# ── candidates & evidence ───────────────────────────────────────────────────────

def save_candidates(run_id: int, cands: list[Candidate]) -> None:
    with connect() as c:
        c.executemany(
            "INSERT OR REPLACE INTO candidates (run_id, ticker, rank, data) VALUES (?, ?, ?, ?)",
            [(run_id, x.ticker, x.rank, x.model_dump_json()) for x in cands],
        )


def get_candidates(run_id: int) -> list[Candidate]:
    with connect() as c:
        rows = c.execute("SELECT data FROM candidates WHERE run_id = ? ORDER BY rank", (run_id,)).fetchall()
        return [Candidate.model_validate_json(r["data"]) for r in rows]


def save_evidence(run_id: int, items: list[Evidence]) -> None:
    with connect() as c:
        c.executemany(
            "INSERT INTO evidence (run_id, ticker, source_id, data) VALUES (?, ?, ?, ?)",
            [(run_id, e.ticker, e.source_id, e.model_dump_json()) for e in items],
        )


def get_evidence(run_id: int, ticker: Optional[str], include_shared: bool = True) -> list[Evidence]:
    """A ticker's evidence pack; with include_shared, plus the run's market/theme rows."""
    with connect() as c:
        if ticker is None:
            rows = c.execute("SELECT data FROM evidence WHERE run_id = ? AND ticker IS NULL", (run_id,))
        elif include_shared:
            rows = c.execute(
                "SELECT data FROM evidence WHERE run_id = ? AND (ticker = ? OR ticker IS NULL)", (run_id, ticker)
            )
        else:
            rows = c.execute("SELECT data FROM evidence WHERE run_id = ? AND ticker = ?", (run_id, ticker))
        return [Evidence.model_validate_json(r["data"]) for r in rows.fetchall()]


# ── briefs & reviews ────────────────────────────────────────────────────────────

def _brief_from_row(row: sqlite3.Row) -> Brief:
    b = Brief.model_validate_json(row["final"] or row["draft"])
    b.id, b.status, b.theme_final = row["id"], row["status"], row["theme_final"]
    b.created_at, b.updated_at = row["created_at"], row["updated_at"]
    return b


def save_brief(b: Brief) -> int:
    ts = now_iso()
    with connect() as c:
        cur = c.execute(
            """INSERT INTO briefs (run_id, ticker, date, mode, status, theme_suggested, draft, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT (run_id, ticker) DO UPDATE SET
                 mode = excluded.mode, status = excluded.status, theme_suggested = excluded.theme_suggested,
                 draft = excluded.draft, final = NULL, updated_at = excluded.updated_at""",
            (b.run_id, b.ticker, b.date, b.mode, b.status, b.theme_suggested, b.model_dump_json(), ts, ts),
        )
        row = c.execute("SELECT id FROM briefs WHERE run_id = ? AND ticker = ?", (b.run_id, b.ticker)).fetchone()
        return int(row["id"] if row else cur.lastrowid)


def get_brief(brief_id: int) -> Optional[Brief]:
    with connect() as c:
        row = c.execute("SELECT * FROM briefs WHERE id = ?", (brief_id,)).fetchone()
        return _brief_from_row(row) if row else None


def get_draft(brief_id: int) -> Optional[Brief]:
    """The brief exactly as the pipeline produced it, before any review."""
    with connect() as c:
        row = c.execute("SELECT draft FROM briefs WHERE id = ?", (brief_id,)).fetchone()
        return Brief.model_validate_json(row["draft"]) if row else None


def list_briefs(
    date: Optional[str] = None, run_id: Optional[int] = None, ticker: Optional[str] = None,
    theme: Optional[str] = None, statuses: Optional[list[str]] = None,
    since: Optional[str] = None, limit: int = 500,
) -> list[Brief]:
    q, args = "SELECT * FROM briefs WHERE 1=1", []
    for cond, val in (("date = ?", date), ("run_id = ?", run_id), ("ticker = ?", ticker), ("date >= ?", since)):
        if val is not None:
            q, args = q + f" AND {cond}", args + [val]
    if theme:
        q, args = q + " AND COALESCE(theme_final, theme_suggested) = ?", args + [theme]
    if statuses:
        q += f" AND status IN ({','.join('?' * len(statuses))})"
        args += statuses
    q += " ORDER BY date DESC, id ASC LIMIT ?"
    args.append(limit)
    with connect() as c:
        return [_brief_from_row(r) for r in c.execute(q, args).fetchall()]


def save_review(brief: Brief, action: str, edited_chars: int, seconds_open: int, diff: dict) -> None:
    ts = now_iso()
    with connect() as c:
        c.execute(
            "INSERT INTO reviews (brief_id, action, edited_chars, seconds_open, diff, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (brief.id, action, edited_chars, seconds_open, json.dumps(diff), ts),
        )
        c.execute(
            "UPDATE briefs SET status = ?, theme_final = ?, final = ?, negative = ?, updated_at = ? WHERE id = ?",
            (brief.status, brief.theme_final, brief.model_dump_json(), int(brief.status == "rejected"), ts, brief.id),
        )


def list_reviews(since: Optional[str] = None) -> list[sqlite3.Row]:
    q = """SELECT r.*, b.date AS brief_date, b.run_id FROM reviews r JOIN briefs b ON b.id = r.brief_id"""
    args: list = []
    if since:
        q, args = q + " WHERE b.date >= ?", [since]
    with connect() as c:
        return c.execute(q + " ORDER BY r.id", args).fetchall()


def set_block_flag(brief_id: int, claim_id: str, on: bool) -> None:
    with connect() as c:
        if on:
            c.execute("INSERT OR IGNORE INTO block_flags (brief_id, claim_id, created_at) VALUES (?, ?, ?)",
                      (brief_id, claim_id, now_iso()))
        else:
            c.execute("DELETE FROM block_flags WHERE brief_id = ? AND claim_id = ?", (brief_id, claim_id))


def get_block_flags(brief_id: int) -> list[str]:
    with connect() as c:
        rows = c.execute("SELECT claim_id FROM block_flags WHERE brief_id = ? ORDER BY claim_id", (brief_id,))
        return [r["claim_id"] for r in rows.fetchall()]


# ── eval ────────────────────────────────────────────────────────────────────────

def save_eval_run(kind: str, scores: dict, label: str = "", prompt_version: str = "", model: str = "") -> int:
    with connect() as c:
        cur = c.execute(
            "INSERT INTO eval_runs (kind, label, prompt_version, model, scores, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (kind, label, prompt_version, model, json.dumps(scores), now_iso()),
        )
        return int(cur.lastrowid)


def list_eval_runs(kind: Optional[str] = None, limit: int = 20) -> list[dict]:
    q, args = "SELECT * FROM eval_runs", []
    if kind:
        q, args = q + " WHERE kind = ?", [kind]
    with connect() as c:
        rows = c.execute(q + " ORDER BY id DESC LIMIT ?", args + [limit]).fetchall()
        return [dict(r) | {"scores": json.loads(r["scores"])} for r in rows]


def save_golden_items(set_name: str, items: list[tuple[int, str, str]]) -> int:
    with connect() as c:
        c.executemany(
            "INSERT OR IGNORE INTO golden_items (set_name, run_id, ticker, date) VALUES (?, ?, ?, ?)",
            [(set_name, r, t, d) for r, t, d in items],
        )
        return c.execute("SELECT COUNT(*) FROM golden_items WHERE set_name = ?", (set_name,)).fetchone()[0]


def get_golden_items(set_name: str) -> list[sqlite3.Row]:
    with connect() as c:
        return c.execute("SELECT * FROM golden_items WHERE set_name = ? ORDER BY id", (set_name,)).fetchall()
