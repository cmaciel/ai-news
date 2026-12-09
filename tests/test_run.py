import json
from pathlib import Path
from datetime import datetime, timedelta, timezone

import pytest

from collector.articles import Article
from collector.config import Config
from collector.feed import validate_feed
from collector.models import Candidate
from collector.run import PipelineFailed, execute, run_pipeline
from collector.summarize import Summary, SummarizerAPIError

NOW = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)
LONG = "Model details and benchmark numbers. " * 20


def make_cfg(**over):
    base = dict(min_score=1.0, half_life_hours=36, max_llm_calls=60, min_sources_ok=1,
                weights={"hn_points": 1.0}, sources={}, window_hours=48, feed_size=40,
                source_bonus={})
    base.update(over)
    return Config(**base)


def cand(title, url=None, points=100, hours_ago=1, source="Hacker News", signal_only=False, hint=""):
    return Candidate(source=source, title=title, url=url or f"https://news.example/{title.replace(' ', '-')}",
                     published=NOW - timedelta(hours=hours_ago),
                     signals={"hn_points": float(points)} if points else {},
                     text_hint=hint, signal_only=signal_only,
                     discussion_url="https://news.ycombinator.com/item?id=1")


class FakeSummarizer:
    def __init__(self, exclude=(), raise_api=False, none_for=()):
        self.calls, self.exclude, self.raise_api, self.none_for = [], set(exclude), raise_api, set(none_for)

    def summarize(self, cluster, text):
        self.calls.append(cluster.title)
        if self.raise_api:
            raise SummarizerAPIError("down")
        if cluster.title in self.none_for:
            return None
        if cluster.title in self.exclude:
            return Summary(False, "other", "", "", "Tutorial")
        return Summary(True, "model_release", f"Headline: {cluster.title}", " ".join(["fact"] * 70), None)


def fetchers(**by_name):
    return {name: (lambda items=items: items) if not isinstance(items, Exception) else _raiser(items)
            for name, items in by_name.items()}


def _raiser(exc):
    def f():
        raise exc
    return f


def articles(text=LONG, image=None):
    return lambda url: Article(text, [image] if isinstance(image, str) else (image or []))


def run(cfg=None, fs=None, summ=None, fetch_text=lambda url: LONG, seen=None, prev=None, now=NOW,
        fetch_article=None, fetch_image=None):
    return run_pipeline(cfg or make_cfg(), now, fs or fetchers(hn=[cand("Mistral releases Large 3")]),
                        summ or FakeSummarizer(), fetch_article or (lambda url: Article(fetch_text(url), None)),
                        seen if seen is not None else {}, prev, fetch_image=fetch_image)


def test_end_to_end_builds_valid_feed():
    res = run(fs=fetchers(hn=[cand("Mistral releases Large 3", points=400), cand("New KV cache trick", points=50)]))
    validate_feed(res.feed)
    items = res.feed["items"]
    assert [i["title"] for i in items] == ["Headline: Mistral releases Large 3", "Headline: New KV cache trick"]
    top = items[0]
    assert top["url"] == "https://news.example/Mistral-releases-Large-3" and top["category"] == "model_release"
    assert top["sources"] == [{"name": "Hacker News", "url": "https://news.ycombinator.com/item?id=1", "signal": "400 pts"}]
    assert res.sources_ok == 1 and res.llm_calls == 2 and res.feed["generated_at"] == "2026-12-08T12:00:00Z"


def test_failed_source_is_skipped_and_reported():
    res = run(fs=fetchers(hn=[cand("Mistral releases Large 3")], reddit=RuntimeError("403")))
    assert res.sources_failed == ["reddit"] and res.sources_ok == 1 and len(res.feed["items"]) == 1


def test_too_few_sources_raises():
    with pytest.raises(PipelineFailed):
        run(cfg=make_cfg(min_sources_ok=2), fs=fetchers(hn=[cand("A")], reddit=RuntimeError("x")))


def test_howto_never_reaches_summarizer():
    s = FakeSummarizer()
    run(fs=fetchers(hn=[cand("How to fine-tune Llama on a laptop"), cand("Mistral releases Large 3")]), summ=s)
    assert s.calls == ["Mistral releases Large 3"]


