# Rename, Re-lore & Release: TRINETRA → ARGUS — assessment & plan

*Status: plan for approval. No code renamed yet. Name locked: **Argus**. End goal: public GitHub release.*

---

## 0. Why Argus

TRINETRA (त्रिनेत्र, "three eyes" — Shiva's eye of perception) becomes **ARGUS** — *Argos Panoptes*, the hundred-eyed giant who never fully sleeps (some eyes always open). The lineage is deliberate: **three eyes → all eyes.** Argus is the **SIGINT + OSINT collection & organization node** of the intel ecosphere — the all-seeing watcher that gathers the world's signals, organizes them, and feeds the other tools:

- **Arsenal** — the armory (tooling / vuln-db / graph)
- **Crucible** — trial by fire (AI red-team)
- **Mimir** — the well of knowledge (pentest orchestration + SLM distillation)
- **Argus** — the eyes: collect → enrich → correlate → **feed the ecosphere** over the local HMAC-signed bridge (`crucible_bridge` ↔ `slm.bridge`), fully on-box (INV #7).

`cyberbrain/` stays named `cyberbrain` — it is the *portable shared brain*, not part of the app's identity; only its origin-comment mentions of "trinetra" get refreshed.

---

## 1. Blast-radius assessment (measured)

| Metric | Count |
|---|---|
| Files containing `trinetra` (any case) | **65** |
| Lowercase `trinetra` in `.py` (package / imports / DB) | ~90 |
| `TRINETRA` branding strings (py / md / html) | ~57 |
| Files with absolute `from trinetra` imports | **26** (entry ×1 + **25 test files**) |
| Absolute `trinetra.X` imports *inside* the `trinetra/` package | **0** ← the key finding |

**Why this is tractable:** the package imports itself purely relatively (`from .config`, `from . import db`). After `git mv trinetra argus`, every internal import keeps working with **zero edits**. The real work is four narrow seams — entry points, test imports, branding strings, and the DB path — each mechanical and covered by the 211-test suite.

**Risk:** medium-wide but low-depth; fully test-guarded. ~0.5–1 day.

---

## 2. What changes (inventory)

| # | Area | Change | Notes / risk |
|---|---|---|---|
| R1 | **Package dir** | `git mv trinetra/ argus/` | preserves history; internal relative imports unaffected |
| R2 | **Entry launcher** | `trinetra.py` → `argus.py`; `from trinetra.cli` → `from argus.cli` | keep a 3-line `trinetra.py` deprecation shim (prints "renamed to argus.py", calls through) for muscle memory — *optional* |
| R3 | **`__main__`** | `trinetra/__main__.py` → moves with the dir; confirm it imports `from .cli` (relative) | `python -m argus` works |
| R4 | **Test imports** | `from trinetra` → `from argus` in **25 test files** | pure mechanical sed; the suite is the guard |
| R5 | **DB path** | `DB_PATH = ROOT / "argus.db"` + a one-time **adopt** of an existing `trinetra.db` (+ `-wal`/`-shm` sidecars) on first run | **must not orphan the 134 MB existing DB** — see §3.2 |
| R6 | **pyproject** | `name = "argus-intel"`, `packages = ["argus", "cyberbrain"]`, add `argus = "argus.cli:main"` console script | distribution name `argus-intel` avoids the crowded PyPI `argus` namespace; import package stays `argus` |
| R7 | **Branding (~57)** | `TRINETRA` → `ARGUS` in user-facing output: `web.py` (HTML `<title>`, banner), `report.py` (INTSUM headers), `brief.py`, `cli.py` (banners), `static/index.html` + `app.js` | keep a "formerly TRINETRA / त्रिनेत्र" heritage line |
| R8 | **Scheduler** | `schedule.py` task name `TrinetraRefresh` → `ArgusRefresh` | a user who already registered the old task removes it manually (note in output) |
| R9 | **.gitignore** | `trinetra.db` → `argus.db` (+ `-wal`/`-shm`); `.trinetra-cache/` → `.argus-cache/`; refresh comments | also rename the cache dir constant if present |
| R10 | **cyberbrain comments** | refresh "trinetra" origin mentions in `cyberbrain/{brain,cli,rag,vectors,__init__}.py` docstrings | comments only — no behavior; low priority |
| R11 | **Docs & memory** | `README.md`, `CLAUDE.md`, `docs/*`, blueprint, `MEMORY.md` → Argus identity + ecosphere lore | the re-lore (§4) |
| R12 | **egg-info** | regenerate via `pip install -e .` | `trinetra.egg-info/` deleted; `argus_intel.egg-info/` created |

---

## 3. Decisions to lock before executing

1. **Distribution vs import name** — recommend import package **`argus`** (what you type: `from argus...`, `python -m argus`) with pyproject distribution name **`argus-intel`** (future-proof against PyPI `argus*` collisions). *Confirm, or pick another distribution name.*
2. **DB migration** — recommend **auto-adopt**: on first run, if `argus.db` is absent but `trinetra.db` exists, rename it (+ WAL sidecars) to `argus.db` once, logging it. Zero data loss, zero manual step. *(Alternative: document a manual `mv`.)*
3. **`trinetra.py` shim** — keep a tiny deprecation shim so old muscle memory / any scheduled task still works for one release? *Recommend yes (cheap, kind).* 
4. **Repo/folder name** — the on-disk repo folder is `Cyber_eye` and the git remote may be separate. Renaming the **GitHub repo + local folder** is outside this codebase change and is your call (GitHub redirects old URLs; local folder rename breaks nothing but the path). *This plan covers the code package only.*

---

## 4. The re-lore (content)

- **README.md** — new hero: "ARGUS — the all-seeing SIGINT + OSINT collector & organizer. The eyes of the intel ecosphere." Reframe from "India threat-intel dashboard" to "collects, enriches and correlates open-source + signals intelligence, and feeds Arsenal / Crucible / Mimir over a local bridge." Keep the India-focus as the primary lens, not the whole scope.
- **CLAUDE.md** — update the "What this is" + add an **Ecosphere** section (the bridge, peer corpus/IOC/signal exchange, shared SLM) alongside the existing invariants (all of which still hold).
- **Blueprint** — add Argus naming to §0 and a short "Ecosphere integration" note under Dimension A (the bridge is where the SLM + judgments flow between nodes).
- **Banners / titles** — the SOC-dark GUI and INTSUM headers carry the new name; the "all eyes" motif can inform the future GUI beautification (Dimension B).

---

## 5. Migration runbook (ordered, test-guarded)

1. Pre-flight: clean tree, `pytest` green (211), commit any WIP.
2. `git mv trinetra argus` → `git mv argus/__main__.py` stays; rename `trinetra.py` → `argus.py`.
3. Mechanical replace: `from trinetra` → `from argus` across `tests/` and `argus.py` (then `grep -rn "trinetra" --include=*.py` must show **only** intentional heritage strings).
4. R5 DB path + the one-time adopt logic in `db.connect()`/`init()`.
5. R6 pyproject; `pip install -e .` to regenerate the console script + egg-info.
6. R7/R8/R9 branding, scheduler name, gitignore, cache-dir constant.
7. `pytest` → **must be 211 green**; fix stragglers (expect only import/string misses).
8. R10 cyberbrain comments, R11 docs re-lore.
9. Smoke: `python argus.py doctor` · `init` · `seed-demo` · `brief` · `python -m argus --help` · `argus --help` (console script).
10. Commit in two logical commits: `refactor: rename trinetra → argus (package/imports/DB/CLI)` and `docs: re-lore to ARGUS + ecosphere identity`.

---

## 6. Rollback

Every step is reversible: `git mv` and the string edits revert cleanly; the DB **adopt** is a file rename (rename back). Because the change is wide but shallow and the suite gates it, a failed step is caught immediately and reverted with `git restore`.

---

## 7. Effort & recommendation

~0.5–1 day, **medium risk, fully test-guarded**. Recommended rollout: **do it as one focused, isolated pass** (not interleaved with feature work), in the two commits above, right after you approve §3's four decisions. The re-lore content (§4) can land in the same pass or immediately after.

---

## 8. GitHub release readiness

### Assessment (measured against the current repo)

| Check | Result |
|---|---|
| Repo size / bloat | **2.78 MiB packed, 160 objects — clean** |
| Secrets / keys / `.env` / credentials in history | **none** ✅ |
| CI | `.github/workflows/ci.yml` **present** ✅ |
| **`trinetra.db` in history** | **⚠ BLOCKER** — committed in `5a6198e` (initial) + `09ad1bf` (~664 KB blob) |
| LICENSE | **missing** (blocker for a public repo) |
| SECURITY.md / CONTRIBUTING.md / CODE_OF_CONDUCT.md / CHANGELOG.md | **missing** (siblings ship all of these) |

### Release template (match the siblings)
- **LICENSE** — Crucible ships "All Rights Reserved" source-available; Mimir/Vantage the same. Intel tooling → *not* a permissive OSS license unless you intend full open-source. (Note: `pentest-engine/LICENSE` reads **"Vantage"** — confirm the canonical ecosphere names first.)
- **.github/** — keep `ci.yml`; add `dependabot.yml`, `ISSUE_TEMPLATE/` (bug + feature), optionally a docs workflow (Crucible has one).
- **Community health** — `SECURITY.md` (vuln-report policy), `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, `CHANGELOG.md`.
- **README (release-grade)** — hero + tagline, badges (tests-passing, python ≥ 3.11, license, "authorized/defensive use only"), quickstart, the ecosphere positioning, a screenshot or two. Both siblings carry an **"authorized / defensive use only"** notice — Argus should too (it already has the line in CLAUDE.md).

### Release-specific decisions (in addition to §3)
5. **License** — match Crucible's source-available "All Rights Reserved", or a named OSS license (MIT / Apache-2.0 / AGPL-3.0)? *Default = source-available, like the siblings.*
6. **History scrub** — remove `trinetra.db` from history with `git filter-repo --path trinetra.db --invert-paths` before the first public push (recommended), **or** start the public repo from a fresh squashed history (loses dev history).
7. **Repo** — new GitHub repo `argus` (display) / `argus-intel` (if the package dist name is taken); push the scrubbed, renamed history. I can prep everything locally; **the actual `gh repo create` + public push is your action** (it's an irreversible outward publish — I'll stage it and hand you the exact commands).

### Release sequence (after the rename/re-lore of §5)
1. Add `LICENSE` + `SECURITY.md` + `CONTRIBUTING.md` + `CODE_OF_CONDUCT.md` + `CHANGELOG.md`.
2. README release polish (badges, ecosphere, screenshots, authorized-use notice).
3. Confirm `.gitignore` excludes `argus.db` / caches / `data/` / `reports/`; `pytest` green.
4. **Scrub `trinetra.db` from history** (filter-repo) — last, just before publishing.
5. Create the GitHub repo, push, tag `v2.0.0` (the rename warrants a major), write release notes.

> Publishing is outward-facing and hard to reverse. I'll do all prep, local scrubbing, and verification; the `gh repo create` / `git push` to public I'll hand to you (or do only on your explicit go-ahead for that specific step).
