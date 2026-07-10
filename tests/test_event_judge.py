"""Event-level estimative judgments — WEP + confidence floor, stored per event."""
import json

from trinetra import enrich_llm, cluster
from trinetra.config import now_ts
from tests.conftest import FakeLLM


def test_judge_events_stores_verdict(conn, monkeypatch):
    cluster.migrate(conn)
    members = json.dumps([
        {"title": "India-China clash at LAC", "source": "Reuters", "reliability": "A", "stance": "neutral"},
        {"title": "Border tension escalates", "source": "The Hindu", "reliability": "B"}])
    conn.execute(
        "INSERT INTO events (id,title,size,members,spread,divergence,n_clusters,top_priority,created_ts) "
        "VALUES (?,?,?,?,?,?,?,?,?)", (1, "India-China border clash", 2, members, "{}", 1, 2, 8.0, now_ts()))
    conn.commit()

    verdict = {"probability_term": "likely", "confidence": "moderate",
               "judgment": "Escalation is likely to continue near the LAC.",
               "key_drivers": ["troop movements"]}
    monkeypatch.setattr(enrich_llm, "LLM", lambda **kw: FakeLLM(jsn=lambda p: verdict))

    rep = enrich_llm.judge_events(conn, limit=5)
    assert rep["judged"] == 1 and rep["candidates"] == 1
    row = conn.execute("SELECT probability, confidence, judgment FROM event_judgments WHERE event_id=1").fetchone()
    assert row["probability"] == "likely"
    assert row["confidence"] == "moderate"                  # floor from A+B distinct strong sources
    assert "likely" in row["judgment"].lower()


def test_judge_events_no_events_table(conn, monkeypatch):
    monkeypatch.setattr(enrich_llm, "LLM", lambda **kw: FakeLLM(jsn=lambda p: {}))
    rep = enrich_llm.judge_events(conn)
    assert rep["judged"] == 0 and "no events" in rep.get("note", "")
