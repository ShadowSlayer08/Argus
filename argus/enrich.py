"""Classification + scoring.

For each unprocessed article: multi-label sector classify, India-relevance,
entity extraction, region, and the priority score:

    priority = sector_weight x (1 + india_relevance_bonus) x recency_decay

INVARIANTS honored here:
  * keyword matching uses word boundaries for single tokens (so "ai" won't fire
    on "said"); multi-word phrases match as substrings  (see `match_term`).
  * `processed` flag is honored — already-processed rows (e.g. KEV) are skipped
    unless force=True.
"""
from __future__ import annotations

import json
import re
import sqlite3

from .config import load_scoring, load_sectors, now_ts

# Scoring tunables now live in config/scoring.yaml (C3, INV #1). Loaded once at
# import; the .get() defaults are the historic values, so a missing file is fail-soft.
_SCORING = load_scoring()
HALF_LIFE_HOURS = _SCORING.get("half_life_hours", 48)        # priority halves every 2 days
RELEVANCE_BONUS_CAP = _SCORING.get("relevance_bonus_cap", 6)  # keep (1 + bonus) bounded
BASELINE_WEIGHT = _SCORING.get("baseline_weight", 1)         # weight for articles matching no sector


# --- keyword matching -------------------------------------------------------

def _is_phrase(term: str) -> bool:
    return " " in term


def _compile(term: str) -> re.Pattern | None:
    """Single tokens -> \\b...\\b regex. Phrases -> None (substring search)."""
    if _is_phrase(term):
        return None
    return re.compile(r"\b" + re.escape(term) + r"\b", re.IGNORECASE)


def match_term(text_lower: str, term: str) -> bool:
    """True if `term` occurs in already-lowercased `text_lower`."""
    if _is_phrase(term):
        return term in text_lower
    return _compile(term).search(text_lower) is not None


class _Classifier:
    """Compiled view of sectors.yaml — built once, reused per article."""

    def __init__(self, cfg: dict):
        self.min_score = cfg.get("min_score", 2)
        self.title_multiplier = cfg.get("title_multiplier", 2)
        # sector -> (label, weight, [(term, weight, compiled_or_None)])
        self.sectors = {}
        for key, block in cfg.get("sectors", {}).items():
            terms = [(t, w, _compile(t)) for t, w in block.get("keywords", {}).items()]
            self.sectors[key] = (block.get("label", key), block.get("weight", 1), terms)
        self.relevance = [(t, w, _compile(t)) for t, w in cfg.get("india_relevance", {}).items()]
        self.entities = {
            etype: [(name, _compile(name)) for name in names]
            for etype, names in cfg.get("entities", {}).items()
        }

    @staticmethod
    def _hit(title_l: str, body_l: str, term: str, pat: re.Pattern | None):
        if pat is None:
            return term in title_l, term in body_l
        return pat.search(title_l) is not None, pat.search(body_l) is not None

    def classify(self, title: str, summary: str) -> dict:
        title_l = (title or "").lower()
        body_l = (summary or "").lower()
        full_l = f"{title_l} {body_l}"

        # --- sectors (multi-label) ---
        matched, weights = [], []
        for key, (_label, weight, terms) in self.sectors.items():
            score = 0
            for term, tw, pat in terms:
                in_title, in_body = self._hit(title_l, body_l, term, pat)
                score += tw * (self.title_multiplier if in_title else 0)
                score += tw * (1 if in_body else 0)
            if score >= self.min_score:
                matched.append(key)
                weights.append(weight)
        sector_weight = max(weights) if weights else BASELINE_WEIGHT

        # --- India relevance ---
        relevance = 0
        for term, val, pat in self.relevance:
            in_title, in_body = self._hit(title_l, body_l, term, pat)
            if in_title or in_body:
                relevance += val

        # --- entities ---
        ents = {}
        for etype, names in self.entities.items():
            found = [name for name, pat in names
                     if (pat.search(full_l) if pat else name.lower() in full_l)]
            if found:
                ents[etype] = found

        return {
            "sectors": matched,
            "sector_weight": sector_weight,
            "relevance": relevance,
            "entities": ents,
        }


def recency_decay(published_ts: int | None, now: int | None = None) -> float:
    """Exponential decay; halves every HALF_LIFE_HOURS. Future/None -> 1.0."""
    if not published_ts:
        return 1.0
    now = now or now_ts()
    age_h = max(0.0, (now - published_ts) / 3600.0)
    return 0.5 ** (age_h / HALF_LIFE_HOURS)


def score_priority(sector_weight: float, relevance: int, published_ts: int | None,
                   now: int | None = None, flat_bonus: float = 0.0) -> float:
    """Unified priority (C3). News passes flat_bonus=0; KEV passes relevance=0 +
    flat_bonus=ransomware_bonus, which reproduces the historic KEV formula exactly."""
    bonus = min(relevance, RELEVANCE_BONUS_CAP)
    return round(sector_weight * (1 + bonus) * recency_decay(published_ts, now) + flat_bonus, 4)


# --- pipeline entry ---------------------------------------------------------

def enrich(conn: sqlite3.Connection, force: bool = False) -> int:
    """(Re)classify + score articles. Returns rows processed."""
    clf = _Classifier(load_sectors())
    now = now_ts()
    where = "" if force else "WHERE processed = 0"
    rows = conn.execute(f"SELECT * FROM articles {where}").fetchall()

    for row in rows:
        res = clf.classify(row["title"], row["summary"])
        region = "india" if (res["relevance"] > 0 or row["country"] == "IN") else "world"
        priority = score_priority(res["sector_weight"], res["relevance"],
                                  row["published_ts"], now)
        conn.execute(
            """
            UPDATE articles SET
                sectors=?, region=?, india_relevance=?, entities=?,
                priority=?, processed=1
            WHERE id=?
            """,
            (json.dumps(res["sectors"]), region, res["relevance"],
             json.dumps(res["entities"]), priority, row["id"]),
        )
    conn.commit()
    return len(rows)
