"""argparse front end. Each subcommand maps to a cmd_* handler."""
from __future__ import annotations

import argparse
import sqlite3
import sys
from urllib.parse import quote_plus

from . import brief, db
from .config import DB_PATH, now_ts
from .enrich import enrich
from .ingest import ingest
from .ingest_json import kev
from .seed import DEMO_ARTICLES


def _need_db() -> sqlite3.Connection:
    if not DB_PATH.exists():
        sys.exit("No DB yet. Run:  python trinetra.py init")
    return db.connect()


# --- handlers ---------------------------------------------------------------

def cmd_init(args):
    from . import config_validate
    problems = config_validate.validate()                 # C2: loud at init, never silent
    if problems:
        print(f"[init] config validation FAILED ({len(problems)} problem(s)):")
        for p in problems:
            print(f"  - {p}")
        sys.exit("[init] fix config/*.yaml and re-run init")
    n = db.init()
    print(f"[init] schema ready at {DB_PATH}")
    print(f"[init] synced {n} sources from config/feeds.yaml")
    print("[init] config validated OK")


def cmd_ingest(args):
    print("[ingest] pulling RSS feeds (dead feeds are skipped)...")
    rep = ingest(limit=args.limit, do_enrich=not args.no_enrich)
    print(f"[ingest] +{rep['added']} new · {rep['sources_ok']} feeds ok · "
          f"{len(rep['sources_dead'])} dead")
    if "enriched" in rep:
        print(f"[ingest] enriched {rep['enriched']} articles")


def cmd_enrich(args):
    conn = _need_db()
    try:
        n = enrich(conn, force=args.force)
        print(f"[enrich] processed {n} articles{' (forced)' if args.force else ''}")
    finally:
        conn.close()


def cmd_kev(args):
    src = args.file or "live CISA feed"
    print(f"[kev] loading KEV from {src}...")
    try:
        rep = kev(file=args.file, limit=args.limit)
    except Exception as exc:  # noqa: BLE001
        sys.exit(f"[kev] failed: {exc}\n      offline? try:  "
                 f"python trinetra.py kev --file PATH")
    retag = f", {rep['retagged']} re-tagged" if rep.get("retagged") else ""
    print(f"[kev] +{rep['added']} new of {rep['total']}{retag} "
          f"({rep['ransomware']} ransomware-linked)")


def cmd_certin(args):
    from . import ingest_certin
    if not DB_PATH.exists():
        db.init()
    r = ingest_certin.certin(file=args.file, url=args.url or ingest_certin.CERTIN_URL, limit=args.limit)
    if r.get("error"):
        print(f"[certin] fetch failed ({r['error']}). Offline? save the advisories page and use --file PATH")
    print(f"[certin] found {r['found']} advisories · +{r['added']} new · {r['retagged']} re-tagged")


def cmd_seed_demo(args):
    if not DB_PATH.exists():
        db.init()
    conn = db.connect()
    try:
        now = now_ts()
        added = 0
        for art in DEMO_ARTICLES:
            # demo headlines are synthetic — link to a live Google News search so
            # the item is actually clickable (the old demo.local URLs went nowhere)
            link = "https://news.google.com/search?q=" + quote_plus(art["title"])
            cur = conn.execute(
                """
                INSERT OR IGNORE INTO articles
                    (source, title, link, summary, published_ts, fetched_ts,
                     country, cluster, reliability, processed)
                VALUES (?,?,?,?,?,?,?,?,?,0)
                """,
                (art["source"], art["title"], link, art["summary"],
                 now - art["hours_ago"] * 3600, now,
                 art["country"], art["cluster"], art.get("reliability", "C")),
            )
            added += cur.rowcount
        conn.commit()
        n = enrich(conn)
        print(f"[seed-demo] +{added} demo articles | enriched {n}")
        print("[seed-demo] try:  python trinetra.py brief --mode commander")
    finally:
        conn.close()


def cmd_brief(args):
    conn = _need_db()
    try:
        kwargs = dict(since=args.since, sector=args.sector, country=args.country,
                      region=args.region, top=args.top)
        (brief.commander if args.mode == "commander" else brief.detailed)(conn, **kwargs)
    finally:
        conn.close()


def cmd_sources(args):
    if getattr(args, "check", False):
        from .ingest import check_feeds
        print("[sources] pinging every feed (needs internet; dead/blocked feeds shown)...")
        rows = check_feeds()
        alive = [r for r in rows if r["ok"]]
        dead = [r for r in rows if not r["ok"]]
        for r in dead:
            print(f"  [DEAD] {r['cluster']:<16} {r['name']:<24} {r['error']}")
        for r in alive:
            print(f"  [ok]   {r['cluster']:<16} {r['name']:<24} {r['entries']} entries")
        print(f"[sources] {len(alive)} alive · {len(dead)} dead/unreachable of {len(rows)} feeds")
        if dead and not alive:
            print("[sources] ALL feeds unreachable — likely no internet in this env, "
                  "or run `python trinetra.py init` to sync feeds.yaml first.")
        return
    conn = _need_db()
    try:
        rows = conn.execute(
            "SELECT name, country, cluster, reliability, "
            "CASE WHEN feed IS NULL THEN 'JSON/none' ELSE 'RSS' END AS kind "
            "FROM sources ORDER BY cluster, name"
        ).fetchall()
        print(f"{len(rows)} sources:")
        for r in rows:
            print(f"  {r['reliability']}  {r['country']:<4} {r['cluster']:<16} "
                  f"{r['kind']:<9} {r['name']}")
    finally:
        conn.close()


