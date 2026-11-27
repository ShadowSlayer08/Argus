"""C2 — load-time config validation (shape/type/required + indicator.sector cross-ref)."""
import pytest

from trinetra import config, config_validate


def test_shipped_config_is_valid():
    # the real config/*.yaml must pass — guards against a bad commit
    assert config_validate.validate() == []


@pytest.fixture
def valid(monkeypatch):
    """Patch all four loaders to a minimal valid config; tests override one piece."""
    base = {
        "feeds": {"sources": [{"name": "Src", "feed": None, "reliability": "B"}]},
        "sectors": {"min_score": 2, "title_multiplier": 2,
                    "sectors": {"cyber_india": {"weight": 10, "keywords": {"cyber": 1}}}},
        "indicators": {"window_hours": 168,
                       "indicators": [{"id": "X", "name": "X", "sector": "cyber_india",
                                       "threshold": 2, "keywords": ["a"]}]},
        "scoring": {"half_life_hours": 48, "kev": {"fixed_weight": 10}},
    }
    monkeypatch.setattr(config, "load_feeds", lambda: base["feeds"])
    monkeypatch.setattr(config, "load_sectors", lambda: base["sectors"])
    monkeypatch.setattr(config, "load_indicators", lambda: base["indicators"])
    monkeypatch.setattr(config, "load_scoring", lambda: base["scoring"])
    return base


def test_valid_config_has_no_problems(valid):
    assert config_validate.validate() == []


def test_indicator_sector_must_exist(valid):
    valid["indicators"]["indicators"][0]["sector"] = "NOPE"
    probs = config_validate.validate()
    assert any("NOPE" in p and "never fire" in p for p in probs)


def test_non_numeric_sector_weight(valid):
    valid["sectors"]["sectors"]["cyber_india"]["weight"] = "heavy"
    assert any("weight" in p and "number" in p for p in config_validate.validate())


def test_missing_indicator_threshold(valid):
    del valid["indicators"]["indicators"][0]["threshold"]
    assert any("threshold" in p for p in config_validate.validate())


def test_bad_reliability_grade(valid):
    valid["feeds"]["sources"][0]["reliability"] = "Z"
    assert any("reliability" in p for p in config_validate.validate())


def test_null_feed_url_is_tolerated(valid):
    valid["feeds"]["sources"][0]["feed"] = None       # KEV/CERT-In sources have no feed URL
    assert config_validate.validate() == []            # INV #3: shape not liveness


def test_missing_source_name(valid):
    del valid["feeds"]["sources"][0]["name"]
    assert any("name" in p for p in config_validate.validate())


def test_validate_or_raise(valid):
    valid["indicators"]["indicators"] = "not-a-list"
    with pytest.raises(config_validate.ConfigError):
        config_validate.validate_or_raise()
