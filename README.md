# AI News Digest

A personal digest of what is happening in AI models, architectures, optimization and deployment. It collects
from Hacker News, Hugging Face, GitHub, arXiv, Reddit (best effort) and lab/industry blogs, clusters duplicates,
ranks by traction, drops tutorials/how-tos, and has Claude Haiku write a title and one-paragraph summary for each
item. A GitHub Actions job refreshes it 3x/day and publishes a small installable web app (PWA) on GitHub Pages.

- Design: `docs/superpowers/specs/2026-12-08-ai-news-digest-design.md`
- Plan: `docs/superpowers/plans/2026-12-08-ai-news-digest.md`

## Read it on Android

Open the Pages URL in Chrome, then menu → **Add to Home screen**.

## Run locally

```bash
python3 -m venv .venv && .venv/bin/pip install -e '.[dev]'
.venv/bin/pytest && node --test "site/test/*.test.js"

.venv/bin/python -m collector.run --dry-run          # fetch + rank only: no LLM, writes nothing
ANTHROPIC_API_KEY=... .venv/bin/python -m collector.run   # full run, writes data/feed.json and data/seen.json
```

## Change things

- **Sources, weights, thresholds:** `collector/sources.yaml` (no code changes needed). A new RSS blog is one
  line under `sources.rss.feeds`; `source_bonus` lets a lab's posts pass the score floor without social signal.
- **Schedule:** the `cron` line in `.github/workflows/digest.yml` (UTC).
- **Cost control:** `max_llm_calls` per run in `sources.yaml`. Already-summarized stories are cached in
  `data/seen.json` and are never summarized twice.

## Failure behavior

A failing source is skipped. If too few sources succeed, every LLM call fails, or the run yields no items,
the run exits non-zero and keeps the previous feed; the workflow then skips deploying.


## Thumbnails
Each item shows a picture taken from the article itself: the page's preview image, else the first real picture in its body
(model-card charts and banners count). Auto-generated link cards (Hugging Face / GitHub), logos, avatars, badges, SVGs,
tiny images and very wide banners are skipped. Pictures are downloaded once, downscaled to at most 800px wide JPEGs and
stored in `data/img/` (about 30 KB each; deleted when their story ages out of `seen.json`). No picture means no image slot.

## CI layout
`digest.yml` has three jobs: `collect` (holds the Anthropic key, read-only repo access), `publish` (commits `data/`, no key),
`deploy` (Pages only). Actions are pinned by commit SHA and Python deps by `requirements.lock`
(regenerate it from a clean venv with `pip install . && pip freeze`).
