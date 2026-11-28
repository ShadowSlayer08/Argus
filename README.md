<p align="center"><b>Argus</b></p>
<p align="center"><i>The eyes of the intel ecosphere.</i></p>

<p align="center">
  <img alt="tests" src="https://img.shields.io/badge/tests-211%20passing-3fd07d?style=flat-square">
  <img alt="python" src="https://img.shields.io/badge/python-3.11%2B-5b9dff?style=flat-square">
  <img alt="scope" src="https://img.shields.io/badge/SIGINT%20%C2%B7%20OSINT-collection%20%26%20organization-45d0e0?style=flat-square">
  <img alt="local" src="https://img.shields.io/badge/local%20only-no%20cloud%20%C2%B7%20no%20telemetry-38d39f?style=flat-square">
  <img alt="license" src="https://img.shields.io/badge/license-source--available-8b91a3?style=flat-square">
  <img alt="status" src="https://img.shields.io/badge/mode-authorized%20%C2%B7%20defensive%20use-ffa53b?style=flat-square">
</p>

---

# Argus

**Local, offline-first SIGINT + OSINT collection & organization — the all-seeing node of the intel ecosphere.**

<p align="center">
  <img src="docs/screenshots/commander.png" alt="Argus — Commander view (single-screen BLUF)" width="880">
  <br><sub><i>Commander view — single-screen BLUF: firing indicators · active alerts · what changed · priority items · I&amp;W.</i></sub>
</p>

Argus watches and listens. It **collects** open-source and signals intelligence
(news across the bias spectrum, cyber threat-intel feeds, national advisories,
IOCs), **organizes** it (classify → score → geolocate → cluster → correlate), and
renders it as a live web dashboard and two CLI briefs — then, in bigger-picture
mode, **feeds the rest of the ecosphere**. It reasons with a local LLM (Ollama)
for summaries, estimative judgments, clustering and RAG. **No cloud, no API keys,
no telemetry** — local is the entire point (OPSEC for intel work).

Argus is **scope- and area-of-impact-specific, not country-specific.** You define
the *area of impact* — a country, a region, a sector, an organization, a threat
actor, a theatre — in `config/` (sectors, indicators, relevance, gazetteer), and
Argus scores and surfaces what matters *within that scope*. The shipped config
targets **India** as a worked example; point it at any area of impact by editing
the YAML — no code change.

```
  collect            organize                      serve / feed
  ───────            ────────                      ────────────
  news · KEV ·  ->   classify · score · geolocate  ->  commander / detailed brief
  IOC · OSINT ·      bias spread · momentum ·           + web dashboard (6 views)
  CERT-In            I&W firing · cluster · graph        + ecosphere bridge (planned)
```

## The ecosphere

Argus is the **collection & organization node** of a connected, fully-local intel ecosystem — the eyes that feed the rest:

| Node | Role |
|---|---|
| **Arsenal** | the armory — tooling, vuln-db, graph |
| **Crucible** | trial by fire — AI red-team / adversarial testing |
| **Mimir** | the well of knowledge — pentest orchestration + SLM distillation |
| **Argus** | **the eyes** — collect → enrich → correlate → feed the rest |

Nodes connect over a **local, HMAC-signed bridge** (no cloud) and act as mutual
teachers: Argus pushes curated OSINT/SIGINT/IOC intel into Mimir's knowledge base
and Crucible's corpus, and consumes their findings back. *(Bridge + shared
distilled SLM are on the roadmap — see `docs/OVERHAUL_BLUEPRINT.md`.)*

## Quick start

```bash
pip install -r requirements.txt           # feedparser, PyYAML, rich  (stdlib otherwise)
python argus.py serve --refresh           # pulls fresh data, then opens the dashboard
```

`serve` bootstraps everything: it creates the DB if missing and, if there are no
articles yet, pulls intel automatically — you never land on an empty dashboard.

First time you want the full picture:

```bash
python argus.py geoip --fetch             # one-time: free offline IP->country DB
python argus.py serve --full              # news + KEV + IOC + GeoIP + LLM, then serve
python argus.py doctor                    # config · DB · Ollama · GeoIP · feeds
```

## Commands

