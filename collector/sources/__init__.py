"""Registry of source fetchers: name -> fetch(cfg, http, now) -> list[Candidate]."""
from . import arxiv, hackernews, reddit, rss

ALL = {
    "hackernews": hackernews.fetch,
    "reddit": reddit.fetch,
    "arxiv": arxiv.fetch,
    "rss": rss.fetch,
}
