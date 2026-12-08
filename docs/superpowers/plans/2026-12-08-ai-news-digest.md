# AI News Digest Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A GitHub-hosted pipeline that collects AI news 3x/day, clusters and ranks it by traction, summarizes it with Claude Haiku 5.5, and serves it as an installable PWA for Android.

**Architecture:** A Python package (`collector/`) runs fetch → normalize → cluster → pre-filter → rank → classify/summarize → publish. It writes `data/feed.json` and `data/seen.json`. A scheduled GitHub Actions workflow runs it, commits the data, and deploys `site/` plus `feed.json` to GitHub Pages. The reader is a framework-free static PWA.

**Tech Stack:** Python (requests, feedparser, pyyaml, anthropic, trafilatura, pytest), plain HTML/CSS/JS (tests via `node --test`), GitHub Actions + Pages.

**Spec:** `docs/superpowers/specs/2026-12-08-ai-news-digest-design.md`

## Global Constraints

- Hosting: GitHub Actions (collector, cron) and GitHub Pages (reader), free tier only. Pages site is public.
- The Anthropic API key exists only as a GitHub repo secret (`ANTHROPIC_API_KEY`) and, for local testing, in the environment. Never committed, never logged, never read from `~/AI/anthropic.key` without the owner's explicit OK.
- Classifier/summarizer model: `claude-haiku-5-5`. Consult the `claude-api` skill before writing the Anthropic call.
- Summaries use only fetched article text; if there is no text, the item is skipped, never invented.
- Every item link is the original article URL, not an aggregator thread, unless no article exists.
- Feed: top ~40 items, 48-hour candidate window, one paragraph of 60 to 100 words per summary, titles under ~90 characters.
- Categories: `model_release | architecture | optimization | deployment | research_trend | other`.
- Reader: no framework, no build step, relative asset paths (Pages serves under `/<repo>/`), mobile-first, dark mode follows system, service worker caches shell and last `feed.json`.
- One failing source never fails a run. If fewer than `min_sources_ok` sources succeed, or the API fails run-wide, keep the previous feed and exit non-zero. Hard cap `max_llm_calls` per run.
- HTTP User-Agent is the generic `ai-news-digest/0.1`; no personal details in any request.
- Commit messages end with `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`.

## Review Focus

1. A source returns malformed JSON, an empty body, HTTP 429, or times out: it is skipped and the run continues (Task 6, Task 9).
2. The same story arrives from HN and Reddit with URL variants (`utm_*`, trailing slash, `http`/`https`, `www.`, arXiv `pdf`/`abs`/`vN`): it must become one cluster (Task 1, Task 3).
3. An article that cannot be fetched or has empty/boilerplate text: no summary is generated and the item is skipped (Task 7).
4. Claude returns invalid JSON, a missing field, or an unknown category: that cluster is skipped, with no crash and no partial item (Task 7).
5. Reader opens with an empty `items` list, or offline with no cached feed: it shows a clear message, not a blank page (Task 10).

---

### Task 1: Project scaffold, models, URL canonicalization

**Files:**
- Create: `pyproject.toml`, `.gitignore`, `collector/__init__.py`, `collector/models.py`, `collector/urls.py`, `tests/test_urls.py`

