# Contributing to Argus

Thanks for considering a contribution. Argus is a local-first **SIGINT + OSINT
collection & organization** tool for **authorized, defensive** use, and a node in
the Arsenal / Crucible / Mimir ecosphere. Read [`CLAUDE.md`](CLAUDE.md) first — it
is the project constitution; the invariants below decide what's accepted.

## Hard rules (non-negotiable — the invariants)

1. **Config is data.** Add a source / sector / indicator / scoring knob by editing
   `config/*.yaml`, never by hardcoding in Python.
2. **`cluster` is a free-form string** — `coverage_spread` and the briefs group by
   whatever string is there. Never turn it into an enum.
3. **Fail-soft.** A dead feed or an unreachable model degrades gracefully; it never
   crashes ingestion. Keep the per-source/-stage `try/except`.
4. **No fabrication.** Analytics surface only *computable* facts; estimative
   judgments carry Words-of-Estimative-Probability + source grading. Fake intel is
   worse than none.
5. **Stay local.** No cloud calls, no API keys, no telemetry. The brain targets a
   local model (Ollama) only.

## Workflow

- Small, focused modules; match the existing patterns.
- **Every change lands with a test** — `pytest -q` (the model is mocked; no network
  in the suite). Config changes land with a parametrized integrity test.
- No new heavy dependencies without discussion. Core deps are `feedparser`,
  `PyYAML`, `rich`; optional extras (e.g. `fpdf2` for PDF) stay optional.
- Run `python argus.py doctor` — it validates config and checks the local stack.

## Scope

Argus **collects and organizes**; it does not exploit, attack, or scan. Pull
requests that add offensive/exploitation capability are out of scope (that's
Crucible / the ecosphere's red-team side), and are closed, not merged.
