"""Traction scoring with time decay."""
import math
from datetime import datetime

from .models import Cluster


def score(
    cluster: Cluster,
    weights: dict[str, float],
    source_bonus: dict[str, float],
    half_life_hours: float,
    now: datetime,
    first_seen: datetime | None = None,
) -> float:
    signal = sum(weights.get(k, 0.0) * math.log1p(v) for k, v in cluster.signals.items())
    multi_source = 0.5 * (len(cluster.source_names) - 1)
    bonus = max(source_bonus.get(name, 0.0) for name in cluster.source_names)
    age_hours = max((now - (first_seen or cluster.first_seen)).total_seconds() / 3600.0, 0.0)
    return (signal + multi_source + bonus) * 0.5 ** (age_hours / half_life_hours)
