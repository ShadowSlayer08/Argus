# Changelog

All notable changes to this project. Dates are UTC.

## [2.0.0] — 2026-11

### Added — Phase 0 core-logic safety
- **WAL + `busy_timeout`** on every connection — fixes "database is locked" under
  `serve --auto`.
- **Load-time config validation** — shape/type/required + the `indicator.sector`
  cross-reference; loud at `init` / `doctor` (a typo'd sector used to silently
  never fire).
- **Config-driven scoring** (`config/scoring.yaml`) — half-life, bonus cap,
  baseline, KEV weights are data now; news + KEV score through one `score_priority`.
- **DST-correct timestamps** (`calendar.timegm`).

### Added — collection, enrichment & reporting
- CERT-In advisory scraper, scheduling (`refresh` / `schedule` for cron /
  Task Scheduler), PDF export, analyst annotations, global search, trends /
  source-health, cross-model consensus + per-event estimative judgments, and the
  portable **`cyberbrain`** package + its standalone `python -m cyberbrain` CLI.

### Planned
- The three-dimension overhaul (logic / brain / GUI) and the ecosphere bridge +
  shared distilled SLM — see `docs/OVERHAUL_BLUEPRINT.md`.

## [1.0.0]

- Initial release: local, offline-first **SIGINT + OSINT collection & organization**
  — ingest (RSS / KEV / IOC) → enrich (classify / score / geolocate / entities) →
  analytics (bias spread / momentum / I&W) → brief / serve, with a local-LLM layer
  (summaries, estimative judgments, clustering, RAG) and a 6-view web dashboard.
