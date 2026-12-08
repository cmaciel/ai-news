# AI News Digest: Design

Date: 2026-12-08. Status: draft, awaiting approval.

## Intent and why

The owner tracks the AI field for themselves. They want a personal digest of what is happening in AI models, new architectures, optimization techniques and deployment/serving. They care about trends and about releases that are gaining traction, not about every announcement, and not about tutorials or how-tos. They read it on an Android phone. It refreshes 3 times a day without their PC being on.

Each item shows: a meaningful title, one paragraph with the key information, and a link to the full article.

## Goals

- Collect from many sources, consolidate duplicates (the same story from 5 outlets is one item), and rank by traction.
- Exclude how-tos, tutorials, listicles, course ads, and pure opinion/hype with no new information.
- Refresh 3x/day with no always-on machine of the owner's.
- Installable on Android as a PWA, with fast load and basic offline reading of the last feed.
- Cost: a few cents a day in API calls; everything else free-tier.

## Non-goals

- No native Android app, push notifications, accounts, or multi-user support.
- No full-text archive or search engine. Recent history only.
- No scraping of paywalled or login-gated content.
- No editorializing beyond the summary paragraph.

## Anti-goals (failure even if it "works")

- A noisy firehose where the owner has to hunt for signal.
- Summaries that invent details not in the source. Summaries must come only from the fetched text.
- Dead or wrong links. Every link must be the original article URL, not an aggregator thread, unless no article exists (for example a model release that is only a Hugging Face page or a GitHub repo).

## Constraints

- Hosting: GitHub Actions (collector, cron) and GitHub Pages (reader). Free tier only. The Pages site is public.
- Secrets: the Anthropic API key lives only as a GitHub repo secret. It is never committed and never written to logs.
- Scheduled workflows can run 5 to 20 minutes late. Acceptable.
- Python for the collector. The reader is plain HTML/CSS/JS with no framework and no build step.

## Approaches considered

| | Where it runs | Phone access | Trade-off |
|---|---|---|---|
| A | Owner's PC (systemd timer) | PWA over Tailscale or home Wi-Fi | Free, but misses updates when the PC is off, and Tailscale is not installed |
| **B (chosen)** | GitHub Actions + Pages | PWA from any network | Works with the PC off; page is public; cron can run late |
| C | PC or cloud | Native Android app | Only option with push notifications; far more work for a reader app |

The owner chose B. C stays open later because the app could read B's JSON feed unchanged.

## Design

### Repo layout

```
~/AI/news/
  collector/            Python package: sources, filter, cluster, rank, summarize, publish
  collector/sources.yaml  source list and per-source settings (editable without code changes)
  site/                 static reader: index.html, app.js, style.css, manifest.webmanifest, sw.js, icons/
  data/feed.json        latest digest (committed by the workflow)
  data/seen.json        URLs/cluster ids already summarized, to avoid repeat API calls
  .github/workflows/digest.yml
  tests/
  docs/superpowers/specs/
```

### Pipeline (one run)

1. **Fetch.** Pull candidates from the sources below, last ~48 hours, in parallel with timeouts. One failing source never fails the run; it is logged and skipped.
2. **Normalize and dedupe.** Canonicalize URLs (strip tracking params), then cluster items that point to the same URL or have highly similar titles. The cluster keeps all source links and signals.
3. **Pre-filter (cheap, no LLM).** Drop items matching how-to patterns in the title (for example "how to", "tutorial", "guide to", "step-by-step", "N ways", "cheat sheet"), and drop items below a minimum traction floor.
4. **Classify and summarize (Claude Haiku 5.5, one call per surviving cluster).** Input: title, source, fetched article text (truncated). Output as structured JSON: `include` (bool), `category` (model_release | architecture | optimization | deployment | research_trend | other), `title` (rewritten, meaningful, under ~90 characters), `summary` (one paragraph, 60 to 100 words, facts only from the supplied text), `reason_excluded` when `include` is false. The prompt tells the model to exclude tutorials, how-tos, marketing fluff, and opinion without new information. Clusters already in `seen.json` are not re-summarized; only their traction score is refreshed.
5. **Rank.** Score = weighted traction signals, time-decayed (so a rising story outranks an old one). See Ranking.
6. **Publish.** Write `data/feed.json` (top ~40 items, newest rankings first), copy it and `site/` into the Pages artifact, and commit `feed.json` and `seen.json` back to the repo. This commit is also what keeps the schedule alive.

