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


def check_feeds(conn: sqlite3.Connection | None = None) -> list[dict]:
    """Ping every feed (fail-soft) and report alive/dead + entry counts.

    The 'why am I not getting news' diagnostic: surfaces rotted/blocked feeds so
    they can be pruned from feeds.yaml. Network-bound — needs internet; in a
    firewalled env every feed reads as unreachable (that is itself the answer).
    """
    own = conn is None
    conn = conn or connect()
    try:
        sources = conn.execute(
            "SELECT * FROM sources WHERE feed IS NOT NULL AND feed != '' ORDER BY cluster, name"
        ).fetchall()
        out = []
        for src in sources:
            try:
                parsed = feedparser.parse(src["feed"])
                n = len(parsed.entries)
                ok = n > 0
                err = "" if ok else str(parsed.get("bozo_exception", "no entries"))[:70]
            except Exception as exc:  # noqa: BLE001 - a check must never crash
                n, ok, err = 0, False, str(exc)[:70]
            out.append({"name": src["name"], "cluster": src["cluster"],
                        "ok": ok, "entries": n, "error": err})
        return out
    finally:
        if own:
            conn.close()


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
