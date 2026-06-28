"""Vector primitives — the reusable retrieval kit (pure stdlib, no numpy).

The cosine/unit/dot math any cyber tool needs, plus a generic SQLite-backed
`VectorStore` (add + cosine query). TRINETRA's `article_vectors` table is one
domain-specific instance of this; another project points a `VectorStore` at its
own table and gets the same `retrieve`. No domain knowledge lives here.
"""
from __future__ import annotations

import json
import math
import sqlite3


def norm(v: list[float]) -> float:
    """L2 norm, floored at 1.0 so it is safe as a divisor for a zero vector."""
    return math.sqrt(sum(x * x for x in v)) or 1.0


def dot(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b))


def unit(v: list[float]) -> list[float] | None:
    """v / |v|, or None for the zero vector (cosine is undefined there)."""
    n = math.sqrt(sum(x * x for x in v))
    if n == 0.0:
        return None
    return [x / n for x in v]


def cosine(a: list[float], b: list[float]) -> float:
    """Cosine similarity; 0.0 on empty / mismatched / zero vectors."""
    if not a or not b or len(a) != len(b):
        return 0.0
    d = na = nb = 0.0
    for x, y in zip(a, b):
        d += x * y
        na += x * x
        nb += y * y
    if na == 0.0 or nb == 0.0:
        return 0.0
    return d / (math.sqrt(na) * math.sqrt(nb))


class VectorStore:
    """Generic cosine vector store over a SQLite table (id TEXT, vector JSON).

    The portable form of TRINETRA's `article_vectors` retrieval: add(id, vec)
    then query(vec) for the top-k nearest by cosine. Row-factory agnostic
    (unpacks positionally). The store owns ONLY ids + vectors; map ids back to
    your own rows in the caller. Deterministic order: sim desc, then id asc.
    """

    def __init__(self, conn: sqlite3.Connection, table: str = "vectors"):
        # isidentifier() blocks injection (no whitespace/quote/semicolon can pass);
        # quoting the name in SQL additionally lets a reserved word ("order") work.
        if not table.isidentifier():
            raise ValueError(f"unsafe table name {table!r}")
        self.conn = conn
        self.table = table
        self._q = f'"{table}"'
        conn.execute(
            f"CREATE TABLE IF NOT EXISTS {self._q} "
            f"(id TEXT PRIMARY KEY, vector TEXT NOT NULL)")

    def add(self, id, vec: list[float]) -> None:
        self.conn.execute(
            f"INSERT INTO {self._q}(id, vector) VALUES(?, ?) "
            f"ON CONFLICT(id) DO UPDATE SET vector=excluded.vector",
            (str(id), json.dumps(list(vec))))

    def query(self, query_vec: list[float], *, k: int = 8, min_sim: float = 0.0) -> list:
        """Top-k (id, similarity) with similarity >= min_sim. [] if query is empty."""
        qu = unit(query_vec or [])
        if qu is None:
            return []
        out = []
        for rid, rvec in self.conn.execute(f"SELECT id, vector FROM {self._q}"):
            u = unit(json.loads(rvec))
            if u is None or len(u) != len(qu):
                continue
            sim = dot(qu, u)
            if sim >= min_sim:
                out.append((rid, sim))
        out.sort(key=lambda x: (-x[1], x[0]))
        return out[:k]


def retrieve(store: VectorStore, query_vec: list[float], *, k: int = 8,
             min_sim: float = 0.0) -> list:
    """Thin alias for store.query — the named 'retrieve' RAG primitive."""
    return store.query(query_vec, k=k, min_sim=min_sim)
