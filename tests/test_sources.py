import json
import threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from collector.config import Config
from collector.http import FetchError, HttpClient
from collector.sources import ALL, arxiv, github, hackernews, huggingface, reddit, rss
from collector.sources.base import collect

FIX = Path(__file__).parent / "fixtures"
NOW = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)


def jfix(name):
    return json.loads((FIX / name).read_text())


class FakeHttp:
    """Routes keyed on URL only; a value that is an Exception is raised."""

    def __init__(self, routes):
        self.routes = routes
        self.calls = []

    def _get(self, url, params=None, headers=None):
        self.calls.append((url, params))
        v = self.routes.get(url)
        if v is None:
            raise FetchError(f"no route {url}")
        if isinstance(v, Exception):
            raise v
        return v

    get_json = _get
    get_text = _get


# ---- Hacker News
def test_hackernews_parses_fixture():
    http = FakeHttp({"https://hn.algolia.com/api/v1/search_by_date": jfix("hn.json")})
    cands = hackernews.fetch({"queries": ["llm"], "min_points": 20}, http, NOW)
    assert [c.title for c in cands] == [
        "Mistral releases Large 3 under Apache 2.0",
        "Ask HN: What inference stack are you running?",
    ]  # untitled dropped, duplicate objectID dropped
    first = cands[0]
    assert first.source == "Hacker News" and first.url == "https://mistral.ai/news/large-3?utm_source=hn"
    assert first.signals == {"hn_points": 412, "hn_comments": 150}
    assert first.discussion_url == "https://news.ycombinator.com/item?id=101"
    assert cands[1].url == "https://news.ycombinator.com/item?id=102"  # self-post


# ---- Reddit
def test_reddit_parses_fixture_and_applies_min_score():
    http = FakeHttp({"https://www.reddit.com/r/LocalLLaMA/top.json": jfix("reddit.json")})
    cands = reddit.fetch({"subreddits": ["LocalLLaMA"], "min_score": 50}, http, NOW)
    assert [c.title for c in cands] == ["Qwen 4 weights are up", "Discussion: is KV cache quantization worth it?"]
    assert cands[0].signals == {"reddit_score": 1200, "reddit_comments": 340}
    assert cands[0].url == "https://huggingface.co/Qwen/Qwen4"
    assert cands[0].discussion_url == "https://www.reddit.com/r/LocalLLaMA/comments/abc/qwen_4/"
    assert cands[1].text_hint.startswith("I benchmarked")


def test_reddit_one_subreddit_failing_keeps_others():
    http = FakeHttp({
        "https://www.reddit.com/r/LocalLLaMA/top.json": jfix("reddit.json"),
        "https://www.reddit.com/r/MachineLearning/top.json": FetchError("429"),
    })
    cands = reddit.fetch({"subreddits": ["LocalLLaMA", "MachineLearning"], "min_score": 50}, http, NOW)
    assert len(cands) == 2


# ---- Hugging Face
def test_huggingface_parses_models_and_papers():
    http = FakeHttp({
        "https://huggingface.co/api/models": jfix("hf_models.json"),
        "https://huggingface.co/api/daily_papers": jfix("hf_papers.json"),
    })
    cands = huggingface.fetch({"models_limit": 50}, http, NOW)
    by_url = {c.url: c for c in cands}
    assert set(by_url) == {"https://huggingface.co/Qwen/Qwen4", "https://arxiv.org/abs/2512.01234"}
    m = by_url["https://huggingface.co/Qwen/Qwen4"]
    assert m.signals == {"hf_likes": 850, "hf_downloads": 120000} and m.published == NOW
    assert m.text_hint == ""  # a tag list is not article text and must never be summarized as one
    # quantized / finetune / adapter / merge / gguf derivatives are dropped; only original releases remain
    assert not any("Qwen4-" in u or "plain-gguf" in u for u in by_url)
    assert by_url["https://arxiv.org/abs/2512.01234"].signals == {"hf_likes": 77}


# ---- GitHub
def test_github_parses_fixture(monkeypatch):
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    http = FakeHttp({"https://api.github.com/search/repositories": jfix("github.json")})
    cands = github.fetch({"topics": ["llm"], "created_within_days": 14, "min_stars": 100}, http, NOW)
    assert [c.url for c in cands] == ["https://github.com/acme/fastinfer"]
    assert cands[0].signals == {"gh_stars": 2300} and cands[0].text_hint == "Fast LLM inference engine"
    assert "Authorization" not in (http.calls[0][1] or {})


def test_github_sends_token_when_present(monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "t0ken")
    seen = {}

    class Spy(FakeHttp):
        def _get(self, url, params=None, headers=None):
            seen["headers"] = headers
            return super()._get(url, params, headers)

        get_json = _get

    http = Spy({"https://api.github.com/search/repositories": jfix("github.json")})
    github.fetch({"topics": ["llm"], "created_within_days": 14, "min_stars": 100}, http, NOW)
    assert seen["headers"]["Authorization"] == "Bearer t0ken"


