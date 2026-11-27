"""Phase-0 safety fixes: C1 (WAL/busy_timeout), C3 (scoring config), C4 (DST-correct ts)."""
import time

from trinetra import db, enrich
from trinetra.config import load_scoring, struct_to_ts


# --- C1: concurrency pragmas -------------------------------------------------

def test_connect_sets_wal_and_busy_timeout():
    conn = db.connect()
    try:
        assert conn.execute("PRAGMA busy_timeout").fetchone()[0] == 5000
        assert conn.execute("PRAGMA journal_mode").fetchone()[0] in ("wal", "memory")
    finally:
        conn.close()


# --- C3: scoring is config-driven + the KEV/news formulas are unified --------

def test_scoring_knobs_come_from_config():
    sc = load_scoring()
    assert enrich.HALF_LIFE_HOURS == sc.get("half_life_hours", 48)
    assert enrich.RELEVANCE_BONUS_CAP == sc.get("relevance_bonus_cap", 6)


def test_kev_flat_bonus_reproduces_old_formula():
    w, ts, now, bonus = 10, 1_700_000_000, 1_700_100_000, 2.0
    old = round(w * enrich.recency_decay(ts, now) + bonus, 4)        # historic KEV shape
    assert enrich.score_priority(w, 0, ts, now, flat_bonus=bonus) == old


def test_news_priority_unchanged_without_flat_bonus():
    ts, now = 1_700_000_000, 1_700_100_000
    assert (enrich.score_priority(8, 3, ts, now)
            == round(8 * (1 + 3) * enrich.recency_decay(ts, now), 4))


# --- C4: feedparser UTC struct -> correct unix ts (DST-safe) -----------------

def test_struct_to_ts_is_utc_not_local():
    import calendar
    st = time.struct_time((2026, 7, 1, 12, 0, 0, 0, 0, 0))          # 2026-07-01 12:00 UTC
    assert struct_to_ts(st) == calendar.timegm(st) == 1782907200
