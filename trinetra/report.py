"""Export the INTSUM to a shareable file — standalone HTML + Markdown (Phase 9).

Pure stdlib, no new deps. Renders the current brief (BLUF, I&W + estimative
judgments, what-changed, events, threat-infra, momentum, coverage) to a
self-contained, print-friendly HTML (Ctrl-P -> Save as PDF) and/or Markdown.
Reuses the analytics/digest/IOC layers — computed only, no fabrication (INV #6).
"""
from __future__ import annotations

import html
import json
import sqlite3
from datetime import datetime, timezone

from . import analytics, cluster, digest, ingest_ioc
from .config import load_sectors, now_ts, parse_since

_WEP = {"almost certain", "very likely", "likely", "roughly even chance",
        "unlikely", "very unlikely", "remote"}


def _has(conn: sqlite3.Connection, table: str) -> bool:
    return conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone() is not None


def build(conn: sqlite3.Connection, since: str = "7d") -> dict:
    """Assemble the report payload from the existing intel layers."""
    labels = {k: b.get("label", k) for k, b in load_sectors().get("sectors", {}).items()}
    indicators = analytics.firing_indicators(conn)
    momentum = analytics.momentum(conn)
    top = analytics.dedupe_by_title(analytics.top_articles(conn, since=since, top=40))[:15]

    judgments = []
    if _has(conn, "judgments"):
        seen = set()
        for j in conn.execute("SELECT * FROM judgments ORDER BY created_ts DESC"):
            if j["indicator_id"] in seen:
                continue
            seen.add(j["indicator_id"])
            judgments.append({"name": j["name"], "probability": j["probability"],
                              "confidence": j["confidence"], "text": j["judgment"]})

    events = (cluster.events_payload(conn, since=since, labels=labels) if _has(conn, "events") else [])
    events = sorted(events, key=lambda e: (not e.get("divergence"), -e.get("top_priority", 0)))[:10]
    iocs = ingest_ioc.overview(conn, since=since) if _has(conn, "iocs") else None
    changes = digest.whats_changed(conn, lookback="24h", indicators=indicators, momentum=momentum)
    coverage = [{"cluster": r["cluster"], "n": r["n"]} for r in analytics.coverage_spread(conn, since=since)][:14]

    return {
        "generated": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "since": since,
        "stats": {
            "articles": conn.execute("SELECT COUNT(*) c FROM articles WHERE processed=1").fetchone()["c"],
            "firing": sum(1 for i in indicators if i["firing"]),
            "events": len(events),
            "iocs": iocs["total"] if iocs else 0,
            "india_iocs": iocs["india_nexus"] if iocs else 0,
        },
        "top": [{"priority": round(r["priority"] or 0, 1), "source": r["source"],
                 "title": r["title"], "link": r["link"], "region": r["region"]} for r in top],
        "indicators": [i for i in indicators if i["firing"]] or indicators[:6],
        "judgments": judgments,
        "changes": changes,
        "events": events,
        "iocs": iocs,
        "momentum": [{"sector": labels.get(m["sector"], m["sector"]), "delta": m["delta"]}
                     for m in momentum if m["delta"]][:8],
        "coverage": coverage,
    }


# --- Markdown ---------------------------------------------------------------

