"""Analyst annotations — module + web payload integration (Phase 14)."""
from trinetra import notes, web
from trinetra.config import now_ts
from tests.conftest import insert_article


def test_add_and_recent(conn):
    nid = notes.add(conn, "https://x/1", "watch this actor")
    assert nid and isinstance(nid, int)
    rows = notes.recent(conn)
    assert len(rows) == 1 and rows[0]["note"] == "watch this actor"
    assert rows[0]["target"] == "https://x/1" and rows[0]["pinned"] == 0


def test_empty_target_or_note_is_rejected(conn):
    assert notes.add(conn, "", "text") is None
    assert notes.add(conn, "tgt", "   ") is None
    assert notes.recent(conn) == []


def test_pinned_sorts_first(conn):
    notes.add(conn, "t", "plain note")
    notes.add(conn, "t", "pinned note", pinned=True)
    rows = notes.recent(conn)
    assert rows[0]["note"] == "pinned note" and rows[0]["pinned"] == 1


def test_by_target_groups_and_flags(conn):
    notes.add(conn, "event:5", "first")
    notes.add(conn, "event:5", "second", pinned=True)
    notes.add(conn, "ioc:1.2.3.4", "infra note")
    m = notes.by_target(conn)
    assert set(m) == {"event:5", "ioc:1.2.3.4"}
    assert len(m["event:5"]) == 2
    assert any(n["pinned"] for n in m["event:5"])


def test_delete(conn):
    nid = notes.add(conn, "t", "gone soon")
    notes.delete(conn, nid)
    assert notes.recent(conn) == []


def test_truncates_overlong(conn):
    notes.add(conn, "t" * 900, "n" * 2000)
    r = notes.recent(conn)[0]
    assert len(r["target"]) == 400 and len(r["note"]) == 1000


def test_by_target_empty_without_table(conn):
    # a fresh schema has no annotations table until first add — must not raise
    assert notes.by_target(conn) == {}
    assert notes.recent(conn) == []


def test_collect_includes_annotations(conn):
    insert_article(conn, id=1, title="India defence pact", region="india",
                   ts=now_ts() - 3600, link="https://x/1")
    notes.add(conn, "https://x/1", "flagged for the morning brief", pinned=True)
    d = web.collect(conn, since="7d")
    assert "annotations" in d
    assert d["annotations"]["https://x/1"][0]["note"] == "flagged for the morning brief"
    assert d["annotations"]["https://x/1"][0]["pinned"] is True
