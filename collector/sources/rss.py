import re
from datetime import datetime

import feedparser

from ..http import HttpClient
from ..models import Candidate
from .base import collect, from_struct, strip_html


def _matcher(keywords: list[str] | None):
    """General-news feeds carry a keywords list; only entries mentioning one (as a whole word) are kept."""
    if not keywords:
        return lambda text: True
    pattern = re.compile(r"\b(?:" + "|".join(re.escape(k) for k in keywords) + r")\b", re.IGNORECASE)
    return lambda text: bool(pattern.search(text))


def _feed(feed: dict, http: HttpClient, now: datetime) -> list[Candidate]:
    parsed = feedparser.parse(http.get_text(feed["url"]))
    wanted = _matcher(feed.get("keywords"))
    out = []
    for e in parsed.entries:
        if not e.get("title") or not e.get("link"):
            continue
        if not wanted(f"{e.title} {strip_html(e.get('summary', ''))}"):
            continue
        t = e.get("published_parsed") or e.get("updated_parsed")
        out.append(Candidate(
            source=feed["name"],
            title=" ".join(e.title.split()),
            url=e.link,
            published=from_struct(t) if t else now,
            text_hint=strip_html(e.get("summary", "")),
        ))
    return out


def fetch(cfg: dict, http: HttpClient, now: datetime) -> list[Candidate]:
    return collect([lambda f=f: _feed(f, http, now) for f in cfg["feeds"]])
