"""Registry of source fetchers: name -> fetch(cfg, http, now) -> list[Candidate]."""
from . import arxiv, github, hackernews, huggingface, reddit, rss

ALL = {
    "hackernews": hackernews.fetch,
    "reddit": reddit.fetch,
    "huggingface": huggingface.fetch,
    "github": github.fetch,
    "arxiv": arxiv.fetch,
    "rss": rss.fetch,
}
