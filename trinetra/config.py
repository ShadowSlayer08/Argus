"""Config loaders + paths + small time helpers.

INVARIANT: config is data, not code. Sources live in feeds.yaml, sectors in
sectors.yaml, the I&W watchlist in indicators.yaml. Nothing here hardcodes a
source or a sector — it only *loads* them.
"""
from __future__ import annotations

import calendar
import re
import time
from datetime import datetime, timezone
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = ROOT / "config"
DB_PATH = ROOT / "trinetra.db"


def _load(name: str) -> dict:
    path = CONFIG_DIR / name
    with open(path, "r", encoding="utf-8") as fh:
        return yaml.safe_load(fh) or {}


def load_feeds() -> dict:
    return _load("feeds.yaml")


def load_sectors() -> dict:
    return _load("sectors.yaml")


def load_indicators() -> dict:
    return _load("indicators.yaml")


def load_ioc() -> dict:
    return _load("ioc.yaml")


def load_osint() -> dict:
    return _load("osint.yaml")


def load_scoring() -> dict:
    """Scoring knobs (C3 — INV #1: tuning the decay/cap is data, not a code edit).
    Fail-soft: a missing scoring.yaml falls back to the in-code defaults."""
    try:
        return _load("scoring.yaml")
    except FileNotFoundError:
        return {}


# --- time helpers -----------------------------------------------------------

def now_ts() -> int:
    """Current UTC unix timestamp."""
    return int(datetime.now(timezone.utc).timestamp())


_SINCE_UNITS = {"m": 60, "h": 3600, "d": 86400, "w": 604800}
_SINCE_RE = re.compile(r"^\s*(\d+)\s*([mhdw])\s*$", re.IGNORECASE)


def parse_since(since: str | None) -> int | None:
    """'24h' / '7d' / '90m' / '2w' -> cutoff unix ts. None/'' -> None (no filter)."""
    if not since:
        return None
    match = _SINCE_RE.match(str(since))
    if not match:
        raise ValueError(f"bad --since value: {since!r} (use e.g. 24h, 7d, 90m)")
    qty, unit = int(match.group(1)), match.group(2).lower()
    return now_ts() - qty * _SINCE_UNITS[unit]


def struct_to_ts(struct: time.struct_time | None) -> int | None:
    """feedparser *_parsed struct_time (UTC) -> unix ts.

    Uses calendar.timegm (C4): the struct is UTC, so mktime (which assumes LOCAL
    time) minus the non-DST time.timezone offset was an hour off on DST hosts.
    """
    if not struct:
        return None
    try:
        return int(calendar.timegm(struct))
    except (OverflowError, ValueError):
        return None
