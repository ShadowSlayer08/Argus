"""RSS ingestion via feedparser.

INVARIANT: a dead/broken feed must never crash ingestion. Every per-feed error
is caught, logged, and skipped. Dedupe is on articles.link (UNIQUE) via
INSERT OR IGNORE.
"""
from __future__ import annotations

import sqlite3

import feedparser

from .config import now_ts, struct_to_ts
from .db import connect
from .enrich import enrich

_INSERT = """
INSERT OR IGNORE INTO articles
    (source_id, source, title, link, summary, published, published_ts,
     fetched_ts, country, cluster, reliability, processed)
VALUES (?,?,?,?,?,?,?,?,?,?,?,0)
"""


def _entry_summary(entry) -> str:
    for key in ("summary", "description"):
        val = entry.get(key)
        if val:
            return val
    return ""


def ingest_source(conn: sqlite3.Connection, src: sqlite3.Row, limit: int | None) -> int:
    parsed = feedparser.parse(src["feed"])
    if parsed.bozo and not parsed.entries:
        raise RuntimeError(parsed.get("bozo_exception", "no entries / parse error"))

    entries = parsed.entries[:limit] if limit else parsed.entries
    added = 0
    fetched = now_ts()
    for entry in entries:
        link = entry.get("link")
        title = entry.get("title")
        if not link or not title:
            continue
        pub_struct = entry.get("published_parsed") or entry.get("updated_parsed")
        cur = conn.execute(
            _INSERT,
            (src["id"], src["name"], title, link, _entry_summary(entry),
             entry.get("published") or entry.get("updated"),
             struct_to_ts(pub_struct) or fetched, fetched,
             src["country"], src["cluster"], src["reliability"]),
        )
        added += cur.rowcount
    return added


def ingest(limit: int | None = None, do_enrich: bool = True) -> dict:
    """Pull every source that has a feed URL. Returns a small report dict."""
    conn = connect()
    try:
        sources = conn.execute(
            "SELECT * FROM sources WHERE feed IS NOT NULL AND feed != ''"
        ).fetchall()
        added, ok, dead = 0, 0, []
        for src in sources:
            try:
                n = ingest_source(conn, src, limit)
                conn.commit()
                added += n
                ok += 1
                print(f"  [ok]   {src['name']:<22} +{n}")
            except Exception as exc:  # noqa: BLE001 - dead feeds must not be fatal
                dead.append(src["name"])
                print(f"  [skip] {src['name']:<22} {exc}")
        report = {"added": added, "sources_ok": ok, "sources_dead": dead}

        if do_enrich:
            report["enriched"] = enrich(conn)
        return report
    finally:
        conn.close()
