"""IOC ingestion + analytics — parsers, india-nexus, upsert/dedupe, overview.

All offline: feed JSON is supplied inline (or via a temp --file); no network.
Relies on config/ioc.yaml's real india_asns gazetteer (9498 Airtel, 4755 TATA).
"""
import json

import pytest

from trinetra import ingest_ioc as ioc
from trinetra.config import now_ts


# --- container flattening ---------------------------------------------------

FEODO_RAW = [
    {"ip_address": "1.2.3.4", "port": 443, "status": "online", "as_number": 9498,
     "as_name": "Bharti Airtel", "country": "IN", "first_seen": "2024-01-01 10:00:00",
     "last_online": "2024-06-01", "malware": "Emotet"},
    {"ip_address": "5.6.7.8", "port": 80, "status": "online", "as_number": "AS24940",
     "as_name": "Hetzner", "country": "DE", "first_seen": "2024-02-01 00:00:00",
     "last_online": "2024-06-02", "malware": "QakBot"},
]
THREATFOX_RAW = {"query_status": "ok", "data": [
    {"ioc": "9.9.9.9:443", "ioc_type": "ip:port", "malware_printable": "RedLine",
     "confidence_level": 75, "first_seen_utc": "2024-03-01 12:00:00", "tags": ["botnet_cc"]},
    {"ioc": "evil.example", "ioc_type": "domain", "malware": "win.cobalt",
     "confidence_level": 90, "tags": ["c2"]},
    {"ioc": "44d88612fea8a8f36de82e1278abb02f", "ioc_type": "md5_hash",
     "malware_printable": "Agent Tesla"},
]}
URLHAUS_RAW = {"100": [{"url": "http://10.0.0.1/x.exe", "host": "10.0.0.1",
                        "date_added": "2024-04-01 09:00:00", "threat": "malware_download",
                        "tags": ["exe"]}]}


def test_records_flattens_all_three_shapes():
    assert len(ioc._records(FEODO_RAW)) == 2          # plain list
    assert len(ioc._records(THREATFOX_RAW)) == 3      # {"data": [...]}
    assert len(ioc._records(URLHAUS_RAW)) == 1        # dict keyed by id -> [record]
    assert ioc._records(None) == [] and ioc._records(42) == []


# --- small normalisers ------------------------------------------------------

def test_as_int():
    assert ioc._as_int("AS9498") == 9498
    assert ioc._as_int(9498) == 9498
    assert ioc._as_int(None) is None
    assert ioc._as_int(True) is None                  # bool is not an ASN
    assert ioc._as_int("garbage") is None


def test_parse_ts():
    assert ioc._parse_ts("2024-01-01 10:00:00") == 1704103200
    assert ioc._parse_ts("2024-01-01") is not None
    assert ioc._parse_ts("") is None
    assert ioc._parse_ts("not-a-date") is None


def test_norm_type_strips_port_and_canonicalises_hash():
    assert ioc._norm_type("ip:port", "1.2.3.4:90") == ("ip", "1.2.3.4")
    assert ioc._norm_type("sha256_hash", "abc") == ("sha256", "abc")
    assert ioc._norm_type("md5_hash", "abc") == ("md5", "abc")
    assert ioc._norm_type("domain", "x.com") == ("domain", "x.com")


# --- per-feed parsers -------------------------------------------------------

def test_feodo_parser():
    a, b = (ioc._from_feodo(r) for r in FEODO_RAW)
    assert a["indicator"] == "1.2.3.4" and a["ioc_type"] == "ip"
    assert a["threat"] == "Emotet" and a["country"] == "IN" and a["asn"] == 9498
    assert b["asn"] == 24940                           # "AS24940" -> 24940
    assert a["last_seen_ts"] is not None


