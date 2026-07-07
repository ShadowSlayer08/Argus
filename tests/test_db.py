"""DB maintenance — retention prune + VACUUM."""
from trinetra import db
from trinetra.config import now_ts
from tests.conftest import insert_article


def test_prune_retention(conn):
    insert_article(conn, id=1, ts=now_ts() - 100 * 86400)   # 100 days old
    insert_article(conn, id=2, ts=now_ts() - 3600)          # recent
    rep = db.prune(conn, days=90, vacuum=False)
    assert rep["deleted"] == 1 and rep["after"] == 1
    assert [r["id"] for r in conn.execute("SELECT id FROM articles")] == [2]


def test_prune_keeps_null_published(conn):
    insert_article(conn, id=1, ts=None)                     # no published_ts
    rep = db.prune(conn, days=1, vacuum=False)
    assert rep["deleted"] == 0                              # NULL published_ts is retained


def test_prune_vacuum_runs(conn):
    insert_article(conn, id=1, ts=now_ts() - 3600)
    rep = db.prune(conn, days=90, vacuum=True)              # VACUUM must not raise
    assert rep["deleted"] == 0