def to_markdown(d: dict) -> str:
    L = [f"# TRINETRA INTSUM — {d['generated']}",
         f"*window {d['since']} · local · offline · no fabrication*", ""]
    s = d["stats"]
    L.append(f"**{s['articles']} items analysed · {s['firing']} indicators firing · "
             f"{s['events']} events · {s['iocs']} IOCs ({s['india_iocs']} india-nexus)**\n")

    c = d["changes"]
    L.append("## What changed (24h)")
    if c["newly_firing"]:
        L.append(f"- **NEWLY FIRING:** {', '.join(c['newly_firing'])}")
    if c["stopped_firing"]:
        L.append(f"- stopped firing: {', '.join(c['stopped_firing'])}")
    L.append(f"- +{c['deltas']['articles']} articles · {len(c['new_events'])} new events · "
             f"+{c['new_india_iocs']} india-nexus IOCs\n")

    if d["judgments"]:
        L.append("## Estimative judgments")
        for j in d["judgments"]:
            L.append(f"- **{j['name']}** — *{j['probability']}* ({j['confidence']} confidence)  \n  {j['text']}")
        L.append("")

    L.append("## Indicators & warning")
    for i in d["indicators"]:
        flag = "🔴 FIRING" if i["firing"] else ""
        L.append(f"- {i['name']} — {i['hits']}/{i['threshold']} {flag}")
    L.append("")

    L.append("## BLUF — priority items")
    for a in d["top"]:
        tag = "IN" if a["region"] == "india" else "WO"
        L.append(f"- `{a['priority']:>4}` [{tag}] **{a['source']}** — {a['title']}")
    L.append("")

    if d["events"]:
        L.append("## Events (one story, many outlets)")
        for e in d["events"]:
            con = " — **CONTESTED FRAMING**" if e.get("divergence") else ""
            L.append(f"- {e['title']} ({e['size']} sources){con}")
        L.append("")

    io = d["iocs"]
    if io:
        L.append("## Threat infrastructure")
        L.append(f"- {io['total']} indicators · {io['india_nexus']} on Indian networks")
        geo = ", ".join(f"{r['country']}:{r['c']}" for r in io.get("by_country", [])[:8])
        mal = ", ".join(f"{r['threat']}:{r['c']}" for r in io.get("by_malware", [])[:6])
        if geo:
            L.append(f"- top hosting geo: {geo}")
        if mal:
            L.append(f"- top malware: {mal}")
        L.append("")

    if d["momentum"]:
        L.append("## Momentum (48h vs prior)")
        L.append(", ".join(f"{m['sector']} {'+' if m['delta'] > 0 else ''}{m['delta']}" for m in d["momentum"]))
        L.append("")
    return "\n".join(L)


# --- HTML (standalone, print-friendly) --------------------------------------

_CSS = """
:root{--ink:#1a2230;--dim:#54627a;--line:#e2e7ef;--red:#c02b3f;--amber:#a9791a;--in:#c85a12}
*{box-sizing:border-box}body{font:14px/1.55 -apple-system,Segoe UI,Roboto,sans-serif;color:var(--ink);
 max-width:900px;margin:24px auto;padding:0 20px;background:#fff}
h1{font-size:22px;margin:0 0 2px}h2{font-size:15px;margin:22px 0 8px;border-bottom:1px solid var(--line);padding-bottom:4px}
.sub{color:var(--dim);font-size:12px;margin-bottom:14px}
.kpi{display:flex;gap:18px;flex-wrap:wrap;margin:10px 0 4px}.kpi b{font-size:18px}.kpi span{color:var(--dim);font-size:12px}
ul{margin:6px 0;padding-left:20px}li{margin:3px 0}
.fire{color:var(--red);font-weight:700}.contested{color:var(--amber);font-weight:700}.in{color:var(--in);font-weight:600}
.pri{font-family:ui-monospace,Consolas,monospace;color:var(--dim)}
.jud{border-left:3px solid var(--line);padding:2px 0 2px 12px;margin:8px 0}.wep{font-weight:700}
.foot{color:var(--dim);font-size:11px;margin-top:26px;border-top:1px solid var(--line);padding-top:8px}
a{color:#1155cc;text-decoration:none}@media print{body{margin:0}a{color:var(--ink)}}
"""


def _e(s) -> str:
    return html.escape(str(s if s is not None else ""))


