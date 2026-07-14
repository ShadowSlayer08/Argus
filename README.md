# TRINETRA

**A local, offline-first diplomatic & threat-intel dashboard for India.**

TRINETRA ingests news across the bias spectrum plus cyber threat-intel feeds into
a local SQLite database, files each item into sectors, scores it *for India*, and
renders it as a live web dashboard and two CLI briefs. It uses a local LLM
(Ollama) for summaries, estimative judgments, clustering and RAG. **No cloud, no
API keys, no telemetry** — local is the entire point (OPSEC for intel work).

```
  news / KEV / IOC  ->  enrich  ->  analytics  ->  brief / serve
   RSS · JSON · txt    classify,    bias spread,   commander / detailed
                       score,       momentum,      + web dashboard
                       geolocate    I&W firing     (6 views)
```

## Quick start

```bash
pip install -r requirements.txt          # feedparser, PyYAML, rich  (stdlib otherwise)
python trinetra.py serve --refresh        # pulls fresh data, then opens the dashboard
```

`serve` bootstraps everything: it creates the DB if missing and, if there are no
articles yet, pulls news automatically — you never land on an empty dashboard.

First time you want the full picture:

```bash
python trinetra.py geoip --fetch          # one-time: free offline IP->country DB
python trinetra.py serve --full           # news + KEV + IOC + GeoIP + LLM, then serve
```

Check everything is healthy at any time:

```bash
python trinetra.py doctor                  # config · DB · Ollama · GeoIP · feeds
```

## Commands