def test_threatfox_parser():
    recs = [ioc._from_threatfox(r) for r in THREATFOX_RAW["data"]]
    assert recs[0]["indicator"] == "9.9.9.9" and recs[0]["ioc_type"] == "ip"   # port stripped
    assert recs[0]["confidence"] == 75
    assert recs[1]["ioc_type"] == "domain" and recs[1]["threat"] == "win.cobalt"
    assert recs[2]["ioc_type"] == "md5"


def test_urlhaus_parser_keeps_host_tag():
    r = ioc._from_urlhaus(URLHAUS_RAW["100"][0])
    assert r["ioc_type"] == "url" and r["threat"] == "malware_download"
    assert "host:10.0.0.1" in r["tags"]


# --- india nexus ------------------------------------------------------------

def test_is_india_nexus():
    asns = {9498, 4755}
    assert ioc.is_india_nexus("IN", None, asns) is True
    assert ioc.is_india_nexus("in", None, asns) is True          # case-insensitive
    assert ioc.is_india_nexus(None, 4755, asns) is True          # gazetteer ASN
    assert ioc.is_india_nexus("US", 12345, asns) is False
    assert ioc.is_india_nexus(None, None, asns) is False


def test_gazetteer_loaded_from_config():
    asns = ioc._india_asns()
    assert 9498 in asns and 4755 in asns                         # Airtel, TATA


# --- ingest (upsert + dedupe + tagging) -------------------------------------

def _write(tmp_path, name, obj):
    p = tmp_path / name
    p.write_text(json.dumps(obj), encoding="utf-8")
    return str(p)


def test_ingest_upserts_and_dedupes(conn, tmp_path):
    f = _write(tmp_path, "feodo.json", FEODO_RAW)
    rep = ioc.ingest_ioc("feodo", file=f, conn=conn)
    assert rep["added"] == 2 and rep["updated"] == 0
    assert rep["india_nexus"] == 1                               # the IN row
    # re-ingest the same file: no new rows, both updated
    rep2 = ioc.ingest_ioc("feodo", file=f, conn=conn)
    assert rep2["added"] == 0 and rep2["updated"] == 2
    assert conn.execute("SELECT COUNT(*) c FROM iocs").fetchone()["c"] == 2


def test_ingest_tags_nexus_by_gazetteer_asn(conn, tmp_path):
    raw = [{"ip_address": "203.0.113.5", "as_number": 4755, "as_name": "TATA",
            "country": "", "last_online": "2024-06-01", "malware": "X"}]   # no country, gazetteer ASN
    f = _write(tmp_path, "f.json", raw)
    ioc.ingest_ioc("feodo", file=f, conn=conn)
    row = conn.execute("SELECT india_nexus, asn FROM iocs WHERE indicator='203.0.113.5'").fetchone()
    assert row["india_nexus"] == 1 and row["asn"] == 4755


def test_ingest_limit(conn, tmp_path):
    f = _write(tmp_path, "feodo.json", FEODO_RAW)
    rep = ioc.ingest_ioc("feodo", file=f, conn=conn, limit=1)
    assert rep["ingested"] == 1
    assert conn.execute("SELECT COUNT(*) c FROM iocs").fetchone()["c"] == 1


def test_unknown_feed_raises(conn):
    with pytest.raises(ValueError):
        ioc.ingest_ioc("nope", conn=conn)


def test_ingest_all_skips_dead_feed(conn, monkeypatch):
    # one feed raises (e.g. unreachable) -> captured as an error report, others continue
    def fake(feed, **kw):
        if feed == "feodo":
            raise RuntimeError("unreachable")
        return {"feed": feed, "added": 1, "updated": 0, "ingested": 1, "india_nexus": 0}
    monkeypatch.setattr(ioc, "ingest_ioc", fake)
    reps = ioc.ingest_all(conn=conn)
    errs = [r for r in reps if r.get("error")]
    assert any(r["feed"] == "feodo" for r in errs)               # dead feed captured
    assert any(r.get("added") == 1 for r in reps)                # others still ran


