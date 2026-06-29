"""Offline GeoIP — resolve an IP to a country. No API, no key, pure stdlib.

Uses a local IP-range→country CSV (free, CC-BY: sapics/ip-location-db, dbip).
Download once with `python trinetra.py geoip --fetch`; thereafter fully offline
(INV #7). Lookup is a binary search over the sorted ranges — instant even for
the 60k+ IOC table. Country-only (no ASN); enough to light up the map and the
india-nexus flag for the tens of thousands of bare-IP indicators.
"""
from __future__ import annotations

import bisect
import csv
import ipaddress
import sqlite3
import urllib.request
from pathlib import Path

from .config import ROOT, load_ioc

_UA = {"User-Agent": "trinetra/1.0"}
_DEFAULT_URL = ("https://raw.githubusercontent.com/sapics/ip-location-db/main/"
                "dbip-country/dbip-country-ipv4.csv")
_DEFAULT_CSV = "data/geoip-country-ipv4.csv"


def _cfg() -> dict:
    return (load_ioc().get("geoip") or {})


def _csv_path() -> Path:
    p = _cfg().get("country_csv", _DEFAULT_CSV)
    p = Path(p)
    return p if p.is_absolute() else (ROOT / p)


def _ip_to_int(s) -> int | None:
    s = str(s).strip()
    try:
        return int(ipaddress.IPv4Address(s))
    except (ipaddress.AddressValueError, ValueError):
        return int(s) if s.isdigit() else None


def fetch(url: str | None = None) -> Path:
    """Download the country DB to the configured path. Needs internet (once)."""
    url = url or _cfg().get("url") or _DEFAULT_URL
    dest = _csv_path()
    dest.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(url, headers=_UA)
    with urllib.request.urlopen(req, timeout=180) as r, open(dest, "wb") as f:
        f.write(r.read())
    return dest


def load(path: str | Path | None = None) -> dict | None:
    """Parse the CSV into sorted (starts, ends, ccs) for bisect. None if missing."""
    p = Path(path) if path else _csv_path()
    if not p.exists():
        return None
    starts: list = []
    ends: list = []
    ccs: list = []
    with open(p, "r", newline="", encoding="utf-8") as fh:
        for row in csv.reader(fh):
            if len(row) < 3:
                continue
            s, e = _ip_to_int(row[0]), _ip_to_int(row[1])
            if s is None or e is None:
                continue
            starts.append(s)
            ends.append(e)
            ccs.append((row[2] or "").strip().upper())
    if starts != sorted(starts):                       # the source is pre-sorted; be safe
        order = sorted(range(len(starts)), key=lambda i: starts[i])
        starts = [starts[i] for i in order]
        ends = [ends[i] for i in order]
        ccs = [ccs[i] for i in order]
    return {"starts": starts, "ends": ends, "ccs": ccs}


def lookup(ip, db: dict | None) -> str | None:
    """ISO2 country for an IP (str or int), or None. Binary search over ranges."""
    if not db:
        return None
    n = _ip_to_int(ip)
    if n is None:
        return None
    i = bisect.bisect_right(db["starts"], n) - 1
    if 0 <= i < len(db["starts"]) and db["starts"][i] <= n <= db["ends"][i]:
        return db["ccs"][i] or None
    return None


def backfill(conn: sqlite3.Connection, *, db: dict | None = None, limit: int | None = None) -> dict:
    """Geolocate IP indicators that lack a country; recompute india_nexus.

    Returns a report. {"error":...} if the DB file is missing (run --fetch first).
    """
    from . import ingest_ioc                              # local import: avoid any cycle
    db = db if db is not None else load()
    if db is None:
        return {"error": f"no geoip db at {_csv_path()} — run: python trinetra.py geoip --fetch"}
    ingest_ioc.migrate(conn)
    india_asns = ingest_ioc._india_asns()
    rows = conn.execute(
        "SELECT id, indicator, asn FROM iocs "
        "WHERE ioc_type='ip' AND (country IS NULL OR country='')"
    ).fetchall()
    geolocated = india = seen = 0
    for r in rows:
        if limit is not None and seen >= limit:
            break
        seen += 1
        cc = lookup(r["indicator"], db)
        if not cc:
            continue
        nexus = ingest_ioc.is_india_nexus(cc, r["asn"], india_asns)
        conn.execute("UPDATE iocs SET country=?, india_nexus=? WHERE id=?",
                     (cc, 1 if nexus else 0, r["id"]))
        geolocated += 1
        if nexus:
            india += 1
    conn.commit()
    return {"candidates": len(rows), "scanned": seen, "geolocated": geolocated, "india_nexus": india}
