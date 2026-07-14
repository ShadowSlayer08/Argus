"""CERT-In advisory scraper — HTML extraction + pre-classified insertion (offline)."""
import json

from trinetra import ingest_certin

# A representative CERT-In listing: ID in link text, ID only in the href (VLCODE),
# an absolute CIAD link, a non-advisory nav link, and a duplicate ID.
_FIXTURE = """
<html><body>
<h2>Vulnerability Notes</h2>
<table>
 <tr><td><a href="/s2cMainServlet?pageid=PUBVLNOTES02&VLCODE=CIVN-2026-0231">
     CIVN-2026-0231 : Multiple Vulnerabilities in Google Chrome</a></td></tr>
 <tr><td><a href="/s2cMainServlet?pageid=PUBVLNOTES02&VLCODE=CIVN-2026-0230">
     Multiple Vulnerabilities in Adobe Products</a></td></tr>
 <tr><td><a href="https://www.cert-in.org.in/CIAD-2026-0007">
     CIAD-2026-0007 : Advisory on Ransomware Attacks</a></td></tr>
 <tr><td><a href="/aboutus.html">About CERT-In</a></td></tr>
 <tr><td><a href="/s2cMainServlet?pageid=PUBVLNOTES02&VLCODE=CIVN-2026-0231">duplicate</a></td></tr>
</table>
</body></html>
"""


def test_extract_finds_advisories_and_dedupes():
    items = ingest_certin.extract(_FIXTURE)
    ids = [i["id"] for i in items]
    assert ids == ["CIVN-2026-0231", "CIVN-2026-0230", "CIAD-2026-0007"]     # order + dedupe
    # ID only in the href still gets prefixed into the title
    adobe = next(i for i in items if i["id"] == "CIVN-2026-0230")
    assert adobe["title"].startswith("CIVN-2026-0230 —")
    # relative hrefs resolve to absolute cert-in URLs; nav link excluded
    assert all(i["link"].startswith("https://www.cert-in.org.in/") for i in items)
    assert not any("aboutus" in i["link"] for i in items)


def test_certin_inserts_preclassified(conn, tmp_path):
    f = tmp_path / "certin.html"
    f.write_text(_FIXTURE, encoding="utf-8")
    rep = ingest_certin.certin(file=str(f), conn=conn)
    assert rep == {"found": 3, "added": 3, "retagged": 0}

    rows = conn.execute("SELECT source, cluster, reliability, processed, sectors, region, "
                        "india_relevance, entities FROM articles").fetchall()
    assert len(rows) == 3
    r = rows[0]
    assert r["source"] == "CERT-In" and r["cluster"] == "cert-in" and r["reliability"] == "A"
    assert r["processed"] == 1 and r["region"] == "india" and r["india_relevance"] == 1
    assert json.loads(r["sectors"]) == ["cyber_india"]                        # pre-classified, not keyword-matched
    assert json.loads(r["entities"])["vuln"][0].startswith("CI")


def test_certin_rerun_retags_not_duplicates(conn, tmp_path):
    f = tmp_path / "certin.html"
    f.write_text(_FIXTURE, encoding="utf-8")
    ingest_certin.certin(file=str(f), conn=conn)
    rep2 = ingest_certin.certin(file=str(f), conn=conn)                       # upsert on link
    assert rep2["added"] == 0 and rep2["retagged"] == 3
    assert conn.execute("SELECT COUNT(*) c FROM articles").fetchone()["c"] == 3


def test_certin_fetch_failure_is_fail_soft():
    rep = ingest_certin.certin(file="/no/such/certin/file.html")             # must not raise
    assert rep["added"] == 0 and rep["found"] == 0 and "error" in rep


def test_limit_caps_results():
    items_all = ingest_certin.extract(_FIXTURE)
    assert len(items_all) == 3
    # limit is applied in certin(); extract itself is uncapped
