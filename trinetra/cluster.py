"""Event clustering — collapse "N outlets -> one story" and measure framing spread.

Backlog #2. Embeds each article's title+summary with the local embedder (bge-m3
via the shared brain), caches the 1024-dim vectors, links near-duplicate coverage
by cosine similarity (connected-components / union-find, so the result is
DETERMINISTIC), assigns articles.event_id, and computes a FRAMING-SPREAD metric:
which source-clusters (in-left / in-right / state-china / intl-western …) cover the
SAME event and how their stored stance differs — the real cross-spectrum bias signal.

INVARIANTS:
  #2  articles.cluster stays the free-form SOURCE grouping; event identity is the
      SEPARATE articles.event_id + events table. Framing groups on DISTINCT cluster,
      so a new source-cluster string needs no code change.
  #6  events + framing are COMPUTED from embeddings + stored stance; nothing invented.
      Absence of stance is reported as "unrated", never as consensus.
  #3/#7  pure-stdlib + local-only (inherited from the brain); embedder down -> skip
      and degrade; serving never calls the brain (reads the pre-built events table).
"""
from __future__ import annotations

import hashlib
import json
import math
import sqlite3

from .config import now_ts, parse_since
from .llm import LLM, load_config as load_llm_config

DEFAULT_THRESHOLD = 0.70
DEFAULT_WINDOW_DAYS = 14
DEFAULT_MIN_SIZE = 2
DEFAULT_MAX_EVENTS = 60

CANON_STANCE = ("pro-India", "neutral", "anti-India", "adversary-framing")
_POLARITY = {"pro-India": 1, "neutral": 0, "anti-India": -1, "adversary-framing": -1}
_GRADES = "ABCDEF"


# --- config -----------------------------------------------------------------

def _cluster_cfg() -> dict:
    return (load_llm_config().get("cluster") or {})


# --- migration (additive + idempotent; mirrors enrich_llm.migrate) ----------

