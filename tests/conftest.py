"""Shared test fixtures. No live network — the local model is always mocked."""
import sqlite3

import pytest

from trinetra import db


@pytest.fixture
def conn():
    """An in-memory DB with the TRINETRA schema (foreign keys on)."""
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys = ON")
    c.executescript(db.SCHEMA)
    yield c
    c.close()


def insert_article(conn, *, id=None, title="t", summary="", source="Src", cluster="c",
                   country="IN", reliability="B", region="india", priority=1.0,
                   ts=1_700_000_000, sectors="[]", entities="{}", processed=1, link=None):
    """Insert a fully-formed (already-enriched) article row for deterministic tests."""
    link = link or f"https://example.test/{id or title}"
    cur = conn.execute(
        "INSERT INTO articles (id, source, title, link, summary, published, published_ts, "
        "fetched_ts, country, cluster, reliability, processed, sectors, region, "
        "india_relevance, entities, priority) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (id, source, title, link, summary, "2024-01-01", ts, ts, country, cluster,
         reliability, processed, sectors, region, 0, entities, priority))
    conn.commit()
    return cur.lastrowid


class FakeLLM:
    """A deterministic stand-in for trinetra.llm.LLM — no network.

    embed() returns a small reproducible vector from the text; generate()/json()
    return whatever the test queued. embed_model/model are set so model-matched
    queries work.
    """
    def __init__(self, *, embed=None, gen=None, jsn=None,
                 embed_model="bge-m3", model="test-model", host="http://127.0.0.1:11434"):
        self.embed_model = embed_model
        self.model = model
        self.host = host
        self._embed = embed
        self._gen = gen
        self._json = jsn

    def embed(self, text, **kw):
        if self._embed is not None:
            return self._embed(text) if callable(self._embed) else self._embed
        h = abs(hash(text))
        return [((h >> (i * 3)) & 7) / 7.0 for i in range(8)]

    def generate(self, prompt, **kw):
        return self._gen(prompt) if callable(self._gen) else self._gen

    def json(self, prompt, **kw):
        return self._json(prompt) if callable(self._json) else self._json

    def models(self):
        return [self.model, self.embed_model]


@pytest.fixture
def fake_llm():
    return FakeLLM
