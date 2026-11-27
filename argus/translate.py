"""Local-LLM translation of non-English items (Phase 10).

Many high-value sources are non-English — state media (Global Times/CN, TASS/RU),
Dawn/PK, and Hindi/regional headlines that arrive via GDELT. This translates them
to English (detecting the source language) so they can be read and framing-analysed
like any other item. Local model only (INV #7); fail-soft (INV #3); the original
is kept — the translation is stored alongside, never overwrites.
"""
from __future__ import annotations

import sqlite3

_PROMPT = (
    "Detect the language of the text below and translate it to English. "
    'Return ONLY JSON: {{"lang":"<ISO 639-1 code>","english":"<the English translation>"}}. '
    "If it is already English, set english to the original text.\n\nTEXT:\n{text}"
)


def migrate(conn: sqlite3.Connection) -> None:
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(articles)")}
    if "llm_lang" not in cols:
        conn.execute("ALTER TABLE articles ADD COLUMN llm_lang TEXT")
    if "llm_translation" not in cols:
        conn.execute("ALTER TABLE articles ADD COLUMN llm_translation TEXT")
    conn.commit()


def _likely_foreign(title: str) -> bool:
    """True when the title is written in a non-Latin script (CJK / Cyrillic /
    Devanagari / Arabic …) — the high-value translation targets. Latin-script
    foreign text (fr/de/es) is left as-is: readable enough and lower priority."""
    if not title:
        return False
    letters = [c for c in title if c.isalpha()]
    if not letters:
        return False
    non_ascii = sum(1 for c in letters if ord(c) > 0x7F)
    return non_ascii / len(letters) > 0.30


def translate(conn: sqlite3.Connection, *, host: str | None = None,
              model: str | None = None, limit: int | None = None) -> dict:
    """Translate not-yet-translated foreign articles. Returns a report."""
    migrate(conn)
    from cyberbrain import cyber
    brain = cyber(host)
    rows = conn.execute(
        "SELECT id, title, summary FROM articles "
        "WHERE processed=1 AND (llm_translation IS NULL OR llm_translation='') "
        "ORDER BY priority DESC").fetchall()
    candidates = [r for r in rows if _likely_foreign(r["title"] or "")]
    translated = skipped = 0
    for r in candidates:
        if limit is not None and translated >= limit:
            break
        text = f"{r['title']}\n{(r['summary'] or '')[:400]}"
        out = brain.summarize(_PROMPT.format(text=text), model=model) if model else \
            brain.summarize(_PROMPT.format(text=text))
        if not out or not out.get("english"):
            skipped += 1
            continue
        conn.execute("UPDATE articles SET llm_lang=?, llm_translation=? WHERE id=?",
                     (str(out.get("lang", "?"))[:8], str(out["english"])[:2000], r["id"]))
        conn.commit()
        translated += 1
    return {"candidates": len(candidates), "translated": translated, "skipped": skipped}