def cmd_stats(args):
    conn = _need_db()
    try:
        total = conn.execute("SELECT COUNT(*) c FROM articles").fetchone()["c"]
        proc = conn.execute(
            "SELECT COUNT(*) c FROM articles WHERE processed=1").fetchone()["c"]
        print(f"articles: {total} total | {proc} processed")
        print("\nby region:")
        for r in conn.execute(
                "SELECT region, COUNT(*) c FROM articles WHERE processed=1 "
                "GROUP BY region ORDER BY c DESC"):
            print(f"  {r['region'] or '-':<8} {r['c']}")
        print("\nby cluster:")
        for r in conn.execute(
                "SELECT cluster, COUNT(*) c FROM articles "
                "GROUP BY cluster ORDER BY c DESC"):
            print(f"  {r['cluster'] or '-':<16} {r['c']}")
    finally:
        conn.close()


def cmd_doctor(args):
    from .config import CONFIG_DIR, load_feeds, load_ioc
    print("TRINETRA doctor — local system check\n")
    for name in ("feeds.yaml", "sectors.yaml", "indicators.yaml", "ioc.yaml", "llm.yaml"):
        print(f"  [{'ok  ' if (CONFIG_DIR / name).exists() else 'MISS'}] config/{name}")
    try:
        print(f"  [ok  ] {len(load_feeds().get('sources', []))} news feeds · "
              f"{len(load_ioc().get('feeds', {}))} IOC feeds configured")
    except Exception as exc:  # noqa: BLE001
        print(f"  [ERR ] config parse: {exc}")

    from . import config_validate                          # C2: validate shape/types/cross-refs
    cfg_problems = config_validate.validate()
    if cfg_problems:
        print(f"  [ERR ] config validation: {len(cfg_problems)} problem(s)")
        for p in cfg_problems[:12]:
            print(f"         - {p}")
    else:
        print("  [ok  ] config validation passed")

    if not DB_PATH.exists():
        print("\n  [MISS] DB not initialized  ->  python trinetra.py init")
    else:
        conn = db.connect()
        try:
            arts = _safe_count(conn, "SELECT COUNT(*) FROM articles")
            ev = _safe_count(conn, "SELECT COUNT(*) FROM events")
            iocs = _safe_count(conn, "SELECT COUNT(*) FROM iocs")
            inx = _safe_count(conn, "SELECT COUNT(*) FROM iocs WHERE india_nexus=1")
            jud = _safe_count(conn, "SELECT COUNT(DISTINCT indicator_id) FROM judgments")
        finally:
            conn.close()
        print(f"\n  [ok  ] DB: {arts} articles · {ev} events · {iocs} IOCs (india {inx}) · {jud} judgments")
        if arts == 0:
            print("         empty — run: python trinetra.py serve --refresh")

    from . import geoip
    gp = geoip._csv_path()
    print(f"  [{'ok  ' if gp.exists() else 'MISS'}] GeoIP DB"
          f"{'' if gp.exists() else '  ->  python trinetra.py geoip --fetch'}")

    try:
        from .enrich_llm import available
        models = available(args.host)
        if models is None:
            print(f"  [warn] Ollama unreachable at {args.host} — LLM features offline "
                  f"(enrich-llm / judge / cluster / ask); the rest works without it")
        else:
            print(f"  [ok  ] Ollama up at {args.host} · {len(models)} models")
    except Exception as exc:  # noqa: BLE001
        print(f"  [warn] Ollama check failed: {exc}")

    if getattr(args, "feeds", False) and DB_PATH.exists():
        from .ingest import check_feeds
        rows = check_feeds()
        dead = [r for r in rows if not r["ok"]]
        print(f"\n  [{'warn' if dead else 'ok  '}] feeds: {len(rows) - len(dead)} alive · "
              f"{len(dead)} dead/unreachable")
        for r in dead[:20]:
            print(f"         DEAD {r['cluster']:<16} {r['name']}")

    print("\n  local · offline-first · no cloud · no telemetry")


def cmd_digest(args):
    conn = _need_db()
    try:
        from . import digest
        digest.snapshot(conn)                               # record current state
        d = digest.whats_changed(conn, lookback=args.since)
        head = f"WHAT CHANGED — last {d['since']}"
        print("\n" + head + ("   (baseline: first snapshot)" if d["baseline"] else ""))
        print("-" * (len(head) + 2))
        if d["newly_firing"]:
            print("  NEWLY FIRING : " + ", ".join(d["newly_firing"]))
        if d["stopped_firing"]:
            print("  stopped      : " + ", ".join(d["stopped_firing"]))
        dl = d["deltas"]
        print(f"  +{dl['articles']} articles · {len(d['new_events'])} new events · "
              f"+{d['new_india_iocs']} india-nexus IOCs")
        for e in d["new_events"][:5]:
            print(f"    event: {e['title'][:62]}" + ("  [CONTESTED]" if e["divergence"] else ""))
        if d["new_articles"]:
            print("  top new headlines:")
            for a in d["new_articles"][:6]:
                print(f"    {a['priority']:>4}  {a['source'][:16]:<16} {a['title'][:50]}")
        if d["momentum"]:
            print("  momentum: " + ", ".join(
                f"{m['sector']} {'+' if m['delta'] > 0 else ''}{m['delta']}" for m in d["momentum"]))
    finally:
        conn.close()