**Interfaces:**
- Produces:
  - `models.Candidate` dataclass: `source: str`, `title: str`, `url: str`, `published: datetime` (tz-aware UTC), `signals: dict[str, float]` (keys: `hn_points, hn_comments, reddit_score, reddit_comments, gh_stars, hf_likes, hf_downloads`), `discussion_url: str | None = None`, `text_hint: str = ""`, `signal_only: bool = False`.
  - `models.Cluster` dataclass: `id: str`, `candidates: list[Candidate]`; properties `url` (canonical URL of the primary candidate, i.e. the earliest non-`signal_only` one), `title` (primary's title), `signals` (per-key sum across candidates), `source_names` (distinct, ordered), `first_seen` (earliest `published`).
  - `urls.canonicalize_url(url: str) -> str`

- [ ] **Step 1:** `git init`, create a venv at `.venv`, write `pyproject.toml` (deps listed in Tech Stack; pytest as dev dep; `testpaths = ["tests"]`), `.gitignore` (`.venv`, `__pycache__`, `*.key`, `.env`), and install with `pip install -e '.[dev]'`.
- [ ] **Step 2: Write failing tests in `tests/test_urls.py`:**
  - `test_strips_tracking_params`: `https://example.com/a?utm_source=x&id=3&fbclid=z` → `https://example.com/a?id=3`
  - `test_normalizes_scheme_www_slash_fragment`: `http://www.Example.com/a/#top` → `https://example.com/a`
  - `test_arxiv_variants_collapse`: `https://arxiv.org/pdf/2512.01234v2.pdf`, `https://arxiv.org/abs/2512.01234v1`, `https://arxiv.org/abs/2512.01234` all → `https://arxiv.org/abs/2512.01234`
  - `test_sorts_remaining_query_params`: `?b=2&a=1` → `?a=1&b=2`
- [ ] **Step 3:** Run `pytest tests/test_urls.py -v`; expect FAIL (module missing).
- [ ] **Step 4:** Implement `canonicalize_url` and the models. Use `urllib.parse`; tracking params are `utm_*`, `fbclid`, `gclid`, `ref`, `ref_src`.
- [ ] **Step 5:** Run the tests; expect PASS.
- [ ] **Step 6:** Commit `chore: scaffold project, models, url canonicalization`.

### Task 2: How-to pre-filter

**Files:**
- Create: `collector/filters.py`, `tests/test_filters.py`

**Interfaces:**
- Produces: `filters.is_howto(title: str) -> bool`

- [ ] **Step 1: Write failing tests:** `test_howto_titles_rejected` (parametrized: "How to fine-tune Llama 4 on your laptop", "A step-by-step guide to RAG", "10 ways to speed up inference", "Transformers cheat sheet", "Tutorial: quantization with bitsandbytes"); `test_news_titles_kept` (parametrized: "Mistral releases Large 3 under Apache 2.0", "New sparse attention cuts KV cache 4x", "How Llama 4 was trained" is **kept**, since a lab's report on how a model was built is news, not a how-to; this pins the patterns to imperative "how to" only).
- [ ] **Step 2:** Run; expect FAIL.
- [ ] **Step 3:** Implement with a case-insensitive regex list (`\bhow to\b`, `\btutorial\b`, `step[- ]by[- ]step`, `\bguide to\b`, `^\d+ (ways|tips|tricks)`, `cheat ?sheet`, `\bfor beginners\b`).
- [ ] **Step 4:** Run; expect PASS. **Step 5:** Commit `feat: how-to title filter`.

### Task 3: Clustering

**Files:**
- Create: `collector/cluster.py`, `tests/test_cluster.py`

**Interfaces:**
- Consumes: `Candidate`, `Cluster`, `canonicalize_url`
- Produces: `cluster.cluster_candidates(cands: list[Candidate], title_threshold: float = 0.85) -> list[Cluster]`. Cluster `id` is `sha1(canonical primary url)[:12]`, stable across runs.

- [ ] **Step 1: Write failing tests:** `test_same_canonical_url_merges` (HN item and Reddit item with URL variants from Review Focus #2 → 1 cluster, `source_names == ["Hacker News", "Reddit"]`, signals summed); `test_similar_titles_merge` (two different outlets, titles differ by punctuation/case/one word, different URLs → 1 cluster); `test_different_stories_stay_separate`; `test_cluster_id_stable_across_runs`; `test_signal_only_never_primary` (arXiv `signal_only` candidate plus an HN one → primary URL is HN's article).
- [ ] **Step 2:** Run; expect FAIL.
- [ ] **Step 3:** Implement. Union by canonical URL first, then merge by title similarity (lowercased, punctuation stripped, `difflib.SequenceMatcher.ratio() >= title_threshold`). Quadratic is fine at this volume.
- [ ] **Step 4:** Run; expect PASS. **Step 5:** Commit `feat: candidate clustering`.

### Task 4: Ranking

**Files:**
- Create: `collector/rank.py`, `tests/test_rank.py`

**Interfaces:**
- Consumes: `Cluster`
- Produces: `rank.score(cluster: Cluster, weights: dict[str, float], source_bonus: dict[str, float], half_life_hours: float, now: datetime) -> float`

Formula: `(Σ weights[k]·ln(1+signals[k]) + 0.5·(len(source_names)−1) + max(source_bonus.get(name, 0) for name in source_names)) · 0.5^(age_hours/half_life_hours)`, where age is measured from `first_seen`. Official lab RSS sources get a `source_bonus` so releases with no social signal still pass the floor.

- [ ] **Step 1: Write failing tests:** `test_more_signal_scores_higher`; `test_multi_source_bonus`; `test_older_decays` (same cluster, 1 half-life older → score halves); `test_source_bonus_lets_lab_post_pass_floor`; `test_empty_signals_scores_zero_without_bonus`.
- [ ] **Step 2:** Run; expect FAIL. **Step 3:** Implement. **Step 4:** Run; expect PASS. **Step 5:** Commit `feat: traction ranking`.

### Task 5: Config and feed module

**Files:**
- Create: `collector/config.py`, `collector/sources.yaml`, `collector/feed.py`, `tests/test_config.py`, `tests/test_feed.py`

**Interfaces:**
- Produces:
  - `config.load_config(path: str) -> Config` (dataclass: `window_hours: int = 48`, `feed_size: int = 40`, `min_score: float`, `half_life_hours: float`, `max_llm_calls: int`, `min_sources_ok: int`, `weights: dict[str, float]`, `source_bonus: dict[str, float]`, `sources: dict[str, dict]`). Raises `ValueError` on missing required keys.
  - `feed.build_feed(items: list[dict], now: datetime) -> dict` (sorted by `score` desc, truncated by caller)
  - `feed.validate_feed(d: dict) -> None` (raises `ValueError`; checks the schema in the spec: `generated_at`, and per item `id, title, summary, category, url, sources[{name,url,signal}], score, first_seen`, with category in the allowed set)
  - `feed.write_feed(path: str, d: dict) -> None` (validates first, writes atomically via temp file + rename)

- [ ] **Step 1: Write failing tests:** `test_load_config_defaults_and_overrides`; `test_missing_key_raises`; `test_validate_accepts_spec_example`; `test_validate_rejects_bad_category`; `test_validate_rejects_missing_url`; `test_write_feed_does_not_touch_file_on_invalid` (existing file unchanged after a `ValueError`).
- [ ] **Step 2:** Run; expect FAIL.
- [ ] **Step 3:** Implement. `sources.yaml` holds all tunables with the spec's initial values (48, 40, weights, bonus for the lab RSS feeds) and the per-source lists (subreddits `LocalLLaMA`, `MachineLearning`; HN keyword queries; RSS feed URLs per the spec's lab list, with a `# verify` comment per URL until Task 6 confirms it).
- [ ] **Step 4:** Run; expect PASS. **Step 5:** Commit `feat: config and feed schema`.

### Task 6: Source fetchers

**Files:**
- Create: `collector/http.py`, `collector/sources/__init__.py`, `collector/sources/{hackernews,reddit,huggingface,github,arxiv,rss}.py`, `tests/fixtures/*.json|xml`, `tests/test_sources.py`

**Interfaces:**
- Produces:
  - `http.HttpClient` with `get_json(url: str, params: dict | None = None, headers: dict | None = None) -> Any` and `get_text(url: str) -> str`; timeout 15s, one retry, generic UA; raises `http.FetchError` on any failure.
  - Each source module exposes `fetch(cfg: dict, http: HttpClient, now: datetime) -> list[Candidate]`.
  - `sources.ALL: dict[str, Callable]` mapping source name → `fetch`.

Per-source notes (the implementer writes the bodies):
- **hackernews:** Algolia `search_by_date` per keyword query, `numericFilters` for the window; points/comments → `hn_points`/`hn_comments`; `discussion_url` is the HN item page; self-posts use the HN URL as `url`.
- **reddit:** `https://www.reddit.com/r/<sub>/top.json?t=day`; `reddit_score`/`reddit_comments`. Reddit may block GitHub-hosted runner IPs. A 403/429 is a normal `FetchError` (skipped). Check the first real Actions run and report to the owner.
- **huggingface:** `https://huggingface.co/api/models?sort=trendingScore&limit=50` → `hf_likes`/`hf_downloads`, `url` is the model page; also `https://huggingface.co/api/daily_papers` → `hf_likes`, `url` is the arXiv abs URL.
- **github:** search API for repos created in the last 14 days with AI topics (`llm`, `inference`, `quantization`, …) sorted by stars → `gh_stars`. **Deviation from spec:** the search API has no 48-hour star gain, so recently created, high-star repos approximate star velocity. Send `GITHUB_TOKEN` from the environment if present.
- **arxiv:** Atom API for cs.LG, cs.CL, cs.AI, newest first; every candidate has `signal_only=True`.
- **rss:** one generic fetcher over the feed list in config using `feedparser.parse(http.get_text(url))`; `text_hint` is the entry summary; no signals (these sources rely on `source_bonus`).

- [ ] **Step 1: Write failing tests** with canned fixtures and a `FakeHttp` that returns fixture data per URL: for each source, `test_<source>_parses_fixture` asserts candidate count, one candidate's title/url/signals; `test_<source>_skips_malformed_entries` (entry missing title/url is dropped, others kept); `test_http_failure_raises_fetcherror` for the client (use a local `http.server` thread returning 500, then 200 on retry, to pin the retry).
- [ ] **Step 2:** Run; expect FAIL. **Step 3:** Implement. **Step 4:** Run; expect PASS.
- [ ] **Step 5:** Live smoke: `python -c` calling each `fetch` once with the real client; print counts. Fix or drop any RSS URL in `sources.yaml` that fails, and remove its `# verify` comment once it works.
- [ ] **Step 6:** Commit `feat: source fetchers`.

### Task 7: Article text and summarizer

**Files:**
- Create: `collector/articles.py`, `collector/summarize.py`, `tests/test_summarize.py`

**Interfaces:**
- Consumes: `Cluster`
- Produces:
  - `articles.fetch_text(url: str, http: HttpClient, max_chars: int = 6000) -> str` (trafilatura extraction; returns `""` on any failure)
  - `summarize.Summary` dataclass: `include: bool`, `category: str`, `title: str`, `summary: str`, `reason_excluded: str | None`
  - `summarize.Summarizer(client, model: str = "claude-haiku-5-5")` with `.summarize(cluster: Cluster, article_text: str) -> Summary | None`. Returns `None` when `article_text` is empty/whitespace (no model call), or when the response is invalid.

- [ ] **Step 1: Write failing tests with a stub `client`** (records calls, returns canned tool-use output): `test_empty_text_returns_none_without_call`; `test_valid_response_parsed`; `test_invalid_json_returns_none`; `test_missing_field_returns_none`; `test_unknown_category_returns_none`; `test_summary_word_count_outside_40_to_140_returns_none` (guard against runaway output; the 60 to 100 target lives in the prompt); `test_prompt_contains_exclusion_rules` (asserts the system prompt mentions tutorials/how-tos/marketing/opinion and "use only the provided text").
- [ ] **Step 2:** Run; expect FAIL.
- [ ] **Step 3:** Implement using forced tool use for structured output. Read the `claude-api` skill first for current SDK usage and the Haiku 5.5 parameters.
- [ ] **Step 4:** Run; expect PASS. **Step 5:** Commit `feat: article text and summarizer`.

### Task 8: Pipeline orchestration and CLI

**Files:**
- Create: `collector/run.py`, `tests/test_run.py`

**Interfaces:**
- Consumes: everything above.
- Produces:
  - `run.run_pipeline(cfg: Config, now: datetime, fetchers: dict[str, Callable[[], list[Candidate]]], summarizer: Summarizer, fetch_text: Callable[[str], str], seen: dict, prev_feed: dict | None) -> PipelineResult` where `PipelineResult` has `feed: dict`, `seen: dict`, `sources_ok: int`, `sources_failed: list[str]`, `llm_calls: int`.
  - CLI: `python -m collector.run --config collector/sources.yaml --data data [--dry-run]`. Exit 0 on a published feed, 1 when keeping the previous one.

Behavior: run fetchers (a `FetchError`/any exception marks the source failed); apply `window_hours`; drop `is_howto` titles; cluster; drop clusters whose candidates are all `signal_only`; score; drop below `min_score`; for each remaining cluster not in `seen`, fetch text (fall back to the first candidate's `text_hint`) and summarize, up to `max_llm_calls` (highest score first). Store results, including `include=false` ones, in `seen[id]`; for known clusters refresh only the score and sources. Build the feed from included items, top `feed_size`. Prune `seen` entries older than 14 days. If `sources_ok < min_sources_ok`, or at least one cluster needed summarizing and every call failed, raise `PipelineFailed` (CLI keeps old files, exits 1).

- [ ] **Step 1: Write failing tests with fake fetchers/summarizer:** `test_end_to_end_builds_valid_feed`; `test_failed_source_is_skipped_and_reported`; `test_too_few_sources_keeps_previous_feed` (data files byte-identical after); `test_all_llm_calls_fail_keeps_previous_feed`; `test_seen_cluster_not_resummarized` (summarizer call count 0 on second run); `test_excluded_cluster_not_reclassified`; `test_llm_call_cap_respected`; `test_howto_never_reaches_summarizer`; `test_signal_only_cluster_dropped`; `test_empty_text_item_skipped_not_published`.
- [ ] **Step 2:** Run; expect FAIL. **Step 3:** Implement `run_pipeline` and the CLI wiring (real `HttpClient`, `anthropic.Anthropic()` reading the key from the environment; refuse to start with a clear message if the key is absent and not `--dry-run`; `--dry-run` uses no LLM and writes nothing).
- [ ] **Step 4:** Run; expect PASS. **Step 5:** Commit `feat: pipeline orchestration and CLI`.

### Task 9: Local end-to-end run and tuning

**Files:**
- Modify: `collector/sources.yaml` (weights, floor, how-to patterns in `filters.py` if needed)

- [ ] **Step 1:** `python -m collector.run --dry-run` against live sources. Review how many candidates/clusters survive each stage (print stage counts). Tune `min_score` so the post-floor volume is ~60 to 100 clusters.
- [ ] **Step 2:** **Ask the owner for permission to use the Anthropic key**, then run one real pass with `ANTHROPIC_API_KEY` set in the environment for that command only. Read the resulting `data/feed.json`: check for how-tos that slipped through, duplicates, bad titles, and links that go to aggregator threads. Adjust weights, patterns or prompt, and repeat until the top 15 read as signal. Report the API cost of the run.
- [ ] **Step 3:** Commit `tune: ranking and filter settings from live run`.

### Task 10: PWA reader

**Files:**
- Create: `site/index.html`, `site/app.js`, `site/lib.js`, `site/style.css`, `site/manifest.webmanifest`, `site/sw.js`, `site/icons/icon-192.png`, `site/icons/icon-512.png`, `site/test/lib.test.js`

**Interfaces:**
- Produces (in `lib.js`, pure functions, ES module): `filterItems(items, category: string) -> items` (`"all"` returns everything), `timeAgo(iso: string, now: Date) -> string` ("5 min ago", "2h ago", "3d ago"), `categoryLabel(category: string) -> string`.

- [ ] **Step 1: Write failing `node --test` tests:** `filterItems` for all/one category/no match; `timeAgo` for minutes, hours, days; `categoryLabel` for all six categories.
- [ ] **Step 2:** Run `node --test site/test/`; expect FAIL. **Step 3:** Implement `lib.js`.
- [ ] **Step 4:** Run; expect PASS.
- [ ] **Step 5:** Build the page: header with "Updated … ago" from `generated_at`, category chips, cards (category tag, title, summary, source/signal line, "Read article" link with `target=_blank rel=noopener`), dark mode via `prefers-color-scheme`, relative paths only. States: empty `items` → "No items yet, check back after the next update"; fetch failure with no cache → "Couldn't load the digest. Check your connection." (Review Focus #5).
- [ ] **Step 6:** `sw.js`: precache shell, network-first for `feed.json` with cache fallback, versioned cache name. `manifest.webmanifest`: `start_url: "./"`, `scope: "./"`, `display: standalone`, both icons. Generate simple icons with Pillow or hand-draw SVG-to-PNG; nothing branded.
- [ ] **Step 7:** Serve `site/` plus a copy of `data/feed.json` locally (`python -m http.server` from a temp dir, run in the background). Verify in Chrome that it renders, the chips filter, offline works after one load, and the install prompt appears. Report anything not verified.
- [ ] **Step 8:** Commit `feat: PWA reader`.

### Task 11: Workflow, repo, first deploy

**Files:**
- Create: `.github/workflows/digest.yml`, `README.md`

- [ ] **Step 1:** Write `digest.yml`: triggers `schedule` at `0 12,18,0 * * *` (UTC; = 07:00, 13:00, 19:00 US Eastern in winter, one hour earlier on the clock in summer) and `workflow_dispatch`. Permissions `contents: write`, `pages: write`, `id-token: write`. Steps: checkout, setup-python 3.13, `pip install .`, run `python -m collector.run` (env `ANTHROPIC_API_KEY` from secrets, `GITHUB_TOKEN`), commit `data/` if changed (`git pull --rebase` first; the commit step also keeps the schedule alive), assemble `_site/` (`site/*` + `data/feed.json`), `upload-pages-artifact`, `deploy-pages`. Use a `concurrency` group so runs don't overlap. If the collector exits 1, skip deploy and let the job fail visibly.
- [ ] **Step 2:** Write `README.md` (what it is, how to add a source, how to change the schedule, how to run locally). Commit `feat: scheduled workflow and README`.
- [ ] **Step 3: Ask the owner to confirm** the repo name (default `ai-news`) and visibility. Then `gh repo create <name> --source . --push`, enable Pages with `gh api -X POST repos/<owner>/<name>/pages -f build_type=workflow`.
- [ ] **Step 4: Ask the owner for permission** to set the secret, then `gh secret set ANTHROPIC_API_KEY < ~/AI/anthropic.key` (stdin only, never echoed).
- [ ] **Step 5:** `gh workflow run digest.yml`, then watch the run with `gh run watch`. Verify: the job is green, `data/feed.json` was committed, the Pages URL loads the reader with the new feed, and the Reddit source's status (ok or blocked) is reported to the owner.
- [ ] **Step 6:** Give the owner the Pages URL and the Android steps: open in Chrome, menu → "Add to Home screen".

---

## Self-review notes

- Spec coverage: pipeline stages 1–6 → Tasks 6/3/2/7/4/8; sources → 6; ranking → 4; feed contract → 5; reader features (list, chips, dark mode, offline, manifest) → 10; scheduling, failure handling, cost cap → 8/11; testing → every task plus Task 9's live run.
- Deviations from spec to flag to the owner: GitHub "star gain in 48h" is approximated by stars of recently created repos (Task 6); cron is fixed UTC so local clock times shift an hour in summer (Task 11).
