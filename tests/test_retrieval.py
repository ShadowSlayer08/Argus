"""Hybrid evidence retrieval: keyword + semantic fusion, tagging, firing unaffected."""
import json

import pytest

from trinetra import cluster
from trinetra.enrich_llm import _evidence
from trinetra.config import now_ts
from tests.conftest import FakeLLM, insert_article


@pytest.fixture
def corpus(conn):
    cluster.migrate(conn)
    ts = now_ts() - 3600                                  # within any reasonable window
    # id1: keyword match (pla) in sector; id2: no keyword but semantically near; id3: wrong sector
    insert_article(conn, id=1, title="PLA activity reported", source="A", priority=5,
                   sectors='["defence_security"]', ts=ts, link="https://1")
    insert_article(conn, id=2, title="forces massing at the frontier", source="B", priority=4,
                   sectors='["defence_security"]', ts=ts, link="https://2")
    insert_article(conn, id=3, title="rupee falls", source="C", priority=3,
                   sectors='["economy_trade"]', ts=ts, link="https://3")
    for aid, vec in [(1, [1, 0, 0]), (2, [1, 0, 0]), (3, [1, 0, 0])]:
        conn.execute("INSERT INTO article_vectors (article_id,dim,vector,norm,model,text_hash,created_ts) "
                     "VALUES (?,?,?,?,?,?,?)", (aid, 3, json.dumps(vec), 1.0, "bge-m3", "h", ts))
    conn.commit()
    return conn


IND = {"id": "T", "name": "test", "sector": "defence_security", "threshold": 1, "keywords": ["pla"]}


def test_keyword_only_returns_just_keyword_hits(corpus):
    ev, total = _evidence(corpus, IND, 168, semantic=False)
    assert total == 1
    assert [e["id"] for e in ev] == [1]
    assert ev[0]["basis"] == "keyword"


def test_hybrid_adds_semantic_tagged_and_firing_unaffected(corpus):
    llm = FakeLLM(embed=lambda t: [1, 0, 0])
    ev, total = _evidence(corpus, IND, 168, semantic=True, llm=llm, min_sim=0.55)
    assert total == 1                                    # keyword_total unchanged by semantic
    bases = {e["id"]: e["basis"] for e in ev}
    assert bases[1] == "keyword"
    assert bases[2] == "semantic"                        # id2 recalled by similarity
    assert 3 not in bases                                # wrong sector, excluded
    sem = next(e for e in ev if e["id"] == 2)
    assert sem["sim"] == 1.0


def test_cross_sector_gate(corpus):
    llm = FakeLLM(embed=lambda t: [1, 0, 0])
    # id3 (economy_trade) is excluded by default sector gate...
    ev, _ = _evidence(corpus, IND, 168, semantic=True, llm=llm, min_sim=0.55, cross_sector=False)
    assert 3 not in {e["id"] for e in ev}
    # ...but reachable when cross_sector is honored
    ev2, _ = _evidence(corpus, IND, 168, semantic=True, llm=llm, min_sim=0.55, cross_sector=True)
    assert 3 in {e["id"] for e in ev2}


def test_semantic_skipped_when_not_firing(corpus):
    # threshold high enough that keyword_total < threshold -> no semantic embed attempt
    ind = {**IND, "threshold": 5}
    calls = []
    llm = FakeLLM(embed=lambda t: (calls.append(t), [1, 0, 0])[1])
    ev, total = _evidence(corpus, ind, 168, semantic=True, llm=llm)
    assert total == 1
    assert calls == []                                   # never embedded (sub-threshold)
