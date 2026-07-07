"""Alerting — watchlist tripwires (Phase 8).

Fires when an I&W indicator NEWLY fires or an event turns CONTESTED. Alerts are
persisted and deduped by key, so you're notified once per episode (and again if it
clears and recurs). Delivery: persisted `alerts` table (source of truth) + console
+ a best-effort Windows desktop toast. Computed from stored state — no fabricated
judgment (INV #6); local-only, fail-soft (INV #7/#3).
"""
from __future__ import annotations

import re
import sqlite3
import subprocess
import sys

from . import analytics
from .config import now_ts


def migrate(conn: sqlite3.Connection) -> None:
    conn.execute("""
        CREATE TABLE IF NOT EXISTS alerts (
            id         INTEGER PRIMARY KEY,
            kind       TEXT NOT NULL,          -- firing | contested
            key        TEXT NOT NULL,          -- dedupe key (kind:refid)
            severity   TEXT,
            title      TEXT,
            detail     TEXT,
            created_ts INTEGER NOT NULL,
            seen       INTEGER NOT NULL DEFAULT 0,
            resolved   INTEGER NOT NULL DEFAULT 0
        )
    """)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_alerts_key ON alerts(key, resolved)")
    conn.commit()


def _has(conn: sqlite3.Connection, table: str) -> bool:
    return conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone() is not None


def _current(conn: sqlite3.Connection) -> dict:
    """Current alert-worthy items keyed by dedupe key."""
    out: dict = {}
    for i in analytics.firing_indicators(conn):
        if i.get("firing"):
            k = f"firing:{i['id']}"
            out[k] = {"kind": "firing", "key": k, "severity": "high",
                      "title": i["name"], "detail": f"{i['hits']}/{i['threshold']} hits in window"}
    if _has(conn, "events"):
        for r in conn.execute(
                "SELECT id, title, size FROM events WHERE divergence=1 ORDER BY top_priority DESC LIMIT 40"):
            k = f"contested:{r['id']}"
            out[k] = {"kind": "contested", "key": k, "severity": "medium",
                      "title": r["title"], "detail": f"{r['size']} sources — framing split"}
    return out


def check(conn: sqlite3.Connection, *, notify: bool = True) -> list:
    """Record NEW tripwires, resolve gone ones, return the new alerts."""
    migrate(conn)
    cur = _current(conn)
    open_keys = {r["key"] for r in conn.execute("SELECT key FROM alerts WHERE resolved=0")}
    now = now_ts()
    new = []
    for k, a in cur.items():
        if k in open_keys:
            continue                                        # already active — no re-alert
        conn.execute(
            "INSERT INTO alerts (kind, key, severity, title, detail, created_ts) VALUES (?,?,?,?,?,?)",
            (a["kind"], a["key"], a["severity"], a["title"], a["detail"], now))
        new.append(a)
    for k in open_keys:                                     # clear ones no longer current
        if k not in cur:
            conn.execute("UPDATE alerts SET resolved=1 WHERE key=? AND resolved=0", (k,))
    conn.commit()
    if notify:
        for a in new:
            _notify(a)
    return new


def recent(conn: sqlite3.Connection, limit: int = 20) -> list:
    if not _has(conn, "alerts"):
        return []
    return [dict(r) for r in conn.execute(
        "SELECT kind, key, severity, title, detail, created_ts, seen, resolved "
        "FROM alerts ORDER BY created_ts DESC LIMIT ?", (limit,))]


def unseen_count(conn: sqlite3.Connection) -> int:
    if not _has(conn, "alerts"):
        return 0
    return conn.execute("SELECT COUNT(*) c FROM alerts WHERE seen=0").fetchone()["c"]


def mark_seen(conn: sqlite3.Connection) -> None:
    if _has(conn, "alerts"):
        conn.execute("UPDATE alerts SET seen=1 WHERE seen=0")
        conn.commit()


# --- delivery ---------------------------------------------------------------

def _notify(alert: dict) -> None:
    print(f"  [ALERT] {alert['kind'].upper()}: {alert['title']}")
    _desktop_toast("TRINETRA alert", f"{alert['kind']}: {alert['title']}")


_SAFE = re.compile(r"[^A-Za-z0-9 ._:/#+\-]")               # neutralize untrusted text for the shell


def _desktop_toast(title: str, body: str) -> None:
    """Best-effort Windows toast. Fail-soft; only sanitized text reaches PowerShell."""
    if not sys.platform.startswith("win"):
        return
    t = _SAFE.sub(" ", str(title))[:64]
    b = _SAFE.sub(" ", str(body))[:120]                    # untrusted event titles → stripped to safe chars
    ps = (
        "[Windows.UI.Notifications.ToastNotificationManager,Windows.UI.Notifications,ContentType=WindowsRuntime]>$null;"
        "$x=[Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent("
        "[Windows.UI.Notifications.ToastTemplateType]::ToastText02);$n=$x.GetElementsByTagName('text');"
        f"$n.Item(0).AppendChild($x.CreateTextNode('{t}'))>$null;"
        f"$n.Item(1).AppendChild($x.CreateTextNode('{b}'))>$null;"
        "$o=[Windows.UI.Notifications.ToastNotification]::new($x);"
        "[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('TRINETRA').Show($o)"
    )
    try:
        subprocess.run(["powershell", "-NoProfile", "-Command", ps],
                       timeout=8, capture_output=True, creationflags=0x08000000)
    except Exception:  # noqa: BLE001 - a toast failure must never affect the pipeline
        pass
