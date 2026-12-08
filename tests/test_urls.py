import pytest

from collector.urls import canonicalize_url


def test_strips_tracking_params():
    assert (
        canonicalize_url("https://example.com/a?utm_source=x&id=3&fbclid=z")
        == "https://example.com/a?id=3"
    )


def test_normalizes_scheme_www_slash_fragment():
    assert canonicalize_url("http://www.Example.com/a/#top") == "https://example.com/a"


@pytest.mark.parametrize(
    "url",
    [
        "https://arxiv.org/pdf/2512.01234v2.pdf",
        "https://arxiv.org/abs/2512.01234v1",
        "https://arxiv.org/abs/2512.01234",
    ],
)
def test_arxiv_variants_collapse(url):
    assert canonicalize_url(url) == "https://arxiv.org/abs/2512.01234"


def test_sorts_remaining_query_params():
    assert canonicalize_url("https://example.com/a?b=2&a=1") == "https://example.com/a?a=1&b=2"
