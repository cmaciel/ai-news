"""Group candidates that describe the same story."""
import re
from difflib import SequenceMatcher

from .models import Candidate, Cluster, cluster_id_for
from .urls import canonicalize_url


def _norm_title(title: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", title.lower())).strip()


def _numbers(title: str) -> frozenset[str]:
    return frozenset(re.findall(r"\d+(?:\.\d+)?", title))


def cluster_candidates(cands: list[Candidate], title_threshold: float = 0.85) -> list[Cluster]:
    parent = list(range(len(cands)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(i: int, j: int) -> None:
        parent[find(i)] = find(j)

    by_url: dict[str, int] = {}
    for i, c in enumerate(cands):
        key = canonicalize_url(c.url)
        if key in by_url:
            union(i, by_url[key])
        else:
            by_url[key] = i

    titles = [_norm_title(c.title) for c in cands]
    numbers = [_numbers(c.title) for c in cands]  # "Llama 4" and "Llama 5" are different stories
    for i in range(len(cands)):
        for j in range(i + 1, len(cands)):
            if find(i) == find(j) or numbers[i] != numbers[j]:
                continue
            if SequenceMatcher(None, titles[i], titles[j]).ratio() >= title_threshold:
                union(i, j)

    groups: dict[int, list[Candidate]] = {}
    for i, c in enumerate(cands):
        groups.setdefault(find(i), []).append(c)

    clusters = []
    for members in groups.values():
        members.sort(key=lambda c: c.published)
        draft = Cluster(id="", candidates=members)
        clusters.append(Cluster(id=cluster_id_for(draft.url), candidates=members))
    return clusters
