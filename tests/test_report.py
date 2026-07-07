"""INTSUM export — build, Markdown/HTML render, file writing, HTML escaping."""
import os

from trinetra import report
from trinetra.config import now_ts
from tests.conftest import insert_article


def test_build_dedupes_and_renders(conn):
    insert_article(conn, id=1, title="India signs defence pact", priority=8.0, region="india",
                   source="The Hindu", ts=now_ts() - 3600, sectors='["defence_security"]', link="https://h/1")
    insert_article(conn, id=2, title="India signs defence pact!", priority=7.0,
                   ts=now_ts() - 3600, link="https://h/2")            # verbatim dup
    d = report.build(conn, since="7d")
    assert d["stats"]["articles"] == 2
    titles = [a["title"] for a in d["top"]]
    assert titles.count("India signs defence pact") + titles.count("India signs defence pact!") == 1

    md = report.to_markdown(d)
    assert "TRINETRA INTSUM" in md and "BLUF" in md and "India signs defence pact" in md

    ht = report.to_html(d)
    assert ht.startswith("<!DOCTYPE html>") and ht.rstrip().endswith("</html>")
    assert "India signs defence pact" in ht


def test_export_writes_both_files(conn, tmp_path):
    insert_article(conn, id=1, ts=now_ts() - 3600)
    paths = report.export(conn, fmt="both", out=str(tmp_path / "rep"), since="7d")
    assert len(paths) == 2
    assert all(os.path.exists(p) for p in paths)
    assert any(p.endswith(".md") for p in paths) and any(p.endswith(".html") for p in paths)


def test_html_escapes_untrusted_titles(conn):
    insert_article(conn, id=1, title="<script>x</script> & pact", priority=5.0,
                   ts=now_ts() - 3600, link="https://h/1")
    ht = report.to_html(report.build(conn, since="7d"))
    assert "<script>x</script>" not in ht                            # neutralized
    assert "&lt;script&gt;" in ht
