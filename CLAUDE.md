# CLAUDE.md — ARGUS

Context for Claude Code working in this repo. Read before editing.

## What this is
ARGUS is a **local, offline-first SIGINT + OSINT collection & organization tool**
— the all-seeing collector node of an intel ecosphere. It ingests news across the
bias spectrum + cyber threat-intel feeds + national advisories + IOCs into a local
SQLite DB, files items into sectors, scores them against a configurable **area of
impact** (ARGUS is *scope*-specific, not country-specific — the shipped config
targets India as a worked example; point it anywhere by editing `config/*.yaml`),
correlates them, and renders two briefs — `commander` (single-screen
BLUF) and `detailed` (full analyst INTSUM) — plus a 6-view web dashboard. No cloud,
no API keys, no telemetry — local is the entire point (OPSEC for intel work).
*(Formerly TRINETRA — "three eyes"; now ARGUS, the hundred-eyed watcher.)*

**Ecosphere.** ARGUS is the *eyes* of a connected, fully-local intel ecosystem —
**Arsenal** (tooling/vuln-db/graph), **Crucible** (AI red-team), **Mimir**
(pentest orchestration + SLM distillation). Nodes connect over a local HMAC-signed
bridge (no cloud): ARGUS feeds curated OSINT/SIGINT/IOC intel to Mimir's knowledge
base + Crucible's corpus and consumes their findings back. (Bridge + shared
distilled SLM are roadmap — see `docs/OVERHAUL_BLUEPRINT.md`.)

## Run / test
```bash
pip install -r requirements.txt --break-system-packages   # this env needs the flag
python argus.py init            # schema + sync sources from config/feeds.yaml
python argus.py seed-demo       # OFFLINE demo data + enrich (use this to test)
python argus.py kev --file PATH # OFFLINE KEV test with a local JSON copy
python argus.py brief --mode commander --since 7d
python argus.py brief --mode detailed --since 7d --sector cyber_india
python argus.py stats           # sanity check counts by sector/region
python argus.py reset           # wipe articles, keep sources/config
```
Live `ingest` and `kev` (no `--file`) need open internet (news hosts + cisa.gov).
In a sandboxed/firewalled env they won't reach external hosts — use `seed-demo`
and `kev --file` to exercise the pipeline. Entry: `python argus.py` or
`python -m argus`.

## Architecture (pipeline)
```
ingest / kev  ->  enrich  ->  analytics  ->  brief
  (RSS, JSON)    (classify,   (bias spread,  (commander /
                  relevance,   momentum,      detailed)
                  entities,    I&W firing)
                  priority)
```
Module map (`argus/`):
- `config.py`     — YAML loaders + `DB_PATH`. All config lives in `config/*.yaml`.
- `db.py`         — schema, `connect()`, `init()`, `sync_sources()`, `prune()`. SQLite, row_factory.
- `ingest.py`     — RSS via `feedparser`; dedupe on `articles.link` (UNIQUE).
- `ingest_json.py`— CISA KEV JSON fetcher (CISA killed RSS May 2025).
- `ingest_certin.py`— CERT-In advisory scraper (India CERT, no RSS; stdlib html.parser, ID-pattern).
- `ingest_ioc.py` / `collect_osint.py` — abuse.ch/OpenPhish/etc. IOC feeds / HN+GDELT+GitHub-advisory OSINT.
- `geoip.py`      — offline IP→country (free dbip CSV, bisect lookup); fills the map + india-nexus.
- `enrich.py`     — multi-label sector classify, India-relevance, entity gazetteer,
                    region, priority. Honors `processed` flag.
- `enrich_llm.py` — LLM summaries/stance + estimative judgments (WEP + consensus + event judgments).
- `analytics.py`  — `top_articles`, `coverage_spread` (bias), `momentum` (deltas),
                    `firing_indicators` (I&W), `daily_volume`, `source_health`.
- `cluster.py` / `correlate.py` — event clustering (embeddings) / entity+IOC correlation graph.
- `rag.py`        — grounded, cited RAG: `ask` (corpus Q&A) + `ask_entity` (actor profile).
- `translate.py`  — local-LLM translation of non-English items.
- `alerts.py`     — tripwire alerts (firing indicators / contested events) + desktop toast.
- `digest.py`     — "what changed" vs the last run; drives the snapshots/trends series.
- `report.py`     — INTSUM export to Markdown/HTML/PDF (`reports/`; PDF via optional fpdf2).
- `notes.py`      — analyst annotations (local notes/pins on any item).
- `schedule.py`   — generate a Task-Scheduler/cron entry for unattended `refresh`.
- `brief.py`      — `commander()` + `detailed()`, rendered with `rich`.
- `web.py`        — stdlib HTTP dashboard: `collect()` payload, `do_GET`/`do_POST`, `search()`.
- `llm.py`        — thin re-export shim over the `cyberbrain/` package (back-compat).
- `cli.py`        — argparse subcommands; each maps to a `cmd_*` handler.

