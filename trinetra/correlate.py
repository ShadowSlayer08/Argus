"""Entity correlation graph — entities as nodes, co-occurrence as edges (backlog #3).

The "all things are connected" layer. Works off the entities already extracted
per article (articles.entities, a JSON {type: [names]} from enrich.py). Two
entities are linked when they appear in the SAME article; edge weight = number
of co-occurring articles. Surfaces 'China x cyber x sanctions'-style linkages.

Pure stdlib — no neo4j, no networkx. At this corpus size an in-memory graph is
instant and keeps the tool local / zero-infra (INV #7). Computed at request time
from the articles table (no extra table, no embedding) — fail-soft and additive.
"""
from __future__ import annotations

import json
import sqlite3
from itertools import combinations

from .config import parse_since

# entity types we graph (from sectors.yaml gazetteer + KEV). Order = legend order.
ENTITY_TYPES = ("country", "actor", "org", "vuln")


def build_graph(conn: sqlite3.Connection, *, since: str = "7d", sector: str | None = None,
                top_nodes: int = 48, min_weight: int = 1) -> dict:
    """Co-occurrence graph of entities in the window.

    Returns {nodes:[{id,label,type,count,degree}], edges:[{source,target,weight}],
    stats:{entities,links}}. Keeps the top_nodes entities by article count and the
    edges among them with weight >= min_weight.
    """
    cutoff = parse_since(since)
    q = ("SELECT id, entities, sectors FROM articles "
         "WHERE processed=1 AND entities IS NOT NULL AND entities != '{}'")
    params: list = []
    if cutoff:
        q += " AND published_ts >= ?"
        params.append(cutoff)
    rows = conn.execute(q, params).fetchall()

    node_type: dict = {}
    node_count: dict = {}
    edge_w: dict = {}
    for r in rows:
        if sector and f'"{sector}"' not in (r["sectors"] or "[]"):
            continue
        ents = json.loads(r["entities"] or "{}")
        names = set()
        for etype, lst in ents.items():
            for n in lst:
                node_type.setdefault(n, etype)
                node_count[n] = node_count.get(n, 0) + 1
                names.add(n)
        for a, b in combinations(sorted(names), 2):       # undirected, sorted key
            edge_w[(a, b)] = edge_w.get((a, b), 0) + 1

    top = sorted(node_count, key=lambda n: (-node_count[n], n))[:top_nodes]
    topset = set(top)
    edges = [{"source": a, "target": b, "weight": w}
             for (a, b), w in edge_w.items()
             if w >= min_weight and a in topset and b in topset]

    degree: dict = {}
    for e in edges:
        degree[e["source"]] = degree.get(e["source"], 0) + 1
        degree[e["target"]] = degree.get(e["target"], 0) + 1
    nodes = [{"id": n, "label": n, "type": node_type.get(n, "org"),
              "count": node_count[n], "degree": degree.get(n, 0)} for n in top]
    return {"nodes": nodes, "edges": edges,
            "stats": {"entities": len(node_count), "links": len(edges)}}


def top_links(conn: sqlite3.Connection, *, since: str = "7d", limit: int = 15) -> list:
    """Strongest entity linkages (for the CLI / a text summary)."""
    g = build_graph(conn, since=since, top_nodes=200)
    return sorted(g["edges"], key=lambda e: -e["weight"])[:limit]