def cmd_alerts(args):
    conn = _need_db()
    try:
        from . import alerts
        new = alerts.check(conn, notify=not args.quiet)
        if new:
            print(f"[alerts] {len(new)} NEW tripwire(s):")
            for a in new:
                print(f"  ! {a['kind'].upper():<9} {a['title']}")
        rows = alerts.recent(conn, limit=args.limit)
        active = [r for r in rows if not r["resolved"]]
        print(f"[alerts] {len(active)} active · {len(rows)} recent")
        for r in rows:
            print(f"  {r['kind']:<9} {r['title'][:58]}" + ("" if not r["resolved"] else "  (resolved)"))
        alerts.mark_seen(conn)
    finally:
        conn.close()


def cmd_prune(args):
    conn = _need_db()
    try:
        rep = db.prune(conn, days=args.days, vacuum=not args.no_vacuum)
        print(f"[prune] removed {rep['deleted']} articles older than {args.days}d "
              f"({rep['before']} -> {rep['after']})" + ("" if args.no_vacuum else " · VACUUM done"))
        if rep["deleted"]:
            print("[prune] re-run `cluster` to rebuild events from the retained set")
    finally:
        conn.close()


def cmd_refresh(args):
    """One-shot unattended data pull — the batch a scheduler runs."""
    if not DB_PATH.exists():
        db.init()
    _refresh(full=args.full, fast=args.fast)


def cmd_schedule(args):
    from . import schedule as sch
    p = sch.plan(every_hours=args.every, task_name=args.name, full=not args.no_llm)
    verb = "refresh" if args.no_llm else "refresh --full"
    print(f"[schedule] {p['platform']}: run `trinetra {verb}` every {p['every_hours']}h\n")
    print(f"1) wrapper script  {p['project']}/{p['wrapper']}:")
    for ln in p["wrapper_content"].splitlines():
        print("     " + ln)
    print(f"\n2) register the task:\n     {p['register']}")
    print(f"\n   (remove later:  {p['remove']} )")
    if args.install:
        try:
            print("\n[schedule] " + sch.install(p))
        except RuntimeError as exc:
            sys.exit(f"[schedule] {exc}")
    else:
        print("\n[schedule] dry-run — add --install (Windows) to write the wrapper + register automatically,")
        print("           or paste the two steps above to schedule it yourself.")


def cmd_export(args):
    conn = _need_db()
    try:
        from . import report
        try:
            paths = report.export(conn, fmt=args.format, out=args.out, since=args.since)
        except RuntimeError as exc:                 # e.g. PDF requested without fpdf2 installed
            sys.exit(f"[export] {exc}")
        for p in paths:
            print(f"[export] wrote {p}")
        if paths and args.format in ("html", "both"):
            print("[export] open the .html and Ctrl-P -> Save as PDF for a PDF")
    finally:
        conn.close()


def cmd_note(args):
    conn = _need_db()
    try:
        from . import notes
        if args.delete:
            notes.delete(conn, args.delete)
            print(f"[note] deleted #{args.delete}")
        elif args.add:
            if not args.on:
                sys.exit("[note] --on TARGET is required with --add")
            nid = notes.add(conn, args.on, args.add, pinned=args.pin)
            print(f"[note] added #{nid} on {args.on}" if nid else "[note] nothing added (empty)")
        else:
            rows = notes.recent(conn, limit=args.limit)
            print(f"[note] {len(rows)} annotation(s):")
            for n in rows:
                pin = "[pin] " if n["pinned"] else ""
                print(f"  #{n['id']} {pin}{n['target'][:44]} :: {n['note'][:56]}")
    finally:
        conn.close()


def cmd_reset(args):
    conn = _need_db()
    try:
        n = conn.execute("SELECT COUNT(*) c FROM articles").fetchone()["c"]
        conn.execute("DELETE FROM articles")
        # derived/fetched tables (no FK). annotations are NOT here — user-authored, kept across reset.
        for t in ("article_vectors", "events", "judgments", "iocs", "snapshots", "alerts"):
            try:
                conn.execute(f"DELETE FROM {t}")
            except sqlite3.OperationalError:
                pass                                           # table not created yet
        conn.commit()
        print(f"[reset] wiped {n} articles + derived data (sources & config kept)")
    finally:
        conn.close()


def _safe_count(conn, sql: str) -> int:
    try:
        return conn.execute(sql).fetchone()[0]
    except sqlite3.OperationalError:
        return 0                                            # table not created yet


