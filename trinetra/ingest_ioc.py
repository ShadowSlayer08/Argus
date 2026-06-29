"""IOC / threat-infrastructure ingestion (Backlog #4).

Pulls key-free abuse.ch feeds (Feodo Tracker, ThreatFox, URLhaus) as bulk JSON
into a local `iocs` table, normalises three different feed shapes to one record,
and flags indicators sitting on Indian networks (geo IN or an ASN in the
config/ioc.yaml gazetteer).

HONEST FRAMING (INV #6): these feeds say where malicious infrastructure is
HOSTED + its malware family. They do NOT name victims. So we surface
"infrastructure by country / ASN / malware" and "indicators on Indian networks"
as COUNTS with provenance (source + timestamp) — never a fabricated
"India is under attack by X" claim.

OFFLINE (INV #3/#7): every feed has a `--file` path (like `kev`), so the
pipeline is exercisable with a local JSON copy in a firewalled env; a dead/uns-
reachable feed raises a clean error the CLI turns into a hint, it never half-
writes. Pure stdlib (urllib/json) — no new deps.
"""
from __future__ import annotations

import json
import re
import sqlite3
import urllib.request
from datetime import datetime, timezone

from .config import load_ioc, now_ts, parse_since
from .db import connect

_UA = {"User-Agent": "trinetra/1.0"}


# --- migration (additive + idempotent; mirrors cluster/enrich_llm.migrate) ---

def migrate(conn: sqlite3.Connection) -> None:
    conn.execute("""
        CREATE TABLE IF NOT EXISTS iocs (
            id            INTEGER PRIMARY KEY,
            indicator     TEXT NOT NULL,
            ioc_type      TEXT NOT NULL,        -- ip | domain | url | md5 | sha256 | ...
            threat        TEXT,                 -- malware family / threat label
            source        TEXT NOT NULL,        -- feodo | threatfox | urlhaus
            reliability   TEXT,                 -- Admiralty grade of the feed
            country       TEXT,                 -- ISO2 of hosting infra (feed-provided)
            asn           INTEGER,              -- hosting AS number (feed-provided)
            as_name       TEXT,
            india_nexus   INTEGER NOT NULL DEFAULT 0,   -- geo IN or ASN in gazetteer
            confidence    INTEGER,              -- feed confidence 0-100 (threatfox)
            first_seen_ts INTEGER,
            last_seen_ts  INTEGER,
            fetched_ts    INTEGER NOT NULL,
            tags          TEXT,                 -- JSON list
            UNIQUE(indicator, ioc_type, source)
        )
    """)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_iocs_country ON iocs(country)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_iocs_asn     ON iocs(asn)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_iocs_india   ON iocs(india_nexus)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_iocs_last    ON iocs(last_seen_ts)")
    conn.commit()


_UPSERT = """
INSERT INTO iocs
    (indicator, ioc_type, threat, source, reliability, country, asn, as_name,
     india_nexus, confidence, first_seen_ts, last_seen_ts, fetched_ts, tags)
VALUES
    (:indicator,:ioc_type,:threat,:source,:reliability,:country,:asn,:as_name,
     :india_nexus,:confidence,:first_seen_ts,:last_seen_ts,:fetched_ts,:tags)
ON CONFLICT(indicator, ioc_type, source) DO UPDATE SET
    threat=excluded.threat, reliability=excluded.reliability,
    country=excluded.country, asn=excluded.asn, as_name=excluded.as_name,
    india_nexus=excluded.india_nexus, confidence=excluded.confidence,
    last_seen_ts=excluded.last_seen_ts, fetched_ts=excluded.fetched_ts,
    tags=excluded.tags
"""


# --- small normalisers ------------------------------------------------------

def _parse_ts(s) -> int | None:
    """abuse.ch timestamps: 'YYYY-MM-DD HH:MM:SS' (UTC), or date-only. -> unix."""
    if not s:
        return None
    txt = str(s).strip().replace("T", " ").rstrip("Z").strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return int(datetime.strptime(txt, fmt).replace(tzinfo=timezone.utc).timestamp())
        except ValueError:
            continue
    return None


