import pytest

from collector.filters import is_howto


@pytest.mark.parametrize(
    "title",
    [
        "How to fine-tune Llama 4 on your laptop",
        "A step-by-step guide to RAG",
        "10 ways to speed up inference",
        "Transformers cheat sheet",
        "Tutorial: quantization with bitsandbytes",
    ],
)
def test_howto_titles_rejected(title):
    assert is_howto(title) is True


@pytest.mark.parametrize(
    "title",
    [
        "Mistral releases Large 3 under Apache 2.0",
        "New sparse attention cuts KV cache 4x",
        "How Llama 4 was trained",
    ],
)
def test_news_titles_kept(title):
    assert is_howto(title) is False