def _refresh(full: bool = False, fast: bool = False):
    """Pull fresh data (news + KEV + IOC + GeoIP); with full, run the LLM layers too."""
    from .ingest import ingest
    print("[refresh] pulling news feeds...")
    rep = ingest()
    print(f"[refresh] +{rep['added']} articles · {rep['sources_ok']} feeds ok · {len(rep['sources_dead'])} dead")
    try:
        from .ingest_json import kev
        kr = kev()
        print(f"[refresh] CISA KEV +{kr['added']}")
    except Exception as exc:  # noqa: BLE001
        print(f"[refresh] KEV skipped: {exc}")
    try:
        from . import ingest_ioc, geoip
        for feed in ("feodo", "threatfox", "urlhaus", "sslbl"):
            try:
                ingest_ioc.ingest_ioc(feed, limit=(None if feed in ("feodo", "sslbl") else 800))
            except Exception as exc:  # noqa: BLE001
                print(f"[refresh] ioc {feed} skipped: {exc}")
        if geoip.load() is not None:
            conn = db.connect()
            try:
                g = geoip.backfill(conn)
                print(f"[refresh] geoip +{g.get('geolocated', 0)} geolocated · {g.get('india_nexus', 0)} india-nexus")
            finally:
                conn.close()
    except Exception as exc:  # noqa: BLE001
        print(f"[refresh] IOC skipped: {exc}")
    try:
        from . import collect_osint as osint
        r = osint.collect_osint("all")
        print(f"[refresh] OSINT +{r.get('added', 0)} articles")
    except Exception as exc:  # noqa: BLE001
        print(f"[refresh] OSINT skipped: {exc}")
    if full:
        conn = db.connect()
        try:
            from . import enrich_llm, cluster
            if enrich_llm.available() is None:
                print("[refresh] Ollama not reachable — skipping LLM layers")
            else:
                print(f"[refresh] LLM summaries{' (fast subset)' if fast else ''}...")
                enrich_llm.enrich_llm(conn, limit=(80 if fast else None))
                print("[refresh] clustering events...")
                cluster.cluster(conn, limit=(1200 if fast else None))
                print("[refresh] estimative judgments...")
                enrich_llm.judge(conn)
        finally:
            conn.close()
    try:                                                    # record a snapshot for the digest
        from . import digest
        conn = db.connect()
        try:
            digest.snapshot(conn)
        finally:
            conn.close()
    except Exception:  # noqa: BLE001
        pass
    try:                                                    # fire watchlist tripwires
        from . import alerts
        conn = db.connect()
        try:
            n = alerts.check(conn)
            if n:
                print(f"[refresh] {len(n)} new alert(s)")
        finally:
            conn.close()
    except Exception:  # noqa: BLE001
        pass


def _serve_banner():
    conn = db.connect()
    try:
        arts = _safe_count(conn, "SELECT COUNT(*) FROM articles")
        ev = _safe_count(conn, "SELECT COUNT(*) FROM events")
        iocs = _safe_count(conn, "SELECT COUNT(*) FROM iocs")
        inx = _safe_count(conn, "SELECT COUNT(*) FROM iocs WHERE india_nexus=1")
        jud = _safe_count(conn, "SELECT COUNT(DISTINCT indicator_id) FROM judgments")
    finally:
        conn.close()
    print("  +---- TRINETRA -------------------------------------")
    print(f"  | {arts} articles | {ev} events | {iocs} IOCs (india {inx}) | {jud} judgments")
    print("  +---------------------------------------------------")


def cmd_serve(args):
    if not DB_PATH.exists():
        print("[serve] no DB yet — initializing schema + sources...")
        db.init()
    if args.full or args.refresh:
        _refresh(full=args.full, fast=args.fast)
    conn = db.connect()
    try:
        n = conn.execute("SELECT COUNT(*) c FROM articles").fetchone()["c"]
    finally:
        conn.close()
    if n == 0:                                              # never serve an empty dashboard
        print("[serve] 0 articles in the DB — pulling news now (one-time)...")
        from .ingest import ingest
        ingest()
    try:                                                    # fresh tripwire state before serving
        from . import alerts
        conn = db.connect()
        try:
            alerts.check(conn)
        finally:
            conn.close()
    except Exception:  # noqa: BLE001
        pass
    _serve_banner()
    from . import web
    web.serve(port=args.port, since=args.since, open_browser=not args.no_open, auto_min=args.auto)


def cmd_enrich_llm(args):
    conn = _need_db()
    try:
        from . import enrich_llm
        if enrich_llm.available(args.host) is None:
            sys.exit(f"[llm] Ollama not reachable at {args.host}. Start it (`ollama serve`) "
                     f"and pull a model. The rest of TRINETRA works without it.")
        print(f"[llm] summarizing via {args.model} (local)...")
        rep = enrich_llm.enrich_llm(conn, host=args.host, model=args.model,
                                    limit=args.limit, force=args.force)
        print(f"[llm] summarized {rep['summarized']} | skipped {rep['skipped']} "
              f"of {rep['candidates']} candidates")
    finally:
        conn.close()


def cmd_translate(args):
    conn = _need_db()
    try:
        from . import translate as tr
        from .enrich_llm import available
        if available(args.host) is None:
            sys.exit(f"[translate] Ollama not reachable at {args.host}. Start it + pull a model.")
        print(f"[translate] translating non-English items via {args.model} (local)...")
        rep = tr.translate(conn, host=args.host, model=args.model, limit=args.limit)
        print(f"[translate] translated {rep['translated']} | skipped {rep['skipped']} "
              f"of {rep['candidates']} non-English candidates")
    finally:
        conn.close()