def _as_int(v) -> int | None:
    """'AS9498' / 9498 / '9498' -> 9498; junk -> None."""
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, int):
        return v
    m = re.search(r"\d+", str(v))
    return int(m.group()) if m else None


def _list(x) -> list:
    if x is None or x == "":
        return []
    return list(x) if isinstance(x, (list, tuple)) else [str(x)]


def _norm_type(raw_type: str, val: str) -> tuple[str, str]:
    """ThreatFox ioc_type -> (canonical type, cleaned indicator)."""
    t = (raw_type or "").lower()
    if t in ("ip:port", "ip"):
        return "ip", val.split(":")[0]
    if t in ("md5_hash", "md5"):
        return "md5", val
    if t in ("sha256_hash", "sha256"):
        return "sha256", val
    if t in ("sha1_hash", "sha1"):
        return "sha1", val
    if t in ("domain", "url"):
        return t, val
    return (t or "other"), val


def _records(raw) -> list:
    """Flatten the three feed container shapes to a list of record dicts.

    Feodo: a JSON array. ThreatFox/URLhaus: a dict keyed by id -> [record] (or
    a {"data": [...] } envelope). Any of these collapses to a flat record list.
    """
    if isinstance(raw, list):
        return [r for r in raw if isinstance(r, dict)]
    if isinstance(raw, dict):
        data = raw.get("data", raw)
        if isinstance(data, list):
            return [r for r in data if isinstance(r, dict)]
        out: list = []
        if isinstance(data, dict):
            for v in data.values():
                if isinstance(v, dict):
                    out.append(v)
                elif isinstance(v, list):
                    out.extend(x for x in v if isinstance(x, dict))
        return out
    return []


# --- per-feed field mappers (record dict -> normalised ioc dict | None) ------

def _from_feodo(rec: dict) -> dict | None:
    ip = rec.get("ip_address")
    if not ip:
        return None
    return {
        "indicator": str(ip), "ioc_type": "ip", "threat": rec.get("malware"),
        "country": rec.get("country"), "asn": _as_int(rec.get("as_number")),
        "as_name": rec.get("as_name"), "confidence": None,
        "first_seen_ts": _parse_ts(rec.get("first_seen")),
        "last_seen_ts": _parse_ts(rec.get("last_online") or rec.get("last_seen")),
        "tags": _list(rec.get("status")),
    }


def _from_threatfox(rec: dict) -> dict | None:
    val = rec.get("ioc") or rec.get("ioc_value")
    if not val:
        return None
    ioc_type, indicator = _norm_type(rec.get("ioc_type", ""), str(val))
    return {
        "indicator": indicator, "ioc_type": ioc_type,
        "threat": rec.get("malware_printable") or rec.get("malware") or rec.get("threat_type"),
        "country": rec.get("country"),
        "asn": _as_int(rec.get("asn") or rec.get("as_number")),
        "as_name": rec.get("as_name"),
        "confidence": _as_int(rec.get("confidence_level")),
        "first_seen_ts": _parse_ts(rec.get("first_seen_utc") or rec.get("first_seen")),
        "last_seen_ts": _parse_ts(rec.get("last_seen_utc") or rec.get("last_seen")),
        "tags": _list(rec.get("tags")),
    }


def _from_urlhaus(rec: dict) -> dict | None:
    url = rec.get("url")
    if not url:
        return None
    host = rec.get("host")
    return {
        "indicator": str(url), "ioc_type": "url", "threat": rec.get("threat"),
        "country": None, "asn": None, "as_name": None, "confidence": None,
        "first_seen_ts": _parse_ts(rec.get("date_added")),
        "last_seen_ts": _parse_ts(rec.get("date_added")),
        "tags": _list(rec.get("tags")) + ([f"host:{host}"] if host else []),
    }


def _from_sslbl(rec: dict) -> dict | None:
    ip = rec.get("ip_address") or rec.get("dst_ip")
    if not ip:
        return None
    ts = _parse_ts(rec.get("DateAdded") or rec.get("Firstseen"))
    return {
        "indicator": str(ip), "ioc_type": "ip",
        "threat": rec.get("Listingreason") or "SSL botnet C2",
        "country": None, "asn": None, "as_name": None, "confidence": None,
        "first_seen_ts": ts, "last_seen_ts": ts, "tags": ["ssl-c2"],
    }


