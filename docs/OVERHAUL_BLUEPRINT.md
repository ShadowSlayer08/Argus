# TRINETRA — Enhancement & Web-GUI Overhaul Blueprint

*Status: proposal for approval. Nothing here is built yet.*
*Method: multi-agent deep-reads of TRINETRA's current state + 5 of the user's own sibling projects.*

---

## 0. Scope & locked decisions

This blueprint covers three dimensions and sequences them into one roadmap:

- **Dimension A — the Brain** (LLM layer: `cyberbrain/`, `trinetra/enrich_llm.py`, `cluster.py`, `rag.py`), learning from **Mimir** (`pentest-engine/`) and **Crucible** (`REDai/`).
- **Dimension B — the Web GUI** overhaul + beautification (`trinetra/static/`, `web.py`), learning from **Crucible frontend** (`REDai/frontend`), **LiquorCabinet**, **Expense_tracker (Kharcha)** and the current-GUI audit.
- **Dimension C — the Core Logic** (non-LLM pipeline: `db.py`, `config.py`, `enrich.py`, `analytics.py`, `cluster.py`, `correlate.py`, `ingest*.py`, orchestration), learning from **Crucible**'s engine architecture and **Mimir**'s plan→stage orchestration + feedback ledgers, plus a full audit of the current core.

