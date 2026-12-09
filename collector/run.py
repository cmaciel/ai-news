"""Pipeline orchestration and CLI: fetch -> cluster -> filter -> rank -> summarize -> publish."""
import argparse
import copy
import functools
import json
import os
import sys
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Callable

from .articles import Article
from .cluster import cluster_candidates
from .config import Config, load_config
from .feed import build_feed, validate_feed, write_feed, write_json_atomic
from .filters import is_howto
from .models import Candidate, Cluster
from .rank import score
from .summarize import MIN_TEXT_CHARS, SummarizerAPIError
from .urls import canonicalize_url

SEEN_RETENTION_DAYS = 14
_SIGNAL_LABELS = [("hn_points", "pts"), ("reddit_score", "upvotes"), ("gh_stars", "stars"), ("hf_likes", "likes")]


class PipelineFailed(Exception):
    """The run could not produce a trustworthy feed; the previous one must be kept."""


class NoItems(PipelineFailed):
    """Nothing publishable this run. The summaries paid for are still valid: they travel with the error."""

    def __init__(self, message: str, seen: dict, images: dict[str, bytes]):
        super().__init__(message)
        self.seen, self.images = seen, images


@dataclass
class Prepared:
    clusters: list[tuple[Cluster, float]]  # highest score first
    stats: dict[str, int]
    sources_ok: int
    sources_failed: list[str]


@dataclass
class PipelineResult:
    feed: dict
    seen: dict
    sources_ok: int
    sources_failed: list[str]
    llm_calls: int
    stats: dict[str, int] = field(default_factory=dict)
    images: dict[str, bytes] = field(default_factory=dict)  # new thumbnails this run, by story id


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse(s: str) -> datetime:
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def _signal_text(c: Candidate) -> str:
    for key, label in _SIGNAL_LABELS:
        if key in c.signals:
            return f"{int(c.signals[key])} {label}"
    return ""


def _sources(cluster: Cluster) -> list[dict]:
    out, seen = [], set()
    for c in cluster.candidates:
        entry = {"name": c.source, "url": c.discussion_url or c.url, "signal": _signal_text(c)}
        key = (entry["name"], entry["url"])
        if key not in seen:
            seen.add(key)
            out.append(entry)
    return out


def _member_urls(cluster: Cluster) -> set[str]:
    return {canonicalize_url(c.url) for c in cluster.candidates}


def _url_index(seen: dict) -> dict[str, str]:
    """canonical member URL -> seen id, so a story keeps its id when its earliest member ages out."""
    return {u: cid for cid, e in seen.items() for u in e.get("urls", [])}


def _match(cluster: Cluster, seen: dict, index: dict[str, str]) -> str | None:
    if cluster.id in seen:
        return cluster.id
    return next((index[u] for u in sorted(_member_urls(cluster)) if u in index), None)


def source_config(cfg: Config, name: str) -> dict:
    """Per-source settings; the global window applies unless the source sets its own."""
    return {"window_hours": cfg.window_hours, **cfg.sources[name]}


def prepare(cfg: Config, now: datetime, fetchers: dict[str, Callable[[], list[Candidate]]],
            seen: dict | None = None) -> Prepared:
    cands: list[Candidate] = []
    ok, failed = 0, []
    for name, fetch in fetchers.items():
        try:
            cands.extend(fetch())
            ok += 1
        except Exception as e:  # one broken source must never fail the run
            print(f"source {name} failed: {e}", file=sys.stderr)
            failed.append(name)
    if ok < cfg.min_sources_ok:
        raise PipelineFailed(f"only {ok} sources succeeded (need {cfg.min_sources_ok}); failed: {failed}")
    stats = {"candidates": len(cands)}
    cutoff = now - timedelta(hours=cfg.window_hours)
    cands = [c for c in cands if c.published >= cutoff]
    stats["in_window"] = len(cands)
    cands = [c for c in cands if not is_howto(c.title)]
    stats["after_howto_filter"] = len(cands)
    clusters = cluster_candidates(cands)
    stats["clusters"] = len(clusters)
    clusters = [c for c in clusters if not all(x.signal_only for x in c.candidates)]
    stats["after_signal_only"] = len(clusters)
    seen = seen or {}
    index = _url_index(seen)

    def scored_cluster(c: Cluster) -> tuple[Cluster, float]:
        # Sources that stamp "published = now" (HF trending, GitHub) must still age: decay from the first sighting.
        cid = _match(c, seen, index)
        origin = min(_parse(seen[cid]["first_seen"]), c.first_seen) if cid else None
        return c, score(c, cfg.weights, cfg.source_bonus, cfg.half_life_hours, now, first_seen=origin)

    scored = [scored_cluster(c) for c in clusters]
    scored = sorted((cs for cs in scored if cs[1] >= cfg.min_score), key=lambda cs: cs[1], reverse=True)
    stats["after_score_floor"] = len(scored)
    return Prepared(scored, stats, ok, failed)


