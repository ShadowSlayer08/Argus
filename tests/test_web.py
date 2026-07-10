"""web.collect end-to-end payload, the <script> bake-guard, and _safe_json."""
from trinetra import web
from trinetra.config import now_ts
from tests.conftest import insert_article


def test_collect_payload_shape(conn):
    insert_article(conn, id=1, title="India defence pact", priority=8.0, region="india",
                   ts=now_ts() - 3600, sectors='["defence_security"]', link="https://x/1")
    d = web.collect(conn, since="7d")
    for k in ("stats", "top", "indicators", "momentum", "coverage", "changes",
              "alerts", "trends", "graph", "sectors", "judgments", "events", "iocs"):
        assert k in d, f"missing key: {k}"
    assert d["stats"]["processed"] == 1
    assert d["top"] and d["top"][0]["title"] == "India defence pact"
    assert len(d["trends"]["volume"]) == 14
    assert d["alerts"]["unseen"] >= 0
    assert d["iocs"] is None                                # no iocs table in the bare schema


def test_render_page_neutralizes_script_breakout(conn):
    html = web.render_page({"x": "</script><script>alert(1)</script>", "y": "<!--x"})
    assert "</script><script>" not in html                  # can't break out of <script>
    assert "<\\/script>" in html and "<\\!--" in html


def test_safe_json():
    assert web._safe_json("[1,2]", []) == [1, 2]
    assert web._safe_json("not json", {"d": 1}) == {"d": 1}
    assert web._safe_json(None, []) == []


def test_search_across_content(conn):
    from trinetra import ingest_ioc
    insert_article(conn, id=1, title="Lazarus hits Indian bank", summary="apt", region="india",
                   ts=now_ts() - 3600, link="https://x/1")
    insert_article(conn, id=2, title="unrelated rupee news", ts=now_ts() - 3600, link="https://x/2")
    ingest_ioc.migrate(conn)
    conn.execute("INSERT INTO iocs (indicator,ioc_type,threat,source,india_nexus,fetched_ts,tags) "
                 "VALUES ('1.2.3.4','ip','Lazarus RAT','feodo',0,?,'[]')", (now_ts(),))
    conn.commit()
    r = web.search(conn, "Lazarus")
    assert [a["title"] for a in r["articles"]] == ["Lazarus hits Indian bank"]
    assert r["iocs"] and r["iocs"][0]["threat"] == "Lazarus RAT"


def test_search_too_short_returns_empty(conn):
    r = web.search(conn, "a")
    assert r["articles"] == [] and r["iocs"] == [] and r["events"] == []
