from datetime import datetime

from ..http import FetchError, HttpClient
from ..models import Candidate
from .base import collect, from_epoch

BASE = "https://www.reddit.com"


def _subreddit(sub: str, cfg: dict, http: HttpClient) -> list[Candidate]:
    data = http.get_json(f"{BASE}/r/{sub}/top.json", params={"t": "day", "limit": 50})
    try:
        children = data["data"]["children"]
    except (TypeError, KeyError) as e:
        raise FetchError("reddit: unexpected payload") from e
    out = []
    for child in children:
        d = child.get("data", {}) if isinstance(child, dict) else {}
        if not d.get("title") or not d.get("permalink"):
            continue
        score = float(d.get("score") or 0)
        if score < cfg.get("min_score", 50):
            continue
        permalink = BASE + d["permalink"]
        out.append(Candidate(
            source="Reddit",
            title=d["title"],
            url=permalink if d.get("is_self") or not d.get("url") else d["url"],
            published=from_epoch(d.get("created_utc", 0)),
            signals={"reddit_score": score, "reddit_comments": float(d.get("num_comments") or 0)},
            discussion_url=permalink,
            text_hint=(d.get("selftext") or "")[:1000],
        ))
    return out


def fetch(cfg: dict, http: HttpClient, now: datetime) -> list[Candidate]:
    return collect([lambda s=s: _subreddit(s, cfg, http) for s in cfg["subreddits"]])
