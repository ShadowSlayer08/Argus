"""LLM translation — non-Latin detection + store-alongside (brain mocked)."""
import cyberbrain

from trinetra import translate
from trinetra.config import now_ts
from tests.conftest import insert_article


def test_likely_foreign_detects_non_latin_scripts():
    assert translate._likely_foreign("भारत नेपाल सीमा")          # Devanagari
    assert translate._likely_foreign("Россия и Индия")           # Cyrillic
    assert translate._likely_foreign("中印边境会谈")               # Chinese
    assert not translate._likely_foreign("India signs pact")     # English
    assert not translate._likely_foreign("")                     # empty
    assert not translate._likely_foreign("Accord de defense")    # latin-script → skipped


def test_translate_stores_alongside(conn, monkeypatch):
    class FakeCyber:
        def summarize(self, prompt, **kw):
            return {"lang": "hi", "english": "India-Nepal border sealed at night"}
    monkeypatch.setattr(cyberbrain, "cyber", lambda host=None: FakeCyber())

    insert_article(conn, id=1, title="भारत नेपाल सीमा रात में सील", ts=now_ts() - 3600)
    insert_article(conn, id=2, title="India signs defence pact", ts=now_ts() - 3600)   # English → skip

    rep = translate.translate(conn)
    assert rep["candidates"] == 1 and rep["translated"] == 1
    row = conn.execute("SELECT llm_lang, llm_translation FROM articles WHERE id=1").fetchone()
    assert row["llm_lang"] == "hi" and "border" in row["llm_translation"].lower()
    # the original title is untouched; the English article gets no translation
    assert conn.execute("SELECT title FROM articles WHERE id=1").fetchone()["title"].startswith("भारत")
    assert conn.execute("SELECT llm_translation FROM articles WHERE id=2").fetchone()["llm_translation"] is None
