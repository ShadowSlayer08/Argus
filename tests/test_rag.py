"""RAG ask() — grounding, refusal, citation integrity, ordering. Model fully mocked."""
import json

import pytest

from trinetra import rag, cluster
from trinetra.config import now_ts
from tests.conftest import FakeLLM, insert_article


class FakeCyber:
    def __init__(self, qvec, answer, embed_model="bge-m3", model="test-model"):
        self._llm = FakeLLM(embed=lambda t: qvec, gen=lambda p: answer,
                            embed_model=embed_model, model=model)

    def llm_for(self, task):
        return self._llm

    def embed(self, text):
        return self._llm.embed(text)


@pytest.fixture
def corpus(conn):
    """Two articles with known vectors: id 10 weakly aligned, id 20 strongly aligned to [1,0,0]."""
    cluster.migrate(conn)
    ts = now_ts() - 3600                                  # within the default 30d window
    insert_article(conn, id=10, title="weak match", source="WeakSrc", link="https://w", ts=ts)
    insert_article(conn, id=20, title="strong match", source="StrongSrc", link="https://s", ts=ts)
    for aid, vec in [(10, [0.45, 0.893, 0.0]), (20, [1.0, 0.0, 0.0])]:
        conn.execute("INSERT INTO article_vectors (article_id,dim,vector,norm,model,text_hash,created_ts) "
                     "VALUES (?,?,?,?,?,?,?)", (aid, 3, json.dumps(vec), 1.0, "bge-m3", "h", 1_700_000_000))
    conn.commit()
    return conn


def _patch(monkeypatch, qvec, answer):
    monkeypatch.setattr(rag, "cyber", lambda host=None: FakeCyber(qvec, answer))


def test_no_vectors_returns_error(conn, monkeypatch):
    cluster.migrate(conn)                       # table exists but empty
    _patch(monkeypatch, [1, 0, 0], "x")
    out = rag.ask(conn, "q")
    assert out["answer"] is None and "no embeddings" in out["error"]


def test_thin_evidence_refuses_with_no_sources(corpus, monkeypatch):
    # query aligns to id20 at cosine 0.42 — a HIT (>= min_sim 0.40) but below the
    # answer bar (answer_min 0.50) -> programmatic refusal, not the model's say-so.
    _patch(monkeypatch, [0.42, 0.10, 0.902], "the model would have answered, but evidence is thin")
    out = rag.ask(corpus, "weakly related question")
    assert out["answer"] == rag.REFUSAL
    assert out["sources"] == [] and out["retrieved"] == []


def test_cited_answer_lists_only_cited_source(corpus, monkeypatch):
    _patch(monkeypatch, [1, 0, 0], "China is doing things [1].")
    out = rag.ask(corpus, "what is happening")
    assert out["answer"].startswith("China")
    assert [s["source"] for s in out["sources"]] == ["StrongSrc"]   # [1] = top hit
    assert out["uncited"] is False


def test_uncited_answer_attaches_no_sources(corpus, monkeypatch):
    _patch(monkeypatch, [1, 0, 0], "China is doing things.")        # no [n] citation
    out = rag.ask(corpus, "what is happening")
    assert out["sources"] == []                                    # NOT all retrieved
    assert out["uncited"] is True


def test_model_refusal_string_yields_no_sources(corpus, monkeypatch):
    _patch(monkeypatch, [1, 0, 0], rag.REFUSAL)
    out = rag.ask(corpus, "what is happening")
    assert out["sources"] == []
    assert out["uncited"] is False


def test_out_of_range_citation_excluded_from_sources(corpus, monkeypatch):
    _patch(monkeypatch, [1, 0, 0], "Claim [9].")                   # only 1-2 passages exist
    out = rag.ask(corpus, "what is happening")
    assert out["sources"] == []                                    # [9] is out of range
    assert out["uncited"] is True


def test_ordering_follows_similarity_not_rowid(corpus, monkeypatch):
    # query [1,0,0]: id 20 (sim 1.0) must be passage [1], id 10 (sim 0.45) passage [2]
    _patch(monkeypatch, [1, 0, 0], "x [1][2].")
    out = rag.ask(corpus, "what is happening")
    assert [r["source"] for r in out["retrieved"]] == ["StrongSrc", "WeakSrc"]


def test_bad_since_window_is_clean_error(corpus, monkeypatch):
    _patch(monkeypatch, [1, 0, 0], "x")
    out = rag.ask(corpus, "q", since="garbage")
    assert out["answer"] is None and "bad time window" in out["error"]


def test_ask_entity_grounds_and_cites(conn, monkeypatch):
    ts = now_ts() - 3600
    insert_article(conn, id=1, title="Lazarus targets Indian banks", summary="APT38 activity",
                   source="The Record", reliability="A", ts=ts, link="https://r/1",
                   entities=json.dumps({"actor": ["Lazarus"]}))
    insert_article(conn, id=2, title="unrelated headline", ts=ts, entities="{}", link="https://r/2")
    _patch(monkeypatch, [1, 0, 0], "Lazarus is a DPRK APT hitting Indian banks [1].")
    out = rag.ask_entity(conn, "Lazarus")
    assert out["answer"].startswith("Lazarus")
    assert [s["source"] for s in out["sources"]] == ["The Record"]     # only the cited passage
    assert out["retrieved"][0]["title"] == "Lazarus targets Indian banks"


def test_ask_entity_no_mentions_refuses(conn, monkeypatch):
    _patch(monkeypatch, [1, 0, 0], "should never be reached")
    out = rag.ask_entity(conn, "NonexistentActor")
    assert out["answer"] == rag.REFUSAL and out["sources"] == []
