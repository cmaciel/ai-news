import os
from datetime import datetime, timedelta

from ..http import FetchError, HttpClient
from ..models import Candidate
from .base import collect

URL = "https://api.github.com/search/repositories"


def _topic(topic: str, cfg: dict, http: HttpClient, now: datetime) -> list[Candidate]:
    since = (now - timedelta(days=cfg.get("created_within_days", 14))).strftime("%Y-%m-%d")
    headers = {"Accept": "application/vnd.github+json"}
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = http.get_json(
        URL,
        params={"q": f"topic:{topic} created:>{since}", "sort": "stars", "order": "desc", "per_page": 30},
        headers=headers,
    )
    if not isinstance(data, dict) or not isinstance(data.get("items"), list):
        raise FetchError("github: unexpected payload")
    out = []
    for r in data["items"]:
        stars = float(r.get("stargazers_count") or 0)
        if not r.get("html_url") or not r.get("full_name") or stars < cfg.get("min_stars", 100):
            continue
        desc = r.get("description") or ""
        out.append(Candidate(
            source="GitHub",
            title=f"{r['full_name']}: {desc}" if desc else r["full_name"],
            url=r["html_url"],
            published=now,  # star-velocity proxy: observed trending now (see plan, Task 6)
            signals={"gh_stars": stars},
            text_hint=desc,
        ))
    return out


def fetch(cfg: dict, http: HttpClient, now: datetime) -> list[Candidate]:
    cands = collect([lambda t=t: _topic(t, cfg, http, now) for t in cfg["topics"]])
    seen, unique = set(), []
    for c in cands:
        if c.url not in seen:
            seen.add(c.url)
            unique.append(c)
    return unique