# ---- arXiv
def test_arxiv_parses_fixture_signal_only():
    http = FakeHttp({"https://export.arxiv.org/api/query": (FIX / "arxiv.xml").read_text()})
    cands = arxiv.fetch({"categories": ["cs.LG"], "max_results": 100}, http, NOW)
    assert len(cands) == 1  # entry without title dropped
    assert cands[0].signal_only is True and cands[0].url == "http://arxiv.org/abs/2512.01234v1"


# ---- RSS
def test_rss_parses_fixture():
    http = FakeHttp({"https://lab.example/feed": (FIX / "rss.xml").read_text()})
    cands = rss.fetch({"feeds": [{"name": "Lab", "url": "https://lab.example/feed"}]}, http, NOW)
    assert [c.title for c in cands] == ["Introducing Model X", "No date entry"]  # linkless dropped
    assert cands[0].source == "Lab" and cands[0].text_hint == "Model X is a new reasoning model."
    assert cands[0].published == datetime(2026, 12, 7, 15, 0, tzinfo=timezone.utc)
    assert cands[1].published == NOW  # undated entries are treated as seen now


# ---- shared failure behavior
@pytest.mark.parametrize("name,cfg,url,payload", [
    ("hackernews", {"queries": ["llm"], "min_points": 1}, "https://hn.algolia.com/api/v1/search_by_date", {"oops": 1}),
    ("reddit", {"subreddits": ["LocalLLaMA"], "min_score": 1}, "https://www.reddit.com/r/LocalLLaMA/top.json", ["not", "a", "dict"]),
    ("github", {"topics": ["llm"], "created_within_days": 14, "min_stars": 1}, "https://api.github.com/search/repositories", {"oops": 1}),
])
def test_bad_payload_raises_fetcherror(name, cfg, url, payload):
    with pytest.raises(FetchError):
        ALL[name](cfg, FakeHttp({url: payload}), NOW)


def test_rss_all_feeds_failing_raises():
    cfg = {"feeds": [{"name": "A", "url": "https://a.example/f"}, {"name": "B", "url": "https://b.example/f"}]}
    with pytest.raises(FetchError):
        rss.fetch(cfg, FakeHttp({}), NOW)


def test_collect_partial_failure_ok_total_failure_raises():
    def ok():
        return [1]

    def bad():
        raise FetchError("x")

    assert collect([ok, bad]) == [1]
    with pytest.raises(FetchError):
        collect([bad, bad])


def test_all_registry_names():
    assert set(ALL) == {"hackernews", "reddit", "huggingface", "github", "arxiv", "rss"}


# ---- HttpClient
class _Handler(BaseHTTPRequestHandler):
    hits = 0

    def do_GET(self):
        type(self).hits += 1
        path = self.path
        if path.startswith("/flaky") and type(self).hits == 1:
            self.send_response(500)
            self.end_headers()
        elif path.startswith("/down"):
            self.send_response(500)
            self.end_headers()
        elif path.startswith("/big"):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"x" * 50_000)
        elif path.startswith("/badjson"):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"<html>not json")
        else:
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"ok": true}')

    def log_message(self, *a):
        pass


@pytest.fixture
def server():
    _Handler.hits = 0
    srv = HTTPServer(("127.0.0.1", 0), _Handler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()


def test_http_retries_once_then_succeeds(server):
    assert HttpClient(retry_delay=0).get_json(server + "/flaky") == {"ok": True}
    assert _Handler.hits == 2


def test_http_failure_raises_fetcherror(server):
    with pytest.raises(FetchError):
        HttpClient(retry_delay=0).get_json(server + "/down")
    assert _Handler.hits == 2  # exactly one retry


def test_http_invalid_json_raises_fetcherror(server):
    with pytest.raises(FetchError):
        HttpClient(retry_delay=0).get_json(server + "/badjson")


def test_http_sends_generic_user_agent(server):
    assert HttpClient(retry_delay=0).user_agent == "ai-news-digest/0.1"


def test_http_get_text_is_capped(server):
    big = HttpClient(retry_delay=0, max_text_bytes=1000).get_text(server + "/big")
    assert 0 < len(big) <= 1000


def test_http_get_bytes_over_cap_raises(server):
    with pytest.raises(FetchError):
        HttpClient(retry_delay=0).get_bytes(server + "/big", max_bytes=1000)
    assert HttpClient(retry_delay=0).get_bytes(server + "/big", max_bytes=10_000_000).startswith(b"x")


def test_source_config_inherits_global_window():
    from collector.run import source_config
    cfg = Config(min_score=1, half_life_hours=36, max_llm_calls=1, min_sources_ok=1, weights={},
                 sources={"hackernews": {"queries": ["a"]}, "arxiv": {"window_hours": 6}}, window_hours=24)
    assert source_config(cfg, "hackernews") == {"queries": ["a"], "window_hours": 24}
    assert source_config(cfg, "arxiv")["window_hours"] == 6
