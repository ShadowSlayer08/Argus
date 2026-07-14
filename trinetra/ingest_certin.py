"""CERT-In advisory scraper — India's national CERT (no RSS).

CERT-In (cert-in.org.in) publishes no RSS, so advisories are scraped from the
HTML listing with the stdlib html.parser (no bs4 dep, per the minimal-deps rule).
Items are PRE-CLASSIFIED like KEV (processed=1, sector cyber_india, region india,
official-source reliability A, cluster 'cert-in'); they do NOT go through keyword
matching (INV #4/#5). Upsert on link so a re-run re-tags rows a forced re-enrich
may have wiped.

Fail-soft (INV #3): any fetch/parse/insert error logs and degrades to a zero
report — it never crashes ingestion. Offline-testable via --file.

NOTE: cert-in.org.in is firewalled in some environments and its markup changes;
the extractor keys on the STABLE advisory-ID pattern (CIVN/CIAD-YYYY-NNNN) rather
than brittle CSS selectors, and should be re-verified against the live page.
"""
from __future__ import annotations

import json
import re
import sqlite3
import urllib.parse
import urllib.request
from html.parser import HTMLParser

from .config import load_sectors, now_ts
from .db import connect
from .enrich import recency_decay

CERTIN_URL = "https://www.cert-in.org.in/"
CERTIN_SECTOR = "cyber_india"
# CIVN = Vulnerability Note, CIAD = Advisory. e.g. CIVN-2026-0123 / CIAD-2026-0007
_ADVISORY_ID = re.compile(r"CI(?:VN|AD)-\d{4}-\d{3,5}", re.I)

_INSERT = """
INSERT INTO articles
    (source, title, link, summary, published, published_ts, fetched_ts,
     country, cluster, reliability, processed, sectors, region,
     india_relevance, entities, priority)
VALUES (?,?,?,?,?,?,?,?,?,?,1,?,?,1,?,?)
ON CONFLICT(link) DO UPDATE SET
    processed=1, sectors=excluded.sectors, region=excluded.region,
    entities=excluded.entities, priority=excluded.priority, title=excluded.title
"""


class _AdvisoryParser(HTMLParser):
    """Collect (href, link-text) for every <a>; the extractor filters by ID pattern."""

    def __init__(self):
        super().__init__()
        self.links: list = []
        self._href = None
        self._buf: list = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self._href = dict(attrs).get("href", "")
            self._buf = []

    def handle_data(self, data):
        if self._href is not None:
            self._buf.append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self._href is not None:
            self.links.append((self._href, " ".join("".join(self._buf).split())))
            self._href = None


def extract(html_text: str, base_url: str = CERTIN_URL) -> list:
    """Pull unique CERT-In advisories ({id, title, link}) from a listing page."""
    p = _AdvisoryParser()
    try:
        p.feed(html_text or "")
    except Exception:                       # noqa: BLE001 - a malformed page must not raise
        pass
    out, seen = [], set()
    for href, text in p.links:
        m = _ADVISORY_ID.search(text) or _ADVISORY_ID.search(href or "")
        if not m:
            continue
        aid = m.group(0).upper()
        if aid in seen:
            continue
        seen.add(aid)
        link = urllib.parse.urljoin(base_url, href) if href else base_url
        title = (text or "").strip() or aid
        if aid not in title.upper():
            title = f"{aid} — {title}"
        out.append({"id": aid, "title": title[:400], "link": link})
    return out


def _fetch(url: str, timeout: int = 25) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "trinetra/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", "replace")


def certin(file: str | None = None, *, conn=None, url: str = CERTIN_URL,
           limit: int | None = None) -> dict:
    """Scrape CERT-In advisories into pre-classified cyber/india articles. Fail-soft.

    Pass conn to reuse a connection (tests); otherwise opens/closes its own."""
    try:
        html_text = (open(file, encoding="utf-8").read() if file else _fetch(url))
    except Exception as exc:                # noqa: BLE001 - fail-soft (INV #3)
        print(f"[certin] fetch failed: {exc}")
        return {"found": 0, "added": 0, "retagged": 0, "error": str(exc)}

    items = extract(html_text, base_url=url)
    if limit:
        items = items[:limit]
    weight = load_sectors().get("sectors", {}).get(CERTIN_SECTOR, {}).get("weight", 10)
    sectors_json = json.dumps([CERTIN_SECTOR])
    now = now_ts()
    priority = round(weight * recency_decay(now, now), 4)   # fresh scrape -> full cyber weight

    own = conn is None
    if own:
        conn = connect()
    try:
        existing = {r["link"] for r in conn.execute(
            "SELECT link FROM articles WHERE cluster='cert-in'")}
        added = retagged = 0
        for it in items:
            try:
                conn.execute(_INSERT, (
                    "CERT-In", it["title"], it["link"], "", "", now, now,
                    "IN", "cert-in", "A", sectors_json, "india",
                    json.dumps({"vuln": [it["id"]]}), priority))
            except sqlite3.Error as exc:
                print(f"[certin] insert skipped {it['id']}: {exc}")
                continue
            if it["link"] in existing:
                retagged += 1
            else:
                added += 1
        conn.commit()
        return {"found": len(items), "added": added, "retagged": retagged}
    finally:
        if own:
            conn.close()
