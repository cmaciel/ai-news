"""Small HTTP client: timeout, one retry, size caps, generic user agent, uniform FetchError."""
import json
import time
from typing import Any

import requests

MAX_JSON_BYTES = 10_000_000


class FetchError(Exception):
    """Any failure to fetch or parse a remote resource."""


class HttpClient:
    user_agent = "ai-news-digest/0.1"

    def __init__(self, timeout: float = 15.0, retry_delay: float = 1.0, max_text_bytes: int = 2_000_000):
        self.timeout = timeout
        self.retry_delay = retry_delay
        self.max_text_bytes = max_text_bytes

    def _get(self, url: str, params: dict | None, headers: dict | None, max_bytes: int,
             truncate: bool) -> tuple[bytes, str | None]:
        """Body (at most max_bytes) and declared encoding. Over the cap: truncate, or fail."""
        hdrs = {"User-Agent": self.user_agent, **(headers or {})}
        last: Exception | None = None
        for attempt in range(2):
            try:
                with requests.get(url, params=params, headers=hdrs, timeout=self.timeout, stream=True) as resp:
                    resp.raise_for_status()
                    body = bytearray()
                    for chunk in resp.iter_content(65536):
                        body += chunk
                        if len(body) > max_bytes:
                            if not truncate:
                                raise FetchError(f"GET {url} exceeds {max_bytes} bytes")
                            return bytes(body[:max_bytes]), resp.encoding
                    return bytes(body), resp.encoding
            except requests.RequestException as e:
                last = e
                if attempt == 0:
                    time.sleep(self.retry_delay)
        raise FetchError(f"GET {url} failed: {last}")

    def get_json(self, url: str, params: dict | None = None, headers: dict | None = None) -> Any:
        body, _ = self._get(url, params, headers, MAX_JSON_BYTES, truncate=False)
        try:
            return json.loads(body)
        except ValueError as e:
            raise FetchError(f"GET {url} returned invalid JSON: {e}") from e

    def get_text(self, url: str, params: dict | None = None, headers: dict | None = None) -> str:
        body, encoding = self._get(url, params, headers, self.max_text_bytes, truncate=True)
        return body.decode(encoding or "utf-8", errors="replace")

    def get_bytes(self, url: str, max_bytes: int, params: dict | None = None, headers: dict | None = None) -> bytes:
        return self._get(url, params, headers, max_bytes, truncate=False)[0]