**Decisions already made (by the user):**
1. Visual direction → **refined dark intel-terminal** (evolve the SOC identity; don't reinvent it).
2. Tech → **vendor a small framework with a build step, but stay fully offline** (no runtime CDN).
3. Deliverable → **this blueprint first**, approve before building.
4. Reference code → the user's **local sibling repos** (analyzed below).

**Non-negotiable invariants preserved throughout:** INV #6 (no fabrication), INV #7 (stay local — no cloud/CDN/telemetry), fail-soft, config-is-data.

---

## 1. Dimension A — The Brain (LLM layer)

TRINETRA's judgment layer today calls the 27B for every firing indicator, **normalizes** the output (`_extract_verdict` clamps to a WEP midpoint) but **never rejects** it, has **no response cache**, **no run budget**, **no eval harness**, and **no single choke point**. Mimir and Crucible — both the user's own, both fully-local — supply exactly the machinery that's missing.

### Inventory (source → TRINETRA mapping → effort/value)

| # | Enhancement | Learned from | Maps to | Effort | Value |
|---|---|---|---|---|---|
| **A1** | **Single qualitative-decision choke point** — `decide()/prose()` wrapper so every LLM call routes through one function (LLM-first, deterministic fallback, one output shape) | Mimir `qualia.py:56/96` | wrap `LLM.json()/generate()` in `cyberbrain`; convert 7 call sites in `enrich_llm.py` (:179,:351,:359,:464,:471) + `rag.py` (:102,:191) | M | **high** (prereqs A3/A4/A8) |
| **A2** | **No-fabrication output guardrail** — `scan_judgment()` that **rejects/flags** a judgment lacking a literal WEP term, a floor-respecting confidence, drivers, or evidence-grounded claims | Crucible `guardrails.py:25-163` | new module + call before INSERT in `judge()/judge_events()` (`enrich_llm.py:376,485`); tag suppressed rows so analytics exclude them | M | **high** (enforces INV #6) |
| **A3** | **Content-addressed response cache** — SQLite cache keyed on `sha256(ollama_payload)`; hit → skip the call. Free, instant, deterministic re-runs | Crucible `cache.py` | hook get/put around the single transport point `LLM._post` (`brain.py:120`); cache generate/chat only (not embed) | L-M | **high** |
| **A4** | **Per-run call + wall-clock budget guard** — thread-safe ceiling at the choke point; `--max-calls`/`--time-budget` bound a nightly 27B batch | Crucible `budget.py:58-73` | guard at top of `LLM._post`; return `None` (every caller already treats as fail-soft skip) | L | **high** |
| **A5** | **Judgment eval harness** — ground-truth fixtures + pytest **floor**: floor-respect, WEP-language presence, consensus split-rate, stability@N | Crucible `classifier_eval.py`, `sampling.py` | new `tests/` harness over the `judgments`/`event_judgments` tables; reuse existing consensus `agreement/split` signal | M | **high** |
| **A6** | **2-stage rule-then-LLM gate** — cheap deterministic rules resolve obvious cases; the 27B is reserved for the ambiguous/contested middle (and can only *upgrade*, never override) | Crucible `classifier.py:142-186`, `main.py:1450-1463` | rule pre-stage in `judge()/judge_events()`; route per-article stance through the `fast` profile (qwen 7B) via `cyber().triage()` | M | medium (savings capped by intel ambiguity — measure first) |
| **A7** | **DBSCAN clustering + dedupe + diversity** — density clustering resists the *chaining* failure of single-linkage union-find; `dedupe(0.92)` drops wire-copy reprints; `semantic_diversity()` = a real "distinct stories" metric | Crucible `embeddings.py:176-315` | lift `_dbscan` into `cyberbrain/vectors.py` (beside cosine), **thread TRINETRA's time-gate into the neighbour test**; config-selectable `cluster.method`, keep union-find default | M | medium |
| **A8** | **★ SLM distillation pipeline** — the flagship. Turn the brain's own decisions into a fine-tuned specialised small model | Mimir `slm/*` | see below | L (per step) / XL (whole) | **high (strategic)** |

### A8 — The self-distilling SLM loop (the headline)

Mimir ships a **complete, offline, local-only pipeline** that converts live LLM decisions into a fine-tuned specialised model. The loop, and how TRINETRA adopts it:

1. **Capture** — because A1 gives one choke point, bolt on an **opt-in append-only SQLite trace** (`slm/trace.py`), gated on an env var (zero cost when unset). One row per decision: prompt, prompt_hash, llm_result **and** the deterministic fallback, `used_fallback`, `validator_passed`, kind/role/model. → `TRINETRA_SLM_TRACE_DB`; store each judgment/summary/stance as a row.
2. **Curate** — operator labels rows `worked / no_signal / muted` (`trace.py:234`). → a tiny `trinetra slm curate` CLI.
3. **Readiness** — `score = min(1.0, worked_count / 500.0)` plus `fallback_rate`, `validator_pass_rate` (`trace.py:201`). Tells you when there's enough signal to train.
4. **Reward** — fold engine-native signals (curator label + consensus agreement + guardrail pass + Crucible peer ±1) into a scalar in `[-1,1]` (`reward.py:189`). TRINETRA already has the consensus `agreement` and (after A2) a guardrail pass bit.
5. **Export** — three dataset shapes: SFT JSONL `{prompt,response,kind,outcome}`, **teacher-student distillation** `{prompt,student,teacher,reward}`, and **DPO/GRPO pairs** from reward deltas (`distill.py`, `train_dpo.py`, `rl.py`).
6. **Train** — a **real QLoRA DPO trainer** (heavy deps gated inside `main`, `--dry-run` validates on CPU; base e.g. Qwen2.5-3B-Instruct) (`train_dpo.py:132`).
7. **Promote** — pin the trained Ollama tag to the `judge`/`reason` roles (`promote.py`), so the router transparently uses the new specialised SLM on the next call.
8. **Cold-start** — `slm.seed` fabricates canonical "worked" rows from docs/fixtures so readiness isn't stuck at 0 before the first run.

**Why this matters for TRINETRA:** the 27B is slow. A specialised **India-threat-intel SLM** distilled from TRINETRA's own curated judgments could run the nightly `enrich-llm`/`judge` pass far faster and cheaper, on-box, while *improving* on consistency (it's trained on the cases the analyst confirmed). This is the concrete payoff of "advancements in AI SLM" → ported into TRINETRA.

**Caveat:** A8 needs A1 (choke point) first, then a **trace corpus to accumulate over real runs** before any training is meaningful — so it's a long-horizon track, not a quick win.

### Brain pitfalls to respect (from the research)

- Judgment caching stays INV #6-safe **only because the prompt embeds the evidence lines** — new evidence → new key → automatic miss. Never key a judgment on indicator-id alone.
- The output guardrail will have false positives (groundedness regexes are blunt) — **pair every reject-guard with a false-positive-rate measurement** (Crucible's block-rate-vs-fp-rate discipline) so good judgments aren't silently dropped.
- Keep consensus on **distinct** models or caching collapses the second opinion.
- The `reason-alt` (Gemma) model leaks `<|channel>` control tokens — strip them before any eval/guard or you'll score spurious disagreement.
- `_extract_verdict` currently **normalizes, not validates** — A2 must *reject/flag*, not coerce, to actually enforce INV #6.

---

## 2. Dimension B — The Web GUI overhaul

The current GUI (541-line `app.js` + 163-line `style.css`, zero-build vanilla + inline SVG) is **well-structured and intel-correct** — the audit's verdict is "migrate the data layer intact, rebuild only the presentation layer." Nothing is thrown away for lack of value; it just needs to stop being string-templated `innerHTML` and become accessible, themeable components.

### B1. Stack & data contract

- **Vite + Preact** (recommended) or React — your established stack is React+Vite (REDai, LiquorCabinet). **Preact** is the API-identical ~4KB option honoring your "tiny framework" choice; for a localhost tool there's no network cost either way, so pick Preact for the clean-slate rewrite and lose nothing. *(React is the fallback if you want zero friction.)*
- **Served offline from `dist/`**: Vite builds to `dist/`, `web.py` serves it (REDai's exact pattern — relative paths + a Vite dev-proxy to the Python port). The browser only ever talks to localhost → INV #7 intact.
- **Freeze `collect()` as the API type.** Hydrate first paint from the baked `window.__TRINETRA__`, then poll `/api/data?since=` every 15s (keep the offline/stale banner). Keep **every** endpoint: `/api/data`, `/health`, `/api/search`, `/api/ask`, `/api/annotate`.
- **Reuse REDai's `api.js` shape** (one `api()` core + named endpoint fns) and its curried-setter hook state. No router library needed beyond preserving the hash deep-link state (`#v=&w=&r=&s=&q=&x=`) with validation of *every* param (current code only validates `w`).

### B2. Design tokens + dual theme (the highest-value, build-agnostic lift)

Adopt **Expense_tracker's theme-split contract** (which is also the artifact-design standard):

- All color/space/radius/motion as custom properties. **Light** tokens on `:root`; a **dark** override block under both `@media (prefers-color-scheme: dark) :root:not([data-theme="light"])` **and** `:root[data-theme="dark"]` — one override set, automatic OS-preference dark + explicit toggle, zero duplication.
- `--accent-rgb: R G B` channel tokens for `rgb(var(--accent-rgb) / .34)` alpha composition.
- A 3-state `applyTheme(system|light|dark)` that flips `data-theme` and rewrites `<meta theme-color>`; redraw SVG/canvas on theme change.
- **Fix the contrast failures:** re-derive `--dim`/`--faint` (and every meta/caption color) to ≥ 4.5:1 at the 10.5–12px sizes they're used at.
- **Unify the two color systems:** today there are CSS tokens *and* JS-hardcoded hex (`GTYPE` node colors, spark colors, map stream colors) that don't even match (`#38bdf8` vs `--cyan #45d0e0`). Everything references one token set; no hex literals in component logic.

### B3. Typography — real fonts, still offline

LiquorCabinet proves the recipe: **`@fontsource`** packages ship OFL woff2 with `@font-face` `url(./files/*.woff2)`; Vite bundles them into `dist/assets/*.woff2`, content-hashed, **zero network**. Pick role tokens:
- `--font-ui` → a clean variable grotesk (e.g. Inter/Outfit variable) for dense body/UI.
- `--font-mono` → a real mono (e.g. JetBrains Mono / IBM Plex Mono) for IOCs, hashes, ASNs, priorities — replacing today's tabular-nums-only "mono".
- Import only the weights used; `font-display: swap`.

### B4. Component system — consolidate the sprawl

Collapse the **~9 overlapping badge primitives** (`chip`, `badge`, `rel`, `wep`, `cmeter`, `ag`, `dchip`, `pill`, `tag`, `cl`) into **one typed `<Badge variant>` / `<Pill>` system** — **without flattening the meanings** (reliability ≠ probability ≠ confidence ≠ stance ≠ agreement ≠ count; these are the product's tradecraft and must stay distinct). Plus shared primitives:
- `<Drawer>` as a **real dialog** (`role="dialog"`, `aria-modal`, focus trap, focus-move-in/restore, labelled) — replacing today's non-dialog `aside`.
- `<EmptyState>` with the honest widen-action + mono command hint (keep the `totals > window` logic).
- `<KpiTile>`, `<BadgeRow>`, `<DataTable>` (reflowing), `<Sparkline>`, `<WorldMap>`, `<Graph>` as components.

### B5. Views & interactions — preserve wholesale

Keep the **6 views** (Commander/Detailed/Events/Graph/Threats/Ask) and **7 drawer types**, re-expressed as components. Treat the **`data-action` taxonomy** (view/region/evdiv/refresh/auto/article/indicator/judgment/event/entity/ioc/ask/alertseen/askentity/notesave/widen/since/sector/search/askinput) as the **feature checklist** — nothing drops. Keep the keyboard shortcuts (`c/d/e/g/t/a`, `/`, `r`, `Esc`, `Enter`). Keep `esc()`/`safeUrl()` (React auto-escapes text but **not** `javascript:` hrefs — keep `safeUrl`).

### B6. Accessibility (the biggest correctness gap)

- Clickable rows/cards/indicators are plain `<tr>/<div data-action>` — **not focusable, no keyboard path**. Rebuild as real `<button>`/`role` elements, Enter/Space-activatable.
- **Color-only encoding everywhere** (reliability, stance, momentum, firing, WEP) — add **text/icon/shape redundancy** so meaning survives grayscale/color-blindness.
- SVG viz expose data only via hover `<title>` — add **keyboard focus + an accessible table alternative** (the `india[]` table already models this for the map; do the same for graph nodes/edges and stance breakdowns).

### B7. Motion & responsive

- Add `@media (prefers-reduced-motion: reduce)` — especially the **Threats map's many concurrent SMIL `animateMotion` streams** (also a perf cost); make it pausable/opt-out.
- Tasteful view-transition + card-enter motion (currently instant/jarring).
- **Real responsive**: today 640px *hides* table columns 3–4 (drops Sector+Source data). **Reflow, don't drop**; design a mobile nav for the 6-button segmented switcher; scale SVG text so 10px labels stay readable.
- Stop the 15s `innerHTML` stage-rebuild (kills focus/scroll/selection, restarts SVG) → Preact keyed reconciliation, data-only swaps; keep the "skip refetch while an input is focused" guard.

### B8. SVG visualizations — keep local, keep hand-rolled

Port the three offline visualizations as components, keeping `world.geo.json` local and introducing **no** hosted map tiles or telemetry-phoning chart lib (INV #7): the equirectangular world choropleth + flows, the force-directed entity graph (320-iter layout, memoized), and the sparklines. Recolor from the unified tokens.

---

## 3. Dimension C — Core Logic Overhaul

TRINETRA's non-LLM core (ingest → enrich → analytics → cluster → correlate → serve) is correct and invariant-respecting, but has grown by accretion. **All three audit agents independently converged on the same top issues:** config-is-data is unguarded, re-processing is all-or-nothing, orchestration is an opaque silent script, and scale is capped by JSON-in-TEXT + O(n²) clustering. None of the 8 invariants is violated today — the overhaul must keep it that way (especially config-is-data, free-form `cluster`, fail-soft).

### Tier C1 — cheap, high-value safety (do first; ~2 days total)

| # | Change | Why | Source | Effort |
|---|---|---|---|---|
| **C1** | **WAL + `busy_timeout` + `synchronous=NORMAL` in `connect()`** | the `ThreadingHTTPServer` + `--auto` writer race today → "database is locked" | audit | ~1h |
| **C2** | **Loud config validation at `init`/`doctor`** — assert every `indicator.sector` exists in `sectors.yaml`, weights numeric, thresholds present | config-is-data (INV #1) is a bare `yaml.safe_load`; a typo'd `indicator.sector` silently makes it **never fire** | Crucible `config_loader.py` + Mimir cross-ref | ~0.5d |
| **C3** | **`scoring:` config block** — move half-life / bonus-cap / baseline + the *separate* KEV formula out of Python; route news + KEV through one `score_priority()` | half the scoring is hardcoded constants, contradicting INV #1 | audit | ~0.5d |
| **C4** | **`struct_to_ts` DST fix** (`calendar.timegm`) | feedparser UTC structs land an hour off on DST hosts → wrong recency/windows | audit | trivial |

### Tier C2 — data model (structural)

| # | Change | Why | Source | Effort |
|---|---|---|---|---|
| **C5** | **Single `user_version` migrations runner** replacing the 7 scattered lazy `migrate()`s; must adopt existing on-disk DBs (detect columns → set version) | no schema versioning; live schema depends on which command ran first; `_has_table`/`_has_column` sprawl | audit + Crucible registry idea | ~1–1.5d |
| **C6** | **Normalize sectors/entities into indexed join tables** (`article_sectors`, `article_entities`) — kill `LIKE '%"x"%'` scans + per-row Python JSON parsing on the hot path (keep free-form strings, INV #2) | unindexable filters + parse cost on every poll | audit | ~1–2d |
| **C7** | **Retention + `source_id` consistency** — prune ages out resolved alerts / old snapshots / stale IOCs + rebuilds events; pick one source-join model | tables grow unbounded; `source_id` is NULL for non-RSS rows | audit | low |

### Tier C3 — orchestration & re-processing (the weakest seam)

| # | Change | Why | Source | Effort |
|---|---|---|---|---|
| **C8** | **Reify `_refresh` into a stage registry + `RefreshPlan` + `refresh --plan/--dry-run` + structured `RunReport` + real exit codes**; read IOC feeds from config, not a literal tuple | opaque linear script, swallows failures, exits 0 on half-fail, hardcodes feeds | Crucible registry + Mimir plan→stage | ~1d |
| **C9** | **Config-fingerprint INCREMENTAL re-enrich + `pinned_classification` flag** — a `sectors.yaml` edit self-heals only the affected rows; pinned KEV/CERT-In rows never lose their tag | config edits re-classify nothing today; `enrich --force` strips pre-classified tags (the **INV #4 footgun**) | Mimir (generalize TRINETRA's own `cluster.embed_new` text-hash) | medium |
| **C10** | **Collector registry (`COLLECTORS` dict) + shared resilient fetch helper** (retry/backoff/Retry-After/timeout) for the JSON/IOC/OSINT/CERT-In collectors | adding a collector needs core edits; a transient 429/5xx silently deflates counts | Crucible `engine.run_test` | ~0.5d |
| **C11** | **Batch-commit `enrich` (per ~500 rows) + scoped reprocess (`--since`/`--sector`)** | one giant transaction isn't resumable + holds a long lock; only `--force`=all exists | audit | low-med |
| **C12** | **Append-only run ledger** (`refresh_runs`/`refresh_events`) + `refresh --resume`; surface last-N in `doctor` | scheduled runs are un-audited (stdout lost under cron); no resume | Mimir `fact_ledger` / autopilot resume | medium |

### Tier C4 — performance at scale (10k articles / 65k IOCs)

| # | Change | Why | Source | Effort |
|---|---|---|---|---|
| **C13** | **Time-bucket blocking / LSH prefilter for the O(n²) clustering** (stdlib first — **no numpy**, INV #7) | pairwise pure-Python dot products are the hard scaling ceiling | audit (pairs with A7 DBSCAN) | high-value |
| **C14** | **TTL-cache the `collect()` payload** keyed on `(since, MAX(fetched_ts))`, invalidate on refresh | every poll recomputes the full ~40-key payload (multiple window scans) | audit | high-value |
| **C15** | **Single keyword-scan pass** — fold firing + evidence into one window pass; `lru_cache` the compiled indicator set | `collect()` scans the window twice for identical matching | audit | low |
| **C16** | **`ioc.overview()` in fewer passes** (or a maintained `iocs_summary`) | ~8 full-table aggregate scans per poll at 65k rows | audit | medium |

### Tier C5 — quality, feedback & observability

| # | Change | Why | Source | Effort |
|---|---|---|---|---|
| **C17** | **Analyst-signal re-ranker** — pins/notes feed back into ranking **at query time** (never baked into `priority`; observable delta, INV #6-safe) | pins are stored but never influence ranking | Mimir `lessons.py` (near drop-in) | medium |
| **C18** | **Entity gazetteer aliases/synonyms** (`name: [aliases]`) — one canonical node; de-dupes the graph; generates the ISO2 bridge | 'China' misses PRC/Beijing; duplicate graph nodes | audit | ~0.5d |
| **C19** | **India-relevance diminishing returns + region threshold (≥2, not >0)** | additive sum saturates at 6; one passing mention flips a world story to the India view | audit | medium |
| **C20** | **stdlib `logging`** (levels + rotating file under `data/`) replacing `print()`; last-run status JSON | zero logging today; cron runs leave no machine-readable status | audit | medium |
| **C21** | **Payload-section provider registry** (decouple the `collect()` god-function) | a new panel edits `collect()` + the stats dict + `app.js` | audit | medium |
| **C22** | **Clustering cohesion guard** (average-link / max-diameter) | single-linkage chains unrelated stories at 0.70 | audit (complements A7 DBSCAN) | low |
| **C23** | **Test hardening** — end-to-end pipeline test, real-`connect()` (WAL/migrations), a scale guard, parametrized config-integrity tests | no e2e / scale / config tests; the fixture only loads base SCHEMA | Crucible parametrize-over-data | medium |

### Logic pitfalls (must hold throughout)

- Move constants + feed-lists **into config** — don't just relocate them in Python (INV #1).
- Join-table `sector`/`cluster` columns stay **free-form strings**, never an enum (INV #2).
- Migrations/validation are **loud at `init`/`doctor`** but must never make a dead feed or a missing table crash ingest (INV #3).
- Preserve KEV's `processed=1` pre-tag + the "re-run `kev`" recovery contract (INV #4).
- The migrations runner must **detect existing columns on current `trinetra.db` files and set `user_version`** rather than assuming a fresh DB — and `conftest` (which only loads base SCHEMA) must switch to the runner, or lazy-migrate-dependent tests break.
- Try **stdlib time-bucket blocking / LSH before numpy** for the O(n²) fix (INV #7 — current deps are only feedparser/pyyaml/rich).

---

## 4. Cross-cutting hardening (bonus wins from the references)

| Win | From | Apply |
|---|---|---|
| **Build-/test-time network-ban assertion** — grep shipped assets for `http://`/`https://`/`fetch(`/`XMLHttpRequest`/`WebSocket`; fail the build/test | Expense `build.py:51-53` | a `tests/test_stay_local.py` that scans `static/`/`dist/` → mechanically enforces INV #7 |
| **Dependency-free encrypted exports** — versioned envelope (PBKDF2→AES-GCM, AAD, iter-bounds) | Expense `crypto.js` | password-protected encrypted INTSUM/DB-backup exports in `report.py` (port the *envelope design* to Python `cryptography`, not the JS) |
| **CSV-injection hardening** — prefix `'` to cells starting `= + - @`, quote + BOM | Expense `core.js:170-175` | if a CSV INTSUM is ever added alongside md/html/pdf |
| **DOM-free logic + dual export guard** | Expense `core.js` | split any client-side math (since-parsing, search highlight) into testable modules |

---

## 5. Phased roadmap (sequencing all three dimensions)

Ordered by **value ÷ risk**, with dependencies honored:

- **Phase 0 — Logic safety quick-wins (~2 days):** C1 WAL + `busy_timeout` · C2 config validation · C3 `scoring:` config block · C4 DST fix. *Cheapest work with the highest payoff — removes live failure surfaces (lock errors, silent dead indicators) and de-risks everything after.*
- **Phase 1 — Brain foundation (backend-only):** A1 choke point → A3 response cache → A4 budget guard → A2 no-fabrication output guardrail → A5 eval harness. *Makes every judgment trustworthy + re-runs free. **Wire A8's trace sink here** so the SLM corpus starts accumulating over real runs.*
- **Phase 2 — Logic structure & orchestration:** C5 migrations runner · C6 normalize join tables · C8 stage-registry `_refresh` + `RunReport` · C9 incremental re-enrich + pinned flag · C10 collector registry + fetch helper · C20 logging · C12 run ledger.
- **Phase 3 — Logic perf & quality:** C13 clustering blocking · C14 payload TTL cache · C15 single keyword pass · C16 IOC aggregates · C17 analyst-signal re-ranker · C18 gazetteer aliases · C19 India-relevance · C21 provider registry · C23 test hardening.
- **Phase 4 — GUI foundation (build-agnostic):** B2 tokens + theme-split · B3 `@fontsource` fonts · contrast fixes · the network-ban test — **landed in the current vanilla stack first**, so the design system is proven before the framework move.
- **Phase 5 — GUI migration (the overhaul):** B1 Vite+Preact served from `dist/` → B4 component system → B5 per-view port → B6 a11y → B7 motion/responsive → B8 SVG components.
- **Phase 6 — Advanced brain:** A6 2-stage gate · A7 DBSCAN option (+ C22 cohesion guard) → then **A8 the SLM distillation** (curate → export QLoRA → train → promote, once readiness ≥ target).
- **Phase 7 — Polish & hardening:** encrypted OPSEC exports · CSV hardening · remaining a11y/responsive · visual refinement · C7 retention.

**Why this order:** Phase 0 is the cheapest, highest-value work and removes *live* failure surfaces, so it precedes everything. Brain Phase 1 is backend-only and immediately useful, and it plants the SLM trace sink early (the corpus must accumulate before A8 can train). Logic structure (Phase 2) precedes logic perf (Phase 3) because the perf wins build on the migrations + normalization. GUI foundation (Phase 4) is build-agnostic CSS, so it de-risks the framework migration (Phase 5). The SLM (A8) lands last — it needs both the choke point *and* an accumulated, curated trace corpus.

> **Minimum-viable slice**, if you want the fastest tangible payoff: Phase 0 (2 days) + the first three items of Phase 1 (choke point + cache + output guardrail). That alone makes the pipeline lock-safe, config-validated, and every judgment trustworthy and free to re-run.

---

## 6. Credits — the "good parts," by project

- **Mimir** (`pentest-engine`): the SLM self-distillation loop (trace → curate → readiness → reward → export QLoRA → train → promote → seed), the single qualitative-decision choke point; **and for logic:** the plan→stage→(opt-in)run model (`RefreshPlan`/`--dry-run`), config-fingerprint incremental re-processing, the bounded analyst-signal re-ranker (`lessons.py`), and the append-only run/fact ledger.
- **Crucible** (`REDai`): the no-fabrication output guardrail (+ block-rate/fp-rate discipline), the judgment eval harness, the 2-stage rule-then-judge classifier, the content-addressed response cache, the single-choke-point budget guard, pure-Python DBSCAN semantic clustering; **and for logic:** load-time config-schema validation, the registry-as-data (`COLLECTORS`/pipeline stages), the resilient retry/backoff fetch wrapper, and parametrize-over-config integrity tests.
- **Crucible frontend** (`REDai/frontend`): the React+Vite-served-by-Python template, the `api.js` layer, curried-setter state, and serve-from-`dist/`.
- **LiquorCabinet**: `@fontsource` offline fonts, the `:root` token system, serif/sans role tokens, component-per-concern, `prefers-reduced-motion`.
- **Expense_tracker (Kharcha)**: the light/dark theme-split token contract, `applyTheme()`, the crypto envelope, the build-time network-ban assertion, CSV-injection + prototype-pollution hardening, DOM-free testable modules.

---

*Next step: approve / adjust the scope and sequencing, then I implement Phase 1 (or whichever phase you pick) in slices with tests, same as the existing codebase discipline.*