| Command | What it does |
|---|---|
| `serve [--refresh\|--full] [--fast] [--auto MIN]` | Web dashboard. `--refresh` pulls data first; `--full` runs the whole pipeline (incl. LLM); `--auto N` refreshes every N min. |
| `init` | Create schema + sync sources from `config/*.yaml`. |
| `ingest` | Pull all RSS news feeds (dead feeds are skipped, never fatal). |
| `kev [--file PATH]` | CISA Known Exploited Vulnerabilities (JSON; `--file` for offline). |
| `certin [--file PATH]` | Scrape CERT-In advisories (India's CERT — no RSS); `--file` for offline. |
| `ioc [--feed F] [--file PATH]` | Threat-infra feeds (abuse.ch, OpenPhish, blocklist.de, CINS, ET, Botvrij). |
| `osint [--source hackernews\|gdelt]` | News OSINT beyond RSS — Hacker News + GDELT global media (key-free). |
| `geoip [--fetch]` | Offline-geolocate IP indicators → country (fills the map + india-nexus). |
| `enrich-llm` / `judge` / `cluster` | Local-LLM summaries+stance / estimative judgments (WEP) / event clustering. |
| `judge-events` | Estimative judgment (WEP + confidence) per clustered event, cross-model consensus. |
| `translate` | Local-LLM translation of non-English items (CN/RU/PK/Hindi) into English. |
| `ask "question" [--entity NAME]` | RAG over the corpus — grounded, cited, refuses when evidence is thin. `--entity` profiles one actor/org. |
| `digest` | "What changed" snapshot vs the previous run (also the trends time-series). |
| `alerts [--check]` | Tripwire alerts: newly-firing indicators + contested-framing events (desktop toast). |
| `export [--format md\|html\|pdf\|all]` | Write the analyst INTSUM to `reports/` — Markdown / HTML / PDF (PDF needs `pip install trinetra[pdf]`). |
| `note --add TEXT --on TARGET [--pin]` | Analyst annotations — pin/note any article, event, IOC, or entity. |
| `refresh [--full]` | One-shot unattended data pull (news+KEV+IOC+GeoIP+OSINT; +LLM with `--full`) — for cron/Task Scheduler. |
| `schedule [--every H] [--install]` | Emit (or register, Windows) a Task-Scheduler/cron entry running `refresh` every H hours. |
| `prune [--days N]` | Retention: delete articles older than N days, then VACUUM. |
| `brief --mode commander\|detailed --since 7d` | Terminal INTSUM (BLUF single-screen, or full analyst brief). |
| `sources [--check]` | List sources, or ping every feed for liveness. |
| `doctor [--feeds]` | One-shot system health check. |
| `stats` / `reset` | Counts by sector/region/cluster / wipe data (keep config + annotations). |
| `seed-demo` / `seed-ioc` | Offline synthetic data to exercise the pipeline with no internet. |

## Dashboard (6 views)

- **Commander** — single-screen BLUF: firing indicators, active alerts, "what
  changed", top items, momentum.
- **Detailed** — full per-sector INTSUM + estimative judgments + bias spread +
  volume/firing trend sparklines + source-health.
- **Events** — clustered "N outlets → one story" with cross-spectrum framing
  spread and per-event estimative judgments.
- **Graph** — entity correlation, overlaid with the IOC layer (malware ↔ country ↔ ASN).
- **Threats** — **threat-infrastructure exposure**: leads with malicious infra on
  Indian networks, a hosting choropleth centred on India (where IOCs are *hosted*,
  not attack telemetry), and ranked country / ASN / malware tables.
- **Ask** — RAG box: grounded, cited answers over the local corpus.

Across all views: a **global search** box (articles + IOCs + events) and
**analyst annotations** — pin/note any item in its drawer; notes badge the item
and persist locally (kept across `reset`).

## Architecture

`trinetra/` — the app:
`config` (YAML loaders) · `db` (schema) · `ingest`/`ingest_json`/`ingest_ioc`
(RSS/KEV/IOC) · `geoip` (offline IP→country) · `enrich` (classify/score) ·
`analytics` (rank/spread/momentum/firing) · `cluster` (events) · `correlate`
(graph) · `enrich_llm` (summaries + judgments) · `rag` (ask) · `brief` · `web`.

`cyberbrain/` — the **portable local-LLM brain**, lifted out so any cyber tool can
reuse it: `from cyberbrain import cyber, VectorStore, retrieve, answer`. Local-only,
fail-soft, task-routed over the model fleet. Point another project at its own
config with `CYBERBRAIN_CONFIG=/path/to/llm.yaml`. (`trinetra/llm.py` is now a thin
re-export shim over this package.)

It also runs **standalone at the shell** — the same brain without TRINETRA:

```bash
python -m cyberbrain health                       # is the local model up?
python -m cyberbrain models                        # installed fleet
python -m cyberbrain gen "one-line TTP for T1566" --profile fast
python -m cyberbrain ask "who was targeted?" --file passages.txt   # grounded + cited
python -m cyberbrain embed "credential phishing"   # 1024-dim vector (bge-m3)
python -m cyberbrain similar "phishing" --file iocs.txt -k 5        # cosine ranking
```

`--config` / `CYBERBRAIN_CONFIG` picks the model config; `--host` is guarded to
loopback; an unreachable brain exits non-zero with a message, never a traceback.

`config/` — **everything is data, not code**: add a source by editing
`feeds.yaml` / `ioc.yaml`, a sector in `sectors.yaml`, an indicator in
`indicators.yaml`. No source or sector is ever hardcoded.

## Principles (invariants)

1. **Config is data** — sources/sectors/indicators live in YAML, never in code.
2. **Fail-soft** — a dead feed or an unreachable model degrades gracefully, never crashes.
3. **Stay local** — the brain refuses any non-localhost host and never follows a redirect off-box.
4. **No fabrication** — analytics only surface *computable* facts; estimative
   judgments carry Words-of-Estimative-Probability + source grading. Fake intel is
   worse than none. The IOC map shows *hosting geography*, not invented attack telemetry.

## Testing

```bash
pip install -e ".[dev]" && pytest -q      # 197 tests, model mocked, no network
```

All offensive/intel framing is for authorized, defensive, personal-analysis use.
