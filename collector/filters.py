"""Cheap, no-LLM pre-filter that drops tutorial/how-to style titles."""
import re

_PATTERNS = [
    r"\bhow to\b",
    r"\btutorial\b",
    r"step[- ]by[- ]step",
    r"\bguide to\b",
    r"^\d+ (ways|tips|tricks)\b",
    r"cheat ?sheet",
    r"\bfor beginners\b",
]
_HOWTO = re.compile("|".join(_PATTERNS), re.IGNORECASE)


def is_howto(title: str) -> bool:
    return bool(_HOWTO.search(title))