def test_signal_only_cluster_dropped_but_adds_to_real_cluster():
    s = FakeSummarizer()
    paper = cand("Sparse attention paper", url="https://arxiv.org/abs/2512.00001", points=0, source="arXiv",
                 signal_only=True)
    lonely = cand("Unrelated arXiv paper", url="https://arxiv.org/abs/2512.00002", points=0, source="arXiv",
                  signal_only=True)
    res = run(fs=fetchers(a=[paper, lonely], hn=[cand("Sparse attention paper", points=300)]), summ=s)
    assert s.calls == ["Sparse attention paper"] and len(res.feed["items"]) == 1


def test_candidates_outside_window_and_below_floor_dropped():
    s = FakeSummarizer()
    run(fs=fetchers(hn=[cand("Old story", hours_ago=100), cand("Tiny story", points=1), cand("Good story")]),
        cfg=make_cfg(min_score=2.0), summ=s)
    assert s.calls == ["Good story"]


def test_seen_cluster_not_resummarized():
    fs = fetchers(hn=[cand("Mistral releases Large 3")])
    s1, s2 = FakeSummarizer(), FakeSummarizer()
    first = run(fs=fs, summ=s1)
    second = run(fs=fs, summ=s2, seen=first.seen, now=NOW + timedelta(hours=6))
    assert len(s1.calls) == 1 and s2.calls == []
    assert [i["title"] for i in second.feed["items"]] == ["Headline: Mistral releases Large 3"]
    assert second.llm_calls == 0


def test_excluded_cluster_not_reclassified_and_not_published():
    fs = fetchers(hn=[cand("Vendor webinar promo")])
    s1, s2 = FakeSummarizer(exclude=["Vendor webinar promo"]), FakeSummarizer()
    first = run(fs=fs, summ=s1)
    assert first.feed["items"] == []
    run(fs=fs, summ=s2, seen=first.seen, now=NOW + timedelta(hours=6))
    assert s2.calls == []


def test_llm_call_cap_respected_highest_score_first():
    s = FakeSummarizer()
    cands = [cand(f"Story {i}", points=10 * (i + 1)) for i in range(5)]
    res = run(cfg=make_cfg(max_llm_calls=2), fs=fetchers(hn=cands), summ=s)
    assert s.calls == ["Story 4", "Story 3"] and res.llm_calls == 2


def test_empty_text_item_skipped_not_published_and_retried_later():
    s = FakeSummarizer()
    res = run(fs=fetchers(hn=[cand("Paywalled scoop")]), summ=s, fetch_text=lambda url: "")
    assert s.calls == [] and res.feed["items"] == [] and res.seen == {}


def test_text_hint_used_when_fetch_fails():
    s = FakeSummarizer()
    res = run(fs=fetchers(hn=[cand("Lab announces model", hint=LONG)]), summ=s, fetch_text=lambda url: "")
    assert s.calls == ["Lab announces model"] and len(res.feed["items"]) == 1


def test_unusable_llm_answer_skips_cluster_only():
    s = FakeSummarizer(none_for=["Bad answer story"])
    res = run(fs=fetchers(hn=[cand("Bad answer story"), cand("Fine story")]), summ=s)
    assert [i["title"] for i in res.feed["items"]] == ["Headline: Fine story"]


def test_all_llm_calls_fail_raises():
    with pytest.raises(PipelineFailed):
        run(summ=FakeSummarizer(raise_api=True))


def test_item_absent_this_run_stays_in_feed_with_decayed_score_until_window_ends():
    first = run(fs=fetchers(hn=[cand("Mistral releases Large 3")]))
    later = run(fs=fetchers(hn=[cand("Different story")]), seen=first.seen, now=NOW + timedelta(hours=10))
    titles = [i["title"] for i in later.feed["items"]]
    assert "Headline: Mistral releases Large 3" in titles
    gone = run(fs=fetchers(hn=[cand("Different story")]), seen=first.seen, now=NOW + timedelta(hours=60))
    assert "Headline: Mistral releases Large 3" not in [i["title"] for i in gone.feed["items"]]


def test_seen_pruned_after_14_days():
    first = run()
    assert len(first.seen) == 1
    later = run(fs=fetchers(hn=[cand("Different story", hours_ago=0)]), seen=first.seen, now=NOW + timedelta(days=15))
    assert all(v["title"] != "Headline: Mistral releases Large 3" for v in later.seen.values())


def test_empty_feed_with_nonempty_previous_feed_raises():
    prev = run().feed
    with pytest.raises(PipelineFailed):
        run(fs=fetchers(hn=[]), prev=prev, seen={})


