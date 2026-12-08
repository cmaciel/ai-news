from datetime import datetime

import feedparser

from ..http import HttpClient
from ..models import Candidate
from .base import from_struct, strip_html

URL = "https://export.arxiv.org/api/query"


def fetch(cfg: dict, http: HttpClient, now: datetime) -> list[Candidate]:
    query = " OR ".join(f"cat:{c}" for c in cfg["categories"])
    text = http.get_text(URL, params={
        "search_query": query,
        "sortBy": "submittedDate",
        "sortOrder": "descending",
        "max_results": cfg.get("max_results", 100),
    })
    out = []
    for e in feedparser.parse(text).entries:
        if not e.get("title") or not e.get("link"):
            continue
        t = e.get("published_parsed") or e.get("updated_parsed")
        out.append(Candidate(
            source="arXiv",
            title=" ".join(e.title.split()),
            url=e.link,
            published=from_struct(t) if t else now,
            text_hint=strip_html(e.get("summary", "")),
            signal_only=True,
        ))
    return out