# JSON-shaped feeds map a record dict -> normalised ioc dict via these.
_PARSERS = {"feodo": _from_feodo, "threatfox": _from_threatfox,
            "urlhaus": _from_urlhaus, "sslbl": _from_sslbl}


# --- india nexus ------------------------------------------------------------

def _india_asns(cfg: dict | None = None) -> set:
    cfg = cfg or load_ioc()
    out = set()
    for k in (cfg.get("india_asns") or {}):
        n = _as_int(k)
        if n is not None:
            out.add(n)
    return out


def is_india_nexus(country: str | None, asn: int | None, india_asns: set) -> bool:
    if country and str(country).upper() == "IN":
        return True
    return asn is not None and asn in india_asns


# --- load (file or live) ----------------------------------------------------

def _load_json(file: str | None, url: str):
    if file:
        with open(file, "r", encoding="utf-8") as fh:
            return json.load(fh)
    req = urllib.request.Request(url, headers=_UA)
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _load_text(file: str | None, url: str) -> list:
    """Read a plaintext blocklist (one indicator per line) -> list of lines."""
    if file:
        with open(file, "r", encoding="utf-8") as fh:
            return fh.read().splitlines()
    req = urllib.request.Request(url, headers=_UA)
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read().decode("utf-8", "replace").splitlines()


def _parse_text_list(lines: list, ioc_type: str):
    """Plaintext blocklists (OpenPhish URLs, blocklist.de / CINS IPs): one
    indicator per line, '#'/';' comments skipped. No geo/threat metadata."""
    for ln in lines:
        s = ln.strip()
        if not s or s[0] in "#;":
            continue
        yield {
            "indicator": s.split()[0], "ioc_type": ioc_type, "threat": None,
            "country": None, "asn": None, "as_name": None, "confidence": None,
            "first_seen_ts": None, "last_seen_ts": None, "tags": [],
        }


def ingest_ioc(feed: str, *, file: str | None = None, limit: int | None = None,
               conn: sqlite3.Connection | None = None) -> dict:
    """Ingest one feed (live URL or local --file copy). Returns a report dict."""
    cfg = load_ioc()
    fcfg = (cfg.get("feeds") or {}).get(feed)
    if not fcfg:
        raise ValueError(f"unknown feed {feed!r}; configure it in config/ioc.yaml")
    fmt = (fcfg.get("format") or "json").lower()
    if fmt == "text":
        lines = _load_text(file, fcfg.get("url", ""))
        normed = list(_parse_text_list(lines, fcfg.get("ioc_type", "ip")))
    else:
        mapper = _PARSERS.get(feed)
        if not mapper:
            raise ValueError(f"no parser for feed {feed!r}")
        raw = _load_json(file, fcfg.get("url", ""))
        normed = [m for m in (mapper(r) for r in _records(raw)) if m]
    india_asns = _india_asns(cfg)
    reliability = fcfg.get("reliability")

    own = conn is None
    conn = conn or connect()
    try:
        migrate(conn)
        existing = {(r["indicator"], r["ioc_type"]) for r in
                    conn.execute("SELECT indicator, ioc_type FROM iocs WHERE source=?", (feed,))}
        now = now_ts()
        added = updated = india = seen = 0
        for norm in normed:
            if limit is not None and seen >= limit:
                break
            seen += 1
            asn = norm.get("asn")
            nexus = is_india_nexus(norm.get("country"), asn, india_asns)
            conn.execute(_UPSERT, {
                "indicator": norm["indicator"], "ioc_type": norm["ioc_type"],
                "threat": norm.get("threat"), "source": feed, "reliability": reliability,
                "country": (norm.get("country") or None), "asn": asn,
                "as_name": norm.get("as_name"), "india_nexus": 1 if nexus else 0,
                "confidence": norm.get("confidence"),
                "first_seen_ts": norm.get("first_seen_ts"),
                "last_seen_ts": norm.get("last_seen_ts"), "fetched_ts": now,
                "tags": json.dumps(norm.get("tags") or []),
            })
            if (norm["indicator"], norm["ioc_type"]) in existing:
                updated += 1
            else:
                added += 1
            if nexus:
                india += 1
        conn.commit()
        return {"feed": feed, "records": len(normed), "ingested": seen,
                "added": added, "updated": updated, "india_nexus": india}
    finally:
        if own:
            conn.close()


