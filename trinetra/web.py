"""Local web dashboard — the GUI front end for TRINETRA.

Backlog #8 ("optional local web viewer"). Pure stdlib (http.server) so it adds
NO dependency and never leaves the box (INV #7: stay local). Binds 127.0.0.1.

The page lives in trinetra/static/{index.html,style.css,app.js}; web.py serves
those and bakes the current payload into index.html on load (the /*__DATA__*/null
token). LIVE: the page re-fetches /api/data on an interval. Three views (INV #8):
COMMANDER BLUF, DETAILED INTSUM, and EVENTS (clustered "N outlets -> one story"
with cross-cluster framing spread). Data is baked so it also renders as a static
snapshot without the server.

    python trinetra.py serve            # http://127.0.0.1:8787
"""
from __future__ import annotations

import json
import sqlite3
import threading
import webbrowser
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs

from . import alerts, analytics, cluster, correlate, digest, ingest_ioc, notes
from .config import load_indicators, load_sectors, now_ts
from .db import connect
from .enrich import match_term

HOST = "127.0.0.1"            # local only — never bind a public interface
DEFAULT_PORT = 8787
_ALLOWED_SINCE = {"24h", "3d", "7d", "30d", "90d", ""}   # "" = all time
STATIC_DIR = Path(__file__).resolve().parent / "static"
_STATIC_TYPES = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
                 ".js": "text/javascript; charset=utf-8", ".json": "application/json",
                 ".svg": "image/svg+xml", ".ico": "image/x-icon"}


def _safe_json(s, default):
    """json.loads that degrades to `default` on a corrupt/legacy row (never raises)."""
    try:
        return json.loads(s) if s else default
    except (ValueError, TypeError):
        return default


def _labels() -> dict:
    return {k: b.get("label", k) for k, b in load_sectors().get("sectors", {}).items()}


def _has_column(conn: sqlite3.Connection, table: str, col: str) -> bool:
    return any(r["name"] == col for r in conn.execute(f"PRAGMA table_info({table})"))


def _has_table(conn: sqlite3.Connection, table: str) -> bool:
    return conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
    ).fetchone() is not None


def _indicator_evidence(conn: sqlite3.Connection, cap: int = 12) -> dict:
    """For each I&W indicator, the articles that match it (for drill-down)."""
    cfg = load_indicators()
    cutoff = now_ts() - cfg.get("window_hours", 168) * 3600
    rows = conn.execute(
        "SELECT title, summary, source, reliability, link, region, sectors "
        "FROM articles WHERE processed=1 AND published_ts >= ? ORDER BY priority DESC",
        (cutoff,),
    ).fetchall()
    out: dict = {}
    for ind in cfg.get("indicators", []):
        sector, kws, ev = ind.get("sector"), ind.get("keywords", []), []
        for r in rows:
            if sector and f'"{sector}"' not in (r["sectors"] or "[]"):
                continue
            if any(match_term(f"{r['title']} {r['summary'] or ''}".lower(), k) for k in kws):
                ev.append({"title": r["title"], "source": r["source"],
                           "reliability": r["reliability"], "link": r["link"],
                           "region": r["region"]})
            if len(ev) >= cap:
                break
        out[ind["id"]] = ev
    return out


