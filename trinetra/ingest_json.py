"""CISA KEV ingestion (JSON).

CISA killed ALL RSS in May 2025, so KEV (Known Exploited Vulnerabilities)
arrives as JSON, not a feed line.

INVARIANT: KEV items are PRE-CLASSIFIED here (processed=1, sector tagged
cyber_india directly). They do NOT go through keyword matching. Priority is a
fixed cyber-weight x recency, +2 if tied to a known ransomware campaign.
Running `enrich --force` will reprocess them and may drop the tag — re-run kev.
"""
from __future__ import annotations

import json
import sqlite3
import urllib.request
from datetime import datetime, timezone

from .config import load_sectors, now_ts
from .db import connect
from .enrich import recency_decay

KEV_URL = ("https://www.cisa.gov/sites/default/files/feeds/"
           "known_exploited_vulnerabilities.json")
KEV_SECTOR = "cyber_india"
RANSOMWARE_BONUS = 2.0

# Upsert on link: re-running `kev` RE-TAGS rows whose classification was wiped
# by `enrich --force` (invariant #4 promises "re-run kev" as the fix).
_INSERT = """
INSERT INTO articles
    (source, title, link, summary, published, published_ts, fetched_ts,
     country, cluster, reliability, processed, sectors, region,
     india_relevance, entities, priority)
VALUES (?,?,?,?,?,?,?,?,?,?,1,?,?,0,?,?)
ON CONFLICT(link) DO UPDATE SET
    processed=1, sectors=excluded.sectors, region=excluded.region,
    entities=excluded.entities, priority=excluded.priority,
    summary=excluded.summary
"""


def _date_ts(date_str: str | None) -> int | None:
    if not date_str:
        return None
    try:
        dt = datetime.strptime(date_str, "%Y-%m-%d").replace(tzinfo=timezone.utc)
        return int(dt.timestamp())
    except ValueError:
        return None


def _load_kev(file: str | None) -> dict:
    if file:
        with open(file, "r", encoding="utf-8") as fh:
            return json.load(fh)
    req = urllib.request.Request(KEV_URL, headers={"User-Agent": "trinetra/1.0"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def kev(file: str | None = None, limit: int | None = None) -> dict:
    """Ingest CISA KEV from URL (or a local --file copy). Returns a report."""
    data = _load_kev(file)
    vulns = data.get("vulnerabilities", [])
    if limit:
        vulns = vulns[:limit]

    cyber_weight = (load_sectors().get("sectors", {})
                    .get(KEV_SECTOR, {}).get("weight", 10))
    sectors_json = json.dumps([KEV_SECTOR])
    now = now_ts()

    conn = connect()
    try:
        existing = {r["link"] for r in conn.execute(
            "SELECT link FROM articles WHERE cluster = 'vuln-feed'")}
        added, retagged, ransom = 0, 0, 0
        for v in vulns:
            cve = v.get("cveID")
            if not cve:
                continue
            is_ransom = str(v.get("knownRansomwareCampaignUse", "")).lower() == "known"
            pub_ts = _date_ts(v.get("dateAdded"))
            priority = round(cyber_weight * recency_decay(pub_ts, now)
                             + (RANSOMWARE_BONUS if is_ransom else 0), 4)
            vendor = v.get("vendorProject", "")
            product = v.get("product", "")
            title = f"{cve} — {v.get('vulnerabilityName', product)}".strip(" —")
            link = f"https://nvd.nist.gov/vuln/detail/{cve}"
            ents = {"vuln": [cve]}
            if vendor:
                ents["org"] = [vendor]

            conn.execute(
                _INSERT,
                (f"CISA KEV ({vendor} {product})".strip(),
                 title, link, v.get("shortDescription", ""),
                 v.get("dateAdded"), pub_ts, now,
                 "US", "vuln-feed", "A", sectors_json, "world",
                 json.dumps(ents), priority),
            )
            if link in existing:
                retagged += 1
            else:
                added += 1
            if is_ransom:
                ransom += 1
        conn.commit()
        return {"total": len(vulns), "added": added,
                "retagged": retagged, "ransomware": ransom}
    finally:
        conn.close()