| Command | What it does |
|---|---|
| `serve [--refresh\|--full] [--fast] [--auto MIN]` | Web dashboard. `--refresh` pulls data first; `--full` runs the whole pipeline (incl. LLM); `--auto N` refreshes every N min. |
| `init` | Create schema + sync sources from `config/*.yaml` (validates config, fails loud on a bad file). |
| `ingest` | Pull all RSS news feeds (dead feeds are skipped, never fatal). |
| `kev [--file PATH]` | CISA Known Exploited Vulnerabilities (JSON; `--file` for offline). |
| `certin [--file PATH]` | Scrape CERT-In advisories (India's CERT — no RSS); `--file` for offline. |
| `ioc [--feed F] [--file PATH]` | Threat-infra feeds (abuse.ch, OpenPhish, blocklist.de, CINS, ET, Botvrij). |
| `osint [--source hackernews\|gdelt]` | OSINT beyond RSS — Hacker News + GDELT global media (key-free). |
| `geoip [--fetch]` | Offline-geolocate IP indicators → country (fills the map + india-nexus). |
| `enrich-llm` / `judge` / `cluster` | Local-LLM summaries+stance / estimative judgments (WEP) / event clustering. |
| `judge-events` | Estimative judgment (WEP + confidence) per clustered event, cross-model consensus. |
| `translate` | Local-LLM translation of non-English items (CN/RU/PK/Hindi) into English. |
| `ask "question" [--entity NAME]` | RAG over the corpus — grounded, cited, refuses when evidence is thin. `--entity` profiles one actor/org. |
| `digest` | "What changed" snapshot vs the previous run (also the trends time-series). |
| `alerts [--check]` | Tripwire alerts: newly-firing indicators + contested-framing events (desktop toast). |
| `export [--format md\|html\|pdf\|all]` | Write the analyst INTSUM to `reports/` — Markdown / HTML / PDF (PDF needs `pip install argus-intel[pdf]`). |
| `note --add TEXT --on TARGET [--pin]` | Analyst annotations — pin/note any article, event, IOC, or entity. |
| `refresh [--full]` | One-shot unattended collection (news+KEV+IOC+GeoIP+OSINT; +LLM with `--full`) — for cron/Task Scheduler. |
| `schedule [--every H] [--install]` | Emit (or register, Windows) a Task-Scheduler/cron entry running `refresh` every H hours. |
| `prune [--days N]` | Retention: delete articles older than N days, then VACUUM. |
| `brief --mode commander\|detailed --since 7d` | Terminal INTSUM (BLUF single-screen, or full analyst brief). |
| `sources [--check]` | List sources, or ping every feed for liveness. |
| `doctor [--feeds]` | One-shot system + config health check. |
| `stats` / `reset` | Counts by sector/region/cluster / wipe data (keep config + annotations). |
| `seed-demo` / `seed-ioc` | Offline synthetic data to exercise the pipeline with no internet. |

*(Entry points: `python argus.py <cmd>` · `python -m argus <cmd>` · the `argus` console script after `pip install -e .`.)*

## Dashboard (6 views)

- **Commander** — single-screen BLUF: firing indicators, active alerts, "what changed", top items, momentum.
- **Detailed** — full per-sector INTSUM + estimative judgments + bias spread + volume/firing trend sparklines + source-health.
- **Events** — clustered "N outlets → one story" with cross-spectrum framing spread and per-event estimative judgments.
- **Graph** — entity correlation, overlaid with the IOC layer (malware ↔ country ↔ ASN).
- **Threats** — **threat-infrastructure exposure**: leads with malicious infra on Indian networks, a hosting choropleth centred on India (where IOCs are *hosted*, not attack telemetry), and ranked country / ASN / malware tables.
- **Ask** — RAG box: grounded, cited answers over the local corpus.

<table>
  <tr>
    <td align="center" width="33%"><img src="docs/screenshots/detailed.png" alt="Detailed view — estimative judgments" width="300"><br><sub><b>Detailed</b> — estimative judgments (WEP + source grading)</sub></td>
    <td align="center" width="33%"><img src="docs/screenshots/graph.png" alt="Graph view — entity correlation" width="300"><br><sub><b>Graph</b> — entity correlation network</sub></td>
    <td align="center" width="33%"><img src="docs/screenshots/threats.png" alt="Threats view — IOC hosting geography" width="300"><br><sub><b>Threats</b> — IOC hosting geography</sub></td>
  </tr>
</table>

Across all views: a **global search** box (articles + IOCs + events) and **analyst annotations** — pin/note any item in its drawer; notes persist locally (kept across `reset`).

## Architecture

`argus/` — the collection & organization app:
`config` (YAML loaders + validation) · `db` (schema, WAL) · `ingest`/`ingest_json`/`ingest_certin`/`ingest_ioc`/`collect_osint` (RSS/KEV/CERT-In/IOC/OSINT) · `geoip` (offline IP→country) · `enrich` (classify/score) · `analytics` (rank/spread/momentum/firing) · `cluster` (events) · `correlate` (graph) · `enrich_llm` (summaries + judgments) · `rag` (ask) · `digest` · `alerts` · `report` · `brief` · `web`.

`cyberbrain/` — the **portable local-LLM brain**, lifted out so any ecosphere tool can reuse it: `from cyberbrain import cyber, VectorStore, retrieve, answer`. Local-only, fail-soft, task-routed over the model fleet; point a sibling at its own config with `CYBERBRAIN_CONFIG=/path/to/llm.yaml`. It also runs standalone:

```bash
python -m cyberbrain health          # is the local model up?
python -m cyberbrain ask "who was targeted?" --file passages.txt   # grounded + cited
python -m cyberbrain similar "phishing" --file iocs.txt -k 5        # cosine ranking
```

`config/` — **everything is data, not code**: add a source by editing `feeds.yaml` / `ioc.yaml`, a sector in `sectors.yaml`, an indicator in `indicators.yaml`, a scoring knob in `scoring.yaml`. No source or sector is ever hardcoded.

## Principles (invariants)

1. **Config is data** — sources/sectors/indicators/scoring live in YAML, never in code; validated loud at `init`/`doctor`.
2. **Fail-soft** — a dead feed or an unreachable model degrades gracefully, never crashes.
3. **Stay local** — the brain refuses any non-localhost host and never follows a redirect off-box; nothing phones home.
4. **No fabrication** — analytics only surface *computable* facts; estimative judgments carry Words-of-Estimative-Probability + source grading. Fake intel is worse than none. The threat map shows *hosting geography*, not invented attack telemetry.

## Testing

```bash
pip install -e ".[dev]" && pytest -q       # 211 tests, model mocked, no network
```

## Authorized & defensive use

Argus is an intelligence **collection & organization** tool for **authorized,
defensive, personal-analysis use**. Collect only from sources you are permitted
to, respect each source's terms, and use the output for defensive analysis. The
authors accept no liability for misuse. See [`SECURITY.md`](SECURITY.md).

<p align="center"><sub>Argus · the eyes of the intel ecosphere · local-first SIGINT + OSINT · authorized &amp; defensive use</sub></p>
