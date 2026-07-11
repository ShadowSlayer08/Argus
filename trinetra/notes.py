"""Analyst annotations — local notes / pins on items (Phase 14).

A single-analyst notepad kept in the DB: attach a note (optionally pinned) to any
item by a stable target key (an article link, "event:<id>", "ioc:<indicator>",
"entity:<name>"). Local-only, no external anything (INV #7). The GUI badges
annotated items and lets you add notes in-place; the CLI `note` mirrors it.
"""
from __future__ import annotations

import sqlite3

from .config import now_ts


def migrate(conn: sqlite3.Connection) -> None:
    conn.execute("""
        CREATE TABLE IF NOT EXISTS annotations (
            id         INTEGER PRIMARY KEY,
            target     TEXT NOT NULL,          -- stable item key (link / event:id / ioc:ind / entity:name)
            note       TEXT NOT NULL,
            pinned     INTEGER NOT NULL DEFAULT 0,
            created_ts INTEGER NOT NULL
        )
    """)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_notes_target ON annotations(target)")
    conn.commit()


def _has(conn: sqlite3.Connection) -> bool:
    return conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='annotations'").fetchone() is not None


def add(conn: sqlite3.Connection, target: str, note: str, *, pinned: bool = False):
    """Add a note on a target. Returns the new id, or None if target/note is empty."""
    migrate(conn)
    target = (target or "").strip()[:400]
    note = (note or "").strip()[:1000]
    if not target or not note:
        return None
    cur = conn.execute(
        "INSERT INTO annotations (target, note, pinned, created_ts) VALUES (?,?,?,?)",
        (target, note, 1 if pinned else 0, now_ts()))
    conn.commit()
    return cur.lastrowid


def recent(conn: sqlite3.Connection, limit: int = 50) -> list:
    if not _has(conn):
        return []
    return [dict(r) for r in conn.execute(
        "SELECT id, target, note, pinned, created_ts FROM annotations "
        "ORDER BY pinned DESC, created_ts DESC LIMIT ?", (limit,))]


def by_target(conn: sqlite3.Connection) -> dict:
    """Map target -> [{note, pinned}] so the GUI can badge annotated items."""
    if not _has(conn):
        return {}
    out: dict = {}
    for r in conn.execute("SELECT target, note, pinned FROM annotations ORDER BY created_ts DESC"):
        out.setdefault(r["target"], []).append({"note": r["note"], "pinned": bool(r["pinned"])})
    return out


def delete(conn: sqlite3.Connection, note_id: int) -> None:
    if _has(conn):
        conn.execute("DELETE FROM annotations WHERE id=?", (note_id,))
        conn.commit()