def _best_text(cluster: Cluster, article: Article) -> str:
    text = article.text or ""
    if len(text.strip()) >= MIN_TEXT_CHARS:
        return text
    return max((c.text_hint for c in cluster.candidates), key=len, default="")


def run_pipeline(
    cfg: Config,
    now: datetime,
    fetchers: dict[str, Callable[[], list[Candidate]]],
    summarizer,
    fetch_article: Callable[[str], Article],
    seen: dict,
    prev_feed: dict | None,
    fetch_image: Callable[[str], bytes | None] | None = None,
) -> PipelineResult:
    prep = prepare(cfg, now, fetchers, seen)
    seen = copy.deepcopy(seen)
    index = _url_index(seen)
    llm_calls = api_failures = 0
    images: dict[str, bytes] = {}
    image_budget = [cfg.max_image_fetches if fetch_image else 0]

    def attempt_image(sid: str, entry: dict, image_urls: list[str]) -> None:
        """Record the picture decision in seen: first usable candidate wins. Out of budget before trying
        anything: leave it undecided so a later run retries."""
        tried = False
        for url in image_urls:
            if image_budget[0] <= 0:
                break
            image_budget[0] -= 1
            tried = True
            data = fetch_image(url)
            if data:
                images[sid] = data
                entry["image"] = f"img/{sid}.jpg"
                return
        if tried or not image_urls:
            entry["image"] = None

    for cluster, sc in prep.clusters:
        cid = _match(cluster, seen, index)
        if cid is not None:  # known story: refresh traction only, never re-summarize
            entry = seen[cid]
            urls = sorted(set(entry.get("urls", [])) | _member_urls(cluster))
            entry.update(score=sc, scored_at=_iso(now), last_seen=_iso(now), sources=_sources(cluster), urls=urls)
            index.update({u: cid for u in urls})
            if entry["include"] and "image" not in entry and image_budget[0] > 0:  # stories from before thumbnails
                attempt_image(cid, entry, fetch_article(entry["url"]).image_urls)
            continue
        if llm_calls >= cfg.max_llm_calls:
            continue
        article = fetch_article(cluster.url)
        text = _best_text(cluster, article)
        if len(text.strip()) < MIN_TEXT_CHARS:
            continue  # nothing reliable to summarize; retried on a later run
        llm_calls += 1
        try:
            summary = summarizer.summarize(cluster, text)
        except SummarizerAPIError as e:
            print(f"summarizer API error: {e}", file=sys.stderr)
            api_failures += 1
            continue
        if summary is None:
            continue
        seen[cluster.id] = {
            "include": summary.include, "category": summary.category, "title": summary.title,
            "summary": summary.summary, "reason_excluded": summary.reason_excluded, "url": cluster.url,
            "first_seen": _iso(cluster.first_seen), "last_seen": _iso(now), "scored_at": _iso(now),
            "score": sc, "sources": _sources(cluster), "urls": sorted(_member_urls(cluster)),
        }
        if summary.include and fetch_image:
            attempt_image(cluster.id, seen[cluster.id], article.image_urls)
        index.update({u: cluster.id for u in seen[cluster.id]["urls"]})
    if llm_calls and api_failures == llm_calls:
        raise PipelineFailed("every LLM call failed; keeping the previous feed")

    prune_before = now - timedelta(days=SEEN_RETENTION_DAYS)
    seen = {k: v for k, v in seen.items() if _parse(v["last_seen"]) >= prune_before}

    window_start = now - timedelta(hours=cfg.window_hours)
    items = []
    for cid, e in seen.items():
        if not e["include"] or _parse(e["last_seen"]) < window_start:
            continue
        idle_hours = (now - _parse(e["scored_at"])).total_seconds() / 3600
        item = {
            "id": cid, "title": e["title"], "summary": e["summary"], "category": e["category"],
            "url": e["url"], "sources": e["sources"], "first_seen": e["first_seen"],
            "score": round(e["score"] * 0.5 ** (idle_hours / cfg.half_life_hours), 4),
        }
        if e.get("image"):
            item["image"] = e["image"]
        items.append(item)
    items = sorted(items, key=lambda i: i["score"], reverse=True)[: cfg.feed_size]
    if not items and prev_feed and prev_feed.get("items"):
        raise NoItems("run produced no items; keeping the previous feed", seen, images)
    feed = build_feed(items, now)
    validate_feed(feed)
    return PipelineResult(feed, seen, prep.sources_ok, prep.sources_failed, llm_calls, prep.stats, images)


def _load_json(path: str):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def recategorize(seen: dict, categorizer) -> tuple[dict, int]:
    """New copy of seen with included entries re-labeled from their title and summary. An entry whose
    lookup fails or comes back unusable keeps its old label. Returns (seen, number of labels changed)."""
    seen = copy.deepcopy(seen)
    changed = 0
    for e in seen.values():
        if not e.get("include"):
            continue
        try:
            category = categorizer.categorize(e["title"], e["summary"])
        except SummarizerAPIError as err:
            print(f"categorize failed: {err}", file=sys.stderr)
            continue
        if category and category != e["category"]:
            e["category"] = category
            changed += 1
    return seen, changed


