"""Build, validate and atomically write the public feed.json."""
import json
import os
import re
import tempfile
from datetime import datetime, timezone

CATEGORIES = {"model_release", "architecture", "optimization", "deployment", "robotics", "research_trend", "industry", "policy", "other"}
_IMAGE_PATH = re.compile(r"^img/[0-9a-f]{12}\.jpg$")
_ITEM_STR_KEYS = ("id", "title", "summary", "url", "first_seen")


def build_feed(items: list[dict], now: datetime) -> dict:
    return {
        "generated_at": now.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "items": sorted(items, key=lambda i: i["score"], reverse=True),
    }


def validate_feed(d: dict) -> None:
    if not isinstance(d.get("generated_at"), str) or not d["generated_at"]:
        raise ValueError("feed: generated_at missing")
    if not isinstance(d.get("items"), list):
        raise ValueError("feed: items must be a list")
    for n, it in enumerate(d["items"]):
        for key in _ITEM_STR_KEYS:
            if not isinstance(it.get(key), str) or not it[key].strip():
                raise ValueError(f"feed item {n}: {key} missing or empty")
        if it.get("category") not in CATEGORIES:
            raise ValueError(f"feed item {n}: invalid category {it.get('category')!r}")
        if "image" in it and not (isinstance(it["image"], str) and _IMAGE_PATH.match(it["image"])):
            raise ValueError(f"feed item {n}: image must be a relative img/<id>.jpg path")
        if not isinstance(it.get("score"), (int, float)):
            raise ValueError(f"feed item {n}: score must be a number")
        srcs = it.get("sources")
        if not isinstance(srcs, list) or not srcs:
            raise ValueError(f"feed item {n}: sources missing")
        for s in srcs:
            if not all(isinstance(s.get(k), str) for k in ("name", "url", "signal")):
                raise ValueError(f"feed item {n}: malformed source entry")


def write_json_atomic(path: str, obj) -> None:
    directory = os.path.dirname(os.path.abspath(path))
    os.makedirs(directory, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=directory, suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(obj, f, indent=2, ensure_ascii=False)
        os.replace(tmp, path)
    except BaseException:
        os.unlink(tmp)
        raise


def write_feed(path: str, d: dict) -> None:
    validate_feed(d)
    write_json_atomic(path, d)
