"""Offline GeoIP — ip→int, range lookup, and the IOC backfill. No network."""
from trinetra import geoip, ingest_ioc
from trinetra.config import now_ts


def test_ip_to_int():
    assert geoip._ip_to_int("1.0.0.0") == 16777216
    assert geoip._ip_to_int("16777216") == 16777216          # integer form too
    assert geoip._ip_to_int("not.an.ip") is None


def test_lookup_binary_search():
    db = {"starts": [16777216, 16777472], "ends": [16777471, 16777727], "ccs": ["US", "CN"]}
    assert geoip.lookup("1.0.0.10", db) == "US"              # 16777216..471
    assert geoip.lookup("1.0.1.10", db) == "CN"              # 16777472..727
    assert geoip.lookup("9.9.9.9", db) is None               # outside all ranges
    assert geoip.lookup("1.0.0.10", None) is None            # no db -> None


def test_load_and_backfill(conn, tmp_path):
    p = tmp_path / "geo.csv"
    p.write_text("1.0.0.0,1.0.0.255,US\n49.205.0.0,49.205.255.255,IN\n", encoding="utf-8")
    db = geoip.load(p)
    assert geoip.lookup("49.205.12.7", db) == "IN"           # an Airtel India range

    ingest_ioc.migrate(conn)
    conn.execute(                                            # a bare IP indicator, no country
        "INSERT INTO iocs (indicator, ioc_type, threat, source, india_nexus, fetched_ts, tags) "
        "VALUES (?,?,?,?,?,?,?)", ("49.205.12.7", "ip", "Lumma", "threatfox", 0, now_ts(), "[]"))
    conn.commit()

    rep = geoip.backfill(conn, db=db)
    assert rep["geolocated"] == 1 and rep["india_nexus"] == 1
    row = conn.execute("SELECT country, india_nexus FROM iocs WHERE indicator='49.205.12.7'").fetchone()
    assert row["country"] == "IN" and row["india_nexus"] == 1


def test_backfill_missing_db_is_clean_error(conn, tmp_path, monkeypatch):
    monkeypatch.setattr(geoip, "_csv_path", lambda: tmp_path / "nope.csv")
    rep = geoip.backfill(conn)                               # load() finds nothing -> clean error
    assert "error" in rep
