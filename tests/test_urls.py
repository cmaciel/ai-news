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


def test_keeps_non_default_port_but_drops_default_ones():
    assert canonicalize_url("https://example.com:8443/a") == "https://example.com:8443/a"
    assert canonicalize_url("http://example.com:80/a") == "https://example.com/a"
    assert canonicalize_url("https://example.com:443/a") == "https://example.com/a"


def test_bare_host_trailing_slash_is_the_same_url():
    assert canonicalize_url("https://example.com") == canonicalize_url("https://example.com/")


def test_export_arxiv_host_collapses_to_arxiv():
    assert canonicalize_url("http://export.arxiv.org/abs/2512.01234v3") == "https://arxiv.org/abs/2512.01234"


def test_ref_param_is_kept_because_it_is_meaningful_on_many_sites():
    assert canonicalize_url("https://github.com/o/r/blob/main/x?ref=v2") == "https://github.com/o/r/blob/main/x?ref=v2"
    assert canonicalize_url("https://example.com/a?ref_src=twsrc") == "https://example.com/a"
