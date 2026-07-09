"""Observable analytics — ranking, coverage spread, momentum, firing indicators.

Pure computation over the articles table; no model, no network.
"""
from trinetra import analytics
from trinetra.config import now_ts
from tests.conftest import insert_article


def test_top_articles_orders_and_filters(conn):
    insert_article(conn, id=1, title="hi", priority=9.0, region="india",
                   ts=now_ts() - 3600, sectors='["cyber_india"]')
    insert_article(conn, id=2, title="lo", priority=1.0, region="world",
                   ts=now_ts() - 3600, sectors='["geopolitics"]')
    insert_article(conn, id=3, title="old", priority=8.0, region="india",
                   ts=now_ts() - 40 * 86400, sectors='["cyber_india"]')   # outside 7d
    rows = analytics.top_articles(conn, since="7d", top=10)
    ids = [r["id"] for r in rows]
    assert ids[0] == 1 and 3 not in ids                          # priority order, window excludes old
    assert all(r["region"] == "india" for r in analytics.top_articles(conn, region="india"))
    assert [r["id"] for r in analytics.top_articles(conn, sector="cyber_india")] == [1]
    assert len(analytics.top_articles(conn, top=1)) == 1


def test_dedupe_by_title_keeps_first():
    rows = [{"title": "India signs defence deal"},
            {"title": "India signs defence deal!"},           # same after normalization
            {"title": "  india SIGNS   defence deal  "},       # same again
            {"title": "Rupee slips"}]
    out = analytics.dedupe_by_title(rows)
    assert [r["title"] for r in out] == ["India signs defence deal", "Rupee slips"]


def test_coverage_spread_groups_by_cluster(conn):
    insert_article(conn, id=1, cluster="in-left", ts=now_ts() - 3600)
    insert_article(conn, id=2, cluster="in-left", ts=now_ts() - 3600)
    insert_article(conn, id=3, cluster="state-china", ts=now_ts() - 3600)
    rows = analytics.coverage_spread(conn, since="7d")
    counts = {r["cluster"]: r["n"] for r in rows}
    assert counts["in-left"] == 2 and counts["state-china"] == 1
    assert rows[0]["cluster"] == "in-left"                        # ordered by n desc


def test_momentum_current_vs_previous_window(conn):
    now = now_ts()
    insert_article(conn, id=1, ts=now - 3600, sectors='["cyber_india"]')       # current 48h
    insert_article(conn, id=2, ts=now - 2 * 3600, sectors='["cyber_india"]')   # current
    insert_article(conn, id=3, ts=now - 60 * 3600, sectors='["cyber_india"]')  # previous window
    m = {x["sector"]: x for x in analytics.momentum(conn, window_hours=48)}
    assert m["cyber_india"]["current"] == 2
    assert m["cyber_india"]["previous"] == 1
    assert m["cyber_india"]["delta"] == 1


def test_source_health(conn):
    conn.execute("INSERT INTO sources (name, feed, cluster) VALUES ('Live','http://l','x')")
    conn.execute("INSERT INTO sources (name, feed, cluster) VALUES ('Quiet','http://d','x')")
    conn.execute("INSERT INTO sources (name, feed, cluster) VALUES ('NoFeed',NULL,'x')")
    conn.commit()
    insert_article(conn, id=1, source="Live", ts=now_ts() - 3600)
    h = analytics.source_health(conn, days=7)
    assert h["total"] == 2                                  # NoFeed (no feed url) excluded
    assert h["producing"] == 1
    assert [s["name"] for s in h["quiet"]] == ["Quiet"]


def test_daily_volume_buckets(conn):
    now = now_ts()
    insert_article(conn, id=1, ts=now - 3600, region="india")       # today
    insert_article(conn, id=2, ts=now - 3600, region="world")       # today
    insert_article(conn, id=3, ts=now - 2 * 86400, region="india")  # 2 days ago
    v = analytics.daily_volume(conn, days=14)
    assert len(v) == 14
    assert v[-1]["n"] == 2 and v[-1]["india"] == 1                  # today's bucket
    assert sum(x["n"] for x in v) == 3                              # all three counted


def test_firing_indicators_threshold(conn, monkeypatch):
    cfg = {"window_hours": 168, "indicators": [
        {"id": "PLA", "name": "PLA buildup", "sector": "defence_security",
         "keywords": ["pla"], "threshold": 2},
        {"id": "QUIET", "name": "quiet", "sector": None,
         "keywords": ["zzznomatch"], "threshold": 1}]}
    monkeypatch.setattr(analytics, "load_indicators", lambda: cfg)
    now = now_ts()
    insert_article(conn, id=1, title="PLA moves near LAC", ts=now - 3600, sectors='["defence_security"]')
    insert_article(conn, id=2, title="PLA drills reported", ts=now - 3600, sectors='["defence_security"]')
    res = {r["id"]: r for r in analytics.firing_indicators(conn)}
    assert res["PLA"]["hits"] == 2 and res["PLA"]["firing"] is True
    assert res["QUIET"]["hits"] == 0 and res["QUIET"]["firing"] is False
    # word-boundary: "pla" must not fire on a substring like "display"
    insert_article(conn, id=3, title="new display panels", ts=now - 3600, sectors='["defence_security"]')
    res2 = {r["id"]: r for r in analytics.firing_indicators(conn)}
    assert res2["PLA"]["hits"] == 2                                # unchanged — no false substring hit
