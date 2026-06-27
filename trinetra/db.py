"""SQLite schema + connection + source sync.

One DB file (config.DB_PATH). `articles.link` is UNIQUE — that is the dedupe
key the whole ingest path relies on.
"""
from __future__ import annotations

import sqlite3

from .config import DB_PATH, load_feeds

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


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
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


def init() -> int:
    """Create schema and sync sources. Returns source count."""
    conn = connect()
    try:
        conn.executescript(SCHEMA)
        conn.commit()
        return sync_sources(conn)
    finally:
        conn.close()
