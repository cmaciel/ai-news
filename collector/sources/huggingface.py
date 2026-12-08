from datetime import datetime

from ..http import FetchError, HttpClient
from ..models import Candidate
from .base import collect, parse_iso, strip_html

MODELS = "https://huggingface.co/api/models"
_DERIVATIVE_PREFIXES = ("base_model:finetune:", "base_model:quantized:", "base_model:adapter:", "base_model:merge:")


def _is_derivative(tags: list[str]) -> bool:
    """Quantizations, finetunes, adapters and merges flood trending lists; keep original releases."""
    return "gguf" in tags or any(t.startswith(_DERIVATIVE_PREFIXES) for t in tags)

PAPERS = "https://huggingface.co/api/daily_papers"


def _models(cfg: dict, http: HttpClient, now: datetime) -> list[Candidate]:
    data = http.get_json(MODELS, params={"sort": "trendingScore", "limit": cfg.get("models_limit", 50)})
    if not isinstance(data, list):
        raise FetchError("huggingface models: unexpected payload")
    out = []
    for m in data:
        if not isinstance(m, dict) or not m.get("id") or _is_derivative(m.get("tags") or []):
            continue
        hint = ", ".join(filter(None, [m.get("pipeline_tag"), *(m.get("tags") or [])[:10]]))
        out.append(Candidate(
            source="Hugging Face",
            title=m["id"],
            url=f"https://huggingface.co/{m['id']}",
            published=now,  # observed trending now; the model itself may be older
            signals={"hf_likes": float(m.get("likes") or 0), "hf_downloads": float(m.get("downloads") or 0)},
            text_hint=hint,
        ))
    return out


def _papers(http: HttpClient, now: datetime) -> list[Candidate]:
    data = http.get_json(PAPERS)
    if not isinstance(data, list):
        raise FetchError("huggingface papers: unexpected payload")
    out = []
    for entry in data:
        p = entry.get("paper") if isinstance(entry, dict) else None
        if not p or not p.get("id") or not p.get("title"):
            continue
        out.append(Candidate(
            source="Hugging Face",
            title=p["title"],
            url=f"https://arxiv.org/abs/{p['id']}",
            published=parse_iso(p["publishedAt"]) if p.get("publishedAt") else now,
            signals={"hf_likes": float(p.get("upvotes") or 0)},
            text_hint=strip_html(p.get("summary", "")),
        ))
    return out


def fetch(cfg: dict, http: HttpClient, now: datetime) -> list[Candidate]:
    return collect([lambda: _models(cfg, http, now), lambda: _papers(http, now)])
