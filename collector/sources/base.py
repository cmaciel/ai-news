"""Helpers shared by source fetchers."""
import calendar
import re
from datetime import datetime, timezone
from typing import Callable

from ..http import FetchError


def collect(jobs: list[Callable[[], list]]) -> list:
    """Run jobs; tolerate partial failure, raise FetchError only if every job failed."""
    results: list = []
    errors: list[FetchError] = []
    for job in jobs:
        try:
            results.extend(job())
        except FetchError as e:
            errors.append(e)
    if jobs and len(errors) == len(jobs):
        raise FetchError(f"all requests failed; last: {errors[-1]}")
    return results


def from_epoch(seconds: float) -> datetime:
    return datetime.fromtimestamp(seconds, tz=timezone.utc)


def from_struct(t) -> datetime:
    return datetime.fromtimestamp(calendar.timegm(t), tz=timezone.utc)


def parse_iso(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(timezone.utc)


def strip_html(s: str, limit: int = 1000) -> str:
    text = re.sub(r"<[^>]+>", " ", s or "")
    return re.sub(r"\s+", " ", text).strip()[:limit]
