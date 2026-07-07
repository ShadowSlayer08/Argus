"""Alerting tripwires — create, dedupe, resolve, recur, contested, mark-seen."""
from trinetra import alerts
from trinetra.config import now_ts


def _firing(monkeypatch, firing_ids):
    monkeypatch.setattr(alerts.analytics, "firing_indicators",
                        lambda conn, **kw: [{"id": i, "name": i.upper(), "firing": i in firing_ids,
                                             "hits": 3, "threshold": 2} for i in ["pak", "china"]])


def test_check_creates_then_dedupes(conn, monkeypatch):
    _firing(monkeypatch, ["pak"])
    new1 = alerts.check(conn, notify=False)
    assert len(new1) == 1 and new1[0]["key"] == "firing:pak"
    assert alerts.check(conn, notify=False) == []           # still firing → no re-alert
    assert alerts.unseen_count(conn) == 1


def test_check_resolves_then_recurs(conn, monkeypatch):
    _firing(monkeypatch, ["pak"])
    alerts.check(conn, notify=False)
    _firing(monkeypatch, [])                                 # stops firing
    alerts.check(conn, notify=False)
    assert conn.execute("SELECT resolved FROM alerts WHERE key='firing:pak'").fetchone()["resolved"] == 1
    _firing(monkeypatch, ["pak"])                            # fires again → a fresh alert
    assert len(alerts.check(conn, notify=False)) == 1


def test_contested_event_alert(conn, monkeypatch):
    _firing(monkeypatch, [])
    from trinetra import cluster
    cluster.migrate(conn)
    conn.execute(
        "INSERT INTO events (id, title, size, members, spread, divergence, created_ts, top_priority) "
        "VALUES (?,?,?,?,?,?,?,?)",
        (1, "China vs India framing", 4, "[]", "{}", 1, now_ts(), 5.0))
    conn.commit()
    new = alerts.check(conn, notify=False)
    assert any(a["kind"] == "contested" and a["key"] == "contested:1" for a in new)


def test_mark_seen(conn, monkeypatch):
    _firing(monkeypatch, ["pak"])
    alerts.check(conn, notify=False)
    assert alerts.unseen_count(conn) == 1
    alerts.mark_seen(conn)
    assert alerts.unseen_count(conn) == 0
