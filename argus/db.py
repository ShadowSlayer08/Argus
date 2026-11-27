"""SQLite schema + connection + source sync.

One DB file (config.DB_PATH). `articles.link` is UNIQUE — that is the dedupe
key the whole ingest path relies on.
"""
from __future__ import annotations

import sqlite3

from .config import DB_PATH, load_feeds, now_ts

SCHEMA = """
CREATE TABLE IF NOT EXISTS sources (
    id          INTEGER PRIMARY KEY,
    name        TEXT UNIQUE NOT NULL,
    feed        TEXT,
    country     TEXT,
    cluster     TEXT,
    reliability TEXT
);

CREATE TABLE IF NOT EXISTS articles (
    id              INTEGER PRIMARY KEY,
    source_id       INTEGER REFERENCES sources(id),
    source          TEXT,
    title           TEXT NOT NULL,
    link            TEXT UNIQUE NOT NULL,
    summary         TEXT,
    published       TEXT,
    published_ts    INTEGER,
    fetched_ts      INTEGER,
    country         TEXT,
    cluster         TEXT,
    reliability     TEXT,
    processed       INTEGER NOT NULL DEFAULT 0,
    sectors         TEXT,    -- JSON list, multi-label
    region          TEXT,    -- india | world
    india_relevance INTEGER NOT NULL DEFAULT 0,
    entities        TEXT,    -- JSON dict {type: [names]}
    priority        REAL NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_articles_ts        ON articles(published_ts);
CREATE INDEX IF NOT EXISTS idx_articles_processed ON articles(processed);
CREATE INDEX IF NOT EXISTS idx_articles_priority  ON articles(priority);
"""


_LEGACY_DB = DB_PATH.with_name("trinetra.db")


def _adopt_legacy_db() -> None:
    """One-time migration (R5): adopt a pre-rename trinetra.db (+ WAL sidecars) as
    argus.db so existing data survives the TRINETRA -> ARGUS rename. No-op once
    argus.db exists or no legacy file is present."""
    if DB_PATH.exists() or not _LEGACY_DB.exists():
        return
    for suf in ("", "-wal", "-shm"):
        src = _LEGACY_DB.with_name(_LEGACY_DB.name + suf)
        if src.exists():
            src.rename(DB_PATH.with_name(DB_PATH.name + suf))
    print(f"[argus] adopted legacy trinetra.db -> {DB_PATH.name}")


def connect() -> sqlite3.Connection:
    _adopt_legacy_db()
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    # Concurrency (C1): the dashboard is a ThreadingHTTPServer and `serve --auto`
    # writes (ingest/ioc/geoip/alerts) while requests read. WAL lets readers and a
    # single writer coexist; busy_timeout waits on a held lock instead of raising
    # "database is locked". NOTE: journal_mode is a no-op on :memory: DBs (tests).
    conn.execute("PRAGMA busy_timeout = 5000")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA synchronous = NORMAL")
    return conn


def sync_sources(conn: sqlite3.Connection) -> int:
    """Upsert every source from feeds.yaml. Returns the source count."""
    sources = load_feeds().get("sources", [])
    for src in sources:
        conn.execute(
            """
            INSERT INTO sources (name, feed, country, cluster, reliability)
            VALUES (:name, :feed, :country, :cluster, :reliability)
            ON CONFLICT(name) DO UPDATE SET
                feed=excluded.feed, country=excluded.country,
                cluster=excluded.cluster, reliability=excluded.reliability
            """,
            {
                "name": src["name"],
                "feed": src.get("feed"),
                "country": src.get("country"),
                "cluster": src.get("cluster"),
                "reliability": src.get("reliability"),
            },
        )
    conn.commit()
    return len(sources)


def source_map(conn: sqlite3.Connection) -> dict[str, sqlite3.Row]:
    return {row["name"]: row for row in conn.execute("SELECT * FROM sources")}


def prune(conn: sqlite3.Connection, days: int = 90, vacuum: bool = True) -> dict:
    """Delete processed articles older than `days` (keep sources/config); optional VACUUM.

    article_vectors cascade-delete with their article (FK ON DELETE CASCADE, foreign_keys
    is ON via connect()). Events are denormalized — re-run `cluster` to rebuild them.
    Keeps the DB fast over months. Returns a small report.
    """
    cutoff = now_ts() - days * 86400
    before = conn.execute("SELECT COUNT(*) c FROM articles").fetchone()["c"]
    conn.execute("DELETE FROM articles WHERE published_ts IS NOT NULL AND published_ts < ?", (cutoff,))
    conn.commit()
    after = conn.execute("SELECT COUNT(*) c FROM articles").fetchone()["c"]
    if vacuum:
        conn.execute("VACUUM")
        conn.commit()
    return {"before": before, "after": after, "deleted": before - after, "days": days}


def init() -> int:
    """Create schema and sync sources. Returns source count."""
    conn = connect()
    try:
        conn.executescript(SCHEMA)
        conn.commit()
        return sync_sources(conn)
    finally:
        conn.close()
