"""Consensus + verdict math — pure, deterministic. Expected values derived independently."""
from trinetra.enrich_llm import (
    _consensus, _extract_verdict, _max_conf, _min_conf, _confidence_floor,
)


def V(prob, conf="moderate"):
    return {"prob": prob, "conf": conf, "text": "", "drivers": []}


def test_agree_takes_higher_confidence():
    prob, conf, agree, _ = _consensus(V("likely", "high"), V("likely", "low"), "low")
    assert (prob, agree, conf) == ("likely", "agree", "high")


def test_near_is_conservative():
    # very likely(1) + likely(2) -> adjacent -> the less-alarming term
    prob, _, agree, _ = _consensus(V("very likely"), V("likely"), "low")
    assert (prob, agree) == ("likely", "near")


def test_near_never_picks_the_scarier_term():
    # P0 fix: almost certain(0) + very likely(1) must NOT yield 'almost certain'
    prob, _, agree, _ = _consensus(V("almost certain", "high"), V("very likely", "high"), "low")
    assert (prob, agree) == ("very likely", "near")


def test_split_caps_confidence_low_and_is_conservative():
    prob, conf, agree, _ = _consensus(V("very likely", "high"), V("unlikely", "high"), "low")
    assert (prob, conf, agree) == ("unlikely", "low", "split")


def test_floor_raises_agree_confidence():
    prob, conf, agree, _ = _consensus(V("likely", "low"), V("likely", "low"), "high")
    assert (agree, conf) == ("agree", "high")   # corroboration floor lifts it


def test_extract_clamps_unknown_probability():
    v = _extract_verdict({"probability_term": "banana", "confidence": "high"}, "low")
    assert v["prob"] == "roughly even chance"


def test_extract_floors_confidence():
    v = _extract_verdict({"probability_term": "likely", "confidence": "low"}, "high")
    assert v["conf"] == "high"


def test_extract_drivers_and_watch():
    v = _extract_verdict({"probability_term": "likely", "key_drivers": ["a"],
                          "what_would_change_it": "x"}, "low")
    assert v["drivers"] == ["a", "Watch: x"]


def test_conf_helpers():
    assert _max_conf("low", "high") == "high"
    assert _max_conf("moderate", "low") == "moderate"
    assert _min_conf("low", "high") == "low"
    assert _min_conf("high", "moderate") == "moderate"


def test_confidence_floor_levels():
    strong = [{"source": "A", "reliability": "A"}, {"source": "B", "reliability": "B"},
              {"source": "C", "reliability": "C"}]
    assert _confidence_floor(strong) == "high"        # >=3 sources, >=2 A/B
    mid = [{"source": "A", "reliability": "B"}, {"source": "B", "reliability": "C"}]
    assert _confidence_floor(mid) == "moderate"       # 2 sources, 1 A/B
    weak = [{"source": "A", "reliability": "C"}]
    assert _confidence_floor(weak) == "low"


def test_floor_counts_distinct_sources_not_rows():
    dup = [{"source": "A", "reliability": "A"}, {"source": "A", "reliability": "B"}]
    assert _confidence_floor(dup) == "low"            # one distinct source -> low


def test_floor_strong_is_distinct_sources_not_rows():
    # X appears twice (a paraphrase); only ONE distinct strong source -> NOT 'high'
    ev = [{"source": "X", "reliability": "A"}, {"source": "X", "reliability": "A"},
          {"source": "Y", "reliability": "C"}, {"source": "Z", "reliability": "C"}]
    assert _confidence_floor(ev) == "moderate"        # 3 sources, 1 distinct strong