def ingest_all(*, limit: int | None = None,
               conn: sqlite3.Connection | None = None) -> list[dict]:
    """Ingest every configured live feed; per-feed errors are captured, not fatal."""
    own = conn is None
    conn = conn or connect()
    reports = []
    try:
        for feed in (load_ioc().get("feeds") or {}):
            try:
                reports.append(ingest_ioc(feed, limit=limit, conn=conn))
            except Exception as exc:  # noqa: BLE001 — INV #3: one dead feed never kills the run
                reports.append({"feed": feed, "error": str(exc)})
        return reports
    finally:
        if own:
            conn.close()


# --- offline demo seed (no network; mirrors seed-demo) ----------------------

_DEMO_IOCS = [
    # source, indicator, type, threat, country, asn, as_name, conf, tags
    ("feodo", "185.220.101.8", "ip", "QakBot", "DE", 24940, "Hetzner", None, ["online"]),
    ("feodo", "45.142.212.61", "ip", "Emotet", "RU", 49505, "Selectel", None, ["online"]),
    ("feodo", "103.158.190.44", "ip", "DcRat", "IN", 394814, "Hostinger India", None, ["online"]),
    ("feodo", "49.205.12.7", "ip", "AsyncRAT", "IN", 9498, "Bharti Airtel", None, ["online"]),
    ("threatfox", "malicious-c2.example", "domain", "Cobalt Strike", None, None, None, 90, ["c2"]),
    ("threatfox", "203.192.220.10", "ip", "RedLine Stealer", "IN", 4755, "TATA Communications", 75, ["botnet_cc"]),
    ("threatfox", "5.8.10.20", "ip", "Mirai", "RU", 200557, "Serverius", 60, ["botnet_cc"]),
    ("urlhaus", "http://198.51.100.9/payload.exe", "url", "GuLoader", None, None, None, None, ["exe", "host:198.51.100.9"]),
    ("urlhaus", "http://103.27.9.14/x.bin", "url", "Lumma Stealer", None, None, None, None, ["host:103.27.9.14"]),
    ("threatfox", "44d88612fea8a8f36de82e1278abb02f", "md5", "Agent Tesla", None, None, None, 80, ["payload"]),
]


def seed_ioc(conn: sqlite3.Connection | None = None) -> dict:
    """Insert a small offline IOC sample (for testing the Threats view sans network)."""
    own = conn is None
    conn = conn or connect()
    try:
        migrate(conn)
        india_asns = _india_asns()
        now = now_ts()
        added = india = 0
        for src, ind, typ, threat, country, asn, as_name, conf, tags in _DEMO_IOCS:
            nexus = is_india_nexus(country, asn, india_asns)
            cur = conn.execute(_UPSERT, {
                "indicator": ind, "ioc_type": typ, "threat": threat, "source": src,
                "reliability": "B", "country": country, "asn": asn, "as_name": as_name,
                "india_nexus": 1 if nexus else 0, "confidence": conf,
                "first_seen_ts": now - 86400, "last_seen_ts": now - 3600,
                "fetched_ts": now, "tags": json.dumps(tags),
            })
            added += cur.rowcount
            if nexus:
                india += 1
        conn.commit()
        return {"seeded": len(_DEMO_IOCS), "india_nexus": india}
    finally:
        if own:
            conn.close()


# --- read / analytics (honest counts + provenance; consumed by web + CLI) ---

def _window(since: str | None) -> tuple[str, list]:
    """Window on FETCH time, not last-seen: a freshly-pulled indicator is current
    intel even if its feed `last_online` is old (Feodo lists active-but-stale C2s).
    Re-running `ioc` refreshes fetched_ts; last_seen is kept for display/ordering."""
    cutoff = parse_since(since)
    if cutoff:
        return "WHERE fetched_ts >= ?", [cutoff]
    return "", []


