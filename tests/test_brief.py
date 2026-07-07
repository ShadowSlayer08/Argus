"""Both brief modes must keep working (invariant #8) — render without crashing."""
from trinetra import brief
from trinetra.config import now_ts
from tests.conftest import insert_article


def test_commander_renders(conn, capsys):
    insert_article(conn, id=1, title="India-China border talks", priority=7.0, region="india",
                   ts=now_ts() - 3600, sectors='["defence_security"]')
    brief.commander(conn, since="7d", region="both", top=10)
    out = capsys.readouterr().out
    assert "COMMANDER" in out and len(out) > 100


def test_detailed_renders(conn, capsys):
    insert_article(conn, id=1, title="Rupee slips vs dollar", priority=5.0,
                   ts=now_ts() - 3600, sectors='["economy_trade"]')
    brief.detailed(conn, since="7d", region="both", top=40)
    out = capsys.readouterr().out
    assert ("DETAILED" in out or "INTSUM" in out) and "Coverage" in out


def test_commander_empty_db_no_crash(conn, capsys):
    brief.commander(conn, since="7d")                       # 0 articles -> must not raise
    assert "COMMANDER" in capsys.readouterr().out
