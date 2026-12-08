"""Core data types shared across the pipeline."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import datetime

from .urls import canonicalize_url


@dataclass
class Candidate:
    source: str
    title: str
    url: str
    published: datetime  # tz-aware UTC
    signals: dict[str, float] = field(default_factory=dict)
    discussion_url: str | None = None
    text_hint: str = ""
    signal_only: bool = False


@dataclass
class Cluster:
    id: str
    candidates: list[Candidate]

    @property
    def primary(self) -> Candidate:
        """Earliest non-signal-only candidate; falls back to earliest overall."""
        pool = [c for c in self.candidates if not c.signal_only] or self.candidates
        return min(pool, key=lambda c: c.published)

    @property
    def url(self) -> str:
        return canonicalize_url(self.primary.url)

    @property
    def title(self) -> str:
        return self.primary.title

    @property
    def signals(self) -> dict[str, float]:
        total: dict[str, float] = {}
        for c in self.candidates:
            for k, v in c.signals.items():
                total[k] = total.get(k, 0.0) + v
        return total

    @property
    def source_names(self) -> list[str]:
        names: list[str] = []
        for c in self.candidates:
            if c.source not in names:
                names.append(c.source)
        return names

    @property
    def first_seen(self) -> datetime:
        return min(c.published for c in self.candidates)


def cluster_id_for(url: str) -> str:
    return hashlib.sha1(canonicalize_url(url).encode()).hexdigest()[:12]
