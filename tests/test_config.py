import pytest

from collector.config import load_config

BASE = """
min_score: 3.0
half_life_hours: 36
max_llm_calls: 60
min_sources_ok: 3
weights: {hn_points: 1.0}
sources:
  hackernews: {queries: [llm]}
"""


def write(tmp_path, text):
    p = tmp_path / "sources.yaml"
    p.write_text(text)
    return str(p)


def test_load_config_defaults_and_overrides(tmp_path):
    cfg = load_config(write(tmp_path, BASE))
    assert cfg.window_hours == 48 and cfg.feed_size == 40  # defaults
    assert cfg.source_bonus == {}
    assert cfg.min_score == 3.0 and cfg.sources["hackernews"]["queries"] == ["llm"]
    cfg2 = load_config(write(tmp_path, BASE + "window_hours: 24\nfeed_size: 10\n"))
    assert cfg2.window_hours == 24 and cfg2.feed_size == 10


def test_missing_key_raises(tmp_path):
    with pytest.raises(ValueError, match="min_score"):
        load_config(write(tmp_path, BASE.replace("min_score: 3.0\n", "")))


def test_shipped_sources_yaml_loads():
    cfg = load_config("collector/sources.yaml")
    assert cfg.window_hours == 48 and cfg.feed_size == 40
    assert {"hackernews", "reddit", "huggingface", "github", "arxiv", "rss"} <= set(cfg.sources)