def collect(conn: sqlite3.Connection, since: str = "7d") -> dict:
    """Assemble the full dashboard payload from the analytics + cluster layers."""
    labels = _labels()
    has_llm = _has_column(conn, "articles", "llm_summary")
    has_judgments = _has_table(conn, "judgments")
    has_events = _has_table(conn, "events")

    has_tr = _has_column(conn, "articles", "llm_translation")
    total = conn.execute("SELECT COUNT(*) c FROM articles").fetchone()["c"]
    proc = conn.execute("SELECT COUNT(*) c FROM articles WHERE processed=1").fetchone()["c"]
    india = conn.execute("SELECT COUNT(*) c FROM articles WHERE region='india'").fetchone()["c"]
    world = conn.execute("SELECT COUNT(*) c FROM articles WHERE region='world'").fetchone()["c"]
    last_ingest = conn.execute("SELECT MAX(fetched_ts) m FROM articles").fetchone()["m"]
    last_judge = (conn.execute("SELECT MAX(created_ts) m FROM judgments").fetchone()["m"]
                  if has_judgments else None)

    rows = analytics.dedupe_by_title(analytics.top_articles(conn, since=since, top=160))
    top = []
    for r in rows:
        keys = json.loads(r["sectors"] or "[]")
        ents = json.loads(r["entities"] or "{}")
        item = {
            "title": r["title"], "link": r["link"], "source": r["source"],
            "cluster": r["cluster"], "country": r["country"],
            "reliability": r["reliability"], "region": r["region"],
            "priority": round(r["priority"], 1), "ts": r["published_ts"],
            "sectors": [labels.get(k, k) for k in keys], "sector_keys": keys,
            "entities": [n for v in ents.values() for n in v][:6],
            "summary": (r["summary"] or "")[:500],
        }
        if has_llm:
            item["llm_summary"] = r["llm_summary"] or ""
            item["llm_stance"] = r["llm_stance"] or ""
            item["llm_bias"] = r["llm_bias"] or ""
        if has_tr and (r["llm_translation"] or ""):
            item["llm_translation"] = r["llm_translation"]
            item["llm_lang"] = r["llm_lang"] or "?"
        top.append(item)

    sec_counts: dict = {}
    for r in rows:
        for k in json.loads(r["sectors"] or "[]"):
            sec_counts[k] = sec_counts.get(k, 0) + 1
    sectors = sorted(({"key": k, "label": labels.get(k, k), "count": v}
                      for k, v in sec_counts.items()), key=lambda d: -d["count"])

    indicators = analytics.firing_indicators(conn)
    evmap = _indicator_evidence(conn)
    for i in indicators:
        i["evidence"] = evmap.get(i["id"], [])
    raw_momentum = analytics.momentum(conn)
    momentum = [{"sector": labels.get(m["sector"], m["sector"]), "current": m["current"],
                 "previous": m["previous"], "delta": m["delta"]}
                for m in raw_momentum]
    coverage = [{"cluster": r["cluster"], "n": r["n"]}
                for r in analytics.coverage_spread(conn, since=since)]

    judgments = []
    if has_judgments:
        seen = set()
        for j in conn.execute("SELECT * FROM judgments ORDER BY created_ts DESC"):
            if j["indicator_id"] in seen:
                continue
            seen.add(j["indicator_id"])
            jk = set(j.keys())
            g = lambda k: j[k] if k in jk else None   # tolerate a pre-consensus schema
            judgments.append({
                "indicator_id": j["indicator_id"], "name": j["name"],
                "probability": j["probability"], "confidence": j["confidence"],
                "text": j["judgment"], "model": j["model"],
                "drivers": _safe_json(j["drivers"], []),
                "evidence": _safe_json(j["evidence"], []),
                "agreement": g("agreement"),
                "model_a": g("model_a"), "prob_a": g("prob_a"), "conf_a": g("conf_a"),
                "model_b": g("model_b"), "prob_b": g("prob_b"), "conf_b": g("conf_b"),
            })

    events = cluster.events_payload(conn, since=since, labels=labels) if has_events else []
    events_meta = cluster.events_meta(conn) if has_events else {}
    if events and _has_table(conn, "event_judgments"):        # attach estimative event judgments
        ejmap = {r["event_id"]: {"probability": r["probability"], "confidence": r["confidence"],
                                 "text": r["judgment"], "drivers": _safe_json(r["drivers"], [])}
                 for r in conn.execute("SELECT event_id, probability, confidence, judgment, drivers "
                                       "FROM event_judgments")}
        for e in events:
            if e["id"] in ejmap:
                e["judgment"] = ejmap[e["id"]]

    has_iocs = _has_table(conn, "iocs")
    iocs = ingest_ioc.overview(conn, since=since) if has_iocs else None
    ioc_meta = ingest_ioc.meta(conn) if has_iocs else {}

    graph = correlate.build_graph(conn, since=since, include_iocs=has_iocs)
    # "what changed" deltas — reuse the indicators/momentum computed above (cheap)
    changes = digest.whats_changed(conn, indicators=indicators, momentum=raw_momentum)

    source_health = analytics.source_health(conn, days=7)
    trends = {"volume": analytics.daily_volume(conn, days=14), "snapshots": []}
    if _has_table(conn, "snapshots"):
        snaps = conn.execute("SELECT created_ts, n_articles, n_india_iocs, firing FROM snapshots "
                             "ORDER BY created_ts DESC LIMIT 60").fetchall()
        trends["snapshots"] = [{"ts": r["created_ts"], "n_articles": r["n_articles"],
                                "n_india_iocs": r["n_india_iocs"] or 0,
                                "firing": len(_safe_json(r["firing"], []))} for r in reversed(snaps)]

    return {
        "generated_ts": now_ts(),
        "generated": datetime.now(timezone.utc).strftime("%H:%M:%S UTC"),
        "since": since, "has_llm": has_llm, "has_events": has_events,
        "has_iocs": has_iocs,
        "stats": {"total": total, "processed": proc, "india": india, "world": world,
                  "firing": sum(1 for i in indicators if i["firing"]),
                  "events": len(events),
                  "divergent": cluster.divergent_count(conn, since) if has_events else 0,
                  "entities": graph["stats"]["entities"], "links": graph["stats"]["links"],
                  "iocs": iocs["total"] if iocs else 0,
                  "iocs_india": iocs["india_nexus"] if iocs else 0},
        "status": {"last_ingest": last_ingest, "last_judge": last_judge,
                   "events_built": events_meta.get("built_ts"),
                   "last_ioc": ioc_meta.get("fetched_ts")},
        "top": top, "sectors": sectors, "indicators": indicators,
        "momentum": momentum, "coverage": coverage, "judgments": judgments,
        "events": events, "events_meta": events_meta, "graph": graph, "iocs": iocs,
        "changes": changes,
        "alerts": {"recent": alerts.recent(conn, 8), "unseen": alerts.unseen_count(conn)},
        "trends": trends, "source_health": source_health,
        "annotations": notes.by_target(conn),        # target-key -> [{note, pinned}] (Phase 14)
        "totals": {                                   # all-time counts -> honest "N exist outside this window" empty states
            "events": (conn.execute("SELECT COUNT(*) c FROM events").fetchone()["c"] if has_events else 0),
            "iocs": (conn.execute("SELECT COUNT(*) c FROM iocs").fetchone()["c"] if has_iocs else 0),
        },
    }


