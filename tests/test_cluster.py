"""Vector math + clustering — pure, deterministic."""
import math

from trinetra.cluster import cosine, _unit, _dot, _components, query_similar


def test_cosine_basic():
    assert cosine([1, 0], [1, 0]) == 1.0
    assert abs(cosine([1, 0], [0, 1])) < 1e-9
    assert cosine([1, 2, 3], [2, 4, 6]) == 1.0       # parallel
    assert cosine([], [1]) == 0.0                    # empty
    assert cosine([1], [1, 2]) == 0.0                # length mismatch
    assert cosine([0, 0], [1, 1]) == 0.0             # zero vector


def test_unit_normalizes_and_guards_zero():
    u = _unit([3, 4])
    assert abs(u[0] - 0.6) < 1e-9 and abs(u[1] - 0.8) < 1e-9
    assert _unit([0, 0]) is None


def test_dot_of_units_equals_cosine():
    a, b = _unit([1, 1]), _unit([1, 0])
    assert abs(_dot(a, b) - math.cos(math.pi / 4)) < 1e-9


def test_components_groups_and_is_deterministic():
    A = (1, _unit([1, 0.0]), 100)
    B = (2, _unit([1, 0.02]), 100)      # ~parallel to A
    C = (3, _unit([0, 1.0]), 100)       # orthogonal
    fwd = _components([A, B, C], 0.9, 0)
    rev = _components([C, B, A], 0.9, 0)   # different order
    assert fwd[1] == fwd[2]              # A,B same component
    assert fwd[3] != fwd[1]              # C separate
    assert fwd[1] == 1                   # lower id wins the root -> deterministic
    assert fwd == rev                    # order-independent


def test_components_time_gate_blocks_far_apart():
    A = (1, _unit([1, 0]), 0)
    B = (2, _unit([1, 0]), 10_000_000)  # identical vec but far in time
    out = _components([A, B], 0.9, gate_s=3600)   # 1h gate
    assert out[1] != out[2]             # gate prevents the link


def test_query_similar_ranks_and_thresholds(conn):
    from trinetra.cluster import migrate
    import json
    migrate(conn)
    def vec(v):
        return json.dumps(v)
    # two articles, vectors near/far from the query
    for aid, v, ts in [(1, [1, 0, 0], 1_700_000_000), (2, [0, 1, 0], 1_700_000_000)]:
        conn.execute("INSERT INTO articles (id,title,link,processed,published_ts,sectors) "
                     "VALUES (?,?,?,1,?,'[]')", (aid, f"t{aid}", f"l{aid}", ts))
        conn.execute("INSERT INTO article_vectors (article_id,dim,vector,norm,model,text_hash,created_ts) "
                     "VALUES (?,?,?,?,?,?,?)", (aid, 3, vec(v), 1.0, "bge-m3", "h", ts))
    conn.commit()
    hits = query_similar(conn, [1, 0, 0], k=5, min_sim=0.5, model="bge-m3")
    assert [aid for aid, _ in hits] == [1]           # only the aligned one passes 0.5
    assert hits[0][1] == 1.0
