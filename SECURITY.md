# Security & Responsible Use

Argus is a **local-first intelligence collection & organization** tool. It pulls
from external sources (news, national advisories, threat-intel feeds, IOC lists)
and organizes them on-box. It is **defensive by design** — it does not attack,
exploit, or probe anything — but intelligence tooling carries responsibilities.

## Authorized & lawful use

- Collect only from sources you are **permitted** to access. Respect each source's
  Terms of Service, `robots` directives, rate limits, and applicable law.
- Use the output for **lawful, defensive, personal-analysis** purposes.
- Argus stays local by invariant: **no cloud, no API keys, no telemetry.** The LLM
  layer (Ollama) refuses any non-localhost host and never follows a redirect
  off-box. Nothing you collect leaves the machine.

## Reporting a vulnerability

Please report security issues **privately** to the maintainer — do **not** open a
public issue for a vulnerability. Include reproduction steps, affected version/commit,
and impact. You'll get an acknowledgement and a fix timeline.

## Data handling

- All state is local **SQLite + files** (`argus.db`, `reports/`, caches). There is
  no account, no server-side storage, and no outbound analytics.
- Exported INTSUMs (Markdown / HTML / PDF) are **plaintext** — handle them as you
  would any intelligence product. (Password-protected encrypted exports are on the
  roadmap; see `docs/OVERHAUL_BLUEPRINT.md`.)
- The bundled `seed-demo` data is **synthetic** — safe for demos and tests.
