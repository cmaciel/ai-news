"""Small HTTP client: timeout, one retry, generic user agent, uniform FetchError."""
import time
from typing import Any

import requests


class FetchError(Exception):
    """Any failure to fetch or parse a remote resource."""


class HttpClient:
    user_agent = "ai-news-digest/0.1"

    def __init__(self, timeout: float = 15.0, retry_delay: float = 1.0):
        self.timeout = timeout
        self.retry_delay = retry_delay

    def _get(self, url: str, params: dict | None, headers: dict | None) -> requests.Response:
        hdrs = {"User-Agent": self.user_agent, **(headers or {})}
        last: Exception | None = None
        for attempt in range(2):
            try:
                resp = requests.get(url, params=params, headers=hdrs, timeout=self.timeout)
                resp.raise_for_status()
                return resp
            except requests.RequestException as e:
                last = e
                if attempt == 0:
                    time.sleep(self.retry_delay)
        raise FetchError(f"GET {url} failed: {last}")

    def get_json(self, url: str, params: dict | None = None, headers: dict | None = None) -> Any:
        resp = self._get(url, params, headers)
        try:
            return resp.json()
        except ValueError as e:
            raise FetchError(f"GET {url} returned invalid JSON: {e}") from e

    def get_text(self, url: str, params: dict | None = None, headers: dict | None = None) -> str:
        return self._get(url, params, headers).text