def cmd_judge(args):
    conn = _need_db()
    try:
        from . import enrich_llm
        models = enrich_llm.available(args.host)
        if models is None:
            sys.exit(f"[judge] Ollama not reachable at {args.host}. Start it and pull a model.")
        mode = "cross-model consensus" if args.consensus else "single-model"
        retr = "keyword-only" if args.no_semantic else "hybrid (keyword+semantic)"
        print(f"[judge] estimative judgments via {args.model} ({mode}, {retr}, local)...")
        rep = enrich_llm.judge(conn, host=args.host, model=args.model,
                               consensus=args.consensus, model2=args.model2,
                               semantic=(False if args.no_semantic else None))
        extra = (f" | {rep['split']} split" if rep.get("consensus") else
                 (" | 2nd model unavailable" if args.consensus else ""))
        sem = f" | +{rep['semantic_evidence']} semantic evidence" if rep.get("semantic_evidence") else ""
        print(f"[judge] wrote {rep['judged']} judgments | {rep['skipped']} skipped | "
              f"{rep['not_firing']} not firing{extra}{sem}")
    finally:
        conn.close()


def cmd_judge_events(args):
    conn = _need_db()
    try:
        from . import enrich_llm
        if enrich_llm.available(args.host) is None:
            sys.exit(f"[judge-events] Ollama not reachable at {args.host}. Start it + pull a model.")
        print(f"[judge-events] estimative judgments per event via {args.model} (local)...")
        rep = enrich_llm.judge_events(conn, host=args.host, model=args.model,
                                      consensus=args.consensus, limit=args.limit)
        if rep.get("note"):
            print(f"[judge-events] {rep['note']}")
        print(f"[judge-events] judged {rep['judged']} events | "
              f"{rep['skipped']} skipped of {rep['candidates']}")
    finally:
        conn.close()


def cmd_cluster(args):
    conn = _need_db()
    try:
        from . import cluster
        if args.events_only:
            print(f"[cluster] rebuilding events from cached vectors (cos>={args.threshold})...")
            rep = cluster.build_events(conn, threshold=args.threshold,
                                       window_days=args.window_days, since=args.since,
                                       model=args.model)
            rep = {"embedded": 0, "cached": 0, "skipped": 0, **rep}
        else:
            if cluster.available(args.host) is None:
                sys.exit(f"[cluster] embedder not reachable at {args.host}. Start it "
                         f"(`ollama serve`) + pull the embed model (`ollama pull bge-m3`). "
                         f"Re-cluster cached vectors offline with --events-only. "
                         f"The rest of TRINETRA works without it.")
            print(f"[cluster] embed new + build events (cos>={args.threshold}, window {args.since})...")
            rep = cluster.cluster(conn, host=args.host, model=args.model,
                                  threshold=args.threshold, window_days=args.window_days,
                                  since=args.since, limit=args.limit, force=args.force)
            print(f"[cluster] embedded {rep['embedded']} (cached {rep['cached']}, "
                  f"skipped {rep['skipped']}) via {rep['model']}")
        print(f"[cluster] {rep['events']} events from {rep['articles']} articles | "
              f"{rep['multi']} multi-source, {rep['contested']} contested, "
              f"{rep['singletons']} singletons")
        if not args.events_only and rep['embedded'] == 0 and rep['cached'] == 0:
            print("[cluster] no vectors available — embedder down? events not rebuilt.")
    finally:
        conn.close()


def cmd_osint(args):
    from . import collect_osint as osint
    if not DB_PATH.exists():
        db.init()
    print(f"[osint] collecting from {args.source} (key-free OSINT APIs)...")
    try:
        rep = osint.collect_osint(args.source)
    except Exception as exc:  # noqa: BLE001
        sys.exit(f"[osint] failed: {exc}")
    for s, v in rep.get("by_source", {}).items():
        print(f"[osint] {s:<11} +{v['added']} new of {v['fetched']} fetched")
    tail = f" | enriched {rep['enriched']}" if rep.get("enriched") else ""
    print(f"[osint] +{rep['added']} articles{tail}")


