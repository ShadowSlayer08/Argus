"""'What changed' digest — snapshots + deltas (newly-firing, new items, baseline)."""
import json

from trinetra import digest
from trinetra.config import now_ts
from tests.conftest import insert_article


_ALL_INDICATORS = ["pak", "china", "cyber"]


def _set_firing(monkeypatch, firing_ids):
    # mirror the real firing_indicators: return ALL indicators, each with a firing flag
    monkeypatch.setattr(digest.analytics, "firing_indicators",
                        lambda conn, **kw: [{"id": i, "name": i.upper(), "firing": i in firing_ids}
                                            for i in _ALL_INDICATORS])


def test_snapshot_records_metrics(conn, monkeypatch):
    _set_firing(monkeypatch, ["pak"])
    insert_article(conn, id=1, ts=now_ts() - 3600)
    m = digest.snapshot(conn)
    assert m["firing"] == ["pak"] and m["n_articles"] == 1
    row = conn.execute("SELECT * FROM snapshots").fetchone()
    assert json.loads(row["firing"]) == ["pak"]


def test_whats_changed_newly_firing_and_new_items(conn, monkeypatch):
    _set_firing(monkeypatch, [])                            # baseline: nothing firing, 0 articles
    digest.snapshot(conn)
    _set_firing(monkeypatch, ["pak"])                       # now: PAK fires + a fresh headline
    insert_article(conn, id=1, title="India-Pak escalation reported", priority=9.0, ts=now_ts() - 1800)
    d = digest.whats_changed(conn, lookback="24h")
    assert d["baseline"] is False
    assert "PAK" in d["newly_firing"] and d["stopped_firing"] == []
    assert any("escalation" in a["title"].lower() for a in d["new_articles"])
    assert d["deltas"]["articles"] == 1


def test_whats_changed_stopped_firing(conn, monkeypatch):
    _set_firing(monkeypatch, ["pak"])                       # baseline: PAK firing
    digest.snapshot(conn)
    _set_firing(monkeypatch, [])                            # now: it stopped
    d = digest.whats_changed(conn, lookback="24h")
    assert "PAK" in d["stopped_firing"] and d["newly_firing"] == []


def test_whats_changed_baseline_when_no_prior(conn, monkeypatch):
    _set_firing(monkeypatch, [])
    d = digest.whats_changed(conn, lookback="24h")          # no snapshots yet
    assert d["baseline"] is True
