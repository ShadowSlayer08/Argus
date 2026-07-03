"""OSINT collectors — normalization, insert, dedupe. Fetch is mocked (no network)."""
from trinetra import collect_osint as osint
from trinetra.config import now_ts

HN = {"hits": [
    {"title": "India CERT-In warns of flaw", "url": "https://x.test/a",
     "created_at_i": now_ts() - 3600, "objectID": "1"},
    {"story_title": "Breach at Tata Electronics", "url": "https://x.test/b",
     "created_at_i": now_ts() - 7200, "objectID": "2"},
    {"title": None, "url": None, "objectID": "3"},          # dropped: no title/link
]}
GDELT = {"articles": [
    {"title": "India-China border talks", "url": "https://g.test/1",
     "domain": "reuters.com", "seendate": "20260629T101500Z"},
    {"title": "", "url": "https://g.test/2"},               # dropped: no title
]}


def _mock(monkeypatch, mapping):
    monkeypatch.setattr(osint.time, "sleep", lambda *a: None)   # no real delays in tests

    def fake(url):
        for key, val in mapping.items():
            if key in url:
                return val
        return {}
    monkeypatch.setattr(osint, "_fetch_json", fake)


def test_hackernews_normalization_and_dedupe(monkeypatch, conn):
    _mock(monkeypatch, {"hn.algolia.com": HN})
    osint.collect_osint("hackernews", conn=conn, do_enrich=False)
    rows = conn.execute("SELECT title, cluster, source FROM articles WHERE cluster='osint-hn'").fetchall()
    assert len(rows) == 2                                   # 2 valid, deduped across the 5 queries
    assert {r["title"] for r in rows} == {"India CERT-In warns of flaw", "Breach at Tata Electronics"}
    assert all(r["source"] == "Hacker News" for r in rows)


def test_gdelt_insert_and_timestamp(monkeypatch, conn):
    _mock(monkeypatch, {"gdeltproject.org": GDELT})
    osint.collect_osint("gdelt", conn=conn, do_enrich=False)
    row = conn.execute("SELECT * FROM articles WHERE cluster='osint-gdelt'").fetchone()
    assert row is not None
    assert row["title"] == "India-China border talks" and row["source"] == "reuters.com"
    assert row["published_ts"] is not None                  # seendate parsed


def test_dedupe_on_rerun(monkeypatch, conn):
    _mock(monkeypatch, {"hn.algolia.com": HN})
    osint.collect_osint("hackernews", conn=conn, do_enrich=False)
    n1 = conn.execute("SELECT COUNT(*) c FROM articles").fetchone()["c"]
    osint.collect_osint("hackernews", conn=conn, do_enrich=False)   # same links
    n2 = conn.execute("SELECT COUNT(*) c FROM articles").fetchone()["c"]
    assert n1 == n2 == 2                                     # INSERT OR IGNORE on link


def test_gdelt_ts_parsing():
    assert osint._gdelt_ts("20260629T101500Z") is not None
    assert osint._gdelt_ts("garbage") is None
    assert osint._gdelt_ts(None) is None
