"""'What changed' digest — deltas over lightweight snapshots (the "so what?" view).

Analysts work in deltas, not absolutes. Each run stores a small metrics snapshot;
`whats_changed` reports what moved vs the snapshot ~24h ago: which I&W indicators
NEWLY fired (or stopped), new events, fresh india-nexus IOCs, top new headlines,
and sector momentum. All computed from stored data — no fabricated judgment (INV #6).
"""
from __future__ import annotations

import json
import sqlite3

from . import analytics
from .config import now_ts, parse_since


def migrate(conn: sqlite3.Connection) -> None:
    conn.execute("""
        CREATE TABLE IF NOT EXISTS snapshots (
            id           INTEGER PRIMARY KEY,
            created_ts   INTEGER NOT NULL,
            firing       TEXT,                 -- JSON list of firing indicator ids
            n_articles   INTEGER,
            n_events     INTEGER,
            n_contested  INTEGER,
            n_india_iocs INTEGER
        )
    """)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_snap_ts ON snapshots(created_ts)")
    conn.commit()


def _has(conn: sqlite3.Connection, table: str) -> bool:
    return conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone() is not None


def _count(conn: sqlite3.Connection, sql: str, params=()) -> int:
    try:
        return conn.execute(sql, params).fetchone()[0]
    except sqlite3.OperationalError:
        return 0


def _metrics(conn: sqlite3.Connection) -> dict:
    firing = [i["id"] for i in analytics.firing_indicators(conn) if i["firing"]]
    return {
        "firing": firing,
        "n_articles": _count(conn, "SELECT COUNT(*) FROM articles WHERE processed=1"),
        "n_events": _count(conn, "SELECT COUNT(*) FROM events") if _has(conn, "events") else 0,
        "n_contested": _count(conn, "SELECT COUNT(*) FROM events WHERE divergence=1") if _has(conn, "events") else 0,
        "n_india_iocs": _count(conn, "SELECT COUNT(*) FROM iocs WHERE india_nexus=1") if _has(conn, "iocs") else 0,
    }


def snapshot(conn: sqlite3.Connection) -> dict:
    """Record the current metrics snapshot. Returns the metrics."""
    migrate(conn)
    m = _metrics(conn)
    conn.execute(
        "INSERT INTO snapshots (created_ts, firing, n_articles, n_events, n_contested, n_india_iocs) "
        "VALUES (?,?,?,?,?,?)",
        (now_ts(), json.dumps(m["firing"]), m["n_articles"], m["n_events"],
         m["n_contested"], m["n_india_iocs"]))
    conn.commit()
    return m


def _prior(conn: sqlite3.Connection, cutoff: int):
    """Most recent snapshot at/before `cutoff`; else the oldest snapshot (baseline)."""
    row = conn.execute(
        "SELECT * FROM snapshots WHERE created_ts <= ? ORDER BY created_ts DESC LIMIT 1",
        (cutoff,)).fetchone()
    if row is None:
        row = conn.execute("SELECT * FROM snapshots ORDER BY created_ts ASC LIMIT 1").fetchone()
    return row


def whats_changed(conn: sqlite3.Connection, lookback: str = "24h", *,
                  indicators=None, momentum=None) -> dict:
    """Deltas vs ~lookback ago: newly/stopped firing, new events/IOCs/headlines, momentum.

    `indicators` / `momentum` may be passed in (as web.collect already computes them)
    to avoid recomputing the keyword scan on every dashboard poll.
    """
    migrate(conn)
    lb = parse_since(lookback)
    cutoff = lb if lb is not None else (now_ts() - 86400)
    prior = _prior(conn, cutoff)

    inds_list = indicators if indicators is not None else analytics.firing_indicators(conn)
    inds = {i["id"]: i for i in inds_list}
    cur_firing = {i["id"] for i in inds_list if i.get("firing")}
    prior_firing = set(json.loads(prior["firing"] or "[]")) if prior else set()
    newly_firing = [inds[i]["name"] for i in sorted(cur_firing - prior_firing) if i in inds]
    stopped_firing = [inds[i]["name"] for i in sorted(prior_firing - cur_firing) if i in inds]

    new_events = []
    if _has(conn, "events"):
        for r in conn.execute(
                "SELECT id, title, size, divergence FROM events WHERE first_ts >= ? "
                "ORDER BY top_priority DESC LIMIT 10", (cutoff,)):
            new_events.append({"id": r["id"], "title": r["title"], "size": r["size"],
                               "divergence": bool(r["divergence"])})
    new_india_iocs = _count(conn,
        "SELECT COUNT(*) FROM iocs WHERE india_nexus=1 AND fetched_ts >= ?", (cutoff,)) if _has(conn, "iocs") else 0
    _raw = conn.execute(
        "SELECT title, link, priority, source FROM articles "
        "WHERE processed=1 AND published_ts >= ? ORDER BY priority DESC LIMIT 24", (cutoff,)).fetchall()
    new_articles = [{"title": r["title"], "link": r["link"],
                     "priority": round(r["priority"] or 0, 1), "source": r["source"]}
                    for r in analytics.dedupe_by_title(_raw)][:10]     # drop syndicated dupes
    mom = momentum if momentum is not None else analytics.momentum(conn)
    momentum_out = [m for m in mom if m.get("delta")][:6]

    cur = {
        "n_articles": _count(conn, "SELECT COUNT(*) FROM articles WHERE processed=1"),
        "n_events": _count(conn, "SELECT COUNT(*) FROM events") if _has(conn, "events") else 0,
        "n_india_iocs": _count(conn, "SELECT COUNT(*) FROM iocs WHERE india_nexus=1") if _has(conn, "iocs") else 0,
    }

    def d(key):
        return cur[key] - (prior[key] if prior else 0)

    return {
        "since": lookback, "baseline": prior is None,
        "newly_firing": newly_firing, "stopped_firing": stopped_firing,
        "new_events": new_events, "new_india_iocs": new_india_iocs,
        "new_articles": new_articles, "momentum": momentum_out,
        "deltas": {"articles": d("n_articles"), "events": d("n_events"),
                   "india_iocs": d("n_india_iocs")},
        "generated_ts": now_ts(),
    }
