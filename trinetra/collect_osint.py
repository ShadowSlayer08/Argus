"""OSINT collectors — news/media OSINT BEYOND RSS. Key-free APIs, fail-soft, local.

RSS misses a lot: global outlets, cyber/tech chatter, breaking stories our ~110
feeds don't carry. This layer pulls from OSINT APIs that need NO key:
  * Hacker News (Algolia) — cyber / tech / breach stories
  * GDELT DOC API         — global news-media monitor (thousands of outlets)

Each collector normalizes into the articles table (processed=0); `enrich` then
scores it for India like any other source. Config is data (config/osint.yaml).
Gov sources that block scraping (PIB/MEA/MoD/CERT-In) arrive as Google-News
site: proxy feeds in feeds.yaml instead — no scraper needed.

INV #3: every fetch is fail-soft (a 429/parse error skips that query, never
crashes). INV #7: nothing but the named public endpoints is contacted.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone

from .config import ROOT, load_osint, now_ts
from .db import connect
from .enrich import enrich

_UA = {"User-Agent": "Mozilla/5.0 trinetra-osint/1.0"}

_INSERT = """
INSERT OR IGNORE INTO articles
    (source, title, link, summary, published, published_ts, fetched_ts,
     country, cluster, reliability, processed)
VALUES (?,?,?,?,?,?,?,?,?,?,0)
"""


def _fetch_json(url: str):
    with urllib.request.urlopen(urllib.request.Request(url, headers=_UA), timeout=30) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


_CACHE = ROOT / ".trinetra-cache" / "osint"


def _cached_json(url: str, *, ttl: int = 1800, retries: int = 2):
    """Fetch JSON with an on-disk cache (TTL) + 429 backoff; serve stale on failure.

    For rate-limited APIs (GDELT 429s constantly). Fresh cache avoids the hit
    entirely; on a 429 we back off and retry, then fall back to stale cache so the
    firehose still lands. .trinetra-cache/ is gitignored.
    """
    try:
        _CACHE.mkdir(parents=True, exist_ok=True)
    except OSError:
        return _fetch_json(url)                         # can't cache → just fetch
    fp = _CACHE / (hashlib.sha1(url.encode("utf-8")).hexdigest()[:16] + ".json")
    if fp.exists() and (now_ts() - int(fp.stat().st_mtime)) < ttl:
        try:
            return json.loads(fp.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            pass
    last = None
    for i in range(retries + 1):
        try:
            data = _fetch_json(url)
            try:
                fp.write_text(json.dumps(data), encoding="utf-8")
            except OSError:
                pass
            return data
        except Exception as exc:  # noqa: BLE001
            last = exc
            if getattr(exc, "code", None) == 429 and i < retries:
                time.sleep(2 * (i + 1))
                continue
            break
    if fp.exists():                                     # stale beats nothing
        try:
            return json.loads(fp.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            pass
    raise last if last is not None else RuntimeError("fetch failed")


# --- collectors (each returns a list of normalized article dicts) -----------

def _from_hackernews(cfg: dict) -> list:
    rel = cfg.get("reliability", "C")
    out = []
    for q in cfg.get("queries", []):
        url = ("http://hn.algolia.com/api/v1/search_by_date?tags=story&hitsPerPage=40&query="
               + urllib.parse.quote(q))
        try:
            data = _fetch_json(url)
        except Exception:  # noqa: BLE001 - one bad query never kills the run
            continue
        for h in data.get("hits", []):
            title = h.get("title") or h.get("story_title")
            link = h.get("url") or (f"https://news.ycombinator.com/item?id={h.get('objectID')}"
                                    if h.get("objectID") else None)
            if not title or not link:
                continue
            out.append({"source": "Hacker News", "title": title, "link": link, "summary": "",
                        "published_ts": h.get("created_at_i"), "country": "INTL",
                        "cluster": "osint-hn", "reliability": rel})
    return out


def _gdelt_ts(s) -> int | None:
    try:
        return int(datetime.strptime(str(s), "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc).timestamp())
    except (ValueError, TypeError):
        return None


def _from_gdelt(cfg: dict) -> list:
    rel = cfg.get("reliability", "C")
    span = cfg.get("timespan", "3d")
    ttl = int(cfg.get("cache_ttl", 1800))
    out = []
    for q in cfg.get("queries", []):
        url = ("https://api.gdeltproject.org/api/v2/doc/doc?mode=artlist&format=json"
               "&maxrecords=50&sort=datedesc&timespan=" + urllib.parse.quote(str(span))
               + "&query=" + urllib.parse.quote(q))
        try:
            data = _cached_json(url, ttl=ttl)           # cache + 429 backoff + stale fallback
        except Exception:  # noqa: BLE001 - still failing → skip that query
            continue
        for a in (data.get("articles") or []):
            if not a.get("title") or not a.get("url"):
                continue
            out.append({"source": a.get("domain") or "GDELT", "title": a["title"], "link": a["url"],
                        "summary": "", "published_ts": _gdelt_ts(a.get("seendate")),
                        "country": None, "cluster": "osint-gdelt", "reliability": rel})
        time.sleep(0.5)                                 # gentle pacing between queries
    return out


def _gh_ts(s) -> int | None:
    try:
        return int(datetime.strptime(str(s), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp())
    except (ValueError, TypeError):
        return None


def _from_github(cfg: dict) -> list:
    """GitHub Security Advisories — reviewed CVEs (key-free REST API)."""
    rel = cfg.get("reliability", "B")
    per = int(cfg.get("per_page", 50))
    url = f"https://api.github.com/advisories?per_page={per}&type=reviewed&sort=published"
    try:
        data = _fetch_json(url)
    except Exception:  # noqa: BLE001
        return []
    if not isinstance(data, list):
        return []
    out = []
    for a in data:
        link = a.get("html_url")
        if not link:
            continue
        sev, cve, summ = a.get("severity"), a.get("cve_id"), (a.get("summary") or "")
        title = ((f"[{sev}] " if sev else "") + (f"{cve}: " if cve else "")
                 + (summ or a.get("ghsa_id") or "advisory"))
        out.append({"source": "GitHub Advisory", "title": title[:300], "link": link,
                    "summary": summ, "published_ts": _gh_ts(a.get("published_at")),
                    "country": "INTL", "cluster": "osint-github", "reliability": rel})
    return out


_COLLECTORS = {"hackernews": _from_hackernews, "gdelt": _from_gdelt, "github": _from_github}


def _insert(conn: sqlite3.Connection, rows: list, now: int) -> int:
    added = 0
    for r in rows:
        cur = conn.execute(_INSERT, (
            r["source"], r["title"], r["link"], r.get("summary", ""), None,
            r.get("published_ts") or now, now, r.get("country"),
            r["cluster"], r.get("reliability", "C")))
        added += cur.rowcount
    return added


def collect_osint(source: str = "all", *, conn: sqlite3.Connection | None = None,
                  do_enrich: bool = True) -> dict:
    """Run OSINT collector(s), insert (dedupe on link), then enrich. Report dict."""
    cfg = load_osint()
    own = conn is None
    conn = conn or connect()
    try:
        now = now_ts()
        per, added = {}, 0
        sources = list(_COLLECTORS) if source == "all" else [source]
        for s in sources:
            fn, scfg = _COLLECTORS.get(s), cfg.get(s)
            if not fn or not scfg:
                continue
            rows = fn(scfg)
            a = _insert(conn, rows, now)
            conn.commit()
            per[s] = {"fetched": len(rows), "added": a}
            added += a
        report = {"added": added, "by_source": per}
        if do_enrich and added:
            report["enriched"] = enrich(conn)
        return report
    finally:
        if own:
            conn.close()
