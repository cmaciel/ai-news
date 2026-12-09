"""Fetch an article once: readable text plus its lead image, and make thumbnails from images."""
import io
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

import trafilatura
from PIL import Image, ImageOps

from .http import FetchError, HttpClient

MIN_CHARS = 200  # shorter extractions are boilerplate (cookie notices, paywalls), not articles
THUMB_MAX_WIDTH = 800  # sharp on a phone card, a fraction of original size
THUMB_MIN_WIDTH = 300  # smaller images are icons and logos, not pictures worth showing
THUMB_MIN_HEIGHT = 150  # very wide strips are banners
MAX_DOWNLOAD_BYTES = 10_000_000
Image.MAX_IMAGE_PIXELS = 50_000_000  # refuse decompression bombs (Pillow raises above 2x this)


@dataclass
class Article:
    text: str
    image_url: str | None


def _http_url(value: str | None, base: str) -> str | None:
    if not value:
        return None
    url = urljoin(base, value.strip())
    return url if urlsplit(url).scheme in ("http", "https") else None


def fetch_article(url: str, http: HttpClient, max_chars: int = 6000) -> Article:
    try:
        html = http.get_text(url)
    except Exception:  # fetch problems must never fail the run
        return Article("", None)
    text, image = "", None
    try:
        text = (trafilatura.extract(html) or "").strip()
        meta = trafilatura.extract_metadata(html, default_url=url)
        image = _http_url(getattr(meta, "image", None), url)
    except Exception:
        pass
    return Article(text[:max_chars] if len(text) >= MIN_CHARS else "", image)


def fetch_thumbnail(image_url: str, http: HttpClient) -> bytes | None:
    """Downscaled JPEG bytes of the image, or None when it is missing, unusable, or too small to be worth showing."""
    try:
        raw = http.get_bytes(image_url, max_bytes=MAX_DOWNLOAD_BYTES)
        img = Image.open(io.BytesIO(raw))
        img = ImageOps.exif_transpose(img)
        w, h = img.size
        if w < THUMB_MIN_WIDTH or h < THUMB_MIN_HEIGHT:
            return None
        if img.mode in ("RGBA", "LA", "P"):
            img = img.convert("RGBA")
            flat = Image.new("RGB", img.size, (255, 255, 255))
            flat.paste(img, mask=img.getchannel("A"))
            img = flat
        else:
            img = img.convert("RGB")
        if w > THUMB_MAX_WIDTH:
            img = img.resize((THUMB_MAX_WIDTH, max(1, round(h * THUMB_MAX_WIDTH / w))), Image.LANCZOS)
        out = io.BytesIO()
        img.save(out, "JPEG", quality=80, optimize=True)
        return out.getvalue()
    except (FetchError, OSError, ValueError, Image.DecompressionBombError):
        return None


def fetch_text(url: str, http: HttpClient, max_chars: int = 6000) -> str:
    return fetch_article(url, http, max_chars).text
