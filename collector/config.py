"""Load tunables and per-source settings from sources.yaml."""
from dataclasses import dataclass, field

import yaml

_REQUIRED = ("min_score", "half_life_hours", "max_llm_calls", "min_sources_ok", "weights", "sources")


@dataclass
class Config:
    min_score: float
    half_life_hours: float
    max_llm_calls: int
    min_sources_ok: int
    weights: dict[str, float]
    sources: dict[str, dict]
    window_hours: int = 48
    feed_size: int = 40
    max_image_fetches: int = 40
    source_bonus: dict[str, float] = field(default_factory=dict)


def load_config(path: str) -> Config:
    with open(path) as f:
        raw = yaml.safe_load(f) or {}
    for key in _REQUIRED:
        if key not in raw:
            raise ValueError(f"config missing required key: {key}")
    return Config(**raw)
