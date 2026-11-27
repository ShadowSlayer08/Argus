"""Load-time config validation (C2).

Config is data (INV #1), but it was fully TRUSTED: a typo'd `indicator.sector`,
a non-numeric weight, or a missing threshold failed SILENTLY (the indicator just
never fired, hits=0, no error). This validates SHAPE / TYPE / REQUIRED-FIELDS plus
the one cross-reference that bites hardest — every `indicator.sector` must name a
real sector — and returns problems as human-readable strings.

Deliberately loud at `init` / `doctor` only; ingest/serve stay fail-soft (INV #3).
Validates types, not liveness (that's `sources --check`). NEVER enum-constrains
`cluster` (INV #2) and tolerates null feed URLs (KEV/CERT-In sources).
"""
from __future__ import annotations

from . import config

_RELIABILITY = set("ABCDEF")


def _is_num(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def _is_int(x) -> bool:
    return isinstance(x, int) and not isinstance(x, bool)


def _load(loader, label: str, problems: list) -> dict:
    try:
        return loader() or {}
    except FileNotFoundError:
        problems.append(f"{label}: file not found")
    except Exception as exc:                    # malformed YAML etc. — report, don't crash
        problems.append(f"{label}: failed to parse ({exc})")
    return {}


def validate() -> list[str]:
    """Return a list of config problems. Empty list = valid."""
    problems: list[str] = []
    feeds = _load(config.load_feeds, "feeds.yaml", problems)
    sectors_doc = _load(config.load_sectors, "sectors.yaml", problems)
    indicators_doc = _load(config.load_indicators, "indicators.yaml", problems)
    scoring = _load(config.load_scoring, "scoring.yaml", problems)

    # --- feeds.yaml -----------------------------------------------------------
    sources = feeds.get("sources")
    if sources is None:
        problems.append("feeds.yaml: missing top-level 'sources' list")
    elif not isinstance(sources, list):
        problems.append("feeds.yaml: 'sources' must be a list")
    else:
        for i, s in enumerate(sources):
            if not isinstance(s, dict):
                problems.append(f"feeds.yaml source #{i}: must be a mapping")
                continue
            if not s.get("name"):
                problems.append(f"feeds.yaml source #{i}: missing required 'name'")
            rel = s.get("reliability")
            if rel is not None and str(rel).upper() not in _RELIABILITY:
                problems.append(f"feeds.yaml source '{s.get('name', '?')}': "
                                f"reliability {rel!r} is not one of A-F")

    # --- sectors.yaml ---------------------------------------------------------
    sectors = sectors_doc.get("sectors")
    sector_keys: set = set()
    if sectors is None:
        problems.append("sectors.yaml: missing top-level 'sectors' mapping")
    elif not isinstance(sectors, dict):
        problems.append("sectors.yaml: 'sectors' must be a mapping")
    else:
        sector_keys = set(sectors)
        for key, blk in sectors.items():
            if not isinstance(blk, dict):
                problems.append(f"sectors.yaml sector '{key}': must be a mapping")
                continue
            if not _is_num(blk.get("weight")):
                problems.append(f"sectors.yaml sector '{key}': 'weight' must be a number "
                                f"(got {blk.get('weight')!r})")
            if not blk.get("keywords"):
                problems.append(f"sectors.yaml sector '{key}': missing/empty 'keywords'")
    for fld in ("min_score", "title_multiplier"):
        if fld in sectors_doc and not _is_num(sectors_doc[fld]):
            problems.append(f"sectors.yaml: '{fld}' must be a number")

    # --- indicators.yaml ------------------------------------------------------
    inds = indicators_doc.get("indicators")
    if inds is None:
        problems.append("indicators.yaml: missing top-level 'indicators' list")
    elif not isinstance(inds, list):
        problems.append("indicators.yaml: 'indicators' must be a list")
    else:
        for i, ind in enumerate(inds):
            if not isinstance(ind, dict):
                problems.append(f"indicators.yaml indicator #{i}: must be a mapping")
                continue
            name = ind.get("name") or ind.get("id") or f"#{i}"
            if not ind.get("name") and not ind.get("id"):
                problems.append(f"indicators.yaml indicator #{i}: missing 'name'/'id'")
            if not _is_int(ind.get("threshold")):
                problems.append(f"indicators.yaml indicator '{name}': 'threshold' must be an "
                                f"integer (got {ind.get('threshold')!r})")
            if not ind.get("keywords"):
                problems.append(f"indicators.yaml indicator '{name}': missing/empty 'keywords'")
            sec = ind.get("sector")
            if sec and sector_keys and sec not in sector_keys:
                problems.append(f"indicators.yaml indicator '{name}': sector '{sec}' is not "
                                f"defined in sectors.yaml — it would silently never fire")
    wh = indicators_doc.get("window_hours")
    if wh is not None and not _is_int(wh):
        problems.append("indicators.yaml: 'window_hours' must be an integer")

    # --- scoring.yaml (optional file; type-check what's present) --------------
    for fld in ("half_life_hours", "relevance_bonus_cap", "baseline_weight"):
        if fld in scoring and not _is_num(scoring[fld]):
            problems.append(f"scoring.yaml: '{fld}' must be a number")
    kev = scoring.get("kev")
    if isinstance(kev, dict):
        for fld in ("fixed_weight", "ransomware_bonus"):
            if fld in kev and not _is_num(kev[fld]):
                problems.append(f"scoring.yaml: 'kev.{fld}' must be a number")

    return problems


class ConfigError(ValueError):
    """Raised by validate_or_raise when config is invalid."""


def validate_or_raise() -> None:
    """Raise ConfigError listing every problem (used by `init`)."""
    problems = validate()
    if problems:
        raise ConfigError("config validation failed:\n  - " + "\n  - ".join(problems))