def cmd_ioc(args):
    from . import ingest_ioc as iocmod
    if not DB_PATH.exists():
        db.init()
    if args.file and args.feed == "all":
        sys.exit("[ioc] --file needs a specific --feed (one file = one feed shape)")
    src = args.file or "live abuse.ch feeds"
    print(f"[ioc] loading {args.feed} from {src}...")
    try:
        if args.feed == "all":
            reps = iocmod.ingest_all(limit=args.limit)
        else:
            reps = [iocmod.ingest_ioc(args.feed, file=args.file, limit=args.limit)]
    except Exception as exc:  # noqa: BLE001
        sys.exit(f"[ioc] failed: {exc}\n      offline? try:  "
                 f"python trinetra.py ioc --feed feodo --file PATH  "
                 f"(or: python trinetra.py seed-ioc)")
    for rep in reps:
        if rep.get("error"):
            print(f"[ioc] {rep['feed']:<10} skipped ({rep['error']})")
        else:
            print(f"[ioc] {rep['feed']:<10} +{rep['added']} new, {rep['updated']} updated "
                  f"of {rep['ingested']} ({rep['india_nexus']} on Indian networks)")
    conn = db.connect()
    try:
        ov = iocmod.overview(conn)
        print(f"[ioc] {ov['total']} indicators in window · {ov['india_nexus']} india-nexus")
        if ov["by_country"]:
            print("[ioc] top hosting geo: " +
                  ", ".join(f"{r['country']}:{r['c']}" for r in ov["by_country"][:6]))
    finally:
        conn.close()
    # auto-geolocate fresh IP indicators if the GeoIP DB is present (fail-soft, opt-in by presence)
    try:
        from . import geoip
        if geoip.load() is not None:
            conn2 = db.connect()
            try:
                rep = geoip.backfill(conn2)
                if not rep.get("error") and rep.get("geolocated"):
                    print(f"[ioc] geoip: +{rep['geolocated']} geolocated · "
                          f"+{rep['india_nexus']} india-nexus")
            finally:
                conn2.close()
    except Exception:  # noqa: BLE001
        pass


def cmd_seed_ioc(args):
    from . import ingest_ioc as iocmod
    if not DB_PATH.exists():
        db.init()
    rep = iocmod.seed_ioc()
    print(f"[seed-ioc] +{rep['seeded']} demo IOCs ({rep['india_nexus']} on Indian networks)")
    print("[seed-ioc] try:  python trinetra.py ioc   |   open the Threats tab in `serve`")


def cmd_geoip(args):
    from . import geoip
    if args.fetch:
        print("[geoip] downloading country DB (one-time, a few MB)...")
        try:
            dest = geoip.fetch()
        except Exception as exc:  # noqa: BLE001
            sys.exit(f"[geoip] fetch failed: {exc}")
        print(f"[geoip] saved -> {dest}")
    if not DB_PATH.exists():
        if args.fetch:
            return
        sys.exit("No DB yet. Run init + ioc first.")
    conn = db.connect()
    try:
        print("[geoip] geolocating IP indicators (offline)...")
        rep = geoip.backfill(conn)
        if rep.get("error"):
            sys.exit(f"[geoip] {rep['error']}")
        print(f"[geoip] geolocated {rep['geolocated']} of {rep['candidates']} IPs "
              f"| +{rep['india_nexus']} now india-nexus")
    finally:
        conn.close()


def cmd_ask(args):
    conn = _need_db()
    try:
        from . import rag
        if args.entity:
            print(f"[ask] profiling entity '{args.entity}' locally...")
            r = rag.ask_entity(conn, args.entity, host=args.host, since=args.since)
        elif args.question:
            print("[ask] retrieving + reasoning locally...")
            r = rag.ask(conn, args.question, host=args.host, since=args.since)
        else:
            sys.exit("[ask] give a question, or --entity NAME")
        if r.get("error"):
            sys.exit(f"[ask] {r['error']}")
        print("\n" + (r.get("answer") or "(no answer)"))
        for s in r.get("sources", []) or []:
            sim = f" ~{s['sim']}" if s.get("sim") is not None else ""
            print(f"  [{s['n']}] {s['source']} ({s['grade']}){sim}  {s['title'][:62]}")
    finally:
        conn.close()