def search(conn: sqlite3.Connection, q: str, limit: int = 8) -> dict:
    """Global search across articles + IOCs + events. Cheap LIKE match, capped."""
    q = (q or "").strip()[:100]
    if len(q) < 2:
        return {"q": q, "articles": [], "iocs": [], "events": []}
    like = f"%{q}%"
    articles = [{"title": r["title"], "link": r["link"], "source": r["source"],
                 "region": r["region"], "priority": round(r["priority"] or 0, 1)}
                for r in conn.execute(
                    "SELECT title,link,source,region,priority FROM articles "
                    "WHERE processed=1 AND (title LIKE ? OR summary LIKE ?) "
                    "ORDER BY priority DESC LIMIT ?", (like, like, limit))]
    iocs = []
    if _has_table(conn, "iocs"):
        iocs = [{"indicator": r["indicator"], "ioc_type": r["ioc_type"], "threat": r["threat"],
                 "country": r["country"], "india_nexus": r["india_nexus"]}
                for r in conn.execute(
                    "SELECT indicator,ioc_type,threat,country,india_nexus FROM iocs "
                    "WHERE indicator LIKE ? OR threat LIKE ? LIMIT ?", (like, like, limit))]
    events = []
    if _has_table(conn, "events"):
        events = [{"id": r["id"], "title": r["title"], "size": r["size"]}
                  for r in conn.execute(
                      "SELECT id,title,size FROM events WHERE title LIKE ? "
                      "ORDER BY top_priority DESC LIMIT ?", (like, limit))]
    return {"q": q, "articles": articles, "iocs": iocs, "events": events}


def _index_html() -> str:
    return (STATIC_DIR / "index.html").read_text(encoding="utf-8")


def render_page(data: dict) -> str:
    # Safe inline embedding: neutralize sequences that could break out of <script>.
    blob = (json.dumps(data)
            .replace("</", "<\\/").replace("<!--", "<\\!--").replace("<script", "<\\script"))
    return _index_html().replace("/*__DATA__*/null", blob)