def overview(conn: sqlite3.Connection, *, since: str | None = None,
             top_n: int | None = None) -> dict:
    """Ranked infrastructure counts with provenance — the Threats payload."""
    migrate(conn)
    cfg = load_ioc()
    rcfg = cfg.get("retrieval", {})
    since = since if since is not None else f"{rcfg.get('recent_days', 30)}d"
    top_n = top_n or rcfg.get("top_n", 15)
    where, params = _window(since)

    def rows(sql: str) -> list:
        return [dict(r) for r in conn.execute(sql, params)]

    total = conn.execute(f"SELECT COUNT(*) c FROM iocs {where}", params).fetchone()["c"]
    india = conn.execute(
        f"SELECT COUNT(*) c FROM iocs {where}{' AND' if where else 'WHERE'} india_nexus=1",
        params).fetchone()["c"]
    by_country = rows(
        f"SELECT country, COUNT(*) c, SUM(india_nexus) india FROM iocs {where}"
        f"{' AND' if where else 'WHERE'} country IS NOT NULL "
        f"GROUP BY country ORDER BY c DESC, country LIMIT {int(top_n)}")
    by_asn = rows(
        f"SELECT asn, MAX(as_name) as_name, MAX(country) country, COUNT(*) c, "
        f"MAX(india_nexus) india FROM iocs {where}"
        f"{' AND' if where else 'WHERE'} asn IS NOT NULL "
        f"GROUP BY asn ORDER BY c DESC, asn LIMIT {int(top_n)}")
    by_malware = rows(
        f"SELECT threat, COUNT(*) c FROM iocs {where}"
        f"{' AND' if where else 'WHERE'} threat IS NOT NULL AND threat <> '' "
        f"GROUP BY threat ORDER BY c DESC, threat LIMIT {int(top_n)}")
    by_type = rows(
        f"SELECT ioc_type, COUNT(*) c FROM iocs {where} GROUP BY ioc_type ORDER BY c DESC")
    by_source = rows(
        f"SELECT source, COUNT(*) c, MAX(fetched_ts) fetched, MAX(reliability) reliability "
        f"FROM iocs {where} GROUP BY source ORDER BY c DESC")

    geo_all = rows(
        f"SELECT country, COUNT(*) c, SUM(india_nexus) india FROM iocs {where}"
        f"{' AND' if where else 'WHERE'} country IS NOT NULL "
        f"GROUP BY country ORDER BY c DESC")               # uncapped — feeds the world map

    return {
        "since": since, "total": total, "india_nexus": india,
        "by_country": by_country, "geo_all": geo_all, "by_asn": by_asn,
        "by_malware": by_malware, "by_type": by_type, "sources": by_source,
        "india": india_iocs(conn, since=since, limit=top_n * 2),
        "generated_ts": now_ts(),
    }


def india_iocs(conn: sqlite3.Connection, *, since: str | None = None,
               limit: int = 50) -> list:
    """India-nexus indicators (geo IN or gazetteer ASN), freshest first."""
    migrate(conn)
    where, params = _window(since)
    clause = f"{where}{' AND' if where else 'WHERE'} india_nexus=1"
    sql = (f"SELECT indicator, ioc_type, threat, source, reliability, country, asn, "
           f"as_name, confidence, last_seen_ts, tags FROM iocs {clause} "
           f"ORDER BY COALESCE(last_seen_ts, fetched_ts) DESC, id DESC LIMIT {int(limit)}")
    out = []
    for r in conn.execute(sql, params):
        d = dict(r)
        d["tags"] = json.loads(d.get("tags") or "[]")
        out.append(d)
    return out


def meta(conn: sqlite3.Connection) -> dict:
    """Liveness: row count + last fetch time (for the dashboard health strip)."""
    if not any(r["name"] == "iocs" for r in
               conn.execute("SELECT name FROM sqlite_master WHERE type='table'")):
        return {"count": 0, "fetched_ts": None}
    row = conn.execute("SELECT COUNT(*) c, MAX(fetched_ts) f FROM iocs").fetchone()
    return {"count": row["c"], "fetched_ts": row["f"]}