# --- parser -----------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="trinetra",
        description="Local, offline-first diplomatic & threat-intel dashboard for India.")
    sub = p.add_subparsers(dest="command", required=True)

    sub.add_parser("init", help="create schema + sync sources").set_defaults(func=cmd_init)

    pi = sub.add_parser("ingest", help="pull all RSS feeds")
    pi.add_argument("--limit", type=int, help="max entries per feed")
    pi.add_argument("--no-enrich", action="store_true", help="skip enrichment")
    pi.set_defaults(func=cmd_ingest)

    pe = sub.add_parser("enrich", help="(re)classify + score")
    pe.add_argument("--force", action="store_true", help="reprocess everything")
    pe.set_defaults(func=cmd_enrich)

    pci = sub.add_parser("certin", help="scrape CERT-In advisories (India CERT; no RSS) — live or --file")
    pci.add_argument("--file", help="parse a saved CERT-In HTML page (offline)")
    pci.add_argument("--url", default=None, help="advisories listing URL (default: cert-in.org.in)")
    pci.add_argument("--limit", type=int, default=None)
    pci.set_defaults(func=cmd_certin)

    pk = sub.add_parser("kev", help="pull CISA Known Exploited Vulnerabilities (JSON)")
    pk.add_argument("--limit", type=int, help="max vulns")
    pk.add_argument("--file", help="local KEV JSON copy (offline)")
    pk.set_defaults(func=cmd_kev)

    sub.add_parser("seed-demo", help="insert offline demo data + enrich"
                   ).set_defaults(func=cmd_seed_demo)

    pb = sub.add_parser("brief", help="render a brief")
    pb.add_argument("--mode", choices=["commander", "detailed"], default="commander")
    pb.add_argument("--since", default="7d", help="24h | 7d | 90m | 2w (default 7d)")
    pb.add_argument("--sector", help="filter to one sector key")
    pb.add_argument("--country", help="filter by source country (IN, CN, PK…)")
    pb.add_argument("--region", choices=["india", "world", "both"], default="both")
    pb.add_argument("--top", type=int, default=None, help="max items")
    pb.set_defaults(func=cmd_brief)

    ps = sub.add_parser("serve", help="launch the local web dashboard (GUI) — bootstraps data, can refresh + auto-update")
    ps.add_argument("--port", type=int, default=8787)
    ps.add_argument("--since", default="7d", help="default window for the dashboard")
    ps.add_argument("--no-open", action="store_true", help="don't auto-open the browser")
    ps.add_argument("--refresh", action="store_true", help="pull fresh news + KEV + IOC (+ GeoIP) before serving")
    ps.add_argument("--full", action="store_true", help="full pipeline first: refresh + LLM summaries / events / judgments")
    ps.add_argument("--fast", action="store_true", help="with --full, use limits (skip the slow full 27B pass)")
    ps.add_argument("--auto", type=int, default=0, metavar="MIN",
                    help="auto-refresh news+IOC every MIN minutes while serving (0=off)")
    ps.set_defaults(func=cmd_serve)

    from .enrich_llm import DEFAULT_HOST, DEFAULT_MODEL
    pl = sub.add_parser("enrich-llm", help="local LLM per-article summary + stance/bias")
    pl.add_argument("--model", default=DEFAULT_MODEL)
    pl.add_argument("--host", default=DEFAULT_HOST)
    pl.add_argument("--limit", type=int, help="max articles this run")
    pl.add_argument("--force", action="store_true", help="re-summarize already-done rows")
    pl.set_defaults(func=cmd_enrich_llm)

    pt = sub.add_parser("translate", help="local-LLM translation of non-English items to English")
    pt.add_argument("--model", default=DEFAULT_MODEL)
    pt.add_argument("--host", default=DEFAULT_HOST)
    pt.add_argument("--limit", type=int, help="max items this run")
    pt.set_defaults(func=cmd_translate)

    pj = sub.add_parser("judge", help="local LLM estimative judgments for firing indicators")
    pj.add_argument("--model", default=DEFAULT_MODEL)
    pj.add_argument("--host", default=DEFAULT_HOST)
    pj.add_argument("--consensus", action="store_true",
                    help="run a 2nd reasoner and combine (agreement -> confidence)")
    pj.add_argument("--model2", default=None,
                    help="second-opinion model (default: the reason-alt profile)")
    pj.add_argument("--no-semantic", action="store_true", dest="no_semantic",
                    help="keyword-only evidence (disable bge-m3 semantic recall)")
    pj.set_defaults(func=cmd_judge)

    pje = sub.add_parser("judge-events", help="local LLM estimative judgment per significant event")
    pje.add_argument("--model", default=DEFAULT_MODEL)
    pje.add_argument("--host", default=DEFAULT_HOST)
    pje.add_argument("--consensus", action="store_true", help="run a 2nd reasoner and combine")
    pje.add_argument("--limit", type=int, default=12, help="max events to judge")
    pje.set_defaults(func=cmd_judge_events)

    from . import cluster as _cl
    from .llm import load_config as _llm_cfg
    pc = sub.add_parser("cluster", help="embed articles + collapse N-outlets-one-story into events")
    pc.add_argument("--threshold", type=float, default=_cl.DEFAULT_THRESHOLD,
                    help="cosine link threshold (default 0.70)")
    pc.add_argument("--since", default="7d", help="window of articles to build events from")
    pc.add_argument("--window-days", type=int, dest="window_days", default=_cl.DEFAULT_WINDOW_DAYS,
                    help="max day-gap to link two articles (default 14; 0 = off)")
    pc.add_argument("--limit", type=int, help="max NEW articles to embed this run")
    pc.add_argument("--force", action="store_true", help="purge vectors + re-embed + rebuild")
    pc.add_argument("--events-only", action="store_true", dest="events_only",
                    help="skip embedding; rebuild events from cached vectors (offline)")
    pc.add_argument("--model", default=_llm_cfg().get("embed_model"), help="embedding model")
    pc.add_argument("--host", default=DEFAULT_HOST)
    pc.set_defaults(func=cmd_cluster)

    pa = sub.add_parser("ask", help="ask the corpus (RAG) — a question, or --entity NAME for an entity profile")
    pa.add_argument("question", nargs="?", help="your question (quote it)")
    pa.add_argument("--entity", help="profile an entity (actor/org/malware/ASN) instead of a free question")
    pa.add_argument("--since", default=None, help="corpus window (default from config: 30d)")
    pa.add_argument("--host", default=DEFAULT_HOST)
    pa.set_defaults(func=cmd_ask)

    try:                                  # feed list is data (config/ioc.yaml), not hardcoded
        from .config import load_ioc
        _ioc_feeds = list((load_ioc().get("feeds") or {}).keys())
    except Exception:                     # noqa: BLE001 - missing/bad config must not break the parser
        _ioc_feeds = []
    pio = sub.add_parser("ioc", help="pull key-free threat-infra feeds (abuse.ch, OpenPhish, blocklist.de, CINS)")
    pio.add_argument("--feed", choices=(_ioc_feeds + ["all"]) or ["all"], default="all")
    pio.add_argument("--file", help="local feed copy (offline; needs a specific --feed)")
    pio.add_argument("--limit", type=int, help="max records this run")
    pio.set_defaults(func=cmd_ioc)

    sub.add_parser("seed-ioc", help="insert offline demo IOCs (test the Threats view)"
                   ).set_defaults(func=cmd_seed_ioc)

    pg = sub.add_parser("geoip", help="offline-geolocate IP IOCs -> country (fills the map + india-nexus)")
    pg.add_argument("--fetch", action="store_true", help="download the free country DB first (one-time)")
    pg.set_defaults(func=cmd_geoip)

    po = sub.add_parser("osint", help="collect news OSINT beyond RSS (Hacker News, GDELT, GitHub — key-free)")
    po.add_argument("--source", choices=["hackernews", "gdelt", "github", "all"], default="all")
    po.set_defaults(func=cmd_osint)

    psrc = sub.add_parser("sources", help="list sources (or --check to ping feeds for liveness)")
    psrc.add_argument("--check", action="store_true", help="ping every feed; show dead/unreachable ones")
    psrc.set_defaults(func=cmd_sources)
    sub.add_parser("stats", help="DB stats by sector/region/cluster"
                   ).set_defaults(func=cmd_stats)

    pdoc = sub.add_parser("doctor", help="system health check (DB · Ollama · GeoIP · config · feeds)")
    pdoc.add_argument("--host", default=DEFAULT_HOST, help="Ollama host to check")
    pdoc.add_argument("--feeds", action="store_true", help="also ping every feed (slow)")
    pdoc.set_defaults(func=cmd_doctor)

    pdg = sub.add_parser("digest", help="'what changed since yesterday' — deltas over snapshots")
    pdg.add_argument("--since", default="24h", help="lookback window (default 24h)")
    pdg.set_defaults(func=cmd_digest)

    pal = sub.add_parser("alerts", help="watchlist tripwires — newly-firing indicators / contested events")
    pal.add_argument("--limit", type=int, default=15)
    pal.add_argument("--quiet", action="store_true", help="don't send a desktop notification")
    pal.set_defaults(func=cmd_alerts)

    prf = sub.add_parser("refresh", help="one-shot unattended data pull (news+KEV+IOC+GeoIP+OSINT); for cron/Task Scheduler")
    prf.add_argument("--full", action="store_true", help="also run the LLM layers (summaries / events / judgments)")
    prf.add_argument("--fast", action="store_true", help="with --full, use limits (skip the slow full pass)")
    prf.set_defaults(func=cmd_refresh)

    psc = sub.add_parser("schedule", help="generate a Task-Scheduler/cron entry for unattended `refresh`")
    psc.add_argument("--every", type=int, default=6, metavar="HOURS", help="interval in hours (default 6)")
    psc.add_argument("--name", default="TrinetraRefresh", help="scheduled-task name")
    psc.add_argument("--no-llm", action="store_true", help="schedule `refresh` without --full (skip LLM layers)")
    psc.add_argument("--install", action="store_true", help="write wrapper + register the task (Windows only)")
    psc.set_defaults(func=cmd_schedule)

    pex = sub.add_parser("export", help="export the INTSUM to a file (Markdown / HTML / PDF)")
    pex.add_argument("--format", choices=["md", "html", "both", "pdf", "all"], default="both",
                     help="pdf needs fpdf2 (pip install trinetra[pdf]); all = md+html+pdf")
    pex.add_argument("--out", default="reports", help="output directory (default: reports/)")
    pex.add_argument("--since", default="7d")
    pex.set_defaults(func=cmd_export)
    pn = sub.add_parser("note", help="analyst annotations — add a note/pin to an item, or list them")
    pn.add_argument("--add", metavar="TEXT", help="the note text")
    pn.add_argument("--on", metavar="TARGET", help="target key (article link / event:ID / ioc:IND / entity:NAME)")
    pn.add_argument("--pin", action="store_true", help="pin the note")
    pn.add_argument("--delete", type=int, metavar="ID", help="delete an annotation by id")
    pn.add_argument("--limit", type=int, default=30)
    pn.set_defaults(func=cmd_note)

    ppr = sub.add_parser("prune", help="retention: delete articles older than N days + VACUUM")
    ppr.add_argument("--days", type=int, default=90, help="keep articles newer than this (default 90)")
    ppr.add_argument("--no-vacuum", action="store_true", help="skip VACUUM")
    ppr.set_defaults(func=cmd_prune)

    sub.add_parser("reset", help="wipe articles, keep sources/config"
                   ).set_defaults(func=cmd_reset)
    return p


def main(argv=None):
    # Windows consoles default to cp1252, which raises UnicodeEncodeError on any
    # non-latin char in a headline/IOC. Force UTF-8 with replacement so no command
    # can crash on unicode (PowerShell 7 renders it; legacy shells show a glyph).
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    args = build_parser().parse_args(argv)
    # brief --top default depends on mode
    if getattr(args, "command", None) == "brief" and args.top is None:
        args.top = 10 if args.mode == "commander" else 40
    try:
        args.func(args)
    except KeyboardInterrupt:
        sys.exit("\ninterrupted")


if __name__ == "__main__":
    main()