def migrate(conn: sqlite3.Connection) -> None:
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(articles)")}
    if "event_id" not in cols:
        conn.execute("ALTER TABLE articles ADD COLUMN event_id INTEGER")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS article_vectors (
            article_id INTEGER PRIMARY KEY REFERENCES articles(id) ON DELETE CASCADE,
            dim        INTEGER NOT NULL,
            vector     TEXT    NOT NULL,
            norm       REAL    NOT NULL,
            model      TEXT    NOT NULL,
            text_hash  TEXT    NOT NULL,
            created_ts INTEGER NOT NULL
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS events (
            id            INTEGER PRIMARY KEY,
            title         TEXT,
            size          INTEGER NOT NULL,
            members       TEXT NOT NULL,   -- JSON list of compact member objects
            spread        TEXT NOT NULL,   -- JSON framing-spread snapshot
            sectors       TEXT,            -- JSON list[str] union of member sector KEYS
            regions       TEXT,            -- JSON {"india":n,"world":m}
            top_priority  REAL,
            first_ts      INTEGER,
            last_ts       INTEGER,
            n_clusters    INTEGER,
            divergence    INTEGER NOT NULL DEFAULT 0,
            threshold     REAL,
            model         TEXT,
            created_ts    INTEGER NOT NULL
        )
    """)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_articles_event ON articles(event_id)")
    conn.commit()


# --- vector math (pure stdlib, no numpy) ------------------------------------

def _norm(v: list[float]) -> float:
    return math.sqrt(sum(x * x for x in v)) or 1.0


def _dot(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b))


def _unit(v: list[float]) -> list[float] | None:
    n = math.sqrt(sum(x * x for x in v))
    if n == 0.0:
        return None
    return [x / n for x in v]


def cosine(a: list[float], b: list[float]) -> float:
    """Cosine similarity; 0.0 on empty / mismatched / zero vectors."""
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = na = nb = 0.0
    for x, y in zip(a, b):
        dot += x * y
        na += x * x
        nb += y * y
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (math.sqrt(na) * math.sqrt(nb))


# --- embedding (incremental, fail-soft) -------------------------------------

def _embed_text(row: sqlite3.Row) -> str:
    return f"{row['title']}. {(row['summary'] or '')[:800]}"


def embed_new(conn: sqlite3.Connection, llm: LLM, *, limit: int | None = None,
              force: bool = False) -> dict:
    """Embed processed articles lacking a CURRENT vector (text_hash + model match).

    Incremental — only new/changed rows hit the brain. Per-row commit (resumable).
    INV #3: brain().embed() returns None on failure -> counted skipped, never raises.
    """
    migrate(conn)
    model = llm.embed_model
    if force:
        conn.execute("DELETE FROM article_vectors")
        conn.commit()
    cached = {r["article_id"]: (r["text_hash"], r["model"])
              for r in conn.execute("SELECT article_id, text_hash, model FROM article_vectors")}
    rows = conn.execute(
        "SELECT id, title, summary FROM articles WHERE processed=1 ORDER BY priority DESC"
    ).fetchall()
    embedded = skipped = hit = 0
    for r in rows:
        if limit is not None and embedded >= limit:
            break
        text = _embed_text(r)
        h = hashlib.sha1(text.encode("utf-8")).hexdigest()
        if not force and cached.get(r["id"]) == (h, model):
            hit += 1
            continue
        vec = llm.embed(text)                       # fail-soft: None if brain/model down
        if not vec:
            skipped += 1
            continue
        conn.execute(
            "INSERT INTO article_vectors (article_id,dim,vector,norm,model,text_hash,created_ts) "
            "VALUES (?,?,?,?,?,?,?) ON CONFLICT(article_id) DO UPDATE SET "
            "dim=excluded.dim, vector=excluded.vector, norm=excluded.norm, "
            "model=excluded.model, text_hash=excluded.text_hash, created_ts=excluded.created_ts",
            (r["id"], len(vec), json.dumps(vec), _norm(vec), model, h, now_ts()))
        conn.commit()
        embedded += 1
    return {"candidates": len(rows), "embedded": embedded, "cached": hit,
            "skipped": skipped, "model": model}


# --- clustering (connected components, deterministic) -----------------------

def _components(vectors: list, threshold: float, gate_s: int) -> dict:
    """vectors: [(article_id, unit_vec, published_ts)] in fixed order.

    Edge wherever cosine(dot of unit vecs) >= threshold AND within gate_s seconds.
    Returns {article_id -> root_id}. Order-independent (pure fn of vectors).
    """
    parent = {aid: aid for aid, _, _ in vectors}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[max(ra, rb)] = min(ra, rb)       # lower id wins -> deterministic root

    n = len(vectors)
    for i in range(n):
        ai, vi, ti = vectors[i]
        for j in range(i + 1, n):
            aj, vj, tj = vectors[j]
            if gate_s and ti is not None and tj is not None and abs(ti - tj) > gate_s:
                continue                              # skip only when both timestamps exist
            if _dot(vi, vj) >= threshold:
                union(ai, aj)
    return {aid: find(aid) for aid, _, _ in vectors}


# --- framing-spread (all computed from stored columns) ----------------------

def _has_stance_col(conn: sqlite3.Connection) -> bool:
    return any(r["name"] == "llm_stance" for r in conn.execute("PRAGMA table_info(articles)"))


def _best_grade(a: str | None, b: str | None) -> str | None:
    """Keep the better (lower-letter) Admiralty grade; A beats B beats … beats ?."""
    def rank(g):
        return _GRADES.index(g) if g in _GRADES else len(_GRADES)
    if a is None:
        return b
    if b is None:
        return a
    return a if rank(a) <= rank(b) else b


def _dominant_stance(stances: dict) -> str | None:
    """Mode of the per-cluster stance histogram (CANON_STANCE only).

    Ties break toward larger |polarity| (the more decisive framing), then neutral.
    """
    cand = {s: n for s, n in stances.items() if s in CANON_STANCE}
    if not cand:
        return None
    best_n = max(cand.values())
    tied = [s for s, n in cand.items() if n == best_n]
    return sorted(tied, key=lambda s: (-abs(_POLARITY[s]), _POLARITY[s] != 0))[0]


def _event_record(conn: sqlite3.Connection, member_ids: list, threshold: float,
                  model: str, now: int, has_stance: bool) -> dict:
    """Query the members once and assemble the full events-row dict + spread."""
    qmarks = ",".join("?" * len(member_ids))
    cols = ("id, title, link, source, cluster, reliability, region, priority, "
            "published_ts, sectors" + (", llm_stance" if has_stance else ""))
    rows = conn.execute(
        f"SELECT {cols} FROM articles WHERE id IN ({qmarks})", member_ids).fetchall()
    rows = sorted(rows, key=lambda r: (-(r["priority"] or 0), r["id"]))   # lead = top priority

    by_cluster: dict = {}
    stance_breakdown = {s: 0 for s in CANON_STANCE}
    stance_breakdown["unknown"] = 0
    rel_mix: dict = {}
    sectors: set = set()
    regions = {"india": 0, "world": 0}
    priorities, tss, members = [], [], []
    best_overall = None

    for r in rows:
        c = r["cluster"] or "unknown"
        b = by_cluster.setdefault(c, {"cluster": c, "n": 0, "sources": [],
                                      "stances": {}, "reliability": None})
        b["n"] += 1
        if r["source"] and r["source"] not in b["sources"]:
            b["sources"].append(r["source"])
        st = ((r["llm_stance"] if has_stance else "") or "").strip()
        key = st if st in CANON_STANCE else "unknown"
        stance_breakdown[key] = stance_breakdown.get(key, 0) + 1
        b["stances"][st or "unrated"] = b["stances"].get(st or "unrated", 0) + 1
        b["reliability"] = _best_grade(b["reliability"], r["reliability"])
        best_overall = _best_grade(best_overall, r["reliability"])
        rel_mix[r["reliability"] or "?"] = rel_mix.get(r["reliability"] or "?", 0) + 1
        for k in json.loads(r["sectors"] or "[]"):
            sectors.add(k)
        regions[r["region"]] = regions.get(r["region"], 0) + 1
        if r["priority"] is not None:
            priorities.append(r["priority"])
        if r["published_ts"]:
            tss.append(r["published_ts"])
        members.append({
            "title": r["title"], "link": r["link"], "source": r["source"],
            "cluster": r["cluster"], "reliability": r["reliability"], "region": r["region"],
            "stance": st, "priority": round(r["priority"] or 0, 1), "ts": r["published_ts"],
        })

    source_clusters = sorted(by_cluster.values(), key=lambda d: -d["n"])
    for c in source_clusters:                       # single source of truth for the GUI
        c["dominant"] = _dominant_stance(c["stances"])
    pols = [_POLARITY[c["dominant"]] for c in source_clusters if c["dominant"] in _POLARITY]
    if len(pols) >= 2:
        score, basis = max(pols) - min(pols), "stance"
    else:
        score, basis = 0, "insufficient-stance"

    spread = {
        "source_clusters": source_clusters, "breadth": len(source_clusters),
        "stance_breakdown": stance_breakdown,
        "reliability": {"best": best_overall, "mix": rel_mix},
        "divergence": score >= 2, "divergence_score": score, "divergence_basis": basis,
    }
    return {
        "title": rows[0]["title"], "size": len(rows),
        "members": json.dumps(members), "spread": json.dumps(spread),
        "sectors": json.dumps(sorted(sectors)), "regions": json.dumps(regions),
        "top_priority": max(priorities) if priorities else 0.0,
        "first_ts": min(tss) if tss else None, "last_ts": max(tss) if tss else None,
        "n_clusters": len(source_clusters), "divergence": 1 if score >= 2 else 0,
        "threshold": threshold, "model": model, "created_ts": now,
    }


_EVENT_COLS = ("title size members spread sectors regions top_priority first_ts "
               "last_ts n_clusters divergence threshold model created_ts").split()


# --- build (transactional full rebuild) -------------------------------------

def build_events(conn: sqlite3.Connection, *, threshold: float | None = None,
                 window_days: int | None = None, since: str = "7d",
                 model: str | None = None) -> dict:
    """Cluster cached, model-matched vectors in the window into events (brain-free)."""
    migrate(conn)
    cfg = _cluster_cfg()
    threshold = threshold if threshold is not None else cfg.get("threshold", DEFAULT_THRESHOLD)
    window_days = window_days if window_days is not None else cfg.get("window_days", DEFAULT_WINDOW_DAYS)
    emodel = model or (load_llm_config().get("embed_model") or "")
    gate_s = int(window_days * 86400) if window_days else 0
    cutoff = parse_since(since)
    has_stance = _has_stance_col(conn)

    q = ("SELECT a.id AS id, a.priority AS priority, a.published_ts AS published_ts, "
         "v.vector AS vector FROM articles a JOIN article_vectors v ON v.article_id=a.id "
         "WHERE a.processed=1 AND v.model=? ")
    params = [emodel]
    if cutoff:
        q += "AND a.published_ts >= ? "
        params.append(cutoff)
    q += "ORDER BY a.published_ts ASC, a.id ASC"
    rows = conn.execute(q, params).fetchall()

    vectors = []
    for r in rows:
        u = _unit(json.loads(r["vector"]))
        if u:
            vectors.append((r["id"], u, r["published_ts"]))

    roots = _components(vectors, threshold, gate_s)
    by_root: dict = {}
    for aid, root in roots.items():
        by_root.setdefault(root, []).append(aid)

    now = now_ts()
    events = multi = singletons = contested = 0
    with conn:                                          # one atomic rebuild
        conn.execute("DELETE FROM events")
        conn.execute("UPDATE articles SET event_id = NULL")
        for members in by_root.values():
            rec = _event_record(conn, members, threshold, emodel, now, has_stance)
            cur = conn.execute(
                f"INSERT INTO events ({','.join(_EVENT_COLS)}) "
                f"VALUES ({','.join(':' + c for c in _EVENT_COLS)})", rec)
            eid = cur.lastrowid
            conn.executemany("UPDATE articles SET event_id=? WHERE id=?",
                             [(eid, a) for a in members])
            events += 1
            if rec["size"] > 1:
                multi += 1
            else:
                singletons += 1
            if rec["divergence"]:
                contested += 1
    return {"articles": len(vectors), "events": events, "multi": multi,
            "singletons": singletons, "contested": contested,
            "threshold": threshold, "model": emodel}


def cluster(conn: sqlite3.Connection, *, host: str | None = None, model: str | None = None,
            threshold: float | None = None, window_days: int | None = None,
            since: str = "7d", limit: int | None = None, force: bool = False) -> dict:
    """Orchestrator: migrate -> embed_new -> build_events. The cmd_cluster path."""
    migrate(conn)
    llm = LLM(host=host) if host else LLM()
    if model:
        llm.embed_model = model
    rep_e = embed_new(conn, llm, limit=limit, force=force)
    rep_b = build_events(conn, threshold=threshold, window_days=window_days,
                         since=since, model=llm.embed_model)
    return {**rep_e, **rep_b}


def available(host: str | None = None) -> list | None:
    try:
        return (LLM(host=host) if host else LLM()).models()
    except ValueError:
        return None


# --- read / payload helpers (consumed by web.collect) -----------------------

def events_payload(conn: sqlite3.Connection, *, since: str = "7d", labels: dict,
                   min_size: int | None = None, max_events: int | None = None) -> list:
    """Read pre-built events (no brain, no clustering at request time)."""
    if not any(r["name"] == "events" for r in
               conn.execute("SELECT name FROM sqlite_master WHERE type='table'")):
        return []
    cfg = _cluster_cfg()
    min_size = min_size if min_size is not None else cfg.get("min_size", DEFAULT_MIN_SIZE)
    max_events = max_events if max_events is not None else cfg.get("max_events", DEFAULT_MAX_EVENTS)
    cutoff = parse_since(since)
    out = []
    for row in conn.execute("SELECT * FROM events ORDER BY top_priority DESC"):
        if row["size"] < min_size:
            continue
        if cutoff and row["last_ts"] and row["last_ts"] < cutoff:
            continue
        spread = json.loads(row["spread"] or "{}")
        members = json.loads(row["members"] or "[]")
        span = (round((row["last_ts"] - row["first_ts"]) / 3600)
                if row["first_ts"] and row["last_ts"] else 0)
        out.append({
            "id": row["id"], "title": row["title"],
            "canonical_link": members[0]["link"] if members else "#",
            "size": row["size"], "n_clusters": row["n_clusters"],
            "top_priority": round(row["top_priority"] or 0, 1),
            "first_ts": row["first_ts"], "last_ts": row["last_ts"], "span_h": span,
            "sectors": [labels.get(k, k) for k in json.loads(row["sectors"] or "[]")],
            "regions": json.loads(row["regions"] or "{}"),
            "reliability": spread.get("reliability", {}),
            "divergence": bool(row["divergence"]),
            "divergence_score": spread.get("divergence_score", 0),
            "divergence_basis": spread.get("divergence_basis", ""),
            "stance_breakdown": spread.get("stance_breakdown", {}),
            "source_clusters": spread.get("source_clusters", []),
            "members": members,
        })
        if len(out) >= max_events:
            break
    return out


def events_meta(conn: sqlite3.Connection) -> dict:
    if not any(r["name"] == "events" for r in
               conn.execute("SELECT name FROM sqlite_master WHERE type='table'")):
        return {}
    row = conn.execute(
        "SELECT MAX(created_ts) bt, COUNT(*) n, MAX(threshold) th, MAX(model) m FROM events"
    ).fetchone()
    return {"built_ts": row["bt"], "count": row["n"], "threshold": row["th"], "model": row["m"]}


def query_similar(conn: sqlite3.Connection, query_vec: list, *, since_cutoff: int | None = None,
                  sector: str | None = None, k: int = 8, min_sim: float = 0.55,
                  model: str | None = None) -> list:
    """Top-k (article_id, cosine) for cached vectors near query_vec.

    Semantic retrieval over article_vectors (model-matched, window, optional sector).
    Reuses the clustering vectors — no re-embed. Deterministic (sim desc, id asc).
    The generic primitive a RAG layer queries; returns [] if the query vec is empty.
    """
    qu = _unit(query_vec or [])
    if qu is None:
        return []
    model = model or (load_llm_config().get("embed_model") or "")
    q = ("SELECT a.id AS id, a.sectors AS sectors, v.vector AS vector "
         "FROM articles a JOIN article_vectors v ON v.article_id=a.id "
         "WHERE a.processed=1 AND v.model=?")
    params: list = [model]
    if since_cutoff:
        q += " AND a.published_ts >= ?"
        params.append(since_cutoff)
    out = []
    for r in conn.execute(q, params):
        if sector and f'"{sector}"' not in (r["sectors"] or "[]"):
            continue
        u = _unit(json.loads(r["vector"]))
        if u is None:
            continue
        sim = _dot(qu, u)
        if sim >= min_sim:
            out.append((r["id"], sim))
    out.sort(key=lambda x: (-x[1], x[0]))
    return out[:k]


def divergent_count(conn: sqlite3.Connection, since: str = "7d") -> int:
    """True number of contested events in the window (NOT the capped served slice)."""
    if not any(r["name"] == "events" for r in
               conn.execute("SELECT name FROM sqlite_master WHERE type='table'")):
        return 0
    min_size = _cluster_cfg().get("min_size", DEFAULT_MIN_SIZE)
    cutoff = parse_since(since)
    q = "SELECT COUNT(*) c FROM events WHERE divergence=1 AND size>=?"
    params = [min_size]
    if cutoff:
        q += " AND (last_ts IS NULL OR last_ts>=?)"
        params.append(cutoff)
    return conn.execute(q, params).fetchone()["c"]
