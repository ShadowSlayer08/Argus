"""Entity correlation graph + cross-layer (IOC) overlay."""
import json

from trinetra import correlate, ingest_ioc
from trinetra.config import now_ts
from tests.conftest import insert_article


def _ioc(conn, indicator, threat, country, asn):
    ingest_ioc.migrate(conn)
    conn.execute(
        "INSERT INTO iocs (indicator, ioc_type, threat, source, country, asn, "
        "india_nexus, fetched_ts, tags) VALUES (?,?,?,?,?,?,?,?,?)",
        (indicator, "ip", threat, "feodo", country, asn, 1, now_ts(), "[]"))
    conn.commit()


def test_entity_cooccurrence_graph(conn):
    insert_article(conn, id=1, ts=now_ts() - 3600,
                   entities=json.dumps({"country": ["China", "India"], "actor": ["APT41"]}))
    g = correlate.build_graph(conn, since="7d")
    ids = {n["id"] for n in g["nodes"]}
    assert {"China", "India", "APT41"} <= ids
    assert any({e["source"], e["target"]} == {"China", "India"} for e in g["edges"])


def test_cross_layer_links_malware_to_country_and_asn(conn):
    insert_article(conn, id=1, ts=now_ts() - 3600,
                   entities=json.dumps({"country": ["India"]}))     # news layer: India
    _ioc(conn, "1.2.3.4", "RedLine", "IN", 9498)                    # IOC layer: RedLine in IN/AS9498
    g = correlate.build_graph(conn, since="7d", include_iocs=True)
    types = {n["id"]: n["type"] for n in g["nodes"]}
    assert types.get("RedLine") == "malware"
    assert types.get("AS9498") == "asn"
    assert "India" in types
    # the bridge: RedLine (IOC) <-> India (news country, via ISO2 IN->India)
    assert any({e["source"], e["target"]} == {"RedLine", "India"} for e in g["edges"])
    assert any({e["source"], e["target"]} == {"RedLine", "AS9498"} for e in g["edges"])


def test_iocs_absent_when_flag_off(conn):
    insert_article(conn, id=1, ts=now_ts() - 3600, entities=json.dumps({"country": ["India"]}))
    _ioc(conn, "1.2.3.4", "RedLine", "IN", 9498)
    g = correlate.build_graph(conn, since="7d", include_iocs=False)
    assert "RedLine" not in {n["id"] for n in g["nodes"]}           # overlay off → no IOC nodes


def test_cross_layer_no_iocs_table_is_safe(conn):
    # include_iocs=True but no iocs table yet → must not raise, just the entity graph
    insert_article(conn, id=1, ts=now_ts() - 3600, entities=json.dumps({"org": ["NIC"]}))
    g = correlate.build_graph(conn, since="7d", include_iocs=True)
    assert "NIC" in {n["id"] for n in g["nodes"]}