def to_html(d: dict) -> str:
    s = d["stats"]
    p = ['<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">',
         '<meta name="viewport" content="width=device-width, initial-scale=1">',
         f"<title>TRINETRA INTSUM {_e(d['generated'])}</title><style>{_CSS}</style></head><body>"]
    p.append(f"<h1>TRINETRA INTSUM</h1><div class='sub'>{_e(d['generated'])} · window {_e(d['since'])} "
             "· local · offline · no fabrication</div>")
    p.append("<div class='kpi'>"
             f"<div><b>{s['articles']}</b><br><span>items</span></div>"
             f"<div><b class='fire'>{s['firing']}</b><br><span>firing</span></div>"
             f"<div><b>{s['events']}</b><br><span>events</span></div>"
             f"<div><b>{s['iocs']}</b><br><span>IOCs</span></div>"
             f"<div><b class='in'>{s['india_iocs']}</b><br><span>india-nexus</span></div></div>")

    c = d["changes"]
    p.append("<h2>What changed (24h)</h2><ul>")
    if c["newly_firing"]:
        p.append(f"<li><span class='fire'>NEWLY FIRING:</span> {_e(', '.join(c['newly_firing']))}</li>")
    if c["stopped_firing"]:
        p.append(f"<li>stopped firing: {_e(', '.join(c['stopped_firing']))}</li>")
    p.append(f"<li>+{c['deltas']['articles']} articles · {len(c['new_events'])} new events · "
             f"+{c['new_india_iocs']} india-nexus IOCs</li></ul>")

    if d["judgments"]:
        p.append("<h2>Estimative judgments</h2>")
        for j in d["judgments"]:
            p.append(f"<div class='jud'><b>{_e(j['name'])}</b> — <span class='wep'>{_e(j['probability'])}</span> "
                     f"({_e(j['confidence'])} confidence)<br>{_e(j['text'])}</div>")

    p.append("<h2>Indicators &amp; warning</h2><ul>")
    for i in d["indicators"]:
        flag = " <span class='fire'>FIRING</span>" if i["firing"] else ""
        p.append(f"<li>{_e(i['name'])} — {i['hits']}/{i['threshold']}{flag}</li>")
    p.append("</ul>")

    p.append("<h2>BLUF — priority items</h2><ul>")
    for a in d["top"]:
        tag = "<span class='in'>IN</span>" if a["region"] == "india" else "WO"
        p.append(f"<li><span class='pri'>{a['priority']:>4}</span> [{tag}] <b>{_e(a['source'])}</b> — "
                 f"<a href='{_e(a['link'])}'>{_e(a['title'])}</a></li>")
    p.append("</ul>")

    if d["events"]:
        p.append("<h2>Events — one story, many outlets</h2><ul>")
        for e in d["events"]:
            con = " <span class='contested'>CONTESTED</span>" if e.get("divergence") else ""
            p.append(f"<li>{_e(e['title'])} ({e['size']} sources){con}</li>")
        p.append("</ul>")

    io = d["iocs"]
    if io:
        p.append("<h2>Threat infrastructure</h2><ul>")
        p.append(f"<li>{io['total']} indicators · <span class='in'>{io['india_nexus']} on Indian networks</span></li>")
        geo = ", ".join(f"{_e(r['country'])}:{r['c']}" for r in io.get("by_country", [])[:8])
        mal = ", ".join(f"{_e(r['threat'])}:{r['c']}" for r in io.get("by_malware", [])[:6])
        if geo:
            p.append(f"<li>top hosting geo: {geo}</li>")
        if mal:
            p.append(f"<li>top malware: {mal}</li>")
        p.append("</ul>")

    if d["momentum"]:
        p.append("<h2>Momentum (48h vs prior)</h2><p>" + ", ".join(
            f"{_e(m['sector'])} {'+' if m['delta'] > 0 else ''}{m['delta']}" for m in d["momentum"]) + "</p>")

    p.append("<div class='foot'>TRINETRA · local &amp; offline · no cloud · no telemetry · "
             "hosting geography is not attack telemetry · estimative language per ICD 203</div></body></html>")
    return "".join(p)


# --- PDF (optional dep: fpdf2, pure-python, no system libs) ------------------

def _ascii(s) -> str:
    """Core PDF fonts are latin-1 only; map common unicode punctuation to ASCII
    and replace anything else (e.g. Devanagari headlines) so export never crashes."""
    s = html.unescape(str(s if s is not None else ""))   # feeds store "J&amp;K" -> "J&K" in plain text
    for a, b in (("—", "-"), ("–", "-"), ("·", "-"), ("•", "*"),
                 ("→", "->"), ("’", "'"), ("‘", "'"),
                 ("“", '"'), ("”", '"'), ("\U0001f534", "")):
        s = s.replace(a, b)
    return s.encode("latin-1", "replace").decode("latin-1")


