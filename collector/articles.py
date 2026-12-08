"""Fetch and extract readable article text."""
import trafilatura

from .http import HttpClient

MIN_CHARS = 200  # shorter extractions are boilerplate (cookie notices, paywalls), not articles


def fetch_text(url: str, http: HttpClient, max_chars: int = 6000) -> str:
    try:
        html = http.get_text(url)
        text = trafilatura.extract(html) or ""
    except Exception:  # fetch or extraction problems must never fail the run
        return ""
    text = text.strip()
    if len(text) < MIN_CHARS:
        return ""
    return text[:max_chars]
