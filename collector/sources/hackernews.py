from datetime import datetime, timedelta

from ..http import FetchError, HttpClient
from ..models import Candidate
from .base import collect, from_epoch

URL = "https://hn.algolia.com/api/v1/search_by_date"


def _query(q: str, cfg: dict, http: HttpClient, now: datetime) -> list[Candidate]:
    since = int((now - timedelta(hours=cfg.get("window_hours", 48))).timestamp())
    data = http.get_json(URL, params={
        "query": q,
        "tags": "story",
        "numericFilters": f"created_at_i>{since},points>={cfg.get('min_points', 20)}",
        "hitsPerPage": 50,
    })
    if not isinstance(data, dict) or not isinstance(data.get("hits"), list):
        raise FetchError("hackernews: unexpected payload")
    out = []
    for h in data["hits"]:
        if not h.get("title") or not h.get("objectID"):
            continue
        discussion = f"https://news.ycombinator.com/item?id={h['objectID']}"
        out.append(Candidate(
            source="Hacker News",
            title=h["title"],
            url=h.get("url") or discussion,
            published=from_epoch(h.get("created_at_i", now.timestamp())),
            signals={"hn_points": float(h.get("points") or 0), "hn_comments": float(h.get("num_comments") or 0)},
            discussion_url=discussion,
        ))
    return out


def fetch(cfg: dict, http: HttpClient, now: datetime) -> list[Candidate]:
    cands = collect([lambda q=q: _query(q, cfg, http, now) for q in cfg["queries"]])
    seen, unique = set(), []
    for c in cands:
        if c.discussion_url not in seen:
            seen.add(c.discussion_url)
            unique.append(c)
    return unique