# ---- CLI wrapper: files untouched on failure
def write_cfg(tmp_path):
    p = tmp_path / "sources.yaml"
    p.write_text("min_score: 1.0\nhalf_life_hours: 36\nmax_llm_calls: 60\nmin_sources_ok: 2\n"
                 "weights: {hn_points: 1.0}\nsources: {}\n")
    return str(p)


def test_execute_failure_leaves_data_files_byte_identical(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    (data / "feed.json").write_text('{"previous": true}')
    (data / "seen.json").write_text('{"x": 1}')
    code = execute(write_cfg(tmp_path), str(data), NOW, fetchers(hn=[cand("A")], reddit=RuntimeError("x")),
                   FakeSummarizer(), articles())
    assert code == 1
    assert (data / "feed.json").read_text() == '{"previous": true}'
    assert (data / "seen.json").read_text() == '{"x": 1}'


def test_execute_success_writes_valid_feed_and_seen(tmp_path):
    data = tmp_path / "data"
    code = execute(write_cfg(tmp_path), str(data), NOW,
                   fetchers(hn=[cand("Mistral releases Large 3")], rss=[cand("Another story", source="Lab")]),
                   FakeSummarizer(), articles())
    assert code == 0
    validate_feed(json.loads((data / "feed.json").read_text()))
    assert len(json.loads((data / "seen.json").read_text())) == 2


# ---- review fixes
def test_story_keeps_one_id_and_one_item_when_earliest_member_ages_out():
    older = cand("OpenAI releases GPT-6 with longer context", url="https://openai.example/gpt-6",
                 hours_ago=45, source="OpenAI", points=0)
    newer = cand("OpenAI releases GPT-6 with longer context window", url="https://techsite.example/gpt6",
                 hours_ago=10, points=900)
    s1, s2 = FakeSummarizer(), FakeSummarizer()
    cfg = make_cfg(source_bonus={"OpenAI": 4.0})
    first = run(cfg=cfg, fs=fetchers(a=[older, newer]), summ=s1)
    assert len(first.feed["items"]) == 1
    later = run(cfg=cfg, fs=fetchers(a=[older, newer]), summ=s2, seen=first.seen, now=NOW + timedelta(hours=20))
    assert s2.calls == []  # the first member is now outside the window; same story, not re-summarized
    assert [i["id"] for i in later.feed["items"]] == [i["id"] for i in first.feed["items"]]


def test_republished_candidate_score_decays_across_runs():
    def observed(now):  # like HF trending / GitHub: "published" is always the moment of observation
        return Candidate("Hugging Face", "org/new-model", "https://huggingface.co/org/new-model", now,
                         {"hn_points": 100.0}, text_hint=LONG)
    first = run(fs=fetchers(hf=[observed(NOW)]))
    later_now = NOW + timedelta(hours=40)  # > one half-life (36h)
    second = run(fs=fetchers(hf=[observed(later_now)]), seen=first.seen, now=later_now)
    assert second.feed["items"][0]["score"] < 0.6 * first.feed["items"][0]["score"]


# ---- thumbnails
def img_cfg(**over):
    return make_cfg(**{"max_image_fetches": 40, **over})


def test_new_item_gets_a_thumbnail_from_its_article():
    asked = []
    res = run(cfg=img_cfg(), fetch_article=articles(image="https://img.example/a.png"),
              fetch_image=lambda u: asked.append(u) or b"JPEGDATA")
    item = res.feed["items"][0]
    assert asked == ["https://img.example/a.png"]
    assert item["image"] == f"img/{item['id']}.jpg" and res.images == {item["id"]: b"JPEGDATA"}
    assert res.seen[item["id"]]["image"] == item["image"]
    validate_feed(res.feed)


def test_no_image_means_no_image_field_and_no_retry():
    calls = []
    res = run(cfg=img_cfg(), fetch_article=articles(image="https://img.example/a.png"),
              fetch_image=lambda u: calls.append(u))  # returns None: unusable image
    assert "image" not in res.feed["items"][0] and res.images == {}
    assert list(res.seen.values())[0]["image"] is None
    run(cfg=img_cfg(), seen=res.seen, fetch_article=articles(image="https://img.example/a.png"),
        fetch_image=lambda u: calls.append(u))
    assert len(calls) == 1  # a failed lookup is remembered; the article is not hit again


def test_excluded_story_never_downloads_an_image():
    calls = []
    run(cfg=img_cfg(), summ=FakeSummarizer(exclude=["Mistral releases Large 3"]),
        fetch_article=articles(image="https://img.example/a.png"), fetch_image=lambda u: calls.append(u))
    assert calls == []


def test_known_story_without_an_image_decision_is_backfilled():
    first = run()  # older run: seen entry has no "image" key
    assert "image" not in list(first.seen.values())[0]
    fetched = []
    res = run(cfg=img_cfg(), seen=first.seen, fetch_article=lambda url: fetched.append(url) or Article("", ["https://i/x.png"]),
              fetch_image=lambda u: b"JPEG")
    item = res.feed["items"][0]
    assert fetched == ["https://news.example/Mistral-releases-Large-3"] and item["image"].startswith("img/")


def test_image_downloads_per_run_are_capped():
    cs = [cand(f"Story number {n} about {w}", points=100 + n) for n, w in enumerate(["alpha", "bravo", "charlie"])]
    calls = []
    res = run(cfg=img_cfg(max_image_fetches=2), fs=fetchers(hn=cs), fetch_article=articles(image="https://i/x.png"),
              fetch_image=lambda u: calls.append(u) or b"J")
    assert len(calls) == 2 and len(res.feed["items"]) == 3


def test_execute_writes_thumbnails_and_removes_orphans(tmp_path):
    data = tmp_path / "data"
    (data / "img").mkdir(parents=True)
    (data / "img" / "deadbeef0000.jpg").write_bytes(b"old")
    code = execute(write_cfg(tmp_path), str(data), NOW, fetchers(hn=[cand("A story")], rss=[cand("B story", source="Lab")]),
                   FakeSummarizer(), articles(image="https://i/x.png"), fetch_image=lambda u: b"JPEG")
    assert code == 0
    feed = json.loads((data / "feed.json").read_text())
    names = sorted(p.name for p in (data / "img").iterdir())
    assert names == sorted(Path(i["image"]).name for i in feed["items"])
    assert all((data / i["image"]).read_bytes() == b"JPEG" for i in feed["items"])


def test_no_items_run_keeps_feed_but_saves_new_summaries(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    (data / "feed.json").write_text(json.dumps(run().feed))
    before = (data / "feed.json").read_text()
    code = execute(write_cfg(tmp_path), str(data), NOW + timedelta(days=5),
                   fetchers(hn=[cand("Mystery launch event", hours_ago=-119)], rss=[cand("Other thing", hours_ago=-119, source="Lab")]),
                   FakeSummarizer(exclude=["Mystery launch event", "Other thing"]), articles())
    assert code == 0 and (data / "feed.json").read_text() == before
    assert len(json.loads((data / "seen.json").read_text())) == 2  # the paid-for exclusions are not lost


def test_next_candidate_picture_is_tried_when_the_first_is_unusable():
    asked = []

    def fetch_image(u):
        asked.append(u)
        return b"JPEG" if u.endswith("good.png") else None
    res = run(cfg=img_cfg(), fetch_article=articles(image=["https://i/bad.png", "https://i/good.png", "https://i/never.png"]),
              fetch_image=fetch_image)
    assert asked == ["https://i/bad.png", "https://i/good.png"] and "image" in res.feed["items"][0]


# ---- relabeling existing entries
class FakeCategorizer:
    def __init__(self, answers, fail=()):
        self.answers, self.fail, self.calls = answers, set(fail), []

    def categorize(self, title, summary):
        self.calls.append(title)
        if title in self.fail:
            raise SummarizerAPIError("down")
        return self.answers.get(title)


def test_recategorize_updates_included_entries_and_keeps_old_label_on_failure():
    from collector.run import recategorize, relabel_feed
    seen = {
        "a": {"include": True, "category": "research_trend", "title": "Funding story", "summary": "s"},
        "b": {"include": True, "category": "research_trend", "title": "Broken one", "summary": "s"},
        "c": {"include": True, "category": "other", "title": "Unknown answer", "summary": "s"},
        "d": {"include": False, "category": "other", "title": "Excluded", "summary": ""},
    }
    cat = FakeCategorizer({"Funding story": "industry"}, fail=["Broken one"])
    out, changed = recategorize(seen, cat)
    assert out["a"]["category"] == "industry" and out["b"]["category"] == "research_trend"
    assert out["c"]["category"] == "other" and changed == 1
    assert "Excluded" not in cat.calls and seen["a"]["category"] == "research_trend"  # input untouched
    feed = {"generated_at": "x", "items": [{"id": "a", "category": "research_trend"}, {"id": "zz", "category": "other"}]}
    assert [i["category"] for i in relabel_feed(feed, out)["items"]] == ["industry", "other"]
