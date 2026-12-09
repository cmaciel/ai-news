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
    tokens = [frozenset(t.split()) for t in titles]
    # "Llama 4" and "Llama 5" are different stories, so only titles with equal numbers are ever compared.
    buckets: dict[frozenset[str], list[int]] = {}
    for i, c in enumerate(cands):
        buckets.setdefault(_numbers(c.title), []).append(i)
    for members in buckets.values():
        for a, i in enumerate(members):
            matcher = SequenceMatcher(None, autojunk=False)
            matcher.set_seq2(titles[i])  # seq2 statistics are cached across the inner loop
            for j in members[a + 1:]:
                if find(i) == find(j) or len(tokens[i] & tokens[j]) < 0.5 * len(tokens[i] | tokens[j]):
                    continue  # titles that share few words cannot reach the similarity threshold
                matcher.set_seq1(titles[j])
                if (matcher.real_quick_ratio() >= title_threshold
                        and matcher.quick_ratio() >= title_threshold
                        and matcher.ratio() >= title_threshold):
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