`cyberbrain/` (portable, importable + `python -m cyberbrain` CLI): `brain.py`
(local-only fail-soft Ollama client + `cyber()` task router), `vectors.py`
(`VectorStore`/`retrieve`/cosine), `rag.py` (grounded `answer`), `cli.py`. The
shared "brain" for every cyber tool; config in `config/llm.yaml`.

Config (`config/`):
- `feeds.yaml`      — ~50 sources. Each: name, feed (or null), country, cluster, reliability(A–F).
- `ioc.yaml`        — IOC/threat-infra feed definitions (abuse.ch, OpenPhish, blocklist.de, …).
- `sectors.yaml`    — sector taxonomy + weighted keywords + india_relevance + entity gazetteer.
- `indicators.yaml` — Indicators & Warning watchlist (the future-projection scaffold).
- `llm.yaml`        — the brain: host/model/embed_model, per-task budgets, and workload `profiles:`.

## Scoring model
`priority = sector_weight × (1 + india_relevance_bonus) × recency_decay`
Sector weights in `sectors.yaml` (cyber/geopol/defence highest). KEV items get a
fixed cyber-weight × recency, +2 if tied to a ransomware campaign.

## INVARIANTS — do not break these
1. **Config is data, not code.** Adding a source = edit `feeds.yaml`. Adding a
   sector = add a YAML block in `sectors.yaml`. Never hardcode sources/sectors
   in Python.
2. **`cluster` is a free-form string.** `coverage_spread` and `brief` group by
   whatever string is there. Adding a new cluster needs NO code change. Don't
   turn it into an enum.
3. **Dead feeds must never crash ingestion.** `ingest.py` skips + logs on any
   feed error. Preserve this behavior on any change.
4. **KEV items are pre-classified** (`processed=1`, sector tagged directly).
   They do NOT rely on keyword matching. `enrich --force` will reprocess them
   and may drop the tag — that's acceptable; re-run `kev`.
5. **Keyword matching uses word boundaries** for single words (so "ai" won't
   fire on "said"); phrases use substring. Keep this in `enrich._compile`.
6. **Do NOT fabricate analytic judgments or forecasts.** This is a design
   principle, not a TODO. v1 surfaces *indicators firing* + *momentum deltas*
   (observable, computable). The estimative judgment ("it is LIKELY that…",
   with a confidence band) is the LLM layer's job — and must carry source
   grading + estimative-probability language. Fake intel is worse than none.
7. **Stay local.** No cloud calls, no telemetry. The LLM layer must target a
   local model (Ollama), not a hosted API.
8. **Both brief modes keep working.** commander = one screen, BLUF; detailed =
   full per-sector INTSUM + bias + momentum + I&W.

## Style
CLI-first, modular Python, `argparse` flag interfaces, stdlib + minimal deps
(`feedparser`, `PyYAML`, `rich`). Small focused modules. Match existing patterns.

## Known gotchas
- CISA killed ALL RSS (May 2025) incl KEV/advisories. KEV = JSON via `kev`.
  CERT-In has no RSS either — scraped via `certin` (stdlib HTML parse keyed on the
  CIVN/CIAD-YYYY-NNNN ID pattern; re-verify the extractor if the live markup drifts).
- Reuters/Bloomberg/WSJ/FT have no usable RSS — use the Google News RSS trick
  (see README) as feed lines instead.
- Some feeds in `feeds.yaml` are tagged `(VERIFY)` — higher rot risk.
- State-media feeds (Global Times, TASS) may be geo-blocked from India.

## Backlog (priority order)

Shipped since v1 (do NOT re-implement): the Ollama layer (`enrich_llm` — summaries,
stance, WEP judgments + cross-model consensus + per-event judgments), event
clustering + correlation graph, the IOC/OSINT + GeoIP layers, RAG (`ask` +
entity), translation, alerts, "what changed" digest + trends, INTSUM export,
analyst annotations, global search, and the portable `cyberbrain` package + its
standalone CLI. See the module map above.

Also shipped: **CERT-In scraper** (`certin`), **scheduling** (`refresh` + `schedule`
for cron/Task Scheduler), and **PDF export** (`export --format pdf`, optional fpdf2).
The v1 backlog is now clear.

Remaining / future (nice-to-have, not committed work):
- CERT-In extractor is fixture-verified only — confirm against the live markup once
  cert-in.org.in is reachable.
- Per-advisory CERT-In detail enrichment (dates, CVSS) beyond the listing scrape.

All offensive/intel framing is for authorized, defensive, personal-analysis use.
