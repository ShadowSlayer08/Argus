# CLAUDE.md — TRINETRA

Context for Claude Code working in this repo. Read before editing.

## What this is
TRINETRA is a **local, offline-first diplomatic & threat-intel dashboard for
India**. It ingests news across the bias spectrum + cyber threat-intel feeds
into a local SQLite DB, files items into sectors, scores them *for India*, and
renders two briefs: `commander` (single-screen BLUF) and `detailed` (full
analyst INTSUM). No cloud, no API keys, no telemetry — local is the entire
point (OPSEC for intel work).

## Run / test
```bash
pip install -r requirements.txt --break-system-packages   # this env needs the flag
python trinetra.py init            # schema + sync sources from config/feeds.yaml
python trinetra.py seed-demo       # OFFLINE demo data + enrich (use this to test)
python trinetra.py kev --file PATH # OFFLINE KEV test with a local JSON copy
python trinetra.py brief --mode commander --since 7d
python trinetra.py brief --mode detailed --since 7d --sector cyber_india
python trinetra.py stats           # sanity check counts by sector/region
python trinetra.py reset           # wipe articles, keep sources/config
```
Live `ingest` and `kev` (no `--file`) need open internet (news hosts + cisa.gov).
In a sandboxed/firewalled env they won't reach external hosts — use `seed-demo`
and `kev --file` to exercise the pipeline. Entry: `python trinetra.py` or
`python -m trinetra`.

## Architecture (pipeline)
```
ingest / kev  ->  enrich  ->  analytics  ->  brief
  (RSS, JSON)    (classify,   (bias spread,  (commander /
                  relevance,   momentum,      detailed)
                  entities,    I&W firing)
                  priority)
```
Module map (`trinetra/`):
- `config.py`     — YAML loaders + `DB_PATH`. All config lives in `config/*.yaml`.
- `db.py`         — schema, `connect()`, `init()`, `sync_sources()`. SQLite, row_factory.
- `ingest.py`     — RSS via `feedparser`; dedupe on `articles.link` (UNIQUE).
- `ingest_json.py`— CISA KEV JSON fetcher (CISA killed RSS May 2025).
- `enrich.py`     — multi-label sector classify, India-relevance, entity gazetteer,
                    region, priority. Honors `processed` flag.
- `analytics.py`  — `top_articles`, `coverage_spread` (bias), `momentum` (deltas),
                    `firing_indicators` (I&W).
- `brief.py`      — `commander()` + `detailed()`, rendered with `rich`.
- `cli.py`        — argparse subcommands; each maps to a `cmd_*` handler.

Config (`config/`):
- `feeds.yaml`      — ~50 sources. Each: name, feed (or null), country, cluster, reliability(A–F).
- `sectors.yaml`    — sector taxonomy + weighted keywords + india_relevance + entity gazetteer.
- `indicators.yaml` — Indicators & Warning watchlist (the future-projection scaffold).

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
  CERT-In has no RSS either (needs a scraper — backlog).
- Reuters/Bloomberg/WSJ/FT have no usable RSS — use the Google News RSS trick
  (see README) as feed lines instead.
- Some feeds in `feeds.yaml` are tagged `(VERIFY)` — higher rot risk.
- State-media feeds (Global Times, TASS) may be geo-blocked from India.

## Backlog (priority order)
1. **`enrich_llm.py` — Ollama layer** (local, RTX 5070). Per-article summary,
   stance/bias detection, and the estimative judgment for firing indicators
   (confidence band + WEP language). POST to `http://localhost:11434/api/generate`.
   Highest leverage: turns ~50 feeds from noise into a readable judgment.
2. **Event clustering** (embeddings) — collapse N outlets/one story into one
   event; enables true cross-cluster framing comparison (vs v1 entity spread).
3. **Correlation graph** — entity co-occurrence as edges. The "all connected" layer.
4. **IOC enrichment layer** — abuse.ch (ThreatFox/URLhaus JSON), OTX, GreyNoise.
   Indicator feeds (IPs/hashes), separate from the headline brief.
5. **CERT-In scraper** — https://www.cert-in.org.in/ (no RSS).
6. **Scheduling** — systemd timer / cron for unattended `ingest` + `kev`.
7. **Export** — daily INTSUM to PDF/HTML; optional local web viewer.

All offensive/intel framing is for authorized, defensive, personal-analysis use.