### Sources (initial list, editable in `sources.yaml`)

- **Hacker News** (Algolia API): stories matching AI/LLM keywords, with points and comment counts.
- **Reddit** (public JSON): r/LocalLLaMA, r/MachineLearning, with score and comments.
- **Hugging Face**: trending models and daily papers.
- **GitHub**: trending/star-velocity for AI repos (via search API, sorted by recent stars).
- **arXiv**: cs.LG, cs.CL, cs.AI listings, used only as a signal when a paper is also being discussed elsewhere (arXiv alone is too high-volume).
- **RSS** from lab and industry blogs (Anthropic, OpenAI, Google DeepMind, Meta AI, Mistral, NVIDIA, Hugging Face blog) and news sites focused on AI. The exact feed URLs are verified during build, and any that do not exist are dropped.

### Ranking (traction)

Per cluster: normalized sum of Hacker News points and comments, Reddit score, GitHub star gain in 48 hours, Hugging Face likes/downloads, plus a bonus for the number of independent sources covering it. Weights live in `sources.yaml`. The score decays with age. Exact weights are tuned against real output during build.

### Feed format (`data/feed.json`)

```json
{
  "generated_at": "2026-12-08T17:00:00Z",
  "items": [
    {
      "id": "stable-cluster-id",
      "title": "…",
      "summary": "…",
      "category": "model_release",
      "url": "https://original-article",
      "sources": [{"name": "Hacker News", "url": "…", "signal": "412 pts"}],
      "score": 0.87,
      "first_seen": "…"
    }
  ]
}
```

This format is the contract the reader depends on, and it keeps a native app possible later.

### Reader (PWA)

- One scrolling list, ranked, with a "Updated 2h ago" line at the top.
- Each card: category tag, title, summary paragraph, source/traction line, and a button that opens the original article.
- Category filter chips (All, Models, Architecture, Optimization, Deployment, Research).
- Dark mode following the system setting; mobile-first layout.
- Service worker caches the shell and the last `feed.json` so it opens offline and revalidates when online.
- Web manifest and icons so Chrome offers "Add to Home screen".

### Scheduling

`digest.yml` runs on cron 3x/day (default 07:00, 13:00, 19:00 America/New_York, written as UTC cron lines) and on manual dispatch. Time zone is the owner's current one per the session and can be changed in one line.

### Failure handling

- A source failure is logged and skipped. If fewer than a minimum number of sources succeed, the run keeps the previous `feed.json` and fails visibly rather than publishing an empty feed.
- An API failure on one cluster skips that cluster. A run-wide API failure keeps the previous feed.
- A hard per-run cap on LLM calls bounds cost.

### Testing

Unit tests for URL canonicalization, clustering, the pre-filter, ranking, and feed schema validation, plus tests of the summarizer using a stubbed Claude client. One manual end-to-end run locally against live sources before the first push.

## Decided by the owner

- Option B: GitHub Actions + Pages.
- Personal use, Android phone, updated 3x/day.
- Project lives in `~/AI/news`.

## Calls made by me (the owner can override)

- Python for the collector; plain-JS PWA reader with no framework.
- Claude Haiku 5.5 for classify+summarize.
- Source list above, 48-hour window, ~40 items in the feed.
- Run times 07:00 / 13:00 / 19:00 Eastern.
- Public Pages site, no authentication.
- Repo name `ai-news` (to be confirmed before creation), under the owner's GitHub account.

## Left to the builder

- Exact RSS feed URLs and any per-source quirks.
- Similarity threshold for clustering, ranking weights, traction floor, and the how-to patterns, tuned against real output.
- Prompt wording for the classifier/summarizer.
- Visual design of the reader within the constraints above.

## Needs the owner at build time

- Confirm the GitHub repo name and visibility before `gh` creates it.
- Permission to use the Anthropic key (`~/AI/anthropic.key`) for local testing, and the key set as a repo secret. I will not read or upload the key without being asked.
