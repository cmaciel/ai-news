import copy
import json
from datetime import datetime, timezone

import pytest

from collector.feed import build_feed, validate_feed, write_feed

NOW = datetime(2026, 12, 8, 17, 0, tzinfo=timezone.utc)


def item(**over):
    base = {
        "id": "stable-cluster-id",
        "title": "Meta releases Llama 5",
        "summary": "A paragraph.",
        "category": "model_release",
        "url": "https://example.com/llama5",
        "sources": [{"name": "Hacker News", "url": "https://news.ycombinator.com/item?id=1", "signal": "412 pts"}],
        "score": 0.87,
        "first_seen": "2026-12-08T12:00:00Z",
    }
    base.update(over)
    return base


def test_validate_accepts_spec_example():
    validate_feed({"generated_at": "2026-12-08T17:00:00Z", "items": [item()]})


def test_validate_rejects_bad_category():
    with pytest.raises(ValueError, match="category"):
        validate_feed({"generated_at": "x", "items": [item(category="gossip")]})


def test_validate_rejects_missing_url():
    bad = item()
    del bad["url"]
    with pytest.raises(ValueError, match="url"):
        validate_feed({"generated_at": "x", "items": [bad]})


def test_build_feed_sorts_by_score_desc_and_stamps_time():
    d = build_feed([item(id="a", score=1.0), item(id="b", score=2.0)], NOW)
    assert [i["id"] for i in d["items"]] == ["b", "a"]
    assert d["generated_at"] == "2026-12-08T17:00:00Z"


def test_write_feed_does_not_touch_file_on_invalid(tmp_path):
    path = tmp_path / "feed.json"
    good = {"generated_at": "x", "items": [item()]}
    write_feed(str(path), good)
    before = path.read_bytes()
    bad = copy.deepcopy(good)
    bad["items"][0]["category"] = "nope"
    with pytest.raises(ValueError):
        write_feed(str(path), bad)
    assert path.read_bytes() == before
    assert json.loads(before)["items"][0]["id"] == "stable-cluster-id"


def test_item_image_is_optional_but_must_be_a_relative_thumbnail_path():
    from collector.feed import validate_feed
    base = {"id": "abc123abc123", "title": "t", "summary": "s", "category": "other", "url": "https://x/y",
            "first_seen": "2026-12-08T00:00:00Z", "score": 1.0, "sources": [{"name": "n", "url": "u", "signal": ""}]}
    validate_feed({"generated_at": "x", "items": [base]})
    validate_feed({"generated_at": "x", "items": [{**base, "image": "img/abc123abc123.jpg"}]})
    for bad in ("https://evil.example/x.jpg", "../x.jpg", "img/../../x.jpg", 5, ""):
        with pytest.raises(ValueError):
            validate_feed({"generated_at": "x", "items": [{**base, "image": bad}]})
