from datetime import datetime, timedelta, timezone

from collector.cluster import cluster_candidates
from collector.models import Candidate

T0 = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)


def cand(source, title, url, minutes=0, signals=None, signal_only=False):
    return Candidate(
        source=source,
        title=title,
        url=url,
        published=T0 + timedelta(minutes=minutes),
        signals=signals or {},
        signal_only=signal_only,
    )


def test_same_canonical_url_merges():
    hn = cand("Hacker News", "Meta ships Llama 5", "https://www.example.com/llama5/?utm_source=hn",
              signals={"hn_points": 300})
    rd = cand("Reddit", "Llama 5 is out", "http://example.com/llama5#comments", 5,
              signals={"reddit_score": 900})
    clusters = cluster_candidates([hn, rd])
    assert len(clusters) == 1
    assert clusters[0].source_names == ["Hacker News", "Reddit"]
    assert clusters[0].signals == {"hn_points": 300, "reddit_score": 900}


def test_similar_titles_merge():
    a = cand("RSS A", "Meta releases Llama 5 with 2T parameters", "https://a.example/1")
    b = cand("RSS B", "Meta Releases Llama 5, With 2T Parameters Today!", "https://b.example/2", 10)
    assert len(cluster_candidates([a, b])) == 1


def test_different_stories_stay_separate():
    a = cand("RSS A", "OpenAI ships GPT-6", "https://a.example/1")
    b = cand("RSS B", "Mistral releases Large 3 under Apache 2.0", "https://b.example/2")
    assert len(cluster_candidates([a, b])) == 2


def test_cluster_id_stable_across_runs():
    mk = lambda: [  # noqa: E731
        cand("Hacker News", "Meta ships Llama 5", "https://example.com/llama5?utm_medium=x"),
        cand("Reddit", "Llama 5 is out", "https://example.com/llama5", 5),
    ]
    first = cluster_candidates(mk())[0].id
    second = cluster_candidates(list(reversed(mk())))[0].id
    assert first == second and len(first) == 12


def test_signal_only_never_primary():
    arxiv = cand("arXiv", "Sparse attention at scale", "https://arxiv.org/abs/2512.00001", -60,
                 signal_only=True)
    hn = cand("Hacker News", "Sparse attention at scale", "https://arxiv.org/abs/2512.00001v2", 0)
    hn2 = cand("Hacker News", "Sparse attention at scale", "https://blog.example/sparse", 1)
    clusters = cluster_candidates([arxiv, hn, hn2])
    assert len(clusters) == 1
    assert clusters[0].primary.source == "Hacker News"
    assert not clusters[0].primary.signal_only


def test_titles_differing_only_in_numbers_stay_separate():
    a = cand("RSS A", "Meta releases Llama 4 with open weights", "https://a.example/1")
    b = cand("RSS B", "Meta releases Llama 5 with open weights", "https://b.example/2")
    assert len(cluster_candidates([a, b])) == 2


def test_clustering_1500_candidates_is_fast():
    import random
    import time
    rnd = random.Random(1)
    words = ("model release open weights faster inference quantization attention cache serving training "
             "agents benchmark context latency kernel gpu cluster").split()
    cands = [cand("RSS", " ".join(rnd.choices(words, k=9)), f"https://x.example/{i}") for i in range(1500)]
    t = time.perf_counter()
    assert len(cluster_candidates(cands)) == 1500
    assert time.perf_counter() - t < 5.0