def relabel_feed(feed: dict, seen: dict) -> dict:
    """Copy of feed whose items carry the category currently stored in seen."""
    feed = copy.deepcopy(feed)
    for item in feed["items"]:
        if item["id"] in seen:
            item["category"] = seen[item["id"]]["category"]
    return feed


def _write_images(data_dir: str, seen: dict, images: dict[str, bytes]) -> None:
    """Write new thumbnails, then delete any file no story in seen refers to any more."""
    img_dir = os.path.join(data_dir, "img")
    os.makedirs(img_dir, exist_ok=True)
    for sid, data in images.items():
        tmp = os.path.join(img_dir, f"{sid}.jpg.tmp")
        with open(tmp, "wb") as f:
            f.write(data)
        os.replace(tmp, os.path.join(img_dir, f"{sid}.jpg"))
    wanted = {os.path.basename(e["image"]) for e in seen.values() if e.get("image")}
    for name in os.listdir(img_dir):
        if name not in wanted:
            os.unlink(os.path.join(img_dir, name))


def execute(cfg_path: str, data_dir: str, now: datetime, fetchers, summarizer, fetch_article,
            fetch_image=None) -> int:
    cfg = load_config(cfg_path)
    seen = _load_json(os.path.join(data_dir, "seen.json")) or {}
    prev = _load_json(os.path.join(data_dir, "feed.json"))
    try:
        res = run_pipeline(cfg, now, fetchers, summarizer, fetch_article, seen, prev, fetch_image=fetch_image)
    except NoItems as e:  # keep the live feed, but not at the price of re-paying for the summaries
        _write_images(data_dir, e.seen, e.images)
        write_json_atomic(os.path.join(data_dir, "seen.json"), e.seen)
        print(f"::warning::{e}", file=sys.stderr)
        return 0
    except PipelineFailed as e:
        print(f"PIPELINE FAILED: {e}", file=sys.stderr)
        return 1
    _write_images(data_dir, res.seen, res.images)
    write_feed(os.path.join(data_dir, "feed.json"), res.feed)
    write_json_atomic(os.path.join(data_dir, "seen.json"), res.seen)
    print(f"published {len(res.feed['items'])} items; sources ok={res.sources_ok} "
          f"failed={res.sources_failed}; llm_calls={res.llm_calls}; stages={res.stats}")
    return 0


def _recategorize_files(data_dir: str) -> int:
    if not os.environ.get("ANTHROPIC_API_KEY"):
        print("ANTHROPIC_API_KEY is not set.", file=sys.stderr)
        return 2
    import anthropic

    from .summarize import Summarizer

    seen = _load_json(os.path.join(data_dir, "seen.json")) or {}
    feed = _load_json(os.path.join(data_dir, "feed.json"))
    seen, changed = recategorize(seen, Summarizer(anthropic.Anthropic(timeout=60.0, max_retries=2)))
    write_json_atomic(os.path.join(data_dir, "seen.json"), seen)
    if feed:
        write_feed(os.path.join(data_dir, "feed.json"), relabel_feed(feed, seen))
    print(f"relabeled {changed} entries")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Collect and summarize AI news")
    ap.add_argument("--config", default="collector/sources.yaml")
    ap.add_argument("--data", default="data")
    ap.add_argument("--recategorize", action="store_true",
                    help="re-label stored summaries with the current categories (needs the API key); no fetching")
    ap.add_argument("--dry-run", action="store_true", help="fetch and rank only: no LLM, writes nothing")
    args = ap.parse_args(argv)

    from .articles import fetch_article, fetch_thumbnail
    from .http import HttpClient
    from .sources import ALL

    if args.recategorize:
        return _recategorize_files(args.data)

    cfg = load_config(args.config)
    now = datetime.now(timezone.utc)
    http = HttpClient()
    fetchers = {name: functools.partial(fn, source_config(cfg, name), http, now)
                for name, fn in ALL.items() if name in cfg.sources}

    if args.dry_run:
        try:
            prep = prepare(cfg, now, fetchers, _load_json(os.path.join(args.data, 'seen.json')) or {})
        except PipelineFailed as e:
            print(f"PIPELINE FAILED: {e}", file=sys.stderr)
            return 1
        print(f"sources ok={prep.sources_ok} failed={prep.sources_failed}\nstages={prep.stats}")
        for cluster, sc in prep.clusters[:25]:
            print(f"{sc:6.2f}  {', '.join(cluster.source_names):<30.30}  {cluster.title[:90]}")
        return 0

    if not os.environ.get("ANTHROPIC_API_KEY"):
        print("ANTHROPIC_API_KEY is not set; use --dry-run to run without the LLM.", file=sys.stderr)
        return 2
    import anthropic

    from .summarize import Summarizer

    summarizer = Summarizer(anthropic.Anthropic(timeout=60.0, max_retries=2))
    return execute(args.config, args.data, now, fetchers, summarizer, functools.partial(fetch_article, http=http),
                   functools.partial(fetch_thumbnail, http=http))


if __name__ == "__main__":
    sys.exit(main())
