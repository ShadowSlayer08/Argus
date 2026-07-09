"""Observable analytics — NO fabricated judgments.

INVARIANT #6: v1 only surfaces things that are *computable* from the data:
which articles rank, how widely a story is covered (bias spread), momentum
deltas, and which I&W indicators are firing. The estimative judgment ("it is
LIKELY that…") is the LLM layer's job, not this module's.
"""
from __future__ import annotations

import json
import re
import sqlite3

from .config import load_indicators, now_ts, parse_since
from .enrich import match_term

_TITLE_NORM = re.compile(r"[^a-z0-9]+")


def dedupe_by_title(rows):
    """Drop repeat headlines (same normalized title), keeping the FIRST occurrence.

    Callers pass priority-ordered rows, so the kept copy is the highest-priority /
    best-graded instance. Cross-feed declutter — 110 feeds (wires + aggregators +
    mainstream) republish the same headline. Event clustering handles *near*-dupes;
    this handles verbatim ones cheaply, at request time.
    """
    seen, out = set(), []
    for r in rows:
        key = _TITLE_NORM.sub(" ", (r["title"] or "").lower()).strip()
        if key and key in seen:
            continue
        if key:
            seen.add(key)
        out.append(r)
    return out


def _filters(since=None, sector=None, country=None, region=None):
    """Build a WHERE clause + params shared by the query helpers."""
    clauses, params = ["processed = 1"], []
    cutoff = parse_since(since)
    if cutoff is not None:
        clauses.append("published_ts >= ?")
        params.append(cutoff)
    if sector:
        clauses.append("sectors LIKE ?")
        params.append(f'%"{sector}"%')
    if country:
        clauses.append("country = ?")
        params.append(country)
    if region and region != "both":
        clauses.append("region = ?")
        params.append(region)
    return " AND ".join(clauses), params


def top_articles(conn, since="7d", sector=None, country=None, region=None, top=20):
    where, params = _filters(since, sector, country, region)
    return conn.execute(
        f"SELECT * FROM articles WHERE {where} "
        f"ORDER BY priority DESC, published_ts DESC LIMIT ?",
        (*params, top),
    ).fetchall()


def daily_volume(conn, days=14):
    """Articles per UTC day for the last `days` days -> [{n, india}] oldest→newest.

    Time-series for the trend sparklines (computed from published_ts; available
    immediately, unlike the snapshot series which accumulates over time).
    """
    today = now_ts() // 86400
    start_day = today - days + 1
    rows = conn.execute(
        "SELECT published_ts, region FROM articles WHERE processed=1 AND published_ts >= ?",
        (start_day * 86400,)).fetchall()
    buckets = {d: [0, 0] for d in range(start_day, today + 1)}
    for r in rows:
        d = (r["published_ts"] or 0) // 86400
        if d in buckets:
            buckets[d][0] += 1
            if r["region"] == "india":
                buckets[d][1] += 1
    return [{"n": buckets[d][0], "india": buckets[d][1]} for d in range(start_day, today + 1)]


def source_health(conn, days=7):
    """Which RSS feeds have produced items lately — instant (no network ping).

    A feed with 0 items in the window is 'quiet' (rotted, blocked, or just no news);
    the live liveness probe is `sources --check`. Returns a compact summary.
    """
    cutoff = now_ts() - days * 86400
    rows = conn.execute(
        "SELECT s.name, s.cluster, COUNT(a.id) n "
        "FROM sources s LEFT JOIN articles a ON a.source = s.name AND a.fetched_ts >= ? "
        "WHERE s.feed IS NOT NULL AND s.feed != '' "
        "GROUP BY s.id ORDER BY n ASC, s.name", (cutoff,)).fetchall()
    quiet = [{"name": r["name"], "cluster": r["cluster"]} for r in rows if r["n"] == 0]
    return {"total": len(rows), "producing": sum(1 for r in rows if r["n"] > 0),
            "quiet": quiet[:20], "quiet_count": len(quiet), "days": days}


def coverage_spread(conn, since="7d", sector=None, country=None, region=None):
    """How many articles each cluster contributes — the bias coverage-spread view.

    A story carried by many clusters (in-left, in-right, state-china, …) reads
    differently than one only state media touches. Grouping is by the free-form
    `cluster` string — no enum, per invariant #2.
    """
    where, params = _filters(since, sector, country, region)
    return conn.execute(
        f"SELECT cluster, COUNT(*) AS n FROM articles WHERE {where} "
        f"GROUP BY cluster ORDER BY n DESC",
        params,
    ).fetchall()


def momentum(conn, window_hours=48, sector=None, country=None, region=None):
    """Per-sector deltas: count in the last window vs the window before it."""
    now = now_ts()
    cur_cut = now - window_hours * 3600
    prev_cut = now - 2 * window_hours * 3600
    where, params = _filters(None, sector, country, region)
    rows = conn.execute(
        f"SELECT sectors, published_ts FROM articles "
        f"WHERE {where} AND published_ts >= ?",
        (*params, prev_cut),
    ).fetchall()

    current, previous = {}, {}
    for row in rows:
        bucket = current if row["published_ts"] >= cur_cut else previous
        for sec in json.loads(row["sectors"] or "[]"):
            bucket[sec] = bucket.get(sec, 0) + 1

    out = []
    for sec in set(current) | set(previous):
        cur_n, prev_n = current.get(sec, 0), previous.get(sec, 0)
        out.append({"sector": sec, "current": cur_n, "previous": prev_n,
                    "delta": cur_n - prev_n})
    out.sort(key=lambda d: (d["delta"], d["current"]), reverse=True)
    return out


def firing_indicators(conn, country=None, region=None):
    """Count article hits per I&W indicator inside its window; flag firing ones.

    An indicator FIRES when hits in the rolling window cross its threshold. We
    report the count and the firing flag — we do NOT write the forecast.
    """
    cfg = load_indicators()
    window_h = cfg.get("window_hours", 168)
    cutoff = now_ts() - window_h * 3600

    where, params = _filters(None, None, country, region)
    rows = conn.execute(
        f"SELECT title, summary, sectors FROM articles "
        f"WHERE {where} AND published_ts >= ?",
        (*params, cutoff),
    ).fetchall()
    blobs = [(f"{r['title']} {r['summary'] or ''}".lower(), r["sectors"] or "[]")
             for r in rows]

    results = []
    for ind in cfg.get("indicators", []):
        keywords = ind.get("keywords", [])
        sector = ind.get("sector")
        hits = 0
        for text_l, sectors_json in blobs:
            if sector and f'"{sector}"' not in sectors_json:
                continue
            if any(match_term(text_l, kw) for kw in keywords):
                hits += 1
        threshold = ind.get("threshold", 1)
        results.append({
            "id": ind.get("id"), "name": ind.get("name"), "sector": sector,
            "hits": hits, "threshold": threshold, "firing": hits >= threshold,
        })
    results.sort(key=lambda d: (d["firing"], d["hits"]), reverse=True)
    return results