# --- additional feeds: SSLBL (new json shape) + plaintext blocklists --------

def test_parse_text_list_skips_comments_and_extracts_token():
    lines = ["# header", "; comment", "", "1.2.3.4", "5.6.7.8 trailing junk", "http://evil.test/x"]
    out = list(ioc._parse_text_list(lines, "ip"))
    assert [r["indicator"] for r in out] == ["1.2.3.4", "5.6.7.8", "http://evil.test/x"]
    assert all(r["ioc_type"] == "ip" for r in out)


def test_sslbl_parser():
    r = ioc._from_sslbl({"ip_address": "9.9.9.9", "DateAdded": "2024-05-01 10:00:00",
                         "Listingreason": "Dridex C2"})
    assert r["indicator"] == "9.9.9.9" and r["ioc_type"] == "ip"
    assert r["threat"] == "Dridex C2" and r["last_seen_ts"] is not None
    assert ioc._from_sslbl({"foo": 1}) is None


def test_ingest_text_blocklist(conn, tmp_path):
    p = tmp_path / "openphish.txt"
    p.write_text("# OpenPhish feed\nhttp://a.test/p\nhttp://b.test/q\n", encoding="utf-8")
    rep = ioc.ingest_ioc("openphish", file=str(p), conn=conn)
    assert rep["added"] == 2
    rows = conn.execute("SELECT ioc_type, source FROM iocs ORDER BY indicator").fetchall()
    assert [r["ioc_type"] for r in rows] == ["url", "url"]
    assert all(r["source"] == "openphish" for r in rows)


def test_ingest_sslbl_json(conn, tmp_path):
    raw = [{"ip_address": "203.0.113.9", "DateAdded": "2024-06-01 00:00:00", "Listingreason": "Emotet C2"}]
    p = tmp_path / "sslbl.json"
    p.write_text(json.dumps(raw), encoding="utf-8")
    rep = ioc.ingest_ioc("sslbl", file=str(p), conn=conn)
    assert rep["added"] == 1
    row = conn.execute("SELECT * FROM iocs WHERE source='sslbl'").fetchone()
    assert row["ioc_type"] == "ip" and row["threat"] == "Emotet C2"


# --- seed + analytics -------------------------------------------------------

def test_seed_and_overview(conn):
    rep = ioc.seed_ioc(conn)
    assert rep["seeded"] == 10 and rep["india_nexus"] == 3
    ov = ioc.overview(conn)
    assert ov["total"] == 10 and ov["india_nexus"] == 3
    geo = {r["country"]: r["c"] for r in ov["by_country"]}
    assert geo.get("IN") == 3 and "DE" in geo and "RU" in geo
    types = {r["ioc_type"] for r in ov["by_type"]}
    assert {"ip", "domain", "url", "md5"} <= types
    srcs = {r["source"] for r in ov["sources"]}
    assert {"feodo", "threatfox", "urlhaus"} <= srcs              # provenance present


def test_india_iocs_only_nexus(conn):
    ioc.seed_ioc(conn)
    rows = ioc.india_iocs(conn)
    assert len(rows) == 3
    assert all(r["country"] == "IN" or r["asn"] in ioc._india_asns() for r in rows)
    assert isinstance(rows[0]["tags"], list)                     # tags decoded from JSON


def test_overview_window_excludes_old(conn):
    ioc.seed_ioc(conn)                                           # demo rows are ~now
    # everything is recent, so a 30d window keeps all 10; a tiny window past the
    # rows' last_seen (~now-1h) still includes them; force an OLD row to be excluded
    conn.execute("UPDATE iocs SET last_seen_ts=?, fetched_ts=? WHERE indicator='5.8.10.20'",
                 (now_ts() - 90 * 86400, now_ts() - 90 * 86400))
    conn.commit()
    ov = ioc.overview(conn, since="30d")
    assert ov["total"] == 9                                      # the 90d-old row dropped
