"""feeds.yaml structural validity + the `sources --check` liveness probe.

Structural checks run fully offline (just parse the YAML). The check_feeds probe
is exercised with feedparser mocked — no network.
"""
import pytest

from trinetra import ingest
from trinetra.config import load_feeds

GRADES = set("ABCDEF")


# --- feeds.yaml is well-formed (every connector usable by the ingester) -----

def test_feeds_structure():
    srcs = load_feeds()["sources"]
    assert len(srcs) >= 60                                   # expanded source set
    names = [s["name"] for s in srcs]
    assert len(names) == len(set(names)), "duplicate source names"
    for s in srcs:
        assert s.get("name") and s.get("cluster") and s.get("country"), f"missing field: {s}"
        assert s.get("reliability") in GRADES, f"bad reliability: {s}"
        feed = s.get("feed", "__missing__")
        assert feed is None or (isinstance(feed, str) and feed.startswith("http")), \
            f"bad feed url for {s.get('name')}"


def test_feeds_added_wire_and_aggregator_coverage():
    clusters = {s["cluster"] for s in load_feeds()["sources"]}
    assert "wire" in clusters                                # Reuters/Bloomberg/AP via GN
    assert "in-aggregator" in clusters                       # India topic queries
    assert "in-right" in clusters and "in-left" in clusters  # bias-spread balance
    assert "gov-india" in clusters                           # RBI / official India


def test_feeds_have_independent_media_clusters():
    clusters = {s["cluster"] for s in load_feeds()["sources"]}
    assert "in-independent" in clusters                      # Scroll/Newslaundry/Quint/...
    assert "intl-independent" in clusters                    # Intercept/ProPublica/...
    assert "in-factcheck" in clusters                        # Alt News
    assert "medium" in clusters                              # Medium tag/publication feeds


def test_google_news_feeds_are_india_localised():
    gn = [s for s in load_feeds()["sources"] if "news.google.com" in (s.get("feed") or "")]
    assert gn, "expected Google News workaround feeds"
    assert all("gl=IN" in s["feed"] and "ceid=IN:en" in s["feed"] for s in gn)


# --- sources --check liveness probe (feedparser mocked) ---------------------

class _FakeParsed(dict):
    def __init__(self, entries):
        super().__init__()
        self.entries = entries


def _add_source(conn, name, feed, cluster="in-mainstream", rel="B"):
    conn.execute("INSERT INTO sources (name, feed, country, cluster, reliability) "
                 "VALUES (?,?,?,?,?)", (name, feed, "IN", cluster, rel))
    conn.commit()


def test_check_feeds_reports_alive_and_dead(conn, monkeypatch):
    _add_source(conn, "Live", "https://live/feed")
    _add_source(conn, "Empty", "https://empty/feed")
    monkeypatch.setattr(ingest.feedparser, "parse",
                        lambda u: _FakeParsed([] if "empty" in u else [{"t": 1}, {"t": 2}]))
    by = {r["name"]: r for r in ingest.check_feeds(conn=conn)}
    assert by["Live"]["ok"] is True and by["Live"]["entries"] == 2
    assert by["Empty"]["ok"] is False and by["Empty"]["entries"] == 0


def test_check_feeds_survives_parse_exception(conn, monkeypatch):
    _add_source(conn, "Boom", "https://boom/feed")

    def boom(_u):
        raise RuntimeError("dns failure")
    monkeypatch.setattr(ingest.feedparser, "parse", boom)
    rows = ingest.check_feeds(conn=conn)
    assert rows[0]["ok"] is False and "dns failure" in rows[0]["error"]


def test_check_feeds_ignores_null_feed_sources(conn, monkeypatch):
    _add_source(conn, "KEV", None)                           # JSON source, no feed URL
    _add_source(conn, "Live", "https://live/feed")
    monkeypatch.setattr(ingest.feedparser, "parse", lambda u: _FakeParsed([{"t": 1}]))
    names = {r["name"] for r in ingest.check_feeds(conn=conn)}
    assert "Live" in names and "KEV" not in names           # null-feed rows skipped
