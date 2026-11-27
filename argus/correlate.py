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
# malware/asn come from the IOC layer (cross-layer correlation).
ENTITY_TYPES = ("country", "actor", "org", "vuln", "malware", "asn")

# ISO2 (IOC layer) -> country-entity name (news layer), so a malware family
# hosting infra in IN links to the SAME 'India' node the news graph already uses
# — the bridge that makes the graph cross-layer. Extend freely.
_ISO2_NAME = {
    "IN": "India", "CN": "China", "PK": "Pakistan", "US": "United States",
    "RU": "Russia", "BD": "Bangladesh", "LK": "Sri Lanka", "NP": "Nepal",
    "IR": "Iran", "IL": "Israel", "AF": "Afghanistan", "MM": "Myanmar",
    "GB": "United Kingdom", "UK": "United Kingdom", "DE": "Germany", "FR": "France",
    "JP": "Japan", "KP": "North Korea", "KR": "South Korea",
}


def _has_iocs(conn: sqlite3.Connection) -> bool:
    return conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='iocs'").fetchone() is not None


def _ioc_layer(conn: sqlite3.Connection, cutoff: int | None, top_malware: int = 16):
    """IOC table -> (counts, types, edges). Each indicator links its malware
    family to the hosting country (mapped to the news layer's name) and ASN —
    connecting threat-infrastructure to the geopolitical graph. Computed, honest.

    Capped to the top `top_malware` families by indicator count (keeping only the
    ASNs/countries they touch) so the overlay stays readable, not a hairball."""
    if not _has_iocs(conn):
        return {}, {}, {}
    q = "SELECT threat, country, asn FROM iocs"
    params: list = []
    if cutoff:
        q += " WHERE fetched_ts >= ?"
        params.append(cutoff)
    count: dict = {}
    typ: dict = {}
    ew: dict = {}
    for r in conn.execute(q, params):
        mal = (r["threat"] or "").strip()
        cc = (r["country"] or "").strip().upper()
        cname = _ISO2_NAME.get(cc, cc) if cc else ""
        asn = f"AS{r['asn']}" if r["asn"] is not None else ""
        if mal:
            typ[mal] = "malware"
            count[mal] = count.get(mal, 0) + 1
        if cname:
            typ.setdefault(cname, "country")
            count[cname] = count.get(cname, 0) + 1
        if asn:
            typ[asn] = "asn"
            count[asn] = count.get(asn, 0) + 1
        if mal and cname:
            k = tuple(sorted((mal, cname)))
            ew[k] = ew.get(k, 0) + 1
        if mal and asn:
            k = tuple(sorted((mal, asn)))
            ew[k] = ew.get(k, 0) + 1

    # keep only the top malware families + the ASNs/countries they connect to
    mals = sorted((n for n, t in typ.items() if t == "malware"),
                  key=lambda n: -count[n])[:top_malware]
    malset = set(mals)
    kept_edges: dict = {}
    keep = set(mals)
    for (a, b), w in ew.items():
        m = a if a in malset else (b if b in malset else None)
        if m is None:
            continue
        kept_edges[(a, b)] = w
        keep.add(b if a == m else a)
    count = {n: count[n] for n in keep if n in count}
    typ = {n: typ[n] for n in keep if n in typ}
    return count, typ, kept_edges


def build_graph(conn: sqlite3.Connection, *, since: str = "7d", sector: str | None = None,
                top_nodes: int = 48, min_weight: int = 1, include_iocs: bool = False) -> dict:
    """Co-occurrence graph of entities in the window.

    Returns {nodes:[{id,label,type,count,degree}], edges:[{source,target,weight}],
    stats:{entities,links}}. Keeps the top_nodes entities by article count and the
    edges among them with weight >= min_weight. With include_iocs, also overlays
    the IOC layer (malware↔country↔ASN), bridged to the news country nodes.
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

    if include_iocs:                                   # overlay the IOC layer
        icount, itype, iedges = _ioc_layer(conn, cutoff)
        for n, c in icount.items():
            node_count[n] = node_count.get(n, 0) + c
        for n, t in itype.items():
            node_type.setdefault(n, t)
        for k, w in iedges.items():
            edge_w[k] = edge_w.get(k, 0) + w
        topset |= set(icount)                          # IOC nodes always kept
        _intop = set(top)
        top = top + [n for n in icount if n not in _intop]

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
