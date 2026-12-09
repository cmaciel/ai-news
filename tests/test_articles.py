import io

import pytest
from PIL import Image

from collector.articles import Article, fetch_article, fetch_thumbnail
from collector.http import FetchError

BODY = "".join(f"<p>Paragraph {i}: Mistral released Large 3, an open-weights model with strong reasoning, "
               f"long context and efficient serving on commodity GPUs.</p>" for i in range(8))


def page(head=""):
    return f"<html><head>{head}</head><body><article><h1>Large 3</h1>{BODY}</article></body></html>"


class FakeHttp:
    def __init__(self, text=None, data=None, error=None):
        self.text, self.data, self.error, self.asked = text, data, error, []

    def get_text(self, url, params=None, headers=None):
        if self.error:
            raise self.error
        return self.text

    def get_bytes(self, url, max_bytes, params=None, headers=None):
        self.asked.append((url, max_bytes))
        if self.error:
            raise self.error
        return self.data


def png(w, h, mode="RGB", fmt="PNG"):
    buf = io.BytesIO()
    Image.new(mode, (w, h), (200, 30, 30) if mode == "RGB" else None).save(buf, fmt)
    return buf.getvalue()


# ---- fetch_article
def test_article_carries_text_and_og_image():
    a = fetch_article("https://x.example/a", FakeHttp(page('<meta property="og:image" content="https://cdn.example/hero.jpg">')))
    assert isinstance(a, Article) and "Paragraph 0" in a.text and a.image_urls == ["https://cdn.example/hero.jpg"]


def test_relative_image_url_is_resolved_against_the_article():
    a = fetch_article("https://x.example/news/a", FakeHttp(page('<meta property="og:image" content="/img/hero.jpg">')))
    assert a.image_urls == ["https://x.example/img/hero.jpg"]


def test_non_http_image_url_is_dropped():
    a = fetch_article("https://x.example/a", FakeHttp(page('<meta property="og:image" content="data:image/png;base64,AAAA">')))
    assert a.image_urls == []


def test_page_without_image_has_none():
    assert fetch_article("https://x.example/a", FakeHttp(page())).image_urls == []


def test_article_failure_is_empty_not_raised():
    a = fetch_article("https://x.example/a", FakeHttp(error=FetchError("boom")))
    assert a == Article("", [])


def test_image_is_kept_even_when_text_is_boilerplate():
    html = '<html><head><meta property="og:image" content="https://c.example/i.jpg"></head><body><p>Cookies</p></body></html>'
    a = fetch_article("https://x.example/a", FakeHttp(html))
    assert a.text == "" and a.image_urls == ["https://c.example/i.jpg"]


def body_page(head, imgs):
    tags = "".join(f'<img src="{u}">' for u in imgs)
    return f"<html><head>{head}</head><body><article><h1>Large 3</h1>{tags}{BODY}</article></body></html>"


def test_generated_social_cards_are_not_the_articles_picture():
    head = ('<meta property="og:image" content="https://cdn-thumbnails.huggingface.co/social-thumbnails/models/a/b.png">'
            '<meta name="twitter:image" content="https://opengraph.githubassets.com/abc/o/r">')
    a = fetch_article("https://huggingface.co/a/b", FakeHttp(body_page(head, [])))
    assert a.image_urls == []


def test_body_pictures_are_candidates_when_meta_has_none_and_logos_are_skipped():
    imgs = ["/front/assets/huggingface_logo-noborder.svg", "https://cdn-avatars.huggingface.co/v1/x/y.png",
            "https://img.shields.io/badge/license-mit-blue.png", "https://huggingface.co/a/b/resolve/main/hero.webp",
            "/a/b/resolve/main/chart.png"]
    a = fetch_article("https://huggingface.co/a/b", FakeHttp(body_page("", imgs)))
    assert a.image_urls == ["https://huggingface.co/a/b/resolve/main/hero.webp",
                            "https://huggingface.co/a/b/resolve/main/chart.png"]


def test_meta_image_comes_first_and_candidates_are_limited_and_unique():
    head = '<meta property="og:image" content="https://c.example/og.jpg">'
    imgs = ["https://c.example/og.jpg"] + [f"https://c.example/p{i}.jpg" for i in range(10)]
    a = fetch_article("https://x.example/a", FakeHttp(body_page(head, imgs)))
    assert a.image_urls[0] == "https://c.example/og.jpg" and len(a.image_urls) == 4 == len(set(a.image_urls))


# ---- fetch_thumbnail
def test_large_image_is_downscaled_to_a_jpeg_thumbnail():
    http = FakeHttp(data=png(2400, 1200))
    out = fetch_thumbnail("https://c.example/i.png", http)
    img = Image.open(io.BytesIO(out))
    assert img.format == "JPEG" and img.size == (800, 400)
    assert http.asked[0][1] <= 10_000_000  # download is capped


def test_medium_image_is_not_upscaled_or_needlessly_resized():
    img = Image.open(io.BytesIO(fetch_thumbnail("https://c.example/i.png", FakeHttp(data=png(500, 300)))))
    assert img.size == (500, 300)


def test_transparent_png_becomes_a_valid_jpeg():
    out = fetch_thumbnail("https://c.example/i.png", FakeHttp(data=png(600, 400, "RGBA")))
    assert Image.open(io.BytesIO(out)).mode == "RGB"


@pytest.mark.parametrize("data", [png(120, 120), png(1000, 80), png(3000, 400), b"<html>not an image</html>", b""])
def test_tiny_banner_or_non_image_is_rejected(data):
    assert fetch_thumbnail("https://c.example/i", FakeHttp(data=data)) is None


def test_thumbnail_download_failure_is_none():
    assert fetch_thumbnail("https://c.example/i", FakeHttp(error=FetchError("x"))) is None