class _Handler(BaseHTTPRequestHandler):
    server_version = "TRINETRA/1.0"

    def _send(self, body: bytes, ctype: str):
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        try:
            parts = urlparse(self.path)
            path, qs = parts.path, parse_qs(parts.query, keep_blank_values=True)  # keep `since=` (all-time)
            since = qs.get("since", [self.server.since])[0]
            if since not in _ALLOWED_SINCE:
                since = self.server.since
            if path.startswith("/static/"):
                base = STATIC_DIR.resolve()
                target = (STATIC_DIR / path[len("/static/"):]).resolve()
                if not target.is_relative_to(base) or not target.is_file():
                    self.send_error(404, "not found")
                else:
                    self._send(target.read_bytes(),
                               _STATIC_TYPES.get(target.suffix.lower(), "application/octet-stream"))
                return
            conn = connect()
            try:
                if path in ("/", "/index.html"):
                    self._send(render_page(collect(conn, self.server.since)).encode("utf-8"),
                               "text/html; charset=utf-8")
                elif path in ("/api/data", "/api/data.json"):
                    self._send(json.dumps(collect(conn, since)).encode("utf-8"),
                               "application/json")
                elif path == "/health":
                    self._send(json.dumps(_health()).encode("utf-8"), "application/json")
                elif path == "/api/alerts/seen":
                    alerts.mark_seen(conn)
                    self._send(b'{"ok":true}', "application/json")
                elif path == "/api/search":
                    sq = (qs.get("q", [""])[0] or "").strip()[:100]
                    self._send(json.dumps(search(conn, sq)).encode("utf-8"), "application/json")
                elif path == "/api/ask":
                    from . import rag           # live retrieve+answer (local; may take seconds)
                    ent = (qs.get("entity", [""])[0] or "").strip()[:120]
                    q = (qs.get("q", [""])[0] or "").strip()[:2000]   # cap before embed/prompt
                    if ent:
                        self._send(json.dumps(rag.ask_entity(conn, ent)).encode("utf-8"), "application/json")
                    elif q:
                        self._send(json.dumps(rag.ask(conn, q)).encode("utf-8"), "application/json")
                    else:
                        self._send(b'{"error":"empty question"}', "application/json")
                else:
                    self.send_error(404, "not found")
            finally:
                conn.close()
        except Exception as exc:        # one bad request must not kill a worker
            print(f"  [serve-err] {self.path}: {type(exc).__name__}: {exc}")
            try:
                self.send_error(500, "internal error")
            except Exception:
                pass

    def do_POST(self):
        try:
            parts = urlparse(self.path)
            if parts.path != "/api/annotate":
                self.send_error(404, "not found")
                return
            length = int(self.headers.get("Content-Length", 0) or 0)
            if length <= 0 or length > 8192:                    # local single-user; a note is tiny
                self.send_error(413, "bad length")
                return
            data = json.loads(self.rfile.read(length).decode("utf-8", "replace") or "{}")
            target = (data.get("target") or "").strip()[:400]
            note = (data.get("note") or "").strip()[:1000]
            pinned = bool(data.get("pinned"))
            conn = connect()
            try:
                nid = notes.add(conn, target, note, pinned=pinned)
            finally:
                conn.close()
            self._send(json.dumps({"ok": bool(nid), "id": nid}).encode("utf-8"), "application/json")
        except Exception as exc:            # one bad POST must not kill a worker
            print(f"  [serve-err POST] {self.path}: {type(exc).__name__}: {exc}")
            try:
                self.send_error(500, "internal error")
            except Exception:
                pass

    def log_message(self, *args):
        pass


def _health() -> dict:
    """Liveness for the dashboard status strip (server + local model)."""
    ollama, model = False, None
    try:
        from .enrich_llm import available, DEFAULT_MODEL
        models = available()
        ollama = models is not None
        model = DEFAULT_MODEL if ollama else None
    except Exception:                   # noqa: BLE001 - health must never raise
        pass
    return {"ok": True, "ollama": ollama, "model": model, "server_ts": now_ts()}


def _auto_refresh_loop(minutes: int):
    """Background data refresh while serving — news + a light IOC pull + GeoIP.
    Fail-soft: any error is logged, the loop keeps going (the dashboard re-polls)."""
    import time
    while True:
        time.sleep(max(1, minutes) * 60)
        try:
            from .ingest import ingest
            from . import ingest_ioc, geoip
            rep = ingest()
            try:
                ingest_ioc.ingest_ioc("feodo")
                if geoip.load() is not None:
                    c = connect()
                    try:
                        geoip.backfill(c)
                    finally:
                        c.close()
            except Exception:  # noqa: BLE001 - IOC refresh is best-effort
                pass
            try:
                c = connect()
                try:
                    alerts.check(c)                         # fire tripwires on fresh data
                finally:
                    c.close()
            except Exception:  # noqa: BLE001
                pass
            stamp = datetime.now(timezone.utc).strftime("%H:%M:%S")
            print(f"  [auto] +{rep.get('added', 0)} articles @ {stamp} UTC")
        except Exception as exc:  # noqa: BLE001 - a refresh failure must not stop serving
            print(f"  [auto] refresh error: {exc}")


def serve(port: int = DEFAULT_PORT, since: str = "7d", open_browser: bool = True,
          auto_min: int = 0):
    httpd = ThreadingHTTPServer((HOST, port), _Handler)
    httpd.since = since
    url = f"http://{HOST}:{port}"
    print(f"[serve] TRINETRA dashboard -> {url}  (Ctrl-C to stop)")
    print(f"[serve] local only, bound to {HOST} — nothing leaves the box")
    if auto_min and auto_min > 0:
        threading.Thread(target=_auto_refresh_loop, args=(auto_min,), daemon=True).start()
        print(f"[serve] auto-refresh ON — pulling fresh data every {auto_min} min")
    if open_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n[serve] stopped")
    finally:
        httpd.server_close()