def to_pdf(d: dict, path) -> str:
    """Render the INTSUM to a real PDF via fpdf2 (optional). Returns the path.

    fpdf2 is an OPTIONAL dependency (keeps the core install minimal, INV/style);
    if it is missing we raise a clear, actionable error instead of a traceback."""
    try:
        from fpdf import FPDF
    except ImportError as exc:
        raise RuntimeError(
            "PDF export needs fpdf2 (a pure-python, no-system-deps lib). Install it:\n"
            "  pip install fpdf2        (or:  pip install '.[pdf]')") from exc

    pdf = FPDF(format="A4")
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()

    # multi_cell must return the cursor to the left margin, else the next call
    # sees zero width ("Not enough horizontal space to render a single character").
    def line(t, hgt):
        pdf.multi_cell(0, hgt, _ascii(t), new_x="LMARGIN", new_y="NEXT")

    def h1(t):
        pdf.set_font("Helvetica", "B", 15); pdf.set_text_color(20, 30, 45)
        line(t, 7); pdf.ln(1)

    def h2(t):
        pdf.ln(2); pdf.set_font("Helvetica", "B", 11); pdf.set_text_color(40, 50, 70)
        line(t, 6)
        pdf.set_draw_color(210, 215, 225)
        pdf.line(pdf.l_margin, pdf.get_y(), pdf.l_margin + pdf.epw, pdf.get_y()); pdf.ln(1)

    def body(t, *, bold=False, dim=False, size=9.5):
        pdf.set_font("Helvetica", "B" if bold else "", size)
        pdf.set_text_color(*(84, 98, 122) if dim else (30, 35, 50))
        line(t, 5)

    h1("TRINETRA INTSUM")
    body(f"{d['generated']} - window {d['since']} - local - offline - no fabrication", dim=True, size=8)
    s = d["stats"]
    body(f"{s['articles']} items analysed | {s['firing']} firing | {s['events']} events | "
         f"{s['iocs']} IOCs ({s['india_iocs']} india-nexus)", bold=True)

    c = d["changes"]
    h2("What changed (24h)")
    if c["newly_firing"]:
        body("- NEWLY FIRING: " + ", ".join(c["newly_firing"]))
    if c["stopped_firing"]:
        body("- stopped firing: " + ", ".join(c["stopped_firing"]))
    body(f"- +{c['deltas']['articles']} articles | {len(c['new_events'])} new events | "
         f"+{c['new_india_iocs']} india-nexus IOCs")

    if d["judgments"]:
        h2("Estimative judgments")
        for j in d["judgments"]:
            body(f"{j['name']} - {j['probability']} ({j['confidence']} confidence)", bold=True)
            body(j["text"]); pdf.ln(1)

    h2("Indicators & warning")
    for i in d["indicators"]:
        body(f"- {i['name']} - {i['hits']}/{i['threshold']}" + (" FIRING" if i["firing"] else ""))

    h2("BLUF - priority items")
    for a in d["top"]:
        tag = "IN" if a["region"] == "india" else "WO"
        body(f"- [{a['priority']}] [{tag}] {a['source']} - {a['title']}")

    if d["events"]:
        h2("Events - one story, many outlets")
        for e in d["events"]:
            body(f"- {e['title']} ({e['size']} sources)"
                 + (" - CONTESTED FRAMING" if e.get("divergence") else ""))

    io = d["iocs"]
    if io:
        h2("Threat infrastructure")
        body(f"- {io['total']} indicators | {io['india_nexus']} on Indian networks")
        geo = ", ".join(f"{r['country']}:{r['c']}" for r in io.get("by_country", [])[:8])
        mal = ", ".join(f"{r['threat']}:{r['c']}" for r in io.get("by_malware", [])[:6])
        if geo:
            body("- top hosting geo: " + geo)
        if mal:
            body("- top malware: " + mal)

    if d["momentum"]:
        h2("Momentum (48h vs prior)")
        body(", ".join(f"{m['sector']} {'+' if m['delta'] > 0 else ''}{m['delta']}" for m in d["momentum"]))

    pdf.ln(3)
    body("TRINETRA - local & offline - no cloud - no telemetry - hosting geography is not "
         "attack telemetry - estimative language per ICD 203", dim=True, size=7)
    pdf.output(str(path))
    return str(path)


# --- write ------------------------------------------------------------------

def export(conn: sqlite3.Connection, *, fmt: str = "both", out: str = ".", since: str = "7d") -> list:
    """Render the INTSUM and write file(s). Returns the paths written."""
    from pathlib import Path
    data = build(conn, since=since)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M")
    base = Path(out)
    base.mkdir(parents=True, exist_ok=True)
    paths = []
    if fmt in ("md", "both", "all"):
        fp = base / f"trinetra-intsum-{stamp}.md"
        fp.write_text(to_markdown(data), encoding="utf-8")
        paths.append(str(fp))
    if fmt in ("html", "both", "all"):
        fp = base / f"trinetra-intsum-{stamp}.html"
        fp.write_text(to_html(data), encoding="utf-8")
        paths.append(str(fp))
    if fmt in ("pdf", "all"):
        paths.append(to_pdf(data, base / f"trinetra-intsum-{stamp}.pdf"))
    return paths
